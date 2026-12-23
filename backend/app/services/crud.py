"""Registry-driven CRUD for the dashboard.

Safety rules
  * Table names come only from the registry; column names only from the live
    information_schema column list of that table. Both are back-quoted.
  * Every value is a bound parameter.
  * Every write runs in one transaction. A trigger SIGNAL, CHECK, UNIQUE or
    foreign-key error rolls back the whole operation.
  * Each write reports what happened: affected rows, the SQL that ran, the row
    as MySQL stored it (after BEFORE triggers changed it), the audit rows the
    AFTER triggers wrote, and rows of other tables that triggers updated.
  * After the commit the statements are appended to database/dml_log.sql and the
    entity's SQL data file (students.sql, faculty.sql) is rewritten from its table.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from decimal import Decimal, InvalidOperation
from typing import Any

import pymysql
from sqlalchemy import Connection, bindparam, text
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.core.errors import ApiError, db_error_to_api
from app.core.security import hash_password
from app.db.engines import app_engine
from app.services import catalog, sqlfiles
from app.services.registry import BY_TABLE, ENTITIES, Entity

MASK = "********"
MAX_AUDIT_ROWS = 50      # audit rows returned per operation (the total is always reported)


def q(name: str) -> str:
    return "`" + name.replace("`", "``") + "`"


# --------------------------------------------------------------------------- values
def to_json(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dt.datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, (dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8", "replace")
    return value


def check_password(value: Any) -> str:
    if not isinstance(value, str) or not (8 <= len(value) <= 72) \
            or not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
        raise ApiError(422, "validation_error", "Password: 8-72 characters with at least one letter and one digit.")
    return value


def convert(col: catalog.Column, raw: Any) -> Any:
    """Browser value -> Python value for this column (types checked here, rules in MySQL)."""
    label = catalog.humanize(col.name, is_fk=bool(col.fk_table))
    kind = col.input
    if raw is None:
        return None
    if isinstance(raw, str) and raw.strip() == "" and kind not in ("text", "textarea"):
        return None
    try:
        if kind in ("integer", "fk"):
            if isinstance(raw, bool):
                raise ValueError
            return int(str(raw).strip())
        if kind == "decimal":
            value = Decimal(str(raw).strip())
            if not value.is_finite():
                raise ValueError
            return value
        if kind == "boolean":
            if isinstance(raw, bool):
                return int(raw)
            if str(raw).lower() in ("1", "true", "yes", "on"):
                return 1
            if str(raw).lower() in ("0", "false", "no", "off"):
                return 0
            raise ValueError
        if kind == "datetime":
            return dt.datetime.fromisoformat(str(raw).strip().replace(" ", "T"))
        if kind == "date":
            return dt.date.fromisoformat(str(raw).strip())
        if kind == "enum":
            if raw not in col.enum_values:
                raise ApiError(422, "validation_error",
                               f"{label}: '{raw}' is not one of {', '.join(col.enum_values)}.")
            return raw
        if kind == "json":
            return json.dumps(raw) if not isinstance(raw, str) else json.dumps(json.loads(raw))
    except (ValueError, TypeError, InvalidOperation, json.JSONDecodeError):
        raise ApiError(422, "validation_error", f"{label}: '{raw}' is not a valid {kind} value.") from None
    return str(raw)


def parse_id(entity: Entity, raw_id: str, cols: dict[str, catalog.Column]) -> dict[str, Any]:
    parts = str(raw_id).split(":")
    if len(parts) != len(entity.pk):
        raise ApiError(422, "validation_error", f"Row id '{raw_id}' does not match the key ({', '.join(entity.pk)}).")
    return {name: convert(cols[name], part) for name, part in zip(entity.pk, parts)}


def make_id(entity: Entity, row: dict) -> str:
    return ":".join(str(row[c]) for c in entity.pk)


def where_pk(entity: Entity, prefix: str = "k_") -> str:
    return " AND ".join(f"{q(c)} = :{prefix}{c}" for c in entity.pk)


def pk_params(entity: Entity, key: dict, prefix: str = "k_") -> dict:
    return {f"{prefix}{c}": key[c] for c in entity.pk}


def shown_params(params: dict, secret: set[str]) -> dict:
    return {k: (MASK if k in secret else to_json(v)) for k, v in params.items()}


# --------------------------------------------------------------------------- read
def columns_map(conn: Connection, entity: Entity) -> dict[str, catalog.Column]:
    return {c.name: c for c in catalog.columns(conn, entity.table)}


def _row_dict(entity: Entity, cols: dict[str, catalog.Column], row) -> dict:
    data = {}
    for key, value in row._mapping.items():
        if key in entity.hidden:
            continue
        if key in cols and cols[key].data_type == "json" and isinstance(value, str):
            value = json.loads(value)
        data[key] = to_json(value)
    data["_id"] = make_id(entity, data)
    return data


def fk_labels(conn: Connection, cols: dict[str, catalog.Column], rows: list[dict]) -> None:
    """Add row['_labels'][col] = human label of the referenced row for every FK column."""
    for name, col in cols.items():
        target = BY_TABLE.get(col.fk_table) if col.fk_table else None
        if not target:
            continue
        ids = sorted({r[name] for r in rows if r.get(name) is not None})
        if not ids:
            continue
        pk = target.pk[0]
        stmt = text(f"SELECT {q(pk)} AS v, {target.display} AS l FROM {q(target.table)} WHERE {q(pk)} IN :ids")
        labels = dict(conn.execute(stmt.bindparams(bindparam("ids", expanding=True)), {"ids": ids}).all())
        for r in rows:
            if r.get(name) is not None:
                r.setdefault("_labels", {})[name] = labels.get(r[name])


def list_rows(entity: Entity, filters: dict[str, str], search: str | None, sort: str | None,
              direction: str | None, page: int, page_size: int) -> dict:
    """One page of rows. Without an explicit sort/direction the entity's defaults apply."""
    direction = direction or (entity.default_direction if sort in (None, entity.default_sort) else "asc")
    page_size = max(1, min(page_size, get_settings().max_page_size))
    page = max(1, page)
    with app_engine().connect() as conn:
        cols = columns_map(conn, entity)
        clauses, params = [], {}
        for i, (name, value) in enumerate(filters.items()):
            if name not in cols or name in entity.hidden:
                raise ApiError(422, "validation_error", f"Unknown filter column '{name}'.")
            if value == "":
                continue
            clauses.append(f"{q(name)} = :f{i}")
            params[f"f{i}"] = convert(cols[name], value)
        if search and entity.search:
            clauses.append("(" + " OR ".join(f"{q(c)} LIKE :search" for c in entity.search) + ")")
            params["search"] = f"%{search.strip()[:100]}%"
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        sort_col = sort if sort in cols and sort not in entity.hidden else entity.default_sort
        order = f"{q(sort_col)} {'DESC' if direction == 'desc' else 'ASC'}, " + ", ".join(q(c) for c in entity.pk)
        select = ", ".join(q(c) for c in cols if c not in entity.hidden)
        sql = f"SELECT {select} FROM {q(entity.table)}{where} ORDER BY {order} LIMIT :limit OFFSET :offset"
        total = conn.execute(text(f"SELECT COUNT(*) FROM {q(entity.table)}{where}"), params).scalar()
        rows = [_row_dict(entity, cols, r) for r in conn.execute(
            text(sql), {**params, "limit": page_size, "offset": (page - 1) * page_size})]
        fk_labels(conn, cols, rows)
    return {"entity": entity.name, "rows": rows, "total": total, "page": page, "page_size": page_size,
            "sort": sort_col, "direction": "desc" if direction == "desc" else "asc",
            "sql": sql, "params": shown_params(params, set())}


