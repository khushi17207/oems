"""Request bodies of the dashboard API. Column values are validated per column
by the CRUD service against the live schema, so they arrive as plain JSON."""

from typing import Any

from pydantic import BaseModel, Field

RowValues = dict[str, Any]


class RowsWrite(BaseModel):
    values: RowValues = Field(default_factory=dict)


class IdsBody(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=500)


class BulkUpdateBody(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=500)
    column: str = Field(min_length=1, max_length=64)
    value: Any = None


class PromoteBody(BaseModel):
    to_year_id: int = Field(gt=0)
    ids: list[str] | None = Field(default=None, max_length=5000)   # ticked students
    from_year_id: int | None = Field(default=None, gt=0)           # or: everyone in this year
