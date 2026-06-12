from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from typing import Any, Iterable, Literal, Optional

from google.oauth2 import service_account
from googleapiclient.discovery import build


SheetsValueInputOption = Literal["RAW", "USER_ENTERED"]


@dataclass(frozen=True)
class SheetsAuthConfig:
    service_account_file: Path
    scopes: tuple[str, ...] = ("https://www.googleapis.com/auth/spreadsheets",)


class GoogleSheetsCRUD:
    """
    Small OOP wrapper around Google Sheets API v4 (service account).

    Notes:
    - The service account must have access to the spreadsheet (share the sheet with client_email).
    """

    def __init__(
        self,
        spreadsheet_id: str,
        auth: SheetsAuthConfig,
        *,
        default_sheet_name: Optional[str] = None,
        application_name: str = "GoogleSheetsCRUD",
    ) -> None:
        self._spreadsheet_id = spreadsheet_id
        self._auth = auth
        self._default_sheet_name = default_sheet_name
        self._application_name = application_name
        self._service = None

    @property
    def spreadsheet_id(self) -> str:
        return self._spreadsheet_id

    def _get_service(self):
        if self._service is not None:
            return self._service

        creds = service_account.Credentials.from_service_account_file(
            str(self._auth.service_account_file),
            scopes=list(self._auth.scopes),
        )
        self._service = build(
            "sheets",
            "v4",
            credentials=creds,
            cache_discovery=False,
        )
        return self._service

    def _with_default_sheet(self, a1_range: str) -> str:
        if "!" in a1_range:
            return a1_range
        if not self._default_sheet_name:
            return a1_range
        return f"{self._default_sheet_name}!{a1_range}"

    # -----------------------
    # READ
    # -----------------------
    def read_values(
        self,
        a1_range: str,
        *,
        major_dimension: Literal["ROWS", "COLUMNS"] = "ROWS",
        value_render_option: Literal["FORMATTED_VALUE", "UNFORMATTED_VALUE", "FORMULA"] = "FORMATTED_VALUE",
    ) -> list[list[Any]]:
        """Read values from range and return `values` (default empty list)."""
        a1_range = self._with_default_sheet(a1_range)
        svc = self._get_service()
        resp = (
            svc.spreadsheets()
            .values()
            .get(
                spreadsheetId=self._spreadsheet_id,
                range=a1_range,
                majorDimension=major_dimension,
                valueRenderOption=value_render_option,
            )
            .execute()
        )
        return resp.get("values", [])  # type: ignore[return-value]

    def read_all_values(
        self,
        *,
        sheet_name: Optional[str] = None,
        a1_range: str = "A1:ZZ",
    ) -> list[list[Any]]:
        """
        Convenience: read a wide range like `A1:ZZ` from a specific sheet.
        If `sheet_name` omitted, uses `default_sheet_name` if provided, otherwise reads raw `a1_range`.
        """
        if sheet_name:
            return self.read_values(f"{sheet_name}!{a1_range}")
        return self.read_values(a1_range)

    # -----------------------
    # CREATE (append)
    # -----------------------
    def append_values(
        self,
        a1_range: str,
        values: list[list[Any]],
        *,
        value_input_option: SheetsValueInputOption = "USER_ENTERED",
        insert_data_option: Literal["INSERT_ROWS", "OVERWRITE"] = "INSERT_ROWS",
    ) -> dict[str, Any]:
        """Append rows/columns into range. Typically range is like `Sheet1!A1`."""
        a1_range = self._with_default_sheet(a1_range)
        svc = self._get_service()
        body = {"values": values}
        resp = (
            svc.spreadsheets()
            .values()
            .append(
                spreadsheetId=self._spreadsheet_id,
                range=a1_range,
                valueInputOption=value_input_option,
                insertDataOption=insert_data_option,
                body=body,
            )
            .execute()
        )
        return resp  # type: ignore[return-value]

    # -----------------------
    # UPDATE
    # -----------------------
    def update_values(
        self,
        a1_range: str,
        values: list[list[Any]],
        *,
        value_input_option: SheetsValueInputOption = "USER_ENTERED",
    ) -> dict[str, Any]:
        """Overwrite values in a range."""
        a1_range = self._with_default_sheet(a1_range)
        svc = self._get_service()
        body = {"values": values}
        resp = (
            svc.spreadsheets()
            .values()
            .update(
                spreadsheetId=self._spreadsheet_id,
                range=a1_range,
                valueInputOption=value_input_option,
                body=body,
            )
            .execute()
        )
        return resp  # type: ignore[return-value]

    def batch_update_values(
        self,
        data: Iterable[dict[str, Any]],
        *,
        value_input_option: SheetsValueInputOption = "USER_ENTERED",
    ) -> dict[str, Any]:
        """
        Batch update multiple ranges.

        `data` items should look like:
        - {"range": "Sheet1!A1:B2", "values": [[1,2],[3,4]]}
        """
        svc = self._get_service()
        body = {"valueInputOption": value_input_option, "data": list(data)}
        resp = (
            svc.spreadsheets()
            .values()
            .batchUpdate(
                spreadsheetId=self._spreadsheet_id,
                body=body,
            )
            .execute()
        )
        return resp  # type: ignore[return-value]

    # -----------------------
    # DELETE (clear)
    # -----------------------
    def clear_values(self, a1_range: str) -> dict[str, Any]:
        """Clear values in range (keeps formatting)."""
        a1_range = self._with_default_sheet(a1_range)
        svc = self._get_service()
        resp = (
            svc.spreadsheets()
            .values()
            .clear(
                spreadsheetId=self._spreadsheet_id,
                range=a1_range,
                body={},
            )
            .execute()
        )
        return resp  # type: ignore[return-value]

    # -----------------------
    # SPREADSHEET (layout / formatting)
    # -----------------------
    def batch_update_spreadsheet(self, requests: list[dict[str, Any]]) -> dict[str, Any]:
        """Low-level `spreadsheets.batchUpdate` (merge cells, formats, borders, new sheets, …)."""
        if not requests:
            return {}
        svc = self._get_service()
        return (
            svc.spreadsheets()
            .batchUpdate(
                spreadsheetId=self._spreadsheet_id,
                body={"requests": requests},
            )
            .execute()
        )

    def add_sheet(self, title: str) -> int:
        """Create a new worksheet. Returns numeric `sheetId` for use in grid ranges."""
        resp = self.batch_update_spreadsheet(
            [{"addSheet": {"properties": {"title": title}}}]
        )
        replies = resp.get("replies") or []
        if not replies:
            raise RuntimeError(f"add_sheet: unexpected response: {resp}")
        props = (replies[0].get("addSheet") or {}).get("properties") or {}
        sheet_id = props.get("sheetId")
        if sheet_id is None:
            raise RuntimeError(f"add_sheet: missing sheetId: {resp}")
        return int(sheet_id)