def options(entity: Entity, search: str | None, ids: list[str], limit: int) -> dict:
    """value/label pairs for a foreign-key dropdown pointing at this entity."""
    if len(entity.pk) != 1:
        raise ApiError(422, "validation_error", f"{entity.label} has a composite key and cannot be a dropdown.")
    pk = entity.pk[0]
    with app_engine().connect() as conn:
        clauses, params = [], {"limit": max(1, min(limit, 500))}
        if search:
            clauses.append(f"({entity.display} LIKE :s OR CAST({q(pk)} AS CHAR) = :exact)")
            params.update(s=f"%{search.strip()[:100]}%", exact=search.strip())
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        stmt = f"SELECT {q(pk)} AS value, {entity.display} AS label FROM {q(entity.table)}{where} " \
               f"ORDER BY {q(entity.default_sort)}, {q(pk)} LIMIT :limit"
        items = [dict(r._mapping) for r in conn.execute(text(stmt), params)]
        if ids:
            wanted = [i for i in ids if i not in {str(x["value"]) for x in items}]
            if wanted:
                extra = text(f"SELECT {q(pk)} AS value, {entity.display} AS label FROM {q(entity.table)} "
                             f"WHERE {q(pk)} IN :ids").bindparams(bindparam("ids", expanding=True))
                items += [dict(r._mapping) for r in conn.execute(extra, {"ids": wanted})]
        total = conn.execute(text(f"SELECT COUNT(*) FROM {q(entity.table)}{where}"),
                             {k: v for k, v in params.items() if k != "limit"}).scalar()
    return {"items": [{"value": to_json(i["value"]), "label": i["label"]} for i in items], "total": total}


