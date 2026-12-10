import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.authentication.dependencies import get_current_user
from app.database.database import get_db
from app.embeddings.embedding_service import EmbeddingServiceError
from app.models.chat_history import ChatHistory
from app.models.user import User
from app.rag.retrieval import retrieve_context
from app.schemas.chat import (
    ChatHistoryRead,
    ChatRequest,
    ChatResponse,
    ChatSource,
)
from app.services.gemini_service import (
    GeminiConfigurationError,
    GeminiServiceError,
    generate_answer,
)

router = APIRouter(prefix="/chatbot", tags=["chatbot"])
logger = logging.getLogger(__name__)
_NO_CONTEXT_ANSWER = (
    "I couldn't find relevant information in the uploaded library resources. "
    "I can only answer from available library materials."
)


@router.get("/history", response_model=list[ChatHistoryRead])
def get_chat_history(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[ChatHistoryRead]:
    statement = (
        select(ChatHistory)
        .where(ChatHistory.user_id == current_user.id)
        .order_by(ChatHistory.created_at.desc(), ChatHistory.id)
        .limit(limit)
        .offset(offset)
    )
    history = list(db.scalars(statement))
    return [ChatHistoryRead.model_validate(item) for item in history]


@router.post("/query", response_model=ChatResponse)
async def query_chatbot(
    payload: ChatRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ChatResponse:
    try:
        filters = {
            key: value
            for key, value in (
                ("department", payload.department),
                ("semester", payload.semester),
                ("resource_type", payload.resource_type),
            )
            if value is not None
        }
        retrieved_chunks = await retrieve_context(
            payload.question,
            db=db,
            filters=filters,
        )
        sources = [
            ChatSource(
                title=chunk.metadata.get("title", "Library resource"),
                type=chunk.metadata.get("type", "resource"),
                chunk=chunk.text,
            )
            for chunk in retrieved_chunks
        ]
        if retrieved_chunks:
            answer = await generate_answer(
                payload.question,
                context=[
                    "\n".join(
                        (
                            f"Title: {chunk.metadata.get('title', 'Library resource')}",
                            f"Department: {chunk.metadata.get('department', 'Not specified')}",
                            f"Semester: {chunk.metadata.get('semester', 'Not specified')}",
                            f"Type: {chunk.metadata.get('type', 'resource')}",
                            f"Content: {chunk.text}",
                        )
                    )
                    for chunk in retrieved_chunks
                ],
            )
            source_titles = list(dict.fromkeys(source.title for source in sources))
            missing_citations = [
                f"[Source: {title}]"
                for title in source_titles
                if f"[Source: {title}]".casefold() not in answer.casefold()
            ]
            if missing_citations:
                answer = f"{answer.rstrip()}\n\n{' '.join(missing_citations)}"
        else:
            answer = _NO_CONTEXT_ANSWER
    except GeminiConfigurationError as exc:
        logger.error("Gemini is not configured for a chatbot request.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Gemini is not configured.",
        ) from exc
    except EmbeddingServiceError as exc:
        logger.warning("Gemini query embedding failed.")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Gemini could not create a query embedding.",
        ) from exc
    except GeminiServiceError as exc:
        logger.warning("Gemini answer generation failed.")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Gemini could not process the question.",
        ) from exc
    except SQLAlchemyError as exc:
        logger.error("Library knowledge retrieval failed (%s).", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Library knowledge retrieval is unavailable.",
        ) from exc

    history = ChatHistory(
        user_id=current_user.id,
        question=payload.question,
        answer=answer,
    )
    db.add(history)
    try:
        db.commit()
    except SQLAlchemyError as exc:
        logger.error("Saving chatbot history failed (%s).", type(exc).__name__)
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The response could not be saved to chat history.",
        ) from exc

    return ChatResponse(answer=answer, sources=sources)