def _env(name: str, default: Optional[str] = None) -> Optional[str]:
    val = os.getenv(name)
    return val if (val is not None and val != "") else default


def _load_dotenv(path: Path) -> None:
    """
    Minimal .env loader (KEY=VALUE), without external deps.
    Skips comments and empty lines. Does not override already-set env vars.
    """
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
    # Point of entry for a quick verification run.
    #
    # Required:
    # - share the spreadsheet with your service account `client_email`
    #
    # Env vars you can set:
    # - GOOGLE_SHEETS_SPREADSHEET_ID
    # - GOOGLE_SERVICE_ACCOUNT_FILE (default: exel-factory-7a043ffb9032.json)
    # - GOOGLE_SHEETS_SHEET_NAME (optional)
    # - GOOGLE_SHEETS_A1_RANGE (default: A1:ZZ)

    _load_dotenv(Path(".env"))

    spreadsheet_id = _env("GOOGLE_SHEETS_SPREADSHEET_ID")
    if not spreadsheet_id:
        raise SystemExit("Missing env var GOOGLE_SHEETS_SPREADSHEET_ID")

    _sa = _env("GOOGLE_SERVICE_ACCOUNT_FILE", "exel-factory-7a043ffb9032.json")
    service_account_file = Path(_sa or "exel-factory-7a043ffb9032.json").resolve()
    if not service_account_file.exists():
        raise SystemExit(f"Service account key not found: {service_account_file}")

    sheet_name = _env("GOOGLE_SHEETS_SHEET_NAME")
    a1_range = _env("GOOGLE_SHEETS_A1_RANGE", "A1:ZZ") or "A1:ZZ"

    client = GoogleSheetsCRUD(
        spreadsheet_id=spreadsheet_id,
        auth=SheetsAuthConfig(service_account_file=service_account_file),
        default_sheet_name=sheet_name or None,
    )

    values = client.read_all_values(sheet_name=sheet_name or None, a1_range=a1_range)
    print(f"Read {len(values)} row(s) from range: {sheet_name + '!' if sheet_name else ''}{a1_range}")
    for row in values:
        print(row)
