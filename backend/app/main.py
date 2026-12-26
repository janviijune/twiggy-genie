import mimetypes
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.routing import Route

from backend.app.auth import router as auth_router
from backend.app.catalog import initialize_database
from backend.app.commerce import router as commerce_router
from backend.app.database import start_pool, stop_pool
from backend.app.genie import router as genie_router
from backend.app.mcp_server import MCP_PATH, mcp, mcp_http


@asynccontextmanager
async def lifespan(app: FastAPI):
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        await run_in_threadpool(initialize_database, database_url)
        await run_in_threadpool(start_pool, database_url)
    try:
        async with mcp.session_manager.run():
            yield
    finally:
        await run_in_threadpool(stop_pool)


app = FastAPI(title="Twiggy Genie", lifespan=lifespan)
app.include_router(auth_router)
app.include_router(commerce_router)
app.include_router(genie_router)
app.router.routes.append(Route(MCP_PATH, endpoint=mcp_http))
frontend = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@app.exception_handler(RequestValidationError)
async def validation_error(request, exception: RequestValidationError) -> JSONResponse:
    details = [
        {"loc": error["loc"], "msg": error["msg"], "type": error["type"]}
        for error in exception.errors()
    ]
    return JSONResponse({"detail": details}, status_code=422)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    index = frontend / "index.html"
    if not index.is_file():
        raise HTTPException(status_code=503, detail="Build the frontend first.")
    return FileResponse(index, headers={"Cache-Control": "no-cache"})


mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("font/woff2", ".woff2")
app.mount("/assets", StaticFiles(directory=frontend / "assets", check_dir=False))
