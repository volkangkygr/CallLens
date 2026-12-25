import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.auth import router as auth_router
from api.calls import router as calls_router
from api.health import router as health_router
from api.performance import router as performance_router
from api.public_csat import router as public_csat_router
from api.questions import router as questions_router
from api.representatives import router as representatives_router
from core.access_log import install_quiet_polling_access_log
from core.config import ensure_audio_dir, settings
from core.firebase import init_firebase_for_startup
from workers.loop import run_worker

logger = logging.getLogger("uvicorn.error")

install_quiet_polling_access_log()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info("stage=startup event=ready")
    ensure_audio_dir()
    init_firebase_for_startup()
    stop = asyncio.Event()
    worker: asyncio.Task | None = None
    if settings.worker_enabled:
        worker = asyncio.create_task(run_worker(stop))
    else:
        logger.info("stage=startup event=worker_disabled")
    try:
        yield
    finally:
        stop.set()
        if worker is not None:
            worker.cancel()
            try:
                await worker
            except asyncio.CancelledError:
                pass


app = FastAPI(title="CallLens", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-Csat-Token"],
)
app.include_router(health_router)
app.include_router(public_csat_router)
app.include_router(auth_router)
app.include_router(questions_router)
app.include_router(performance_router)
app.include_router(representatives_router)
app.include_router(calls_router)