def distinct_values(entity: Entity, column: str) -> list:
    with app_engine().connect() as conn:
        cols = columns_map(conn, entity)
        if column not in cols or column in entity.hidden:
            raise ApiError(422, "validation_error", f"Unknown column '{column}'.")
        rows = conn.execute(text(f"SELECT DISTINCT {q(column)} FROM {q(entity.table)} "
                                 f"WHERE {q(column)} IS NOT NULL ORDER BY 1 LIMIT 200")).scalars()
        return [to_json(v) for v in rows]


def summary(entity: Entity) -> dict | None:
    if entity.summary is None:
        return None
    s = entity.summary
    with app_engine().connect() as conn:
        rows = [{k: to_json(v) for k, v in r._mapping.items()}
                for r in conn.execute(text(f"SELECT * FROM {q(s.view)} ORDER BY {q(s.order_by)}"))]
    filter_column = s.filter_column if s.filter_column in entity.filters else None
    skip = {*s.label_columns, s.order_by, s.filter_column}
    metrics = [k for k in (rows[0] if rows else {}) if k not in skip and not k.endswith("_id")]
    return {"view": s.view, "title": s.title, "label_columns": list(s.label_columns),
            "metric_columns": metrics, "filter_column": filter_column, "rows": rows}


def recent_changes(limit: int) -> list[dict]:
    sql = text("""
        SELECT 'students' AS entity, audit_id, student_id AS row_id, action, changed_columns, db_user, changed_at,
               COALESCE(JSON_UNQUOTE(JSON_EXTRACT(new_values, '$.student_name')),
                        JSON_UNQUOTE(JSON_EXTRACT(old_values, '$.student_name'))) AS label
          FROM student_audit
        UNION ALL
        SELECT 'exams', audit_id, exam_id, action, changed_columns, db_user, changed_at, COALESCE(new_title, old_title)
          FROM exam_audit
        UNION ALL
        SELECT 'sign_ins', login_id, login_id, event, account_type, COALESCE(ip_address, ''), created_at, username
          FROM account_login
        ORDER BY changed_at DESC, audit_id DESC
        LIMIT :limit""")
    with app_engine().connect() as conn:
        return [{k: to_json(v) for k, v in r._mapping.items()} for r in conn.execute(sql, {"limit": limit})]


# --------------------------------------------------------------------------- write helpers
class Report:
    """Collects what a write did, for the response."""

    def __init__(self, entity: Entity):
        self.entity = entity
        self.statements: list[dict] = []
        self.affected = 0
        self.changed_ids: list[str] = []
        self.stored: list[dict] = []
        self.audit: list[dict] = []
        self.audit_total = 0
        self.effects: list[dict] = []
        self.executed: list[tuple[str, dict]] = []   # with real values, for database/dml_log.sql

    def run(self, conn: Connection, sql: str, params: dict, secret: set[str] = frozenset()):
        result = conn.execute(text(sql), params)
        self.statements.append({"sql": sql, "params": shown_params(params, secret), "rows": result.rowcount})
        self.executed.append((sql, params))
        return result

    def finish(self, action: str) -> dict:
        """After the commit: log the statements, rewrite the entity's SQL data file, build the response."""
        sqlfiles.after_write(self.entity, action, self.executed)
        return self.as_dict(action)

    def as_dict(self, action: str) -> dict:
        return {"entity": self.entity.name, "action": action, "affected_rows": self.affected,
                "changed_ids": self.changed_ids, "statements": self.statements, "stored_rows": self.stored,
                "audit_rows": self.audit, "audit_total": self.audit_total, "trigger_effects": self.effects}


