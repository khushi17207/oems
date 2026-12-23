"""Live table metadata from information_schema.

Everything the dashboard needs to build its filters and forms comes from here:
column types, NOT NULL, defaults, ENUM values, foreign keys and the CHECK rules
for question types. Nothing about the data is hard-coded in the frontend.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import Connection, text

from app.core.errors import ApiError
from app.services.registry import ANSWER_KEY_CHECK, BY_TABLE, ENTITIES, MCQ_CHECK, TRUE_FALSE_CHECK, Entity

_INT_TYPES = {"tinyint", "smallint", "mediumint", "int", "bigint"}
_TEXT_TYPES = {"text", "tinytext", "mediumtext", "longtext"}


@dataclass
class Column:
    name: str
    data_type: str
    column_type: str
    nullable: bool
    default: str | None
    key: str
    extra: str
    max_length: int | None
    position: int
    enum_values: list[str] = field(default_factory=list)
    fk_table: str | None = None
    fk_column: str | None = None

    @property
    def auto(self) -> bool:
        return "auto_increment" in self.extra

    @property
    def is_boolean(self) -> bool:
        return self.column_type.startswith("tinyint(1)")

    @property
    def input(self) -> str:
        if self.enum_values:
            return "enum"
        if self.fk_table:
            return "fk"
        if self.is_boolean:
            return "boolean"
        if self.data_type == "json":
            return "json"
        if self.data_type in ("datetime", "timestamp"):
            return "datetime"
        if self.data_type == "date":
            return "date"
        if self.data_type in _INT_TYPES:
            return "integer"
        if self.data_type in ("decimal", "float", "double"):
            return "decimal"
        if self.data_type in _TEXT_TYPES:
            return "textarea"
        return "text"


def entity_or_404(name: str) -> Entity:
    entity = ENTITIES.get(name)
    if entity is None:
        raise ApiError(404, "not_found", f"Unknown entity '{name}'.")
    return entity


def parse_enum(column_type: str) -> list[str]:
    """enum('A','B''s') -> ['A', "B's"]"""
    if not column_type.startswith("enum("):
        return []
    return [v.replace("''", "'") for v in re.findall(r"'((?:[^']|'')*)'", column_type[5:-1])]


def humanize(name: str, is_fk: bool = False) -> str:
    if is_fk and name.endswith("_id"):
        name = name[:-3]
    words = name.replace("_", " ").strip()
    return words[:1].upper() + words[1:]


def columns(conn: Connection, table: str) -> list[Column]:
    rows = conn.execute(text("""
        SELECT COLUMN_NAME, DATA_TYPE, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT, COLUMN_KEY, EXTRA,
               CHARACTER_MAXIMUM_LENGTH, ORDINAL_POSITION
          FROM information_schema.COLUMNS
         WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :t
         ORDER BY ORDINAL_POSITION"""), {"t": table}).all()
    if not rows:
        raise ApiError(500, "schema_missing", f"Table or view `{table}` does not exist in the database. "
                                              "Run scripts/init_db.py.")
    cols = [Column(r[0], r[1].lower(), r[2].lower() if not r[2].lower().startswith("enum") else r[2],
                   r[3] == "YES", r[4], r[5], (r[6] or "").lower(), r[7], r[8], parse_enum(r[2]))
            for r in rows]
    fks = foreign_keys(conn, table)
    for col in cols:
        if col.name in fks:
            col.fk_table, col.fk_column = fks[col.name]
    return cols


def foreign_keys(conn: Connection, table: str) -> dict[str, tuple[str, str]]:
    """column -> (table, column) of the entity it points to.

    Single-column foreign keys map directly. A column that only takes part in a
    composite foreign key (answer.exam_id -> exam_question.exam_id) is followed
    to the table where that column is a single-column key (exam.exam_id)."""
    rows = conn.execute(text("""
        SELECT k.TABLE_NAME, k.CONSTRAINT_NAME, k.COLUMN_NAME, k.REFERENCED_TABLE_NAME, k.REFERENCED_COLUMN_NAME,
               (SELECT COUNT(*) FROM information_schema.KEY_COLUMN_USAGE k2
                 WHERE k2.CONSTRAINT_SCHEMA = k.CONSTRAINT_SCHEMA AND k2.TABLE_NAME = k.TABLE_NAME
                   AND k2.CONSTRAINT_NAME = k.CONSTRAINT_NAME) AS width
          FROM information_schema.KEY_COLUMN_USAGE k
         WHERE k.TABLE_SCHEMA = DATABASE() AND k.REFERENCED_TABLE_NAME IS NOT NULL""")).all()
    single: dict[tuple[str, str], tuple[str, str]] = {}
    composite: dict[tuple[str, str], tuple[str, str]] = {}
    for tbl, _, col, rtbl, rcol, width in rows:
        (single if width == 1 else composite)[(tbl, col)] = (rtbl, rcol)

    def resolve(tbl: str, col: str, depth: int = 0) -> tuple[str, str] | None:
        target = single.get((tbl, col)) or composite.get((tbl, col))
        if target is None or depth > 4:
            return None
        rtbl, rcol = target
        if rtbl in BY_TABLE and BY_TABLE[rtbl].pk == (rcol,):
            return target
        return resolve(rtbl, rcol, depth + 1)

    result = {}
    for tbl, col in {k for k in (*single, *composite) if k[0] == table}:
        target = resolve(tbl, col)
        if target:
            result[col] = target
    return result


def choice_rules(conn: Connection) -> dict:
    """Question rules read from the CHECK constraints on `question`:
    which question_type needs options, which is true/false and its two values,
    and which type may have no answer key."""
    rows = dict(conn.execute(text("""
        SELECT CONSTRAINT_NAME, CHECK_CLAUSE FROM information_schema.CHECK_CONSTRAINTS
         WHERE CONSTRAINT_SCHEMA = DATABASE() AND CONSTRAINT_NAME IN (:a, :b, :c)"""),
        {"a": MCQ_CHECK, "b": TRUE_FALSE_CHECK, "c": ANSWER_KEY_CHECK}).all())
    literal = r"_\w+\\*'([^'\\]+)\\*'"

    def first(pattern: str, clause: str | None) -> str | None:
        match = re.search(pattern, clause or "")
        return match.group(1) if match else None

    mcq = rows.get(MCQ_CHECK, "")
    tf = rows.get(TRUE_FALSE_CHECK, "")
    in_list = first(r" in \((.*?)\)\)", tf) or ""
    return {
        "type_column": first(r"`(\w+)` = " + literal, mcq),
        "options_type": first(r"` = " + literal, mcq),
        "options_column": first(r"json_type\(`(\w+)`\)", mcq),
        "true_false_type": first(r"` <> " + literal, tf),
        "true_false_values": re.findall(literal, in_list),
        "no_key_type": first(r"` = " + literal, rows.get(ANSWER_KEY_CHECK)),
    }


def column_payload(entity: Entity, col: Column, option_counts: dict[str, int]) -> dict:
    fk_entity = BY_TABLE.get(col.fk_table) if col.fk_table else None
    readonly = (col.auto or col.name in entity.readonly or not entity.editable)
    trigger_note = entity.trigger_filled.get(col.name)
    required = (not col.nullable and col.default is None and not col.auto and not readonly
                and trigger_note is None)
    return {
        "name": col.name,
        "label": humanize(col.name, is_fk=bool(fk_entity)),
        "data_type": col.data_type,
        "column_type": col.column_type,
        "input": col.input if (col.input != "fk" or fk_entity) else "integer",
        "nullable": col.nullable,
        "default": col.default,
        "primary_key": col.name in entity.pk,
        "auto": col.auto,
        "readonly": readonly,
        "required": required,
        "max_length": col.max_length,
        "enum_values": col.enum_values,
        "fk": ({"entity": fk_entity.name, "label": fk_entity.label,
                "option_count": option_counts.get(fk_entity.table, 0)} if fk_entity else None),
        "note": trigger_note,
        "write_only": False,
    }


def cascade_tables(conn: Connection, table: str) -> list[str]:
    """Tables whose rows MySQL deletes together with a row of `table` (ON DELETE CASCADE, followed down)."""
    edges: dict[str, set[str]] = {}
    for child, parent in conn.execute(text(
            "SELECT TABLE_NAME, REFERENCED_TABLE_NAME FROM information_schema.REFERENTIAL_CONSTRAINTS "
            "WHERE CONSTRAINT_SCHEMA = DATABASE() AND DELETE_RULE = 'CASCADE'")):
        edges.setdefault(parent, set()).add(child)
    found: list[str] = []
    todo = sorted(edges.get(table, ()))
    while todo:
        child = todo.pop(0)
        if child not in found and child != table:
            found.append(child)
            todo += sorted(edges.get(child, ()))
    return found


def schema(conn: Connection, entity: Entity) -> dict:
    cols = [c for c in columns(conn, entity.table) if c.name not in entity.hidden]
    option_counts = {}
    for col in cols:
        if col.fk_table in BY_TABLE and col.fk_table not in option_counts:
            option_counts[col.fk_table] = conn.execute(
                text(f"SELECT COUNT(*) FROM `{col.fk_table}`")).scalar()
    payload = [column_payload(entity, c, option_counts) for c in cols]
    if entity.password_column and entity.editable:
        payload.append({"name": "password", "label": "Password", "data_type": "varchar", "column_type": "",
                        "input": "password", "nullable": False, "default": None, "primary_key": False,
                        "auto": False, "readonly": False, "required": True, "max_length": 72,
                        "enum_values": [], "fk": None, "write_only": True,
                        "note": "Stored only as a bcrypt hash. On edit, leave empty to keep the current password."})
    filters = []
    by_name = {c["name"]: c for c in payload}
    for name in entity.filters:
        col = by_name.get(name)
        if col is None:
            continue
        kind = "enum" if col["enum_values"] else "fk" if col["fk"] else "distinct"
        filters.append({"column": name, "label": col["label"], "kind": kind})
    rules = None
    if entity.choice_rules:
        rules = {**choice_rules(conn), "answer_column": entity.choice_rules.answer_column,
                 "question_column": entity.choice_rules.question_column}
    return {"entity": entity.name, "label": entity.label, "table": entity.table, "kind": entity.kind,
            "primary_key": list(entity.pk), "columns": payload, "filters": filters,
            "default_sort": entity.default_sort, "search_columns": list(entity.search), "choice_rules": rules,
            "deletes_with": [BY_TABLE[t].label if t in BY_TABLE else t for t in cascade_tables(conn, entity.table)]
            if entity.editable else [],
            "sql_file": entity.sql_file.file if entity.sql_file else None}
