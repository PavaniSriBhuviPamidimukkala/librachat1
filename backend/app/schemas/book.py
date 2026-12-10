from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class BookCreate(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    author: str = Field(min_length=1, max_length=255)
    isbn: str | None = Field(default=None, max_length=20)
    department: str | None = Field(default=None, max_length=255)
    semester: str | None = Field(default=None, max_length=50)
    description: str | None = None
    availability: bool = True


class BookRead(BookCreate):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: datetime
