from __future__ import annotations

from dataclasses import dataclass
import io
import os
from pathlib import Path
from typing import Any, BinaryIO, Optional, cast

from google.auth.transport.requests import Request
from google.oauth2 import service_account
from google.oauth2.credentials import Credentials
from google.auth.exceptions import RefreshError
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload, MediaIoBaseUpload


@dataclass(frozen=True)
class DriveAuthConfig:
    service_account_file: Path
    scopes: tuple[str, ...] = (
        "https://www.googleapis.com/auth/drive",
    )


@dataclass(frozen=True)
class DriveUserOAuthConfig:
    """
    OAuth 2.0 для личного аккаунта (JSON «Desktop / installed» из Google Cloud Console).

    При первом запуске откроется браузер; токен сохранится в `token_path` для последующих запусков.
    """

    client_secrets_file: Path
    token_path: Path = Path("token_google_drive_user.json")
    scopes: tuple[str, ...] = (
        # Нужно для поиска папок/файлов по имени и создания файлов в существующих папках.
        # Важно: при смене scope удалите старый token-файл и пройдите OAuth заново.
        "https://www.googleapis.com/auth/drive",
    )


class GoogleDriveUserCRUD:
    """
    Google Drive API v3 от имени пользователя (OAuth 2.0), не сервисный аккаунт.

    Созданные Google Документы и Таблицы появляются в Drive пользователя, в указанной папке.
    """

    MIME_GOOGLE_DOCUMENT = "application/vnd.google-apps.document"
    MIME_GOOGLE_SPREADSHEET = "application/vnd.google-apps.spreadsheet"

    def __init__(
        self,
        oauth: DriveUserOAuthConfig,
        *,
        default_folder_id: Optional[str] = None,
        application_name: str = "GoogleDriveUserCRUD",
        credentials: Optional[Credentials] = None,
    ) -> None:
        self._oauth = oauth
        self._default_folder_id = default_folder_id
        self._application_name = application_name
        # Важно: этот класс работает от имени пользователя (OAuth).
        # Если credentials переданы явно (например, получены/прокинуты клиентом),
        # то мы НЕ делаем скрытую авторизацию/рефреш из файлов — используем их как есть.
        self._credentials: Optional[Credentials] = credentials
        self._service = None

    @property
    def default_folder_id(self) -> Optional[str]:
        return self._default_folder_id

    @staticmethod
    def normalize_drive_id(value: str) -> str:
        """
        Нормализовать ID Drive-объекта.

        Частая ошибка: копируют из URL вместе с `?ths=true` или целиком URL.
        """
        v = value.strip().strip('"').strip("'")
        # Если передали полный URL — попробуем вытащить id=... или сегмент /folders/<id>
        if "://" in v:
            # id=... в query
            if "id=" in v:
                v = v.split("id=", 1)[1]
            # .../folders/<id>
            if "/folders/" in v:
                v = v.split("/folders/", 1)[1]
            # .../d/<id>/ (часто для Drive файлов)
            if "/d/" in v:
                v = v.split("/d/", 1)[1]
        # Отрезаем query/fragment (например ?ths=true)
        v = v.split("?", 1)[0].split("#", 1)[0]
        # Отрезаем возможный хвост после слеша
        v = v.split("/", 1)[0]
        return v

    def _resolve_folder_id(self, folder_id: Optional[str]) -> str:
        fid = folder_id or self._default_folder_id
        if not fid:
            raise ValueError(
                "Укажите folder_id в вызове метода или задайте default_folder_id при создании клиента."
            )
        return self.normalize_drive_id(fid)

    def _load_or_refresh_credentials(self) -> Credentials:
        if self._credentials and self._credentials.valid:
            return self._credentials

        # Если credentials были переданы извне, но сейчас невалидны — пусть вызывающая сторона
        # решает, как их обновлять/получать. Мы не делаем интерактивный OAuth без запроса.
        if self._credentials is not None:
            raise ValueError(
                "Переданные credentials невалидны/истекли. Обновите их снаружи или создайте клиент без credentials."
            )

        creds: Optional[Credentials] = None
        token_path = self._oauth.token_path
        if token_path.exists():
            creds = Credentials.from_authorized_user_file(
                str(token_path),
                scopes=list(self._oauth.scopes),
            )

        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except RefreshError as e:
                # Частый кейс: поменяли scopes (например drive.file -> drive), а refresh_token ещё старый.
                # Google отвечает invalid_scope. Решение — заново пройти OAuth.
                err = str(e)
                if "invalid_scope" in err.lower() or "invalid_scope" in repr(e).lower():
                    try:
                        token_path.unlink(missing_ok=True)  # type: ignore[arg-type]
                    except Exception:
                        pass
                    creds = None
                else:
                    raise

        if not creds or not creds.valid:
            flow = InstalledAppFlow.from_client_secrets_file(
                str(self._oauth.client_secrets_file),
                scopes=list(self._oauth.scopes),
            )
            creds = cast(
                Credentials,
                flow.run_local_server(
                    port=0,
                    access_type="offline",
                    prompt="consent",
                ),
            )

        assert creds is not None
        token_path.parent.mkdir(parents=True, exist_ok=True)
        token_path.write_text(creds.to_json(), encoding="utf-8")
        self._credentials = creds
        self._service = None
        return creds

    def _get_service(self):
        if self._service is not None:
            return self._service
        creds = self._load_or_refresh_credentials()
        self._service = build(
            "drive",
            "v3",
            credentials=creds,
            cache_discovery=False,
        )
        return self._service

    def create_google_document(
        self,
        name: str,
        *,
        folder_id: Optional[str] = None,
        fields: str = "id, name, mimeType, parents, webViewLink",
    ) -> dict[str, Any]:
        """Создать пустой Google Документ в папке пользователя."""
        parent = self._resolve_folder_id(folder_id)
        body: dict[str, Any] = {
            "name": name,
            "mimeType": self.MIME_GOOGLE_DOCUMENT,
            "parents": [parent],
        }
        svc = self._get_service()
        return (
            svc.files()
            .create(
                body=body,
                fields=fields,
                supportsAllDrives=True,
            )
            .execute()
        )

    def create_google_spreadsheet(
        self,
        name: str,
        *,
        folder_id: Optional[str] = None,
        fields: str = "id, name, mimeType, parents, webViewLink",
    ) -> dict[str, Any]:
        """Создать пустую Google Таблицу в папке пользователя."""
        parent = self._resolve_folder_id(folder_id)
        body: dict[str, Any] = {
            "name": name,
            "mimeType": self.MIME_GOOGLE_SPREADSHEET,
            "parents": [parent],
        }
        svc = self._get_service()
        return (
            svc.files()
            .create(
                body=body,
                fields=fields,
                supportsAllDrives=True,
            )
            .execute()
        )

    def find_folder_id_by_name(
        self,
        folder_name: str,
        *,
        parent_id: Optional[str] = None,
    ) -> str:
        """
        Найти папку по имени и вернуть её id.

        По умолчанию ищем везде (чтобы не зависеть от структуры). Если нужно — ограничьте `parent_id`.
        """
        svc = self._get_service()
        escaped_folder_name = folder_name.replace("'", "\\'")
        q_parts = [
            "trashed = false",
            "mimeType = 'application/vnd.google-apps.folder'",
            f"name = '{escaped_folder_name}'",
        ]
        if parent_id:
            q_parts.append(f"'{parent_id}' in parents")
        q = " and ".join(q_parts)
        resp = (
            svc.files()
            .list(
                q=q,
                pageSize=10,
                fields="files(id, name, parents)",
                orderBy="name_natural",
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
            )
            .execute()
        )
        files = resp.get("files", [])
        if not files:
            raise FileNotFoundError(f"Папка {folder_name!r} не найдена (parent_id={parent_id!r}).")
        if len(files) > 1 and parent_id is None:
            # Без parent_id имя может быть не уникально — лучше не угадывать.
            raise ValueError(
                f"Найдено несколько папок с именем {folder_name!r}. "
                f"Уточните parent_id или передайте default_folder_id."
            )
        return cast(str, files[0]["id"])

    def find_file_in_folder(
        self,
        name: str,
        *,
        folder_id: str,
        mime_type: Optional[str] = None,
        fields: str = "files(id, name, mimeType, parents, webViewLink)",
    ) -> Optional[dict[str, Any]]:
        """Найти файл по имени в конкретной папке (вернёт первый матч или None)."""
        svc = self._get_service()
        escaped_name = name.replace("'", "\\'")
        q_parts = [
            "trashed = false",
            f"'{folder_id}' in parents",
            f"name = '{escaped_name}'",
        ]
        if mime_type:
            q_parts.append(f"mimeType = '{mime_type}'")
        q = " and ".join(q_parts)
        resp = (
            svc.files()
            .list(
                q=q,
                pageSize=1,
                fields=fields,
                orderBy="name_natural",
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
            )
            .execute()
        )
        files = resp.get("files", [])
        return files[0] if files else None

    def create_text_file(
        self,
        name: str,
        *,
        content: str = "",
        folder_id: Optional[str] = None,
        fields: str = "id, name, mimeType, parents, webViewLink",
        if_exists: str = "return",
    ) -> dict[str, Any]:
        """
        Создать обычный файл `text/plain` в папке пользователя.

        `if_exists`:
        - "return": если файл уже есть в папке — вернуть его метаданные
        - "error": бросить исключение
        """
        parent = self._resolve_folder_id(folder_id)
        existing = self.find_file_in_folder(name, folder_id=parent, mime_type="text/plain")
        if existing:
            if if_exists == "return":
                return existing
            raise FileExistsError(f"Файл {name!r} уже существует в папке id={parent}.")

        body: dict[str, Any] = {
            "name": name,
            "mimeType": "text/plain",
            "parents": [parent],
        }
        media = MediaIoBaseUpload(
            io.BytesIO(content.encode("utf-8")),
            mimetype="text/plain; charset=utf-8",
            resumable=False,
        )
        svc = self._get_service()
        return (
            svc.files()
            .create(
                body=body,
                media_body=media,
                fields=fields,
                supportsAllDrives=True,
            )
            .execute()
        )

    def create_krolik_roger_in_minicrm(
        self,
        *,
        minicrm_folder_name: str = "miniCRM",
        minicrm_folder_id: Optional[str] = None,
        file_name: str = "Кролик Роджер",
        if_exists: str = "return",
        parent_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """
        Создать файл 'Кролик Роджер' в папке 'miniCRM' (по имени папки).

        Важно: работает только из-под пользовательского OAuth-клиента (Credentials пользователя).
        """
        folder_id = (
            self.normalize_drive_id(minicrm_folder_id)
            if minicrm_folder_id
            else self.find_folder_id_by_name(minicrm_folder_name, parent_id=parent_id)
        )
        return self.create_text_file(file_name, folder_id=folder_id, if_exists=if_exists)


class GoogleDriveCRUD:
    """
    Обертка над Google Drive API v3 (сервисный аккаунт).

    Файлы сервисного аккаунта по умолчанию лежат в «Мой диск» этого аккаунта.
    Чтобы работать с общей папкой, расшарьте папку на email из JSON (`client_email`)
    и укажите `folder_id` или переменную окружения `GOOGLE_DRIVE_FOLDER_ID`.
    """

    def __init__(
        self,
        auth: DriveAuthConfig,
        *,
        folder_id: Optional[str] = None,
        application_name: str = "GoogleDriveCRUD",
    ) -> None:
        self._auth = auth
        self._folder_id = folder_id
        self._application_name = application_name
        self._service = None

    @property
    def folder_id(self) -> Optional[str]:
        return self._folder_id

    def _get_service(self):
        if self._service is not None:
            return self._service

        creds = service_account.Credentials.from_service_account_file(
            str(self._auth.service_account_file),
            scopes=list(self._auth.scopes),
        )
        self._service = build(
            "drive",
            "v3",
            credentials=creds,
            cache_discovery=False,
        )
        return self._service

    # -----------------------
    # READ (list / metadata / download)
    # -----------------------
    def list_files(
        self,
        *,
        query: Optional[str] = None,
        page_size: int = 100,
        fields: str = "nextPageToken, files(id, name, mimeType, parents, modifiedTime, size)",
        order_by: str = "folder, name_natural",
    ) -> list[dict[str, Any]]:
        """
        Список файлов по запросу `q` (синтаксис Drive search).
        Если `query` не задан — все не удалённые в корне или в `folder_id`, если он задан.
        """
        svc = self._get_service()
        q_parts: list[str] = ["trashed = false"]
        if query:
            q_parts.append(f"({query})")
        elif self._folder_id:
            q_parts.append(f"'{self._folder_id}' in parents")
        else:
            q_parts.append("'root' in parents")

        q = " and ".join(q_parts)
        out: list[dict[str, Any]] = []
        page_token: Optional[str] = None
        while True:
            resp = (
                svc.files()
                .list(
                    q=q,
                    pageSize=page_size,
                    fields=fields,
                    orderBy=order_by,
                    pageToken=page_token,
                    supportsAllDrives=True,
                    includeItemsFromAllDrives=True,
                )
                .execute()
            )
            out.extend(resp.get("files", []))
            page_token = resp.get("nextPageToken")
            if not page_token:
                break
        return out

    def list_all_files(
        self,
        *,
        page_size: int = 100,
        fields: str = "nextPageToken, files(id, name, mimeType, parents, modifiedTime, size)",
    ) -> list[dict[str, Any]]:
        """Все не удалённые файлы и папки на диске аккаунта (без ограничения по родителю)."""
        svc = self._get_service()
        q = "trashed = false"
        out: list[dict[str, Any]] = []
        page_token: Optional[str] = None
        while True:
            resp = (
                svc.files()
                .list(
                    q=q,
                    pageSize=page_size,
                    fields=fields,
                    orderBy="folder, name_natural",
                    pageToken=page_token,
                    supportsAllDrives=True,
                    includeItemsFromAllDrives=True,
                )
                .execute()
            )
            out.extend(resp.get("files", []))
            page_token = resp.get("nextPageToken")
            if not page_token:
                break
        return out

    def get_file(self, file_id: str, fields: str = "*") -> dict[str, Any]:
        """Метаданные одного файла."""
        svc = self._get_service()
        return (
            svc.files()
            .get(
                fileId=file_id,
                fields=fields,
                supportsAllDrives=True,
            )
            .execute()
        )

    def download_file_bytes(self, file_id: str) -> bytes:
        """Скачать содержимое файла в память (для бинарных и Google Docs — экспорт не подходит, см. `export_file_bytes`)."""
        svc = self._get_service()
        request = svc.files().get_media(fileId=file_id, supportsAllDrives=True)
        buf = io.BytesIO()
        downloader = MediaIoBaseDownload(buf, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()
        return buf.getvalue()

    def export_file_bytes(self, file_id: str, mime_type: str) -> bytes:
        """Экспорт Google Docs/Sheets/Slides в указанный MIME (например `text/plain`, `application/pdf`)."""
        svc = self._get_service()
        request = svc.files().export_media(fileId=file_id, mimeType=mime_type)
        buf = io.BytesIO()
        downloader = MediaIoBaseDownload(buf, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()
        return buf.getvalue()

    # -----------------------
    # CREATE
    # -----------------------
    def create_file_from_path(
        self,
        local_path: Path | str,
        *,
        name: Optional[str] = None,
        mime_type: Optional[str] = None,
        parents: Optional[list[str]] = None,
        fields: str = "id, name, mimeType, parents",
    ) -> dict[str, Any]:
        """Загрузить файл с диска в Drive."""
        path = Path(local_path)
        if not path.is_file():
            raise FileNotFoundError(str(path))
        display_name = name or path.name
        body: dict[str, Any] = {"name": display_name}
        parent_ids = parents if parents is not None else ([self._folder_id] if self._folder_id else [])
        if parent_ids:
            body["parents"] = parent_ids

        media = MediaFileUpload(str(path), mimetype=mime_type, resumable=True)
        svc = self._get_service()
        return (
            svc.files()
            .create(
                body=body,
                media_body=media,
                fields=fields,
                supportsAllDrives=True,
            )
            .execute()
        )

    def create_file_from_stream(
        self,
        stream: BinaryIO,
        *,
        name: str,
        mime_type: str,
        parents: Optional[list[str]] = None,
        fields: str = "id, name, mimeType, parents",
    ) -> dict[str, Any]:
        """Создать файл из потока (байты в памяти — оберните в `io.BytesIO`)."""
        body: dict[str, Any] = {"name": name}
        parent_ids = parents if parents is not None else ([self._folder_id] if self._folder_id else [])
        if parent_ids:
            body["parents"] = parent_ids

        payload = stream.read()
        media = MediaIoBaseUpload(io.BytesIO(payload), mimetype=mime_type, resumable=True)
        svc = self._get_service()
        return (
            svc.files()
            .create(
                body=body,
                media_body=media,
                fields=fields,
                supportsAllDrives=True,
            )
            .execute()
        )

    def create_folder(
        self,
        name: str,
        *,
        parents: Optional[list[str]] = None,
        fields: str = "id, name, mimeType, parents",
    ) -> dict[str, Any]:
        """Создать папку."""
        body: dict[str, Any] = {
            "name": name,
            "mimeType": "application/vnd.google-apps.folder",
        }
        parent_ids = parents if parents is not None else ([self._folder_id] if self._folder_id else [])
        if parent_ids:
            body["parents"] = parent_ids
        svc = self._get_service()
        return (
            svc.files()
            .create(
                body=body,
                fields=fields,
                supportsAllDrives=True,
            )
            .execute()
        )

    # -----------------------
    # DELETE
    # -----------------------
    def delete_file(self, file_id: str) -> None:
        """Безвозвратное удаление файла или папки."""
        svc = self._get_service()
        svc.files().delete(fileId=file_id, supportsAllDrives=True).execute()

    def trash_file(self, file_id: str, fields: str = "id, name, trashed") -> dict[str, Any]:
        """Переместить в корзину."""
        svc = self._get_service()
        return (
            svc.files()
            .update(
                fileId=file_id,
                body={"trashed": True},
                fields=fields,
                supportsAllDrives=True,
            )
            .execute()
        )


def _env(name: str, default: Optional[str] = None) -> Optional[str]:
    val = os.getenv(name)
    return val if (val is not None and val != "") else default


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and os.getenv(key) in (None, ""):
            os.environ[key] = value


if __name__ == "__main__":
    # Быстрая проверка: при заданном GOOGLE_DRIVE_FOLDER_ID — содержимое этой папки;
    # иначе — все не удалённые файлы на диске (list_all_files).
    #
    # Переменные окружения (как в google_sheets_crud.py):
    # - GOOGLE_SERVICE_ACCOUNT_FILE (по умолчанию: exel-factory-7a043ffb9032.json)
    #
    # Опционально — папка для списка (например miniCRM), ID из URL Drive:
    # - GOOGLE_DRIVE_FOLDER_ID

    _load_dotenv(Path(".env"))

    # -----------------------
    # USER OAUTH MODE (создание файла в miniCRM)
    # -----------------------
    # Чтобы создать "Кролик Роджер" именно от имени пользователя (OAuth),
    # задайте переменные окружения:
    # - GOOGLE_DRIVE_USER_CLIENT_SECRETS: путь к JSON "Desktop / installed"
    # Опционально:
    # - GOOGLE_DRIVE_USER_TOKEN_PATH: куда сохранять токен (по умолчанию token_google_drive_user.json)
    # - GOOGLE_DRIVE_MINICRM_FOLDER_ID: id папки miniCRM (если не хотите/не можете искать по имени)
    # - GOOGLE_DRIVE_MINICRM_PARENT_ID: если в Drive есть несколько папок "miniCRM"
    # Включение режима:
    # - GOOGLE_DRIVE_RUN_USER_OAUTH=1
    run_user_oauth = _env("GOOGLE_DRIVE_RUN_USER_OAUTH")
    if run_user_oauth in ("1", "true", "True", "yes", "YES"):
        client_secrets = _env("GOOGLE_DRIVE_USER_CLIENT_SECRETS")
        if not client_secrets:
            raise SystemExit(
                "Для user OAuth режима задайте GOOGLE_DRIVE_USER_CLIENT_SECRETS (путь к OAuth client secrets JSON)."
            )
        token_path = Path(_env("GOOGLE_DRIVE_USER_TOKEN_PATH", "token_google_drive_user.json") or "token_google_drive_user.json")
        minicrm_folder_id = _env("GOOGLE_DRIVE_MINICRM_FOLDER_ID")
        parent_id = _env("GOOGLE_DRIVE_MINICRM_PARENT_ID")

        user_client = GoogleDriveUserCRUD(
            oauth=DriveUserOAuthConfig(
                client_secrets_file=Path(client_secrets).resolve(),
                token_path=token_path,
            )
        )
        created = user_client.create_krolik_roger_in_minicrm(
            minicrm_folder_id=minicrm_folder_id,
            parent_id=parent_id,
        )
        print(
            f"OK: создан/найден файл 'Кролик Роджер' в 'miniCRM': id={created.get('id')} link={created.get('webViewLink')}"
        )
        raise SystemExit(0)

    _sa = _env("GOOGLE_SERVICE_ACCOUNT_FILE", "exel-factory-7a043ffb9032.json")
    service_account_file = Path(_sa or "exel-factory-7a043ffb9032.json").resolve()
    if not service_account_file.exists():
        raise SystemExit(f"Файл ключа сервисного аккаунта не найден: {service_account_file}")

    folder_id = _env("GOOGLE_DRIVE_FOLDER_ID")

    client = GoogleDriveCRUD(
        auth=DriveAuthConfig(service_account_file=service_account_file),
        folder_id=folder_id,
    )

    # list_all_files() — весь диск; list_files() без своего q — только папка из folder_id / GOOGLE_DRIVE_FOLDER_ID
    if folder_id:
        files = client.list_files()
        print(f"Элементов в папке (id={folder_id}): {len(files)}")
    else:
        files = client.list_all_files()
        print(f"Всего элементов на диске (не в корзине): {len(files)}")
    for f in files:
        mid = f.get("mimeType", "")
        is_folder = mid == "application/vnd.google-apps.folder"
        kind = "папка" if is_folder else "файл"
        parents = f.get("parents") or []
        print(
            f"- [{kind}] id={f.get('id')} name={f.get('name')!r} "
            f"parents={parents} modified={f.get('modifiedTime')} mime={mid}"
        )
