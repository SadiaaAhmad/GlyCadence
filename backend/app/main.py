import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from app.api.analytics import router as analytics_router
from app.api.auth import router as auth_router
from app.api.care_tools import router as care_tools_router
from app.api.chat import router as chat_router
from app.api.glucose_data import router as glucose_data_router
from app.api.meals_catalog import router as meals_catalog_router
from app.api.rag_voice import router as rag_voice_router
from app.api.health import router as health_router
from app.api.investigations import router as investigations_router
from app.api.patients import router as patients_router
from app.api.tracking import router as tracking_router
from app.core.config import get_settings
from app.core.logging import configure_logging

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info("Starting %s v%s (%s)", settings.app_name, settings.app_version, settings.app_env)
    try:
        from sqlalchemy.orm import Session
        import app.models  # noqa: F401
        from app.core.database import Base, get_engine
        from app.rag.vector_store import ensure_global_knowledge_indexed
        from app.services.synthetic_seed import ensure_v2_demo_environment

        engine = get_engine()
        if engine is not None:
            Base.metadata.create_all(bind=engine)
            with Session(bind=engine) as db:
                ensure_v2_demo_environment(db)
                ensure_global_knowledge_indexed(db)
    except Exception as exc:
        logger.warning("Startup DB bootstrap skipped: %s", exc)
    yield
    logger.info("Shutting down %s", settings.app_name)


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="GlyCadence: Longitudinal Diabetes & Wellbeing Intelligence API",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled server exception: %s", exc.__class__.__name__)
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "internal_server_error",
                "message": "An unexpected internal error occurred.",
            }
        },
    )


app.include_router(health_router, prefix="/api/v1")

_STATIC_IMAGES_DIR = Path(__file__).resolve().parent / "static" / "images"
_FRONTEND_IMAGES_DIR = Path(__file__).resolve().parents[2] / "frontend" / "public" / "images"
_IMAGES_DIR = _STATIC_IMAGES_DIR if _STATIC_IMAGES_DIR.exists() else _FRONTEND_IMAGES_DIR
if _IMAGES_DIR.exists():
    app.mount("/images", StaticFiles(directory=str(_IMAGES_DIR)), name="images")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(patients_router, prefix="/api/v1")
app.include_router(tracking_router, prefix="/api/v1")
app.include_router(analytics_router, prefix="/api/v1")
app.include_router(glucose_data_router, prefix="/api/v1")
app.include_router(meals_catalog_router, prefix="/api/v1")
app.include_router(rag_voice_router, prefix="/api/v1")
app.include_router(chat_router, prefix="/api/v1")
app.include_router(care_tools_router, prefix="/api/v1")
app.include_router(investigations_router, prefix="/api/v1")
