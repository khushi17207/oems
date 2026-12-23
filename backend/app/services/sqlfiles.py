"""Editable SQL data files that stay in step with their tables.

Each entity with a `sql_file` in the registry (students, faculty) has a file in
database/ holding one INSERT with every row of its table:

  * after every insert / update / delete made in the dashboard the file is
    rewritten from the table, so it always shows what the table holds;
  * after editing the file by hand (add, change or remove rows), `load` applies
    it: rows missing from the file are deleted, changed rows are updated and new
    rows are inserted, in one transaction, through the real table (so its
    constraints and triggers check every change).

Every statement the dashboard runs is also appended, with its values filled in,
to database/dml_log.sql.
"""

from __future__ import annotations

import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from pymysql.converters import escape_item
from sqlalchemy import Connection, text

from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.engines import app_engine
from app.db.sql_script import split_statements
from app.services import catalog
from app.services.registry import Entity, SqlFile

LOG_FILE = "dml_log.sql"
TEMP_SUFFIX = "_file_rows"
_PARAM = re.compile(r"(?<![:\w]):(\w+)")
_lock = threading.Lock()


def directory() -> Path:
    path = get_settings().sql_files_path
    path.mkdir(parents=True, exist_ok=True)
    return path


def literal(value: Any) -> str:
    """A Python value as a MySQL literal (for files people read, never for executing user input)."""
    if isinstance(value, bool):
        return "1" if value else "0"
    return escape_item(value, "utf8mb4")


def inline(sql: str, params: dict) -> str:
    """SQL text with each :name parameter replaced by its literal value."""
    return _PARAM.sub(lambda m: literal(params[m.group(1)]) if m.group(1) in params else m.group(0), sql)


# --------------------------------------------------------------------------- statement log
def log_statements(entity: Entity, action: str, statements: list[tuple[str, dict]]) -> None:
    if not statements:
        return
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [f"-- {stamp}  {action} on {entity.name}"]
    if action == "load" and entity.sql_file:
        lines.append(f"-- applied {entity.sql_file.file}; its rows were staged in the session-only table "
                     f"{staging_table(entity)}")
    lines += [inline(sql, params).rstrip(";") + ";" for sql, params in statements]
    with _lock, (directory() / LOG_FILE).open("a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n\n")


def log_tail(lines: int = 40) -> str:
    path = directory() / LOG_FILE
    if not path.exists():
        return ""
    return "\n".join(path.read_text(encoding="utf-8").rstrip().splitlines()[-lines:])


# --------------------------------------------------------------------------- export (table -> file)
def _header(entity: Entity, spec: SqlFile) -> str:
    return f"""-- =============================================================================
-- OEMS — {spec.file} : every row of the `{entity.table}` table
--
-- This file and the table are kept in step:
--   * the dashboard rewrites this file after every insert, update or delete
--     made on {entity.label};
--   * to change the data here instead, edit the rows below (add, change or remove
--     lines), then press "Load file into database" under the table on the
--     dashboard, or run:   python scripts/sync_sql.py load {entity.name}
--     Rows missing from the file are deleted, changed rows are updated, new rows
--     are inserted — all in one transaction, checked by the table's constraints
--     and triggers.
--
-- Keep the INSERT line as it is and write one row per line. Values may be SQL
-- expressions, e.g. NOW() or a (SELECT ...) look-up.{spec.note}
-- =============================================================================
"""


def _row(cols: list[str], row: dict, spec: SqlFile) -> str:
    values = []
    for name in cols:
        value = row[name]
        if name in spec.lookups and value is not None:
            table, key, code = spec.lookups[name]
            values.append(f"(SELECT {key} FROM {table} WHERE {code} = {literal(row['_code_' + name])})")
        else:
            values.append(literal(value))
    return "(" + ", ".join(values) + ")"


def export(conn: Connection, entity: Entity) -> Path:
    """Rewrite the entity's data file from its table."""
    spec = entity.sql_file
    assert spec is not None
    cols = [c.name for c in catalog.columns(conn, entity.table)]
    joins, extra = [], []
    for i, (name, (table, key, code)) in enumerate(spec.lookups.items()):
        joins.append(f"LEFT JOIN {table} l{i} ON l{i}.{key} = t.{name}")
        extra.append(f"l{i}.{code} AS _code_{name}")
    select = ", ".join([f"t.`{c}`" for c in cols] + extra)
    order = ", ".join(f"t.`{c}`" for c in entity.pk)
    rows = [dict(r) for r in conn.execute(text(
        f"SELECT {select} FROM `{entity.table}` t {' '.join(joins)} ORDER BY {order}")).mappings()]
    body = _header(entity, spec) + "\n"
    if rows:
        body += f"INSERT INTO {entity.table} ({', '.join(cols)}) VALUES\n"
        body += ",\n".join(" " + _row(cols, r, spec) for r in rows) + ";\n"
    else:
        body += f"-- {entity.table} has no rows.\n-- INSERT INTO {entity.table} ({', '.join(cols)}) VALUES (...);\n"
    path = directory() / spec.file
    with _lock:
        tmp = path.with_suffix(".sql.tmp")
        tmp.write_text(body, encoding="utf-8")
        tmp.replace(path)
    return path


def after_write(entity: Entity, action: str, statements: list[tuple[str, dict]]) -> None:
    """Called after a dashboard write has committed."""
    if not get_settings().sql_files_enabled:
        return
    log_statements(entity, action, statements)
    if entity.sql_file:
        with app_engine().connect() as conn:
            export(conn, entity)


def read(conn: Connection, entity: Entity) -> dict:
    spec = _spec(entity)
    path = directory() / spec.file
    if not path.exists():
        export(conn, entity)
    stat = path.stat()
    return {"entity": entity.name, "file": spec.file, "path": str(path),
            "updated_at": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
            "content": path.read_text(encoding="utf-8"), "log_file": LOG_FILE, "log_tail": log_tail()}


def _spec(entity: Entity) -> SqlFile:
    if entity.sql_file is None:
        raise ApiError(404, "not_found", f"{entity.label} has no SQL data file.")
    return entity.sql_file


# --------------------------------------------------------------------------- load (file -> table)
_INSERT = re.compile(r"^(\s*INSERT\s+INTO\s+)`?(\w+)`?(\s*\()", re.IGNORECASE)


def file_statements(entity: Entity) -> list[str]:
    """The INSERT statements of the entity's file, re-targeted at the staging table."""
    spec = _spec(entity)
    path = directory() / spec.file
    if not path.exists():
        raise ApiError(404, "not_found", f"{spec.file} does not exist yet.")
    staged = []
    for stmt in split_statements(path.read_text(encoding="utf-8")):
        match = _INSERT.match(stmt.sql)
        if not match or match.group(2).lower() != entity.table:
            raise ApiError(422, "invalid_file", f"{spec.file} line {stmt.line}: only INSERT INTO {entity.table} "
                                                "statements are allowed in this file.")
        staged.append(f"{match.group(1)}{staging_table(entity)}{match.group(3)}{stmt.sql[match.end():]}")
    return staged


def staging_table(entity: Entity) -> str:
    return entity.table + TEMP_SUFFIX
