"""The dashboard API: one generic, registry-checked CRUD surface over every table.

Every endpoint needs an administrator (the only accounts that sign in).
"""

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import CurrentUser, require_admin
from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.engines import app_engine
from app.schemas.dashboard import BulkUpdateBody, IdsBody, PromoteBody, RowsWrite
from app.services import catalog, crud, sqlfiles
from app.services.registry import ENTITIES

router = APIRouter(prefix="/api", tags=["dashboard"])
PAGE_SIZES = (10, 25, 50, 100, 200)


@router.get("/entities")
def entities(current: CurrentUser = Depends(require_admin)):
    return [{"name": e.name, "label": e.label, "kind": e.kind, "group": e.group,
             "can_write": e.editable and current.is_admin, "has_summary": e.summary is not None,
             "can_promote": e.promote and current.is_admin}
            for e in ENTITIES.values()]


@router.get("/entities/{name}/schema")
def entity_schema(name: str, _: CurrentUser = Depends(require_admin)):
    entity = catalog.entity_or_404(name)
    with app_engine().connect() as conn:
        result = catalog.schema(conn, entity)
    limit = get_settings().max_page_size
    result["page_sizes"] = [size for size in PAGE_SIZES if size <= limit]
    return result


@router.get("/entities/{name}/rows")
def entity_rows(name: str, request: Request, page: int = 1, page_size: int = 25,
                sort: str | None = Query(default=None, max_length=64),
                direction: str | None = Query(default=None, pattern="^(asc|desc)$"),
                search: str | None = Query(default=None, max_length=100),
                _: CurrentUser = Depends(require_admin)):
    """Filters are passed as f.<column>=<value> (equality), e.g. f.year_id=2."""
    entity = catalog.entity_or_404(name)
    filters = {k[2:]: v for k, v in request.query_params.items() if k.startswith("f.")}
    return crud.list_rows(entity, filters, search, sort, direction, page, page_size)


@router.get("/entities/{name}/options")
def entity_options(name: str, search: str | None = Query(default=None, max_length=100),
                   ids: list[str] = Query(default_factory=list), limit: int | None = None,
                   _: CurrentUser = Depends(require_admin)):
    entity = catalog.entity_or_404(name)
    return crud.options(entity, search, ids, limit or get_settings().fk_option_limit)


@router.get("/entities/{name}/distinct/{column}")
def entity_distinct(name: str, column: str, _: CurrentUser = Depends(require_admin)):
    return crud.distinct_values(catalog.entity_or_404(name), column)


@router.get("/entities/{name}/summary")
def entity_summary(name: str, _: CurrentUser = Depends(require_admin)):
    return crud.summary(catalog.entity_or_404(name))


@router.post("/entities/{name}/rows", status_code=201)
def insert_row(name: str, body: RowsWrite, _: CurrentUser = Depends(require_admin)):
    return crud.insert(catalog.entity_or_404(name), body.values)


@router.put("/entities/{name}/rows/{row_id}")
def update_row(name: str, row_id: str, body: RowsWrite, _: CurrentUser = Depends(require_admin)):
    return crud.update(catalog.entity_or_404(name), row_id, body.values)


@router.delete("/entities/{name}/rows")
def delete_rows(name: str, body: IdsBody, _: CurrentUser = Depends(require_admin)):
    return crud.delete_many(catalog.entity_or_404(name), body.ids)


@router.post("/entities/{name}/bulk-update")
def bulk_update(name: str, body: BulkUpdateBody, _: CurrentUser = Depends(require_admin)):
    return crud.bulk_update(catalog.entity_or_404(name), body.ids, body.column, body.value)


@router.get("/lookups/academic-years")
def academic_years(_: CurrentUser = Depends(require_admin)):
    """value/label pairs of every academic year, in sort_order (for the year dropdowns)."""
    return crud.options(ENTITIES["academic_years"], None, [], get_settings().max_page_size)["items"]


@router.post("/students/promote")
def promote_students(body: PromoteBody, _: CurrentUser = Depends(require_admin)):
    if body.ids is not None and len(body.ids) == 0:
        raise ApiError(422, "validation_error", "Tick at least one student.")
    return crud.promote(body.to_year_id, body.ids, body.from_year_id)


@router.get("/recent-changes")
def recent_changes(limit: int = Query(default=20, ge=1, le=100), _: CurrentUser = Depends(require_admin)):
    return crud.recent_changes(limit)


@router.get("/sql-files/{name}")
def sql_file(name: str, _: CurrentUser = Depends(require_admin)):
    """The entity's editable SQL data file (database/students.sql, faculty.sql) and the statement log."""
    entity = catalog.entity_or_404(name)
    with app_engine().connect() as conn:
        return sqlfiles.read(conn, entity)


@router.post("/sql-files/{name}/load")
def load_sql_file(name: str, _: CurrentUser = Depends(require_admin)):
    """Apply hand edits of the SQL data file to the table, in one transaction."""
    return crud.load_file(catalog.entity_or_404(name))
