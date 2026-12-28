"""DemandIQ API, for this computer only.

Run: python -m uvicorn api.main:app
Then open http://127.0.0.1:8000/docs

There are no accounts yet, so it must not be reachable from other computers. Requests are
accepted only when they are addressed to this computer and, if a web page sends them, only from
the DemandIQ website running here. Otherwise any site open in the browser could add data.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from api.routes import datasets
from src.preprocessing.cleaning import DataValidationError
from src.workspace.errors import ChoiceNeeded
from src.workspace.reader import MAX_BYTES
from src.workspace.store import WORKSPACE, Store

WEBSITE = ["http://localhost:3000", "http://127.0.0.1:3000"]
OWN_DOCS = ["http://localhost:8000", "http://127.0.0.1:8000"]
FORM_ALLOWANCE = 1_000_000  # the other form fields around the file


def create_app(root: Path = WORKSPACE) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.store = Store(root)
        yield
        app.state.store.close()

    app = FastAPI(title="DemandIQ API", version="1", lifespan=lifespan)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        origin = request.headers.get("origin")
        if origin and origin not in WEBSITE + OWN_DOCS:
            return JSONResponse({"detail": "This website may not use the API"}, 403)
        length = request.headers.get("content-length", "")
        if length.isdigit() and int(length) > MAX_BYTES + FORM_ALLOWANCE:
            return JSONResponse(
                {"detail": f"The file is larger than {MAX_BYTES // 1_000_000} MB"}, 413
            )
        return await call_next(request)

    app.add_middleware(CORSMiddleware, allow_origins=WEBSITE, allow_methods=["GET", "POST"])
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.exception_handler(ChoiceNeeded)
    async def choice_needed(_request: Request, error: ChoiceNeeded) -> JSONResponse:
        return JSONResponse(
            {"detail": str(error), "option": error.option, "choices": error.choices}, 422
        )

    @app.exception_handler(DataValidationError)
    async def invalid_data(_request: Request, error: DataValidationError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 422)

    api = APIRouter(prefix="/api/v1")

    @api.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    api.include_router(datasets.router)
    app.include_router(api)
    return app


app = create_app()
