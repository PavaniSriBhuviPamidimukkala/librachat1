import unicodedata
from dataclasses import dataclass
from typing import Mapping

import pymupdf

MAX_PDF_PAGES = 1000
MAX_EXTRACTED_TEXT_CHARS = 400_000


@dataclass(frozen=True)
class PreparedDocument:
    document_id: str
    title: str
    text: str
    metadata: Mapping[str, str]


class PDFProcessingError(ValueError):
    pass


class PDFSizeLimitError(PDFProcessingError):
    pass


def extract_pdf_text(pdf_data: bytes) -> str:
    if not pdf_data:
        raise PDFProcessingError("PDF content must not be empty.")
    if b"%PDF-" not in pdf_data[:1024]:
        raise PDFProcessingError("Uploaded file is not a valid PDF.")

    try:
        with pymupdf.open(stream=pdf_data, filetype="pdf") as document:
            if document.needs_pass:
                raise PDFProcessingError("Password-protected PDFs are not supported.")
            if document.page_count > MAX_PDF_PAGES:
                raise PDFSizeLimitError("PDF exceeds the page limit.")

            page_text = []
            text_size = 0
            for page in document:
                text = page.get_text("text")
                text_size += len(text)
                if text_size > MAX_EXTRACTED_TEXT_CHARS:
                    raise PDFSizeLimitError("Extracted text exceeds the size limit.")
                page_text.append(text)
    except (pymupdf.FileDataError, pymupdf.EmptyFileError, RuntimeError) as exc:
        raise PDFProcessingError("Unable to extract text from this PDF.") from exc

    return "\n\n".join(page_text)


def clean_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text)
    normalized = "".join(
        character
        for character in normalized
        if character in "\n\t"
        or not unicodedata.category(character).startswith("C")
    )
    paragraphs = [" ".join(line.split()) for line in normalized.splitlines()]
    return "\n\n".join(paragraph for paragraph in paragraphs if paragraph)


def prepare_document(
    document_id: str,
    title: str,
    text: str,
    metadata: Mapping[str, str] | None = None,
) -> PreparedDocument:
    cleaned_text = clean_text(text)
    if not document_id.strip():
        raise ValueError("document_id must not be empty.")
    if not title.strip():
        raise ValueError("title must not be empty.")
    if not cleaned_text:
        raise ValueError("Document text must not be empty.")

    return PreparedDocument(
        document_id=document_id.strip(),
        title=title.strip(),
        text=cleaned_text,
        metadata=dict(metadata or {}),
    )
