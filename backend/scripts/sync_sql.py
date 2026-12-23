"""Keep database/students.sql and database/faculty.sql in step with their tables.

    python scripts/sync_sql.py load students     # apply your edits of students.sql to the table
    python scripts/sync_sql.py export            # rewrite both files from the tables

The dashboard does the same: it rewrites a file after every change made on the
dashboard, and its "Load file into database" button runs `load`.
Run from the backend/ folder.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.errors import ApiError  # noqa: E402
from app.db.engines import app_engine  # noqa: E402
from app.services import crud, sqlfiles  # noqa: E402
from app.services.registry import ENTITIES  # noqa: E402

SYNCED = [name for name, e in ENTITIES.items() if e.sql_file]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("load", "export"))
    parser.add_argument("entities", nargs="*", choices=SYNCED, help=f"default: {' '.join(SYNCED)}")
    args = parser.parse_args()
    for name in args.entities or SYNCED:
        entity = ENTITIES[name]
        try:
            if args.action == "load":
                r = crud.load_file(entity)
                print(f"{entity.sql_file.file}: {r['inserted']} inserted, {r['updated']} updated, "
                      f"{r['deleted']} deleted")
            else:
                with app_engine().connect() as conn:
                    print(f"wrote {sqlfiles.export(conn, entity)}")
        except ApiError as exc:
            print(f"[x] {exc.message}")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
