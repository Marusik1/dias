from __future__ import annotations

import os
from pathlib import Path

from migrate_excel_to_pg import migrate


# One-time helper script. You can delete it after migration.
DEFAULT_EXCEL_PATH = r"C:\Users\m4rus\OneDrive\Desktop\edo\backend\data\db.xlsx"


def main() -> None:
    if not os.getenv("EXCEL_DB_PATH"):
        os.environ["EXCEL_DB_PATH"] = DEFAULT_EXCEL_PATH
    if not Path(os.environ["EXCEL_DB_PATH"]).exists():
        raise SystemExit(f"Excel file not found: {os.environ['EXCEL_DB_PATH']}")
    migrate()


if __name__ == "__main__":
    main()
