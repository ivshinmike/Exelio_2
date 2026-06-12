from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# Важно: при запуске `python gui/tk_client.py` текущая директория может быть не корнем проекта,
# из-за чего не находится пакет `google_integration`. Добавляем корень проекта в sys.path.
_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import tkinter as tk
from dataclasses import dataclass, field
from datetime import datetime, timezone
from tkinter import messagebox, ttk
from typing import Any, Optional

import requests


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
        # Для Google-переменных часто бывает ситуация: в системе есть пустая переменная,
        # а реальные значения лежат в `.env`. Тогда нужно перезаписать пустое значение.
        if not key:
            continue
        cur = os.getenv(key)
        google_keys = (
            "GOOGLE_DRIVE_USER_CLIENT_SECRETS",
            "GOOGLE_DRIVE_USER_TOKEN_PATH",
            "GOOGLE_DRIVE_MINICRM_FOLDER_ID",
            "GOOGLE_DRIVE_MINICRM_PARENT_ID",
        )
        if key in google_keys:
            if cur in (None, ""):
                os.environ[key] = value
            continue
        if cur in (None, ""):
            os.environ[key] = value


def _load_kv_settings(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    out: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k:
            out[k] = v
    return out


def _save_kv_settings(path: Path, data: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"{k}={v}" for k, v in sorted(data.items(), key=lambda kv: kv[0]) if v.strip()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


@dataclass(frozen=True)
class ApiConfig:
    base_url: str = field(default_factory=lambda: os.getenv("CRM_API_BASE_URL", "http://127.0.0.1:8000"))
    timeout_s: float = field(default_factory=lambda: float(os.getenv("CRM_API_TIMEOUT", "10")))


class ApiClient:
    def __init__(self, cfg: ApiConfig) -> None:
        self._cfg = cfg

    def _url(self, path: str) -> str:
        return self._cfg.base_url.rstrip("/") + path

    def _request(self, method: str, path: str, *, params: dict[str, Any] | None = None, json_body: Any | None = None) -> Any:
        r = requests.request(
            method,
            self._url(path),
            params=params,
            json=json_body,
            timeout=self._cfg.timeout_s,
        )
        if r.status_code >= 400:
            try:
                payload = r.json()
                detail = payload.get("detail", r.text)
                if isinstance(detail, list):
                    parts: list[str] = []
                    for item in detail:
                        if isinstance(item, dict):
                            loc = item.get("loc")
                            msg = item.get("msg")
                            parts.append(f"{loc}: {msg}")
                        else:
                            parts.append(str(item))
                    detail = "; ".join(parts) if parts else str(detail)
            except Exception:
                detail = r.text
            raise RuntimeError(f"{method} {self._url(path)} -> {r.status_code}: {detail}")
        if r.status_code == 204:
            return None
        if r.text.strip() == "":
            return None
        return r.json()

    # health
    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health")

    # clients
    def get_client(self, client_id: int) -> dict[str, Any]:
        return self._request("GET", f"/clients/{client_id}")

    def list_clients(self) -> list[dict[str, Any]]:
        return self._request("GET", "/clients")

    def search_clients(self, q: str) -> list[dict[str, Any]]:
        return self._request("GET", "/clients/search", params={"q": q})

    def create_client(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/clients", json_body=payload)

    def update_client(self, client_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("PATCH", f"/clients/{client_id}", json_body=payload)

    def archive_client(self, client_id: int) -> dict[str, Any]:
        return self._request("POST", f"/clients/{client_id}/archive")

    def delete_client(self, client_id: int) -> None:
        self._request("DELETE", f"/clients/{client_id}")

    # deals
    def get_deal(self, deal_id: int) -> dict[str, Any]:
        return self._request("GET", f"/deals/{deal_id}")

    def list_deals(self) -> list[dict[str, Any]]:
        return self._request("GET", "/deals")

    def search_deals(self, q: str) -> list[dict[str, Any]]:
        return self._request("GET", "/deals/search", params={"q": q})

    def create_deal(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/deals", json_body=payload)

    def update_deal(self, deal_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("PATCH", f"/deals/{deal_id}", json_body=payload)

    def delete_deal(self, deal_id: int) -> None:
        self._request("DELETE", f"/deals/{deal_id}")

    # tasks
    def get_task(self, task_id: int) -> dict[str, Any]:
        return self._request("GET", f"/tasks/{task_id}")

    def list_tasks(self) -> list[dict[str, Any]]:
        return self._request("GET", "/tasks")

    def create_task(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/tasks", json_body=payload)

    def update_task(self, task_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("PATCH", f"/tasks/{task_id}", json_body=payload)

    def mark_task_done(self, task_id: int, done: bool) -> dict[str, Any]:
        return self._request("POST", f"/tasks/{task_id}/done", params={"done": str(done).lower()})

    def delete_task(self, task_id: int) -> None:
        self._request("DELETE", f"/tasks/{task_id}")


class JsonEditor(tk.Toplevel):
    def __init__(self, master: tk.Misc, title: str, initial: dict[str, Any]) -> None:
        super().__init__(master)
        self.title(title)
        self.geometry("720x560")
        self.minsize(640, 420)
        self.resizable(True, True)
        self._result: Optional[dict[str, Any]] = None

        top_btns = ttk.Frame(self)
        top_btns.pack(fill="x", padx=8, pady=(8, 0))
        ttk.Button(top_btns, text="Сохранить (Enter)", command=self._on_ok).pack(side="right")
        ttk.Button(top_btns, text="Отмена (Esc)", command=self._on_cancel).pack(side="right", padx=(0, 8))
        ttk.Label(
            top_btns,
            text="Подсказка: Ctrl+Enter тоже сохраняет. Если кнопки «внизу» не видно — используйте верхние.",
        ).pack(side="left")

        text_wrap = ttk.Frame(self)
        text_wrap.pack(fill="both", expand=True, padx=8, pady=8)

        self._text = tk.Text(text_wrap, wrap="none")
        yscroll = ttk.Scrollbar(text_wrap, orient="vertical", command=self._text.yview)
        xscroll = ttk.Scrollbar(text_wrap, orient="horizontal", command=self._text.xview)
        self._text.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)

        self._text.grid(row=0, column=0, sticky="nsew")
        yscroll.grid(row=0, column=1, sticky="ns")
        xscroll.grid(row=1, column=0, sticky="ew")
        text_wrap.rowconfigure(0, weight=1)
        text_wrap.columnconfigure(0, weight=1)

        self._text.insert("1.0", json.dumps(initial, ensure_ascii=False, indent=2))

        btns = ttk.Frame(self)
        btns.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(btns, text="Сохранить", command=self._on_ok).pack(side="right")
        ttk.Button(btns, text="Отмена", command=self._on_cancel).pack(side="right", padx=(0, 8))

        self.transient(master.winfo_toplevel())
        self.grab_set()
        self._text.focus_set()

        self.bind("<Return>", lambda _e: self._on_ok())
        self.bind("<Control-Return>", lambda _e: self._on_ok())
        self.bind("<Escape>", lambda _e: self._on_cancel())

        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self.lift()
        self.attributes("-topmost", True)
        self.after(200, lambda: self.attributes("-topmost", False))

    def _on_ok(self) -> None:
        raw = self._text.get("1.0", "end").strip()
        try:
            obj = json.loads(raw) if raw else {}
            if not isinstance(obj, dict):
                raise ValueError("JSON должен быть объектом (словарём)")
            self._result = obj
            self.destroy()
        except Exception as e:
            messagebox.showerror("Некорректный JSON", str(e), parent=self)

    def _on_cancel(self) -> None:
        self._result = None
        self.destroy()

    def result(self) -> Optional[dict[str, Any]]:
        return self._result


class ClientFormDialog(tk.Toplevel):
    """Простая форма клиента (без JSON), чтобы удобно вводить email/phone."""

    def __init__(self, master: tk.Misc, title: str, initial: dict[str, Any]) -> None:
        super().__init__(master)
        self.title(title)
        self.geometry("560x360")
        self.minsize(520, 320)
        self.resizable(True, True)
        self._result: Optional[dict[str, Any]] = None

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, padx=10, pady=10)

        ttk.Label(body, text="Имя *").grid(row=0, column=0, sticky="w")
        self._name = ttk.Entry(body, width=50)
        self._name.grid(row=0, column=1, sticky="ew", pady=(0, 6))

        ttk.Label(body, text="Email").grid(row=1, column=0, sticky="w")
        self._email = ttk.Entry(body, width=50)
        self._email.grid(row=1, column=1, sticky="ew", pady=(0, 6))

        ttk.Label(body, text="Телефон").grid(row=2, column=0, sticky="w")
        self._phone = ttk.Entry(body, width=50)
        self._phone.grid(row=2, column=1, sticky="ew", pady=(0, 6))

        ttk.Label(body, text="Статус").grid(row=3, column=0, sticky="w")
        self._status = ttk.Combobox(body, values=("active", "archived"), state="readonly", width=47)
        self._status.grid(row=3, column=1, sticky="ew", pady=(0, 6))

        ttk.Label(body, text="Заметка").grid(row=4, column=0, sticky="nw")
        self._note = tk.Text(body, height=6, wrap="word")
        self._note.grid(row=4, column=1, sticky="nsew", pady=(0, 6))

        body.columnconfigure(1, weight=1)
        body.rowconfigure(4, weight=1)

        self._name.insert(0, str(initial.get("name", "")))
        self._email.insert(0, str(initial.get("email", "") or ""))
        self._phone.insert(0, str(initial.get("phone", "") or ""))
        self._status.set(str(initial.get("status", "active") or "active"))
        self._note.insert("1.0", str(initial.get("note", "") or ""))

        btns = ttk.Frame(self)
        btns.pack(fill="x", padx=10, pady=(0, 10))
        ttk.Button(btns, text="Сохранить", command=self._on_save).pack(side="right")
        ttk.Button(btns, text="Отмена", command=self._on_cancel).pack(side="right", padx=(0, 8))

        self.transient(master.winfo_toplevel())
        self.grab_set()
        self._name.focus_set()

        self.bind("<Return>", lambda _e: self._on_save())
        self.bind("<Escape>", lambda _e: self._on_cancel())
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self.lift()

    @staticmethod
    def _clean_optional_str(value: str) -> Optional[str]:
        v = value.strip()
        return v if v else None

    def _on_save(self) -> None:
        name = self._name.get().strip()
        if not name:
            messagebox.showerror("Клиент", "Имя обязательно.", parent=self)
            return

        payload: dict[str, Any] = {
            "name": name,
            "email": self._clean_optional_str(self._email.get()),
            "phone": self._clean_optional_str(self._phone.get()),
            "note": self._clean_optional_str(self._note.get("1.0", "end")),
            "status": self._status.get().strip() or "active",
        }
        self._result = payload
        self.destroy()

    def _on_cancel(self) -> None:
        self._result = None
        self.destroy()

    def result(self) -> Optional[dict[str, Any]]:
        return self._result


class TaskFormDialog(tk.Toplevel):
    """Форма задачи: обязательно нужен client_id и/или deal_id (иначе backend отклонит)."""

    def __init__(self, master: tk.Misc, title: str, api: "ApiClient", initial: dict[str, Any]) -> None:
        super().__init__(master)
        self._api = api
        self.title(title)
        self.geometry("720x420")
        self.minsize(680, 380)
        self.resizable(True, True)
        self._result: Optional[dict[str, Any]] = None

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, padx=10, pady=10)

        ttk.Label(body, text="Заголовок *").grid(row=0, column=0, sticky="w")
        self._title = ttk.Entry(body, width=70)
        self._title.grid(row=0, column=1, sticky="ew", pady=(0, 6))

        ttk.Label(body, text="Статус").grid(row=1, column=0, sticky="w")
        self._status = ttk.Combobox(body, values=("open", "done"), state="readonly", width=67)
        self._status.grid(row=1, column=1, sticky="ew", pady=(0, 6))

        ttk.Label(body, text="Дедлайн (опционально)").grid(row=2, column=0, sticky="w")
        self._due = ttk.Entry(body, width=70)
        self._due.grid(row=2, column=1, sticky="ew", pady=(0, 6))
        ttk.Label(
            body,
            text="Форматы: YYYY-MM-DD или DD.MM.YYYY (или ISO datetime)",
        ).grid(row=3, column=1, sticky="w")

        ttk.Label(body, text="Клиент").grid(row=4, column=0, sticky="w")
        self._client = ttk.Combobox(body, state="readonly", width=67)
        self._client.grid(row=4, column=1, sticky="ew", pady=(6, 6))

        ttk.Label(body, text="Сделка").grid(row=5, column=0, sticky="w")
        self._deal = ttk.Combobox(body, state="readonly", width=67)
        self._deal.grid(row=5, column=1, sticky="ew", pady=(0, 6))

        ttk.Label(body, text="Описание").grid(row=6, column=0, sticky="nw")
        self._desc = tk.Text(body, height=6, wrap="word")
        self._desc.grid(row=6, column=1, sticky="nsew", pady=(0, 6))

        body.columnconfigure(1, weight=1)
        body.rowconfigure(6, weight=1)

        self._client_map: dict[str, Optional[int]] = {}
        self._deal_map: dict[str, Optional[int]] = {}

        clients = self._api.list_clients()
        client_values: list[str] = ["— не выбран —"]
        self._client_map[client_values[0]] = None
        for c in clients:
            cid = c.get("id")
            if cid is None:
                continue
            label = f"#{cid} — {c.get('name')}"
            client_values.append(label)
            self._client_map[label] = int(cid)

        deals = self._api.list_deals()
        deal_values: list[str] = ["— не выбрана —"]
        self._deal_map[deal_values[0]] = None
        for d in deals:
            did = d.get("id")
            if did is None:
                continue
            label = f"#{did} — {d.get('title')}"
            deal_values.append(label)
            self._deal_map[label] = int(did)

        self._client["values"] = client_values
        self._deal["values"] = deal_values

        if len(client_values) <= 1 and len(deal_values) <= 1:
            messagebox.showwarning(
                "Задача",
                "Сейчас нет ни клиентов, ни сделок в базе.\n"
                "Сначала создайте клиента и/или сделку — иначе задачу привязать некуда.",
                parent=self,
            )

        self._title.insert(0, str(initial.get("title", "")))
        self._status.set(str(initial.get("status", "open") or "open"))

        due_val = initial.get("due_at")
        if due_val:
            self._due.insert(0, str(due_val))

        self._desc.insert("1.0", str(initial.get("description", "") or ""))

        # preselect
        init_client_id = initial.get("client_id")
        if init_client_id is not None:
            for lbl, cid in self._client_map.items():
                if cid == int(init_client_id):
                    self._client.set(lbl)
                    break
        else:
            self._client.set(client_values[0])

        init_deal_id = initial.get("deal_id")
        if init_deal_id is not None:
            for lbl, did in self._deal_map.items():
                if did == int(init_deal_id):
                    self._deal.set(lbl)
                    break
        else:
            self._deal.set(deal_values[0])

        btns = ttk.Frame(self)
        btns.pack(fill="x", padx=10, pady=(0, 10))
        ttk.Button(btns, text="Сохранить", command=self._on_save).pack(side="right")
        ttk.Button(btns, text="Отмена", command=self._on_cancel).pack(side="right", padx=(0, 8))

        self.transient(master.winfo_toplevel())
        self.grab_set()
        self._title.focus_set()

        self.bind("<Return>", lambda _e: self._on_save())
        self.bind("<Escape>", lambda _e: self._on_cancel())
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self.lift()

    @staticmethod
    def _parse_due_at(value: str) -> Optional[datetime]:
        v = value.strip()
        if not v:
            return None
        # ISO
        try:
            if v.endswith("Z"):
                v2 = v[:-1] + "+00:00"
            else:
                v2 = v
            return datetime.fromisoformat(v2)
        except Exception:
            pass
        for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
            try:
                return datetime.strptime(v, fmt).replace(tzinfo=timezone.utc)
            except Exception:
                continue
        raise ValueError("Не удалось распознать дедлайн. Используйте YYYY-MM-DD или DD.MM.YYYY.")

    def _on_save(self) -> None:
        title = self._title.get().strip()
        if not title:
            messagebox.showerror("Задача", "Заголовок обязателен.", parent=self)
            return

        client_id = self._client_map.get(self._client.get(), None)
        deal_id = self._deal_map.get(self._deal.get(), None)
        if client_id is None and deal_id is None:
            messagebox.showerror(
                "Задача",
                "Нужно выбрать клиента и/или сделку.\n"
                "Иначе backend отклонит создание задачи.",
                parent=self,
            )
            return

        try:
            due_dt = self._parse_due_at(self._due.get())
        except Exception as e:
            messagebox.showerror("Задача", str(e), parent=self)
            return

        desc = self._desc.get("1.0", "end").strip()
        payload: dict[str, Any] = {
            "title": title,
            "description": desc if desc else None,
            "status": self._status.get().strip() or "open",
            "due_at": due_dt,
            "client_id": client_id,
            "deal_id": deal_id,
        }
        self._result = payload
        self.destroy()

    def _on_cancel(self) -> None:
        self._result = None
        self.destroy()

    def result(self) -> Optional[dict[str, Any]]:
        return self._result


class MiniCRMApp(ttk.Frame):
    def __init__(self, master: tk.Tk, api: ApiClient) -> None:
        super().__init__(master)
        self._api = api
        self.pack(fill="both", expand=True)

        self._project_root = Path(__file__).resolve().parents[1]
        self._google_gui_settings_path = self._project_root / "google_gui_settings.txt"
        self._apply_saved_google_settings()

        header = ttk.Frame(self)
        header.pack(fill="x", padx=10, pady=(10, 0))
        self._status_var = tk.StringVar(value=f"API: {self._api._cfg.base_url} (не проверено)")
        ttk.Label(header, textvariable=self._status_var).pack(side="left")
        ttk.Button(header, text="Подключиться / Обновить", command=self.refresh_all).pack(side="right")

        self._notebook = ttk.Notebook(self)
        self._notebook.pack(fill="both", expand=True, padx=10, pady=10)

        self._clients_tab = ttk.Frame(self._notebook)
        self._deals_tab = ttk.Frame(self._notebook)
        self._tasks_tab = ttk.Frame(self._notebook)
        self._reports_tab = ttk.Frame(self._notebook)

        self._notebook.add(self._clients_tab, text="Клиенты")
        self._notebook.add(self._deals_tab, text="Сделки")
        self._notebook.add(self._tasks_tab, text="Задачи")
        self._notebook.add(self._reports_tab, text="Отчёты")

        self._build_clients_tab()
        self._build_deals_tab()
        self._build_tasks_tab()
        self._build_reports_tab()

        # Если GUI запустили раньше backend'а — дадим шанс подняться и переподключимся.
        self.after(200, self.refresh_all)

    # -----------------------
    # UI helpers
    # -----------------------
    @staticmethod
    def _selected_id(tree: ttk.Treeview) -> Optional[int]:
        sel = tree.selection()
        if not sel:
            return None
        item = tree.item(sel[0])
        values = item.get("values") or []
        if not values:
            return None
        try:
            return int(values[0])
        except Exception:
            return None

    @staticmethod
    def _clear_tree(tree: ttk.Treeview) -> None:
        for iid in tree.get_children():
            tree.delete(iid)

    def _error(self, err: Exception) -> None:
        messagebox.showerror("Ошибка", str(err), parent=self.winfo_toplevel())

    def _apply_saved_google_settings(self) -> None:
        data = _load_kv_settings(self._google_gui_settings_path)
        # backward compat keys (если когда-то сохраняли под другими именами)
        legacy = {
            "client_secrets_file": "GOOGLE_DRIVE_USER_CLIENT_SECRETS",
            "token_path": "GOOGLE_DRIVE_USER_TOKEN_PATH",
            "minicrm_folder_id": "GOOGLE_DRIVE_MINICRM_FOLDER_ID",
            "minicrm_parent_id": "GOOGLE_DRIVE_MINICRM_PARENT_ID",
        }
        for legacy_key, env_key in legacy.items():
            if legacy_key in data and env_key not in data:
                data[env_key] = data[legacy_key]

        for env_key in (
            "GOOGLE_DRIVE_USER_CLIENT_SECRETS",
            "GOOGLE_DRIVE_USER_TOKEN_PATH",
            "GOOGLE_DRIVE_MINICRM_FOLDER_ID",
            "GOOGLE_DRIVE_MINICRM_PARENT_ID",
        ):
            if os.getenv(env_key) in (None, "") and data.get(env_key):
                os.environ[env_key] = data[env_key]

    def _persist_google_settings_from_env(self) -> None:
        keys = (
            "GOOGLE_DRIVE_USER_CLIENT_SECRETS",
            "GOOGLE_DRIVE_USER_TOKEN_PATH",
            "GOOGLE_DRIVE_MINICRM_FOLDER_ID",
            "GOOGLE_DRIVE_MINICRM_PARENT_ID",
        )
        to_save = {k: (os.getenv(k) or "") for k in keys}
        _save_kv_settings(self._google_gui_settings_path, to_save)

    def _google_drive_user(self):
        from google_integration.google_drive import DriveUserOAuthConfig, GoogleDriveUserCRUD

        client_secrets = os.getenv("GOOGLE_DRIVE_USER_CLIENT_SECRETS")
        if not client_secrets:
            raise RuntimeError(
                "Не задан GOOGLE_DRIVE_USER_CLIENT_SECRETS.\n"
                "Добавь в `.env` или в файл `google_gui_settings.txt` строку:\n"
                "GOOGLE_DRIVE_USER_CLIENT_SECRETS=D:\\path\\to\\client_secret....json"
            )

        token_path = os.getenv("GOOGLE_DRIVE_USER_TOKEN_PATH", "token_google_drive_user.json")
        oauth_cfg = DriveUserOAuthConfig(
            client_secrets_file=Path(client_secrets).resolve(),
            token_path=Path(token_path),
        )  # type: ignore[call-arg]
        return GoogleDriveUserCRUD(oauth=oauth_cfg)

    def _resolve_minicrm_folder_id(self, drive) -> str:
        minicrm_folder_id = os.getenv("GOOGLE_DRIVE_MINICRM_FOLDER_ID")
        if minicrm_folder_id:
            return drive.normalize_drive_id(minicrm_folder_id)
        parent_id = os.getenv("GOOGLE_DRIVE_MINICRM_PARENT_ID")
        return drive.find_folder_id_by_name("miniCRM", parent_id=parent_id)

    def _upload_text_report_to_drive(self, *, filename: str, content: str) -> dict[str, Any]:
        drive = self._google_drive_user()
        folder_id = self._resolve_minicrm_folder_id(drive)
        created = drive.create_text_file(filename, content=content, folder_id=folder_id, if_exists="return")
        self._persist_google_settings_from_env()
        return created

    # -----------------------
    # Clients tab
    # -----------------------
    def _build_clients_tab(self) -> None:
        top = ttk.Frame(self._clients_tab)
        top.pack(fill="x", padx=8, pady=8)

        ttk.Label(top, text="Поиск").pack(side="left")
        self._clients_search = ttk.Entry(top, width=40)
        self._clients_search.pack(side="left", padx=6)
        ttk.Button(top, text="Найти", command=self.search_clients).pack(side="left")
        ttk.Button(top, text="Сброс", command=self.refresh_clients).pack(side="left", padx=(6, 0))

        ttk.Button(top, text="Создать", command=self.create_client).pack(side="right")
        ttk.Button(top, text="Редактировать", command=self.edit_client).pack(side="right", padx=(0, 6))
        ttk.Button(top, text="Архив", command=self.archive_client).pack(side="right", padx=(0, 6))
        ttk.Button(top, text="Удалить", command=self.delete_client).pack(side="right", padx=(0, 6))

        cols = ("id", "name", "email", "phone", "status", "updated_at")
        tree_wrap = ttk.Frame(self._clients_tab)
        tree_wrap.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        self._clients_tree = ttk.Treeview(tree_wrap, columns=cols, show="headings", height=16)
        for c in cols:
            self._clients_tree.heading(c, text=c)
        self._clients_tree.column("id", width=60, anchor="e")
        self._clients_tree.column("name", width=220)
        self._clients_tree.column("email", width=180)
        self._clients_tree.column("phone", width=130)
        self._clients_tree.column("status", width=90)
        self._clients_tree.column("updated_at", width=160)
        yscroll = ttk.Scrollbar(tree_wrap, orient="vertical", command=self._clients_tree.yview)
        self._clients_tree.configure(yscrollcommand=yscroll.set)
        self._clients_tree.pack(side="left", fill="both", expand=True)
        yscroll.pack(side="right", fill="y")

    def refresh_clients(self) -> None:
        try:
            rows = self._api.list_clients()
            self._clear_tree(self._clients_tree)
            for r in rows:
                self._clients_tree.insert(
                    "",
                    "end",
                    values=(r.get("id"), r.get("name"), r.get("email"), r.get("phone"), r.get("status"), r.get("updated_at")),
                )
        except Exception as e:
            self._error(e)

    def search_clients(self) -> None:
        q = self._clients_search.get().strip()
        if not q:
            self.refresh_clients()
            return
        try:
            rows = self._api.search_clients(q)
            self._clear_tree(self._clients_tree)
            for r in rows:
                self._clients_tree.insert(
                    "",
                    "end",
                    values=(r.get("id"), r.get("name"), r.get("email"), r.get("phone"), r.get("status"), r.get("updated_at")),
                )
        except Exception as e:
            self._error(e)

    def create_client(self) -> None:
        dlg = ClientFormDialog(self, "Создать клиента", {"name": "Новый клиент", "status": "active"})
        self.wait_window(dlg)
        payload = dlg.result()
        if payload is None:
            return
        try:
            self._api.create_client(payload)
            self.refresh_clients()
        except Exception as e:
            self._error(e)

    def edit_client(self) -> None:
        cid = self._selected_id(self._clients_tree)
        if cid is None:
            messagebox.showinfo("Клиенты", "Выберите клиента в таблице.", parent=self.winfo_toplevel())
            return
        try:
            current = self._api.get_client(cid)
        except Exception as e:
            self._error(e)
            return
        dlg = ClientFormDialog(
            self,
            "Редактировать клиента",
            {
                "name": current.get("name", ""),
                "email": current.get("email"),
                "phone": current.get("phone"),
                "note": current.get("note"),
                "status": current.get("status", "active"),
            },
        )
        self.wait_window(dlg)
        payload = dlg.result()
        if payload is None:
            return
        try:
            self._api.update_client(cid, payload)
            self.refresh_clients()
        except Exception as e:
            self._error(e)

    def archive_client(self) -> None:
        cid = self._selected_id(self._clients_tree)
        if cid is None:
            messagebox.showinfo("Клиенты", "Выберите клиента в таблице.", parent=self.winfo_toplevel())
            return
        if not messagebox.askyesno("Архив", f"Архивировать клиента id={cid}?", parent=self.winfo_toplevel()):
            return
        try:
            self._api.archive_client(cid)
            self.refresh_clients()
        except Exception as e:
            self._error(e)

    def delete_client(self) -> None:
        cid = self._selected_id(self._clients_tree)
        if cid is None:
            messagebox.showinfo("Клиенты", "Выберите клиента в таблице.", parent=self.winfo_toplevel())
            return
        if not messagebox.askyesno("Удаление", f"Удалить клиента id={cid}? Это необратимо.", parent=self.winfo_toplevel()):
            return
        try:
            self._api.delete_client(cid)
            self.refresh_clients()
        except Exception as e:
            self._error(e)

    # -----------------------
    # Deals tab
    # -----------------------
    def _build_deals_tab(self) -> None:
        top = ttk.Frame(self._deals_tab)
        top.pack(fill="x", padx=8, pady=8)

        ttk.Label(top, text="Поиск").pack(side="left")
        self._deals_search = ttk.Entry(top, width=40)
        self._deals_search.pack(side="left", padx=6)
        ttk.Button(top, text="Найти", command=self.search_deals).pack(side="left")
        ttk.Button(top, text="Сброс", command=self.refresh_deals).pack(side="left", padx=(6, 0))

        ttk.Button(top, text="Создать", command=self.create_deal).pack(side="right")
        ttk.Button(top, text="Редактировать", command=self.edit_deal).pack(side="right", padx=(0, 6))
        ttk.Button(top, text="Удалить", command=self.delete_deal).pack(side="right", padx=(0, 6))

        cols = ("id", "title", "amount", "currency", "status", "client_id", "updated_at")
        tree_wrap = ttk.Frame(self._deals_tab)
        tree_wrap.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        self._deals_tree = ttk.Treeview(tree_wrap, columns=cols, show="headings", height=16)
        for c in cols:
            self._deals_tree.heading(c, text=c)
        self._deals_tree.column("id", width=60, anchor="e")
        self._deals_tree.column("title", width=260)
        self._deals_tree.column("amount", width=90, anchor="e")
        self._deals_tree.column("currency", width=70)
        self._deals_tree.column("status", width=110)
        self._deals_tree.column("client_id", width=80, anchor="e")
        self._deals_tree.column("updated_at", width=160)
        yscroll = ttk.Scrollbar(tree_wrap, orient="vertical", command=self._deals_tree.yview)
        self._deals_tree.configure(yscrollcommand=yscroll.set)
        self._deals_tree.pack(side="left", fill="both", expand=True)
        yscroll.pack(side="right", fill="y")

    def refresh_deals(self) -> None:
        try:
            rows = self._api.list_deals()
            self._clear_tree(self._deals_tree)
            for r in rows:
                self._deals_tree.insert(
                    "",
                    "end",
                    values=(
                        r.get("id"),
                        r.get("title"),
                        r.get("amount"),
                        r.get("currency"),
                        r.get("status"),
                        r.get("client_id"),
                        r.get("updated_at"),
                    ),
                )
        except Exception as e:
            self._error(e)

    def search_deals(self) -> None:
        q = self._deals_search.get().strip()
        if not q:
            self.refresh_deals()
            return
        try:
            rows = self._api.search_deals(q)
            self._clear_tree(self._deals_tree)
            for r in rows:
                self._deals_tree.insert(
                    "",
                    "end",
                    values=(
                        r.get("id"),
                        r.get("title"),
                        r.get("amount"),
                        r.get("currency"),
                        r.get("status"),
                        r.get("client_id"),
                        r.get("updated_at"),
                    ),
                )
        except Exception as e:
            self._error(e)

    def create_deal(self) -> None:
        editor = JsonEditor(
            self,
            "Создать сделку (JSON)",
            {"title": "Новая сделка", "status": "new", "currency": "RUB", "client_id": None},
        )
        self.wait_window(editor)
        payload = editor.result()
        if payload is None:
            return
        try:
            self._api.create_deal(payload)
            self.refresh_deals()
        except Exception as e:
            self._error(e)

    def edit_deal(self) -> None:
        did = self._selected_id(self._deals_tree)
        if did is None:
            messagebox.showinfo("Сделки", "Выберите сделку в таблице.", parent=self.winfo_toplevel())
            return
        try:
            current = self._api.get_deal(did)
        except Exception as e:
            self._error(e)
            return
        current_editable = {k: v for k, v in current.items() if k not in ("id", "created_at", "updated_at")}
        editor = JsonEditor(self, "Редактировать сделку (JSON)", current_editable)
        self.wait_window(editor)
        payload = editor.result()
        if payload is None:
            return
        try:
            self._api.update_deal(did, payload)
            self.refresh_deals()
        except Exception as e:
            self._error(e)

    def delete_deal(self) -> None:
        did = self._selected_id(self._deals_tree)
        if did is None:
            messagebox.showinfo("Сделки", "Выберите сделку в таблице.", parent=self.winfo_toplevel())
            return
        if not messagebox.askyesno("Удаление", f"Удалить сделку id={did}? Это необратимо.", parent=self.winfo_toplevel()):
            return
        try:
            self._api.delete_deal(did)
            self.refresh_deals()
        except Exception as e:
            self._error(e)

    # -----------------------
    # Tasks tab
    # -----------------------
    def _build_tasks_tab(self) -> None:
        top = ttk.Frame(self._tasks_tab)
        top.pack(fill="x", padx=8, pady=8)

        ttk.Button(top, text="Обновить", command=self.refresh_tasks).pack(side="left")
        ttk.Button(top, text="Создать", command=self.create_task).pack(side="right")
        ttk.Button(top, text="Редактировать", command=self.edit_task).pack(side="right", padx=(0, 6))
        ttk.Button(top, text="Done", command=lambda: self.mark_task(True)).pack(side="right", padx=(0, 6))
        ttk.Button(top, text="Open", command=lambda: self.mark_task(False)).pack(side="right", padx=(0, 6))
        ttk.Button(top, text="Удалить", command=self.delete_task).pack(side="right", padx=(0, 6))

        cols = ("id", "title", "status", "due_at", "client_id", "deal_id", "updated_at")
        tree_wrap = ttk.Frame(self._tasks_tab)
        tree_wrap.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        self._tasks_tree = ttk.Treeview(tree_wrap, columns=cols, show="headings", height=16)
        for c in cols:
            self._tasks_tree.heading(c, text=c)
        self._tasks_tree.column("id", width=60, anchor="e")
        self._tasks_tree.column("title", width=320)
        self._tasks_tree.column("status", width=90)
        self._tasks_tree.column("due_at", width=160)
        self._tasks_tree.column("client_id", width=80, anchor="e")
        self._tasks_tree.column("deal_id", width=80, anchor="e")
        self._tasks_tree.column("updated_at", width=160)
        yscroll = ttk.Scrollbar(tree_wrap, orient="vertical", command=self._tasks_tree.yview)
        self._tasks_tree.configure(yscrollcommand=yscroll.set)
        self._tasks_tree.pack(side="left", fill="both", expand=True)
        yscroll.pack(side="right", fill="y")

    def refresh_tasks(self) -> None:
        try:
            rows = self._api.list_tasks()
            self._clear_tree(self._tasks_tree)
            for r in rows:
                self._tasks_tree.insert(
                    "",
                    "end",
                    values=(
                        r.get("id"),
                        r.get("title"),
                        r.get("status"),
                        r.get("due_at"),
                        r.get("client_id"),
                        r.get("deal_id"),
                        r.get("updated_at"),
                    ),
                )
        except Exception as e:
            self._error(e)

    def create_task(self) -> None:
        dlg = TaskFormDialog(
            self,
            "Создать задачу",
            self._api,
            {"title": "Новая задача", "status": "open"},
        )
        self.wait_window(dlg)
        payload = dlg.result()
        if payload is None:
            return
        try:
            self._api.create_task(payload)
            self.refresh_tasks()
        except Exception as e:
            self._error(e)

    def edit_task(self) -> None:
        tid = self._selected_id(self._tasks_tree)
        if tid is None:
            messagebox.showinfo("Задачи", "Выберите задачу в таблице.", parent=self.winfo_toplevel())
            return
        try:
            current = self._api.get_task(tid)
        except Exception as e:
            self._error(e)
            return
        dlg = TaskFormDialog(
            self,
            "Редактировать задачу",
            self._api,
            {
                "title": current.get("title", ""),
                "status": current.get("status", "open"),
                "due_at": current.get("due_at"),
                "description": current.get("description"),
                "client_id": current.get("client_id"),
                "deal_id": current.get("deal_id"),
            },
        )
        self.wait_window(dlg)
        payload = dlg.result()
        if payload is None:
            return
        try:
            self._api.update_task(tid, payload)
            self.refresh_tasks()
        except Exception as e:
            self._error(e)

    def mark_task(self, done: bool) -> None:
        tid = self._selected_id(self._tasks_tree)
        if tid is None:
            messagebox.showinfo("Задачи", "Выберите задачу в таблице.", parent=self.winfo_toplevel())
            return
        try:
            self._api.mark_task_done(tid, done=done)
            self.refresh_tasks()
        except Exception as e:
            self._error(e)

    def delete_task(self) -> None:
        tid = self._selected_id(self._tasks_tree)
        if tid is None:
            messagebox.showinfo("Задачи", "Выберите задачу в таблице.", parent=self.winfo_toplevel())
            return
        if not messagebox.askyesno("Удаление", f"Удалить задачу id={tid}? Это необратимо.", parent=self.winfo_toplevel()):
            return
        try:
            self._api.delete_task(tid)
            self.refresh_tasks()
        except Exception as e:
            self._error(e)

    # -----------------------
    # refresh
    # -----------------------
    def refresh_all(self) -> None:
        try:
            self._api.health()
            self._status_var.set(f"API: {self._api._cfg.base_url} (ok)")
        except Exception as e:
            self._status_var.set(f"API: {self._api._cfg.base_url} (ошибка)")
            self._error(e)
            messagebox.showinfo(
                "miniCRM",
                "Похоже, backend недоступен или запущен не тот сервис.\n\n"
                "Проверь запуск (PowerShell):\n"
                "  $env:CRM_DB_PATH = \"D:\\\\Exelio_2\\\\minicrm.sqlite3\"\n"
                "  .\\\\venv\\\\Scripts\\\\python.exe -m uvicorn backend.crm_api:app --reload\n\n"
                "И что CRM_API_BASE_URL указывает на тот же адрес/порт.",
                parent=self.winfo_toplevel(),
            )
            # Автоповтор (не блокируем UI).
            self.after(1500, self.refresh_all)
            return
        self.refresh_clients()
        self.refresh_deals()
        self.refresh_tasks()
        self.refresh_reports_preview()

    # -----------------------
    # Reports tab
    # -----------------------
    @staticmethod
    def _parse_date_yyyy_mm_dd(value: str) -> datetime:
        # Local date range; we compare to ISO timestamps from API (UTC "Z")
        return datetime.strptime(value.strip(), "%Y-%m-%d").replace(tzinfo=timezone.utc)

    @staticmethod
    def _parse_api_iso_z(value: Optional[str]) -> Optional[datetime]:
        if not value:
            return None
        s = value.strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        return datetime.fromisoformat(s)

    def _build_reports_tab(self) -> None:
        top = ttk.Frame(self._reports_tab)
        top.pack(fill="x", padx=8, pady=8)

        ttk.Label(top, text="Период (created_at), UTC").pack(side="left")
        ttk.Label(top, text="с").pack(side="left", padx=(10, 0))
        self._rep_from = ttk.Entry(top, width=12)
        self._rep_from.pack(side="left", padx=6)
        ttk.Label(top, text="по").pack(side="left")
        self._rep_to = ttk.Entry(top, width=12)
        self._rep_to.pack(side="left", padx=6)

        today = datetime.now(tz=timezone.utc).date().isoformat()
        self._rep_from.insert(0, today)
        self._rep_to.insert(0, today)

        ttk.Button(top, text="Сформировать", command=self.refresh_reports_preview).pack(side="left", padx=(10, 0))

        export = ttk.Frame(self._reports_tab)
        export.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Label(export, text="Выгрузка в Google Drive (отдельные файлы):").pack(side="left")
        ttk.Button(export, text="Сводный", command=self.export_summary_report_to_drive).pack(side="right")
        ttk.Button(export, text="Задачи", command=self.export_tasks_report_to_drive).pack(side="right", padx=(0, 6))
        ttk.Button(export, text="Сделки", command=self.export_deals_report_to_drive).pack(side="right", padx=(0, 6))
        ttk.Button(export, text="Клиенты", command=self.export_clients_report_to_drive).pack(side="right", padx=(0, 6))

        self._rep_text = tk.Text(self._reports_tab, wrap="word", height=25)
        self._rep_text.pack(fill="both", expand=True, padx=8, pady=(0, 8))

    def _range_end_inclusive(self, to_dt: datetime) -> datetime:
        return to_dt.replace(hour=23, minute=59, second=59, microsecond=0)

    def _deals_created_in_range(self, from_dt: datetime, to_dt: datetime) -> list[dict[str, Any]]:
        deals = self._api.list_deals()
        to_end = self._range_end_inclusive(to_dt)
        out: list[dict[str, Any]] = []
        for d in deals:
            created = self._parse_api_iso_z(d.get("created_at"))
            if created and from_dt <= created <= to_end:
                out.append(d)
        return out

    def _tasks_created_in_range(self, from_dt: datetime, to_dt: datetime) -> list[dict[str, Any]]:
        tasks = self._api.list_tasks()
        to_end = self._range_end_inclusive(to_dt)
        out: list[dict[str, Any]] = []
        for t in tasks:
            created = self._parse_api_iso_z(t.get("created_at"))
            if created and from_dt <= created <= to_end:
                out.append(t)
        return out

    def _generate_summary_report(self, from_dt: datetime, to_dt: datetime) -> str:
        clients = self._api.list_clients()
        deals_in_range = self._deals_created_in_range(from_dt, to_dt)
        tasks = self._api.list_tasks()

        # sums per client
        sums_by_client: dict[int, float] = {}
        total_sum = 0.0
        for d in deals_in_range:
            amt = d.get("amount")
            try:
                amount = float(amt) if amt is not None else 0.0
            except Exception:
                amount = 0.0
            total_sum += amount
            cid = d.get("client_id")
            if cid is not None:
                try:
                    cid_i = int(cid)
                except Exception:
                    continue
                sums_by_client[cid_i] = sums_by_client.get(cid_i, 0.0) + amount

        clients_by_id = {int(c["id"]): c for c in clients if c.get("id") is not None}

        # overdue open tasks
        now = datetime.now(tz=timezone.utc)
        overdue: list[dict[str, Any]] = []
        for t in tasks:
            if t.get("status") != "open":
                continue
            due = self._parse_api_iso_z(t.get("due_at"))
            if due and due < now:
                overdue.append(t)

        # funnel by deal status in range
        funnel: dict[str, int] = {}
        for d in deals_in_range:
            st = str(d.get("status") or "unknown")
            funnel[st] = funnel.get(st, 0) + 1

        lines: list[str] = []
        lines.append(f"Сводный отчёт miniCRM за период {from_dt.date().isoformat()} — {to_dt.date().isoformat()} (created_at)")
        lines.append("")
        lines.append("1) Клиенты и суммы сделок за период (по привязанным client_id)")
        if sums_by_client:
            for cid, s in sorted(sums_by_client.items(), key=lambda kv: kv[1], reverse=True):
                c = clients_by_id.get(cid)
                name = c.get("name") if c else f"client_id={cid}"
                lines.append(f"- {name}: {s:.2f}")
        else:
            lines.append("- (нет сделок с client_id в выбранном периоде)")
        lines.append(f"Итого по всем сделкам за период (включая без клиента): {total_sum:.2f}")
        lines.append("")

        lines.append("2) Просроченные задачи (status=open, due_at < now)")
        if overdue:
            for t in sorted(overdue, key=lambda x: x.get("due_at") or "")[:200]:
                lines.append(f"- #{t.get('id')}: {t.get('title')} (due_at={t.get('due_at')}, client_id={t.get('client_id')}, deal_id={t.get('deal_id')})")
        else:
            lines.append("- (нет просроченных задач)")
        lines.append("")

        lines.append("3) Воронка сделок за период (кол-во по статусам)")
        if funnel:
            for st, cnt in sorted(funnel.items(), key=lambda kv: kv[0]):
                lines.append(f"- {st}: {cnt}")
        else:
            lines.append("- (нет сделок в выбранном периоде)")
        lines.append("")

        return "\n".join(lines)

    def _generate_clients_report(self, from_dt: datetime, to_dt: datetime) -> str:
        clients = self._api.list_clients()
        to_end = self._range_end_inclusive(to_dt)
        in_range: list[dict[str, Any]] = []
        for c in clients:
            created = self._parse_api_iso_z(c.get("created_at"))
            if created and from_dt <= created <= to_end:
                in_range.append(c)

        lines: list[str] = []
        lines.append(f"Отчёт: клиенты (created_at) {from_dt.date().isoformat()} — {to_dt.date().isoformat()}")
        lines.append(f"Всего в периоде: {len(in_range)}")
        lines.append("")
        for c in sorted(in_range, key=lambda x: int(x.get("id") or 0)):
            lines.append(
                f"- id={c.get('id')} name={c.get('name')!r} status={c.get('status')} "
                f"email={c.get('email')!r} phone={c.get('phone')!r} updated_at={c.get('updated_at')}"
            )
        return "\n".join(lines)

    def _generate_deals_report(self, from_dt: datetime, to_dt: datetime) -> str:
        deals_in_range = self._deals_created_in_range(from_dt, to_dt)
        lines: list[str] = []
        lines.append(f"Отчёт: сделки (created_at) {from_dt.date().isoformat()} — {to_dt.date().isoformat()}")
        lines.append(f"Всего в периоде: {len(deals_in_range)}")
        lines.append("")
        funnel: dict[str, int] = {}
        for d in deals_in_range:
            st = str(d.get("status") or "unknown")
            funnel[st] = funnel.get(st, 0) + 1
        lines.append("Воронка (кол-во по статусам):")
        for st, cnt in sorted(funnel.items(), key=lambda kv: kv[0]):
            lines.append(f"- {st}: {cnt}")
        lines.append("")
        lines.append("Список:")
        for d in sorted(deals_in_range, key=lambda x: int(x.get("id") or 0)):
            lines.append(
                f"- id={d.get('id')} title={d.get('title')!r} status={d.get('status')} amount={d.get('amount')} "
                f"currency={d.get('currency')} client_id={d.get('client_id')} updated_at={d.get('updated_at')}"
            )
        return "\n".join(lines)

    def _generate_tasks_report(self, from_dt: datetime, to_dt: datetime) -> str:
        tasks_in_range = self._tasks_created_in_range(from_dt, to_dt)
        now = datetime.now(tz=timezone.utc)
        overdue: list[dict[str, Any]] = []
        for t in self._api.list_tasks():
            if t.get("status") != "open":
                continue
            due = self._parse_api_iso_z(t.get("due_at"))
            if due and due < now:
                overdue.append(t)

        lines: list[str] = []
        lines.append(f"Отчёт: задачи (created_at) {from_dt.date().isoformat()} — {to_dt.date().isoformat()}")
        lines.append(f"Всего в периоде: {len(tasks_in_range)}")
        lines.append("")
        lines.append("Просроченные (open, due_at < now) — вне фильтра периода, но важно для операционки:")
        if overdue:
            for t in sorted(overdue, key=lambda x: x.get("due_at") or "")[:200]:
                lines.append(
                    f"- id={t.get('id')} title={t.get('title')!r} due_at={t.get('due_at')} "
                    f"client_id={t.get('client_id')} deal_id={t.get('deal_id')}"
                )
        else:
            lines.append("- (нет)")
        lines.append("")
        lines.append("Список задач в периоде:")
        for t in sorted(tasks_in_range, key=lambda x: int(x.get("id") or 0)):
            lines.append(
                f"- id={t.get('id')} title={t.get('title')!r} status={t.get('status')} due_at={t.get('due_at')} "
                f"client_id={t.get('client_id')} deal_id={t.get('deal_id')} updated_at={t.get('updated_at')}"
            )
        return "\n".join(lines)

    def refresh_reports_preview(self) -> None:
        try:
            from_dt = self._parse_date_yyyy_mm_dd(self._rep_from.get())
            to_dt = self._parse_date_yyyy_mm_dd(self._rep_to.get())
            if to_dt < from_dt:
                raise ValueError("Дата 'по' должна быть >= даты 'с'")
            report = self._generate_summary_report(from_dt, to_dt)
            self._rep_text.delete("1.0", "end")
            self._rep_text.insert("1.0", report)
        except Exception as e:
            self._error(e)

    def export_clients_report_to_drive(self) -> None:
        self._export_named_report("clients", self._generate_clients_report)

    def export_deals_report_to_drive(self) -> None:
        self._export_named_report("deals", self._generate_deals_report)

    def export_tasks_report_to_drive(self) -> None:
        self._export_named_report("tasks", self._generate_tasks_report)

    def export_summary_report_to_drive(self) -> None:
        self._export_named_report("summary", self._generate_summary_report)

    def _export_named_report(self, kind: str, builder) -> None:
        try:
            from_dt = self._parse_date_yyyy_mm_dd(self._rep_from.get())
            to_dt = self._parse_date_yyyy_mm_dd(self._rep_to.get())
            if to_dt < from_dt:
                raise ValueError("Дата 'по' должна быть >= даты 'с'")
            report = builder(from_dt, to_dt)
        except Exception as e:
            self._error(e)
            return

        name = f"miniCRM_{kind}_{from_dt.date().isoformat()}_{to_dt.date().isoformat()}.txt"
        try:
            created = self._upload_text_report_to_drive(filename=name, content=report)
        except Exception as e:
            self._error(e)
            return

        link = created.get("webViewLink") or created.get("id")
        messagebox.showinfo("Google Drive", f"Готово.\n\nФайл: {name}\nСсылка/ID: {link}", parent=self.winfo_toplevel())


def main() -> None:
    # Подхватываем переменные из .env (если не заданы через окружение).
    project_root = Path(__file__).resolve().parents[1]
    _load_dotenv(project_root / ".env")

    cfg = ApiConfig()
    api = ApiClient(cfg)

    root = tk.Tk()
    root.title("miniCRM (Tkinter client)")
    root.geometry("1100x650")

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass

    MiniCRMApp(root, api)
    root.mainloop()


if __name__ == "__main__":
    main()

