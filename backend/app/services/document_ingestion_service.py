import math
from uuid import UUID, uuid4

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import GEMINI_EMBEDDING_DIMENSIONS
from app.embeddings.embedding_service import embed_documents
from app.document_processing.extractor import (
    MAX_EXTRACTED_TEXT_CHARS,
    PDFProcessingError,
    extract_pdf_text,
    prepare_document,
)
from app.models.resource import Resource, ResourceChunk
from app.rag.chunking import chunk_text
from app.vector_store.sqlalchemy_store import SQLAlchemyVectorStore
from app.vector_store.store import VectorRecord

MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_DOCUMENT_CHUNKS = 500


class DocumentTooLargeError(ValueError):
    pass


class InvalidDocumentMetadataError(ValueError):
    pass


class DocumentIngestionError(RuntimeError):
    pass


class DocumentPersistenceError(RuntimeError):
    pass


async def ingest_pdf(
    db: Session,
    *,
    pdf_data: bytes,
    title: str,
    department: str,
    semester: str,
    resource_type: str,
    uploaded_by: UUID,
) -> Resource:
    if len(pdf_data) > MAX_PDF_BYTES:
        raise DocumentTooLargeError("PDF exceeds the 10 MB upload limit.")
    title = title.strip()
    department = department.strip()
    semester = semester.strip()
    resource_type = resource_type.strip()
    if not all((title, department, semester, resource_type)):
        raise InvalidDocumentMetadataError(
            "Title, department, semester, and type must not be blank."
        )

    extracted_text = extract_pdf_text(pdf_data)
    if len(extracted_text) > MAX_EXTRACTED_TEXT_CHARS:
        raise DocumentTooLargeError("Extracted text exceeds the size limit.")

    resource_id = uuid4()
    prepared = prepare_document(
        str(resource_id),
        title,
        extracted_text,
        metadata={"title": title, "department": department, "semester": semester},
    )
    chunks = chunk_text(prepared.text)
    if not chunks:
        raise PDFProcessingError("PDF contains no extractable text.")
    if len(chunks) > MAX_DOCUMENT_CHUNKS:
        raise DocumentTooLargeError("PDF produces too many text chunks.")

    embeddings = await embed_documents(chunks)
    if len(embeddings) != len(chunks) or any(
        len(embedding) != GEMINI_EMBEDDING_DIMENSIONS
        or not all(math.isfinite(value) for value in embedding)
        for embedding in embeddings
    ):
        raise DocumentIngestionError("Gemini returned incomplete embeddings.")

    resource = Resource(
        id=resource_id,
        title=title,
        type=resource_type,
        department=department,
        semester=semester,
        content=prepared.text,
        uploaded_by=uploaded_by,
    )
    resource_chunks = [
        ResourceChunk(
            id=uuid4(),
            chunk_index=index,
            chunk_text=chunk,
        )
        for index, chunk in enumerate(chunks)
    ]
    resource.chunks.extend(resource_chunks)
    records = [
        VectorRecord(
            chunk_id=str(resource_chunk.id),
            document_id=str(resource_id),
            chunk_index=index,
            text=chunk,
            embedding=embeddings[index],
            metadata={
                "title": title,
                "department": department,
                "semester": semester,
                "type": resource_type,
            },
        )
        for index, (chunk, resource_chunk) in enumerate(
            zip(chunks, resource_chunks, strict=True)
        )
    ]

    try:
        db.add(resource)
        db.flush()
        await SQLAlchemyVectorStore(db).upsert(records)
        db.commit()
        db.refresh(resource)
    except SQLAlchemyError as exc:
        db.rollback()
        raise DocumentPersistenceError(
            "Unable to save the uploaded library resource."
        ) from exc

    return resource
