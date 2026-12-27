import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError

from .auth import allowed_origins, require_owner
from .commerce import BusinessError
from .db import ROOT
from .provider import provider
from .routes import calls, catalog, customers, knowledge, orders, public, quotations, workspace
from .seed import initialize

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app):
    initialize()
    async with httpx.AsyncClient(trust_env=False, limits=httpx.Limits(keepalive_expiry=60)) as client:
        app.state.http_client = provider.client = client
        try:
            yield
        finally:
            app.state.http_client = provider.client = None


app = FastAPI(title="BizVoice AI", version="2.0.0", openapi_url=None, lifespan=lifespan,
              dependencies=[Depends(require_owner)])
app.add_middleware(
    CORSMiddleware, allow_origins=allowed_origins(),
    allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Content-Type"],
)


@app.exception_handler(BusinessError)
async def business_error(_, exc):
    return JSONResponse({"detail": str(exc), "data": exc.details}, status_code=exc.status)


@app.exception_handler(IntegrityError)
async def conflict_error(_, exc):
    logger.info("Database constraint rejected a write: %s", type(exc.orig).__name__)
    return JSONResponse({"detail": "The record conflicts with existing data"}, status_code=409)


for module in (workspace, catalog, customers, quotations, orders, calls, knowledge, public):
    app.include_router(module.router)


# FastAPI's built-in documentation pages skip the owner check, so they are ordinary routes here
@app.get("/api/openapi.json", include_in_schema=False)
def api_schema():
    return app.openapi()


@app.get("/api/docs", include_in_schema=False)
def api_docs():
    return get_swagger_ui_html(openapi_url="/api/openapi.json", title=app.title)


dist = ROOT / "frontend" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
