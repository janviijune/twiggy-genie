from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

app = FastAPI(title="Twiggy Genie")
frontend = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    index = frontend / "index.html"
    if not index.is_file():
        raise HTTPException(status_code=503, detail="Build the frontend first.")
    return FileResponse(index, headers={"Cache-Control": "no-cache"})


app.mount("/assets", StaticFiles(directory=frontend / "assets", check_dir=False))
