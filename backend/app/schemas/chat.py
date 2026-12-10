from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ChatHistoryCreate(BaseModel):
    user_id: UUID
    question: str = Field(min_length=1)
    answer: str = Field(min_length=1)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    department: str | None = Field(default=None, max_length=255)
    semester: str | None = Field(default=None, max_length=50)
    resource_type: str | None = Field(default=None, max_length=64)

    @field_validator("question")
    @classmethod
    def question_must_not_be_blank(cls, question: str) -> str:
        question = question.strip()
        if not question:
            raise ValueError("Question must not be blank.")
        return question

    @field_validator("department", "semester", "resource_type", mode="before")
    @classmethod
    def filter_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise ValueError("Metadata filters must not be blank.")
        return value


class ChatSource(BaseModel):
    title: str = Field(min_length=1)
    type: str = Field(min_length=1)
    chunk: str = Field(min_length=1)


class ChatResponse(BaseModel):
    answer: str = Field(min_length=1)
    sources: list[ChatSource] = Field(default_factory=list)


class ChatHistoryRead(ChatHistoryCreate):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: datetime
