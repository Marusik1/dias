from __future__ import annotations

from app.migrate_excel_to_pg import migrate


if __name__ == "__main__":
    counts = migrate()
    print("Migration completed.")
    for sheet, count in counts.items():
        print(f"{sheet}: {count}")
