"""FastAPI application factory for local and isolated integration databases."""

import asyncio
import json
import logging
import os
import threading
from contextlib import asynccontextmanager
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg import IntegrityError, OperationalError
from psycopg_pool import PoolTimeout
from starlette.middleware.trustedhost import TrustedHostMiddleware

from service import auth, local_models, policy_ingestion, worker
from service.api import cases, integrations, policy_documents, policy_sources
from service.db import DATABASE, new_pool
from service.privacy import diagnostic_fields

log = logging.getLogger("uvicorn.error")


def create_app(database=DATABASE, start_worker=True):
    @asynccontextmanager
    async def lifespan(app):
        with new_pool(database) as pool:
            app.state.pool = pool
            stop = threading.Event()
            app.state.worker = None
            app.state.policy_worker = None
            if start_worker:
                if local_models.enabled():
                    # Complete cold model loads before readiness and the first review.
                    await asyncio.to_thread(local_models.warmup)
                runner = threading.Thread(target=worker.run, args=(pool, stop), daemon=True)
                app.state.worker = runner
                runner.start()
                app.state.policy_worker = threading.Thread(
                    target=policy_ingestion.run, args=(pool, stop), daemon=True
                )
                app.state.policy_worker.start()
                if integrations.stripe_routes():
                    threading.Thread(
                        target=integrations.reconcile_periodically, args=(pool, stop), daemon=True
                    ).start()
            try:
                yield
            finally:
                stop.set()
                if start_worker:
                    runner.join(timeout=6)
                    app.state.policy_worker.join(timeout=6)

    app = FastAPI(title="RefundTrace · local workspace", version="0.2.0", lifespan=lifespan)
    origin = os.getenv("REFUNDTRACE_ORIGIN")
    hosts = (
        ["localhost", "127.0.0.1", "api"] if origin else ["localhost", "127.0.0.1", "testserver"]
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)
    origins = (
        {origin}
        if origin
        else {
            "http://127.0.0.1:3100",
            "http://127.0.0.1:8100",
            "http://localhost:3100",
            "http://localhost:8100",
        }
    )

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        request.state.request_id = uuid4().hex
        started = perf_counter()
        error = None
        try:
            if request.method not in ("HEAD", "GET") and request.headers.get(
                "origin"
            ) not in origins | {None}:
                res = JSONResponse({"detail": "Origin denied"}, 403)
            else:
                res = await call_next(request)
        except Exception as exc:  # noqa: BLE001 - log only the exception class at the API boundary
            error = type(exc).__name__
            res = JSONResponse({"detail": "Internal service error"}, 500)
        elapsed = round((perf_counter() - started) * 1000, 2)
        log.log(
            logging.ERROR if res.status_code >= 500 else logging.INFO,
            json.dumps(
                diagnostic_fields(
                    request.state.request_id,
                    request.method,
                    getattr(request.scope.get("route"), "path", "unmatched"),
                    res.status_code,
                    elapsed,
                    error,
                )
            ),
        )
        res.headers["Server-Timing"] = f"api;dur={elapsed}"
        res.headers["X-Content-Type-Options"] = "nosniff"
        res.headers["X-Request-ID"] = request.state.request_id
        # Proxy compression buffers small SSE frames until the gzip block fills.
        stream = res.headers.get("content-type", "").startswith("text/event-stream")
        res.headers["Cache-Control"] = "no-store, no-transform" if stream else "no-store"
        return res

    @app.exception_handler(IntegrityError)
    async def conflict(request, exc):
        return JSONResponse({"detail": "Duplicate or inconsistent record"}, 409)

    @app.exception_handler(RequestValidationError)
    async def validation(request, exc):
        return JSONResponse(
            {"detail": "Invalid request", "fields": [e["loc"] for e in exc.errors()]}, 422
        )

    @app.exception_handler(OperationalError)
    @app.exception_handler(PoolTimeout)
    async def offline(request, exc):
        return JSONResponse({"detail": "Database unavailable"}, 503)

    @app.get("/readyz")
    def ready():
        if app.state.worker and not app.state.worker.is_alive():
            return JSONResponse({"detail": "Worker unavailable"}, 503)
        if app.state.policy_worker and not app.state.policy_worker.is_alive():
            return JSONResponse({"detail": "Policy worker unavailable"}, 503)
        with app.state.pool.connection() as conn:
            conn.execute("SELECT 1 FROM investigation LIMIT 1")
        return {"database": "available", "mode": "isolated" if origin else "local"}

    from service.api import administration

    app.include_router(administration.router)
    app.include_router(policy_documents.router)
    app.include_router(policy_sources.router)
    app.include_router(auth.router)
    app.include_router(cases.router)
    app.include_router(integrations.router)
    return app