def _audit_mark(conn: Connection, entity: Entity) -> int:
    if not entity.audit:
        return 0
    return conn.execute(text(f"SELECT COALESCE(MAX(audit_id), 0) FROM {q(entity.audit[0])}")).scalar()


def _collect_audit(conn: Connection, entity: Entity, mark: int, report: Report) -> None:
    if not entity.audit:
        return
    table = q(entity.audit[0])
    report.audit_total = conn.execute(text(f"SELECT COUNT(*) FROM {table} WHERE audit_id > :m"), {"m": mark}).scalar()
    rows = conn.execute(text(f"SELECT * FROM {table} WHERE audit_id > :m ORDER BY audit_id LIMIT :n"),
                        {"m": mark, "n": MAX_AUDIT_ROWS})
    for r in rows:
        item = {k: to_json(v) for k, v in r._mapping.items()}
        for key in ("old_values", "new_values"):
            if isinstance(item.get(key), str):
                item[key] = json.loads(item[key])
        report.audit.append({"table": entity.audit[0], **item})


def _collect_effects(conn: Connection, entity: Entity, keys: set, report: Report) -> None:
    for effect in entity.effects:
        values = sorted(k for k in keys if k is not None)
        if not values:
            continue
        cols = ", ".join(q(c) for c in effect.columns)
        stmt = text(f"SELECT {cols} FROM {q(effect.table)} WHERE {q(effect.key)} IN :keys") \
            .bindparams(bindparam("keys", expanding=True))
        report.effects.append({"label": effect.label, "table": effect.table,
                               "rows": [{k: to_json(v) for k, v in r._mapping.items()}
                                        for r in conn.execute(stmt, {"keys": values})]})


def _stored_row(conn: Connection, entity: Entity, cols: dict, key: dict) -> dict | None:
    select = ", ".join(q(c) for c in cols if c not in entity.hidden)
    row = conn.execute(text(f"SELECT {select} FROM {q(entity.table)} WHERE {where_pk(entity)}"),
                       pk_params(entity, key)).first()
    return _row_dict(entity, cols, row) if row else None


def _writable(entity: Entity, cols: dict[str, catalog.Column], name: str, *, allow_pk: bool) -> catalog.Column:
    col = cols.get(name)
    if col is None or name in entity.hidden:
        raise ApiError(422, "validation_error", f"Unknown column '{name}' for {entity.label}.")
    if col.auto or name in entity.readonly or (name in entity.pk and not allow_pk):
        raise ApiError(422, "validation_error", f"{catalog.humanize(name)} is maintained by the database "
                                                "and cannot be changed here.")
    return col


def prepare_values(entity: Entity, cols: dict[str, catalog.Column], values: dict, *, insert: bool) -> tuple[dict, set]:
    """Validate and convert submitted values -> {column: value}, plus names of secret params."""
    data, secret = {}, set()
    for name, raw in values.items():
        if name == "password" and entity.password_column:
            if raw in (None, "") and not insert:
                continue
            data[entity.password_column] = hash_password(check_password(raw))
            secret.add(entity.password_column)
            continue
        col = _writable(entity, cols, name, allow_pk=True)   # auto-increment keys are refused inside
        data[name] = convert(col, raw)
    if insert:
        missing = [catalog.humanize(c.name, is_fk=bool(c.fk_table)) for c in cols.values()
                   if not c.nullable and c.default is None and not c.auto and c.name not in entity.readonly
                   and c.name not in entity.trigger_filled and c.name not in data
                   and c.name != entity.password_column]
        if entity.password_column and entity.password_column not in data:
            missing.append("Password")
        if missing:
            raise ApiError(422, "validation_error", f"Required: {', '.join(missing)}.")
    return data, secret


