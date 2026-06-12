"""Thin wrapper around the canonical Drive integration in `scripts/`."""

from scripts.google_drive_crud import (  # noqa: F401
    DriveAuthConfig,
    DriveUserOAuthConfig,
    GoogleDriveCRUD,
    GoogleDriveUserCRUD,
)
