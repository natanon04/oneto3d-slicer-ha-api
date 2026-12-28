from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from slicer_service.api.errors import ApiError, api_error_response, error_body
from slicer_service.api.routes.admin_keys import router as keys_router
from slicer_service.api.routes.conversions import router as conversions_router
from slicer_service.api.routes.health import router as health_router
from slicer_service.api.routes.jobs import router as jobs_router
from slicer_service.api.routes.load import router as load_router
from slicer_service.api.routes.profiles import router as profiles_router
from slicer_service.bootstrap import startup_data
from slicer_service.config import get_settings
from slicer_service.db.session import get_session_factory
from slicer_service.runtime import enqueue_factory
from slicer_service.workers.reconcile import start_reconciler


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    db = get_session_factory()()
    try:
        startup_data(db, settings)
    finally:
        db.close()
    if settings.storage_backend != "memory":
        start_reconciler(settings, enqueue_factory(settings))
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    docs_url = "/docs" if settings.slicer_enable_docs else None
    app = FastAPI(
        title="Oneto3D Slicer API",
        lifespan=lifespan,
        docs_url=docs_url,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.slicer_enable_docs else None,
    )
    app.include_router(health_router)
    app.include_router(jobs_router)
    app.include_router(conversions_router)
    app.include_router(load_router)
    app.include_router(profiles_router)
    app.include_router(keys_router)

    @app.exception_handler(ApiError)
    async def _api_error(_request: Request, exc: ApiError) -> JSONResponse:
        return api_error_response(exc)

    @app.exception_handler(RequestValidationError)
    async def _validation(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content=error_body("INVALID_PARAMETER", "invalid request", {"errors": exc.errors()}),
        )

    return app


app = create_app()