def _require_table(entity: Entity) -> None:
    if not entity.editable:
        raise ApiError(405, "read_only", f"{entity.label} is read-only.")


def _translate(exc: DBAPIError, prefix: str = "") -> ApiError:
    api = db_error_to_api(exc)
    if prefix:
        api.message = f"{prefix}{api.message}"
    return api


# --------------------------------------------------------------------------- write operations
def insert(entity: Entity, values: dict) -> dict:
    _require_table(entity)
    report = Report(entity)
    try:
        with app_engine().connect() as conn, conn.begin():
            cols = columns_map(conn, entity)
            data, secret = prepare_values(entity, cols, values, insert=True)
            names = list(data)
            sql = (f"INSERT INTO {q(entity.table)} ({', '.join(q(n) for n in names)}) "
                   f"VALUES ({', '.join(':' + n for n in names)})")
            mark = _audit_mark(conn, entity)
            result = report.run(conn, sql, data, secret)
            report.affected = result.rowcount
            key = {c: (result.lastrowid if cols[c].auto else data.get(c)) for c in entity.pk}
            stored = _stored_row(conn, entity, cols, key)
            if stored:
                report.stored.append(stored)
                report.changed_ids.append(stored["_id"])
            _collect_audit(conn, entity, mark, report)
            _collect_effects(conn, entity, {(stored or {}).get(e.key) for e in entity.effects}, report)
    except DBAPIError as exc:
        raise _translate(exc) from None
    return report.finish("insert")


def update(entity: Entity, row_id: str, values: dict) -> dict:
    _require_table(entity)
    report = Report(entity)
    try:
        with app_engine().connect() as conn, conn.begin():
            cols = columns_map(conn, entity)
            key = parse_id(entity, row_id, cols)
            data, secret = prepare_values(entity, cols, values, insert=False)
            if not data:
                raise ApiError(422, "validation_error", "Nothing to update: no values were sent.")
            assignments = ", ".join(f"{q(n)} = :{n}" for n in data)
            sql = f"UPDATE {q(entity.table)} SET {assignments} WHERE {where_pk(entity)}"
            before = _stored_row(conn, entity, cols, key)
            if before is None:
                raise ApiError(404, "not_found", f"{entity.label}: row {row_id} does not exist.")
            mark = _audit_mark(conn, entity)
            result = report.run(conn, sql, {**data, **pk_params(entity, key)}, secret)
            report.affected = result.rowcount
            new_key = {c: data.get(c, key[c]) for c in entity.pk}
            stored = _stored_row(conn, entity, cols, new_key)
            if stored:
                report.stored.append(stored)
                report.changed_ids.append(stored["_id"])
            _collect_audit(conn, entity, mark, report)
            keys = {before.get(e.key) for e in entity.effects} | {(stored or {}).get(e.key) for e in entity.effects}
            _collect_effects(conn, entity, keys, report)
    except DBAPIError as exc:
        raise _translate(exc) from None
    return report.finish("update")


def blocking_rows(entity: Entity, key: dict) -> list[str]:
    """What still refers to a row through a foreign key that does not cascade, e.g. '5 rows in exam'."""
    with app_engine().connect() as conn:
        refs: dict[tuple[str, str], list[tuple[str, str]]] = {}
        for name, table, col, ref_col in conn.execute(text("""
                SELECT k.CONSTRAINT_NAME, k.TABLE_NAME, k.COLUMN_NAME, k.REFERENCED_COLUMN_NAME
                  FROM information_schema.KEY_COLUMN_USAGE k
                  JOIN information_schema.REFERENTIAL_CONSTRAINTS r
                    ON r.CONSTRAINT_SCHEMA = k.CONSTRAINT_SCHEMA AND r.CONSTRAINT_NAME = k.CONSTRAINT_NAME
                 WHERE k.TABLE_SCHEMA = DATABASE() AND k.REFERENCED_TABLE_NAME = :table
                   AND r.DELETE_RULE <> 'CASCADE'
                 ORDER BY k.CONSTRAINT_NAME, k.ORDINAL_POSITION"""), {"table": entity.table}):
            refs.setdefault((name, table), []).append((col, ref_col))
        found = []
        for (_, table), pairs in refs.items():
            if not all(ref in key for _, ref in pairs):
                continue
            where = " AND ".join(f"{q(col)} = :{ref}" for col, ref in pairs)
            count = conn.execute(text(f"SELECT COUNT(*) FROM {q(table)} WHERE {where}"),
                                 {ref: key[ref] for _, ref in pairs}).scalar()
            if count:
                found.append(f"{count} row{'s' if count != 1 else ''} in {table}")
        return found


