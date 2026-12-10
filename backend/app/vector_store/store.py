from dataclasses import dataclass, field
from typing import Mapping, Protocol, Sequence


@dataclass(frozen=True)
class VectorRecord:
    chunk_id: str
    document_id: str
    chunk_index: int
    text: str
    embedding: Sequence[float]
    metadata: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class VectorSearchResult:
    chunk_id: str
    document_id: str
    chunk_index: int
    text: str
    score: float
    metadata: Mapping[str, str] = field(default_factory=dict)


class VectorStore(Protocol):
    async def upsert(self, records: Sequence[VectorRecord]) -> None: ...

    async def search(
        self,
        embedding: Sequence[float],
        *,
        limit: int,
        filters: Mapping[str, str] | None = None,
    ) -> list[VectorSearchResult]: ...
