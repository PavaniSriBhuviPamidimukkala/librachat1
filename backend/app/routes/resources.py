from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session

from app.authentication.dependencies import (
    require_resource_access,
    require_resource_management,
)
from app.database.database import get_db
from app.document_processing.extractor import PDFProcessingError, PDFSizeLimitError
from app.embeddings.embedding_service import EmbeddingServiceError
from app.models.user import User
from app.schemas.resource import ResourceCreate, ResourceRead
from app.services.document_ingestion_service import (
    MAX_PDF_BYTES,
    DocumentIngestionError,
    DocumentPersistenceError,
    DocumentTooLargeError,
    InvalidDocumentMetadataError,
    ingest_pdf,
)
from app.services.gemini_service import GeminiConfigurationError
from app.services.resource_service import (
    ResourceNotFoundError,
    create_resource,
    delete_resource,
    list_resources,
    update_resource,
)

router = APIRouter(prefix="/resources", tags=["resources"])
DatabaseSession = Annotated[Session, Depends(get_db)]
ResourceViewer = Annotated[User, Depends(require_resource_access)]
ResourceAdmin = Annotated[User, Depends(require_resource_management)]


@router.get("", response_model=list[ResourceRead])
def get_resources(
    _: ResourceViewer,
    db: DatabaseSession,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[ResourceRead]:
    resources = list_resources(db, limit=limit, offset=offset)
    return [ResourceRead.model_validate(resource) for resource in resources]


@router.post(
    "",
    response_model=ResourceRead,
    status_code=status.HTTP_201_CREATED,
)
def add_resource(
    payload: ResourceCreate,
    current_user: ResourceAdmin,
    db: DatabaseSession,
) -> ResourceRead:
    resource = create_resource(db, payload, uploaded_by=current_user.id)
    return ResourceRead.model_validate(resource)


@router.post(
    "/upload",
    response_model=ResourceRead,
    status_code=status.HTTP_201_CREATED,
)
async def upload_resource(
    file: Annotated[UploadFile, File()],
    title: Annotated[str, Form(min_length=1, max_length=500)],
    department: Annotated[str, Form(min_length=1, max_length=255)],
    semester: Annotated[str, Form(min_length=1, max_length=50)],
    resource_type: Annotated[str, Form(alias="type", min_length=1, max_length=64)],
    current_user: ResourceAdmin,
    db: DatabaseSession,
) -> ResourceRead:
    if file.content_type not in {"application/pdf", "application/octet-stream"}:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Only PDF files are supported.",
        )
    if file.size is not None and file.size > MAX_PDF_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="PDF exceeds the 10 MB upload limit.",
        )

    pdf_data = bytearray()
    try:
        while chunk := await file.read(64 * 1024):
            pdf_data.extend(chunk)
            if len(pdf_data) > MAX_PDF_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="PDF exceeds the 10 MB upload limit.",
                )
    finally:
        await file.close()

    try:
        resource = await ingest_pdf(
            db,
            pdf_data=bytes(pdf_data),
            title=title,
            department=department,
            semester=semester,
            resource_type=resource_type,
            uploaded_by=current_user.id,
        )
    except PDFSizeLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=str(exc),
        ) from exc
    except PDFProcessingError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except DocumentTooLargeError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=str(exc),
        ) from exc
    except InvalidDocumentMetadataError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except GeminiConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document embedding is not configured.",
        ) from exc
    except EmbeddingServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to generate embeddings for this document.",
        ) from exc
    except DocumentIngestionError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to prepare embeddings for this document.",
        ) from exc
    except DocumentPersistenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to save this library resource.",
        ) from exc

    return ResourceRead.model_validate(resource)


@router.put("/{resource_id}", response_model=ResourceRead)
def edit_resource(
    resource_id: UUID,
    payload: ResourceCreate,
    _: ResourceAdmin,
    db: DatabaseSession,
) -> ResourceRead:
    try:
        resource = update_resource(db, resource_id, payload)
    except ResourceNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Resource not found.",
        ) from None
    return ResourceRead.model_validate(resource)


@router.delete("/{resource_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_resource(
    resource_id: UUID,
    _: ResourceAdmin,
    db: DatabaseSession,
) -> None:
    try:
        delete_resource(db, resource_id)
    except ResourceNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Resource not found.",
        ) from None