def delete_many(entity: Entity, ids: list[str]) -> dict:
    """All-or-nothing: if MySQL refuses one row (e.g. a foreign key), nothing is deleted."""
    _require_table(entity)
    report = Report(entity)
    effect_keys: set = set()
    current = None
    keys: list[tuple[str, dict]] = []
    try:
        with app_engine().connect() as conn, conn.begin():
            cols = columns_map(conn, entity)
            keys = [(row_id, parse_id(entity, row_id, cols)) for row_id in dict.fromkeys(ids)]
            sql = f"DELETE FROM {q(entity.table)} WHERE {where_pk(entity)}"
            mark = _audit_mark(conn, entity)
            for current, key in keys:
                before = _stored_row(conn, entity, cols, key)
                if before is None:
                    raise ApiError(404, "not_found",
                                   f"{entity.label}: row {current} no longer exists. Nothing was deleted.")
                effect_keys |= {before.get(e.key) for e in entity.effects}
                result = report.run(conn, sql, pk_params(entity, key))
                report.affected += result.rowcount
                report.changed_ids.append(current)
            _collect_audit(conn, entity, mark, report)
            _collect_effects(conn, entity, effect_keys, report)
    except DBAPIError as exc:
        api = _translate(exc, f"Row {current} could not be deleted, so no rows were deleted (rolled back). ")
        blocked = current is not None and (api.details or {}).get("mysql_errno") in (1451, 1217)
        users = blocking_rows(entity, dict(keys)[current]) if blocked else []
        if users:
            api.message = (f"Row {current} could not be deleted, so no rows were deleted (rolled back). "
                           f"It is still used by {', '.join(users)}; delete or change those rows first.")
        api.details = {**(api.details or {}), "failed_id": current}
        raise api from None
    return report.finish("delete")


def bulk_update(entity: Entity, ids: list[str], column: str, value: Any, action: str = "bulk_update") -> dict:
    _require_table(entity)
    report = Report(entity)
    if column == "password" or column in entity.pk:
        raise ApiError(422, "validation_error", "Keys and passwords cannot be bulk edited.")
    current = None
    try:
        with app_engine().connect() as conn, conn.begin():
            cols = columns_map(conn, entity)
            col = _writable(entity, cols, column, allow_pk=False)
            converted = convert(col, value)
            sql = f"UPDATE {q(entity.table)} SET {q(column)} = :value WHERE {where_pk(entity)}"
            mark = _audit_mark(conn, entity)
            for current in dict.fromkeys(ids):
                key = parse_id(entity, current, cols)
                result = report.run(conn, sql, {"value": converted, **pk_params(entity, key)})
                if result.rowcount == 0:
                    raise ApiError(404, "not_found", f"{entity.label}: row {current} does not exist. "
                                                     "Nothing was changed.")
                report.affected += result.rowcount
                report.changed_ids.append(current)
            _collect_audit(conn, entity, mark, report)
    except DBAPIError as exc:
        api = _translate(exc, f"Row {current} was refused, so no rows were changed (rolled back). ")
        api.details = {**(api.details or {}), "failed_id": current}
        raise api from None
    return report.finish(action)


