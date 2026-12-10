from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.authentication.dependencies import (
    require_book_access,
    require_book_management,
)
from app.database.database import get_db
from app.models.user import User
from app.schemas.book import BookCreate, BookRead
from app.services.book_service import (
    BookNotFoundError,
    DuplicateISBNError,
    create_book,
    delete_book,
    list_books,
    search_books,
    update_book,
)

router = APIRouter(prefix="/books", tags=["books"])
DatabaseSession = Annotated[Session, Depends(get_db)]
BookViewer = Annotated[User, Depends(require_book_access)]
BookAdmin = Annotated[User, Depends(require_book_management)]


@router.get("/search", response_model=list[BookRead])
def search_book_catalog(
    _: BookViewer,
    db: DatabaseSession,
    title: str | None = Query(default=None, min_length=1, max_length=500),
    author: str | None = Query(default=None, min_length=1, max_length=255),
    department: str | None = Query(default=None, min_length=1, max_length=255),
    semester: str | None = Query(default=None, min_length=1, max_length=50),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[BookRead]:
    books = search_books(
        db,
        title=title,
        author=author,
        department=department,
        semester=semester,
        limit=limit,
        offset=offset,
    )
    return [BookRead.model_validate(book) for book in books]


@router.get("", response_model=list[BookRead])
def get_books(
    _: BookViewer,
    db: DatabaseSession,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[BookRead]:
    books = list_books(db, limit=limit, offset=offset)
    return [BookRead.model_validate(book) for book in books]


@router.post(
    "",
    response_model=BookRead,
    status_code=status.HTTP_201_CREATED,
)
def add_book(payload: BookCreate, _: BookAdmin, db: DatabaseSession) -> BookRead:
    try:
        book = create_book(db, payload)
    except DuplicateISBNError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A book with this ISBN already exists.",
        ) from None
    return BookRead.model_validate(book)


@router.put("/{book_id}", response_model=BookRead)
def edit_book(
    book_id: UUID,
    payload: BookCreate,
    _: BookAdmin,
    db: DatabaseSession,
) -> BookRead:
    try:
        book = update_book(db, book_id, payload)
    except BookNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Book not found.",
        ) from None
    except DuplicateISBNError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A book with this ISBN already exists.",
        ) from None
    return BookRead.model_validate(book)


@router.delete("/{book_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_book(book_id: UUID, _: BookAdmin, db: DatabaseSession) -> Response:
    try:
        delete_book(db, book_id)
    except BookNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Book not found.",
        ) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)
