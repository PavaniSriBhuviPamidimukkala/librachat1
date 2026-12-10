from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import CORS_ORIGINS
from app.database.database import initialize_local_database
from app.routes.auth import router as auth_router
from app.routes.books import router as books_router
from app.routes.chatbot import router as chatbot_router
from app.routes.health import router as health_router
from app.routes.resources import router as resources_router
from app.services.gemini_service import close_gemini_client


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_local_database()
    try:
        yield
    finally:
        await close_gemini_client()


app = FastAPI(title="LibraChat Backend", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(CORS_ORIGINS),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(health_router)
app.include_router(auth_router)
app.include_router(chatbot_router)
app.include_router(books_router)
app.include_router(resources_router)


@app.get("/")
async def root() -> dict[str, str]:
    return {"message": "LibraChat Backend Running"}