def promote(to_year_id: int, ids: list[str] | None, from_year_id: int | None) -> dict:
    entity = ENTITIES["students"]
    if bool(ids) == bool(from_year_id):
        raise ApiError(422, "validation_error", "Choose either the ticked students or a whole year to move.")
    if ids:
        return bulk_update(entity, ids, "year_id", to_year_id, action="promote")

    report = Report(entity)
    with app_engine().connect() as conn:
        codes = dict(conn.execute(text("SELECT year_id, year_code FROM academic_year WHERE year_id IN (:a, :b)"),
                                  {"a": from_year_id, "b": to_year_id}).all())
        if from_year_id not in codes or to_year_id not in codes:
            raise ApiError(422, "validation_error", "Unknown academic year.")
        mark = _audit_mark(conn, entity)
        conn.commit()
        params = {"from_code": codes[from_year_id], "to_code": codes[to_year_id]}
        try:
            # the procedure manages its own transaction (START TRANSACTION ... COMMIT)
            report.run(conn, "CALL sp_promote_students(:from_code, :to_code, @moved)", params)
            moved = conn.execute(text("SELECT @moved")).scalar()
            report.statements.append({"sql": "SELECT @moved", "params": {}, "rows": 1})
            conn.commit()
        except DBAPIError as exc:
            conn.rollback()
            raise _translate(exc) from None
        report.affected = int(moved or 0)
        _collect_audit(conn, entity, mark, report)
        report.changed_ids = [str(i) for i in conn.execute(
            text("SELECT DISTINCT student_id FROM student_audit WHERE audit_id > :m"), {"m": mark}).scalars()]
    return report.finish("promote")


def load_file(entity: Entity) -> dict:
    """Apply the entity's SQL data file to its table in one transaction (see services/sqlfiles.py):
    rows missing from the file are deleted, changed rows updated, new rows inserted."""
    _require_table(entity)
    statements = sqlfiles.file_statements(entity)
    report = Report(entity)
    table, stage = q(entity.table), q(sqlfiles.staging_table(entity))
    try:
        with app_engine().connect() as conn, conn.begin():
            cols = list(columns_map(conn, entity))
            on = " AND ".join(f"t.{q(c)} = n.{q(c)}" for c in entity.pk)
            first_pk = q(entity.pk[0])
            conn.execute(text(f"DROP TEMPORARY TABLE IF EXISTS {stage}"))
            conn.execute(text(f"CREATE TEMPORARY TABLE {stage} LIKE {table}"))
            raw = conn.connection.dbapi_connection.cursor()
            try:
                for sql in statements:      # the file's own text; '%' and ':' must reach MySQL untouched
                    raw.execute(sql)
            finally:
                raw.close()
            mark = _audit_mark(conn, entity)
            key = ", ".join(f"n.{q(c)}" for c in entity.pk)
            changed = " OR ".join(f"NOT (t.{q(c)} <=> n.{q(c)})" for c in cols if c not in entity.pk)
            updated = [make_id(entity, dict(r._mapping)) for r in conn.execute(text(
                f"SELECT {key} FROM {table} t JOIN {stage} n ON {on} WHERE {changed}"))]
            inserted = [make_id(entity, dict(r._mapping)) for r in conn.execute(text(
                f"SELECT {key} FROM {stage} n LEFT JOIN {table} t ON {on} WHERE t.{first_pk} IS NULL"))]
            deleted = report.run(conn, f"DELETE t FROM {table} t LEFT JOIN {stage} n ON {on} "
                                       f"WHERE n.{first_pk} IS NULL", {}).rowcount
            if updated:
                report.run(conn, f"UPDATE {table} t JOIN {stage} n ON {on} SET "
                                 + ", ".join(f"t.{q(c)} = n.{q(c)}" for c in cols if c not in entity.pk)
                                 + f" WHERE {changed}", {})
            if inserted:
                report.run(conn, f"INSERT INTO {table} ({', '.join(q(c) for c in cols)}) "
                                 f"SELECT {', '.join('n.' + q(c) for c in cols)} FROM {stage} n "
                                 f"LEFT JOIN {table} t ON {on} WHERE t.{first_pk} IS NULL", {})
            conn.execute(text(f"DROP TEMPORARY TABLE {stage}"))
            report.affected = deleted + len(updated) + len(inserted)
            report.changed_ids = updated + inserted
            _collect_audit(conn, entity, mark, report)
    except (DBAPIError, pymysql.MySQLError) as exc:
        api = db_error_to_api(exc)
        api.message = f"{entity.sql_file.file} could not be loaded, so nothing was changed (rolled back). {api.message}"
        raise api from None
    return report.finish("load") | {"inserted": len(inserted), "updated": len(updated), "deleted": deleted}
