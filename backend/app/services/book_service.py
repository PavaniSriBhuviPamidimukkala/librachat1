from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.book import Book
from app.schemas.book import BookCreate


class BookNotFoundError(Exception):
    pass


class DuplicateISBNError(Exception):
    pass


def list_books(db: Session, *, limit: int, offset: int) -> list[Book]:
    statement = select(Book).order_by(Book.title, Book.id).limit(limit).offset(offset)
    return list(db.scalars(statement))


def search_books(
    db: Session,
    *,
    title: str | None,
    author: str | None,
    department: str | None,
    semester: str | None,
    limit: int,
    offset: int,
) -> list[Book]:
    statement = select(Book)
    for column, value in (
        (Book.title, title),
        (Book.author, author),
        (Book.department, department),
        (Book.semester, semester),
    ):
        if value is not None:
            statement = statement.where(column.ilike(f"%{value.strip()}%"))

    statement = statement.order_by(Book.title, Book.id).limit(limit).offset(offset)
    return list(db.scalars(statement))


def create_book(db: Session, payload: BookCreate) -> Book:
    book = Book(**payload.model_dump())
    db.add(book)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise DuplicateISBNError from exc
    db.refresh(book)
    return book


def update_book(db: Session, book_id: UUID, payload: BookCreate) -> Book:
    book = db.get(Book, book_id)
    if book is None:
        raise BookNotFoundError

    for field, value in payload.model_dump().items():
        setattr(book, field, value)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise DuplicateISBNError from exc
    db.refresh(book)
    return book


def delete_book(db: Session, book_id: UUID) -> None:
    book = db.get(Book, book_id)
    if book is None:
        raise BookNotFoundError
    db.delete(book)
    db.commit()
