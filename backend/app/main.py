import json
import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from sqlalchemy import text

from app.config import settings
from app.db import SessionLocal
from app.routes.identity import router as auth_router
from app.routes.platform import router as platform_router
from app.routes.trading import router as api_router
from app.services.trading import seed

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("atlas.api")
REQUESTS = Counter("atlas_http_requests_total", "HTTP requests", ["method", "route", "status"])
LATENCY = Histogram("atlas_http_duration_seconds", "Request latency", ["route"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    with SessionLocal() as db:
        seed(db)
    yield


app = FastAPI(
    title="Atlas Trading reconstructed foundation",
    version="0.1.1",
    lifespan=lifespan,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings().web_origin],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
)
app.include_router(auth_router, prefix="/api")
app.include_router(api_router, prefix="/api")
app.include_router(platform_router, prefix="/api")


@app.middleware("http")
async def boundary(request: Request, call_next):
    correlation = str(uuid.uuid4())
    start = time.monotonic()
    origin = request.headers.get("origin")
    if (
        request.method not in {"GET", "HEAD", "OPTIONS"}
        and origin
        and origin != settings().web_origin
    ):
        return JSONResponse({"detail": "Origin not allowed"}, status_code=403)
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("request_failed correlation_id=%s", correlation)
        response = JSONResponse(
            {"detail": "Internal error", "correlation_id": correlation}, status_code=500
        )
    route = getattr(request.scope.get("route"), "path", "unmatched")
    REQUESTS.labels(request.method, route, str(response.status_code)).inc()
    LATENCY.labels(route).observe(time.monotonic() - start)
    logger.info(
        json.dumps(
            {
                "event": "http",
                "method": request.method,
                "route": route,
                "status": response.status_code,
                "correlation_id": correlation,
            }
        )
    )
    response.headers.update(
        {
            "X-Request-ID": correlation,
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
        }
    )
    return response


@app.get("/api/health")
def health():
    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "environment": settings().environment,
        "live_enabled": settings().live_trading_enabled,
    }


@app.get("/metrics", include_in_schema=False)
def metrics():
    return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})
