"""JobHunter API + static frontend host. Deployable #1 (web).
Deployable #2 is service/poller.py; optional #3 is mcp_server/server.py."""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from app.config import settings
from app.auth import router as auth_router
from app.routers.profile import router as profile_router
from app.routers.companies import router as companies_router
from app.routers.applications import router as applications_router
from app.routers.jobs import router as jobs_router

app = FastAPI(title="JobHunter", version="0.1.0")
app.add_middleware(SessionMiddleware, secret_key=settings.SECRET_KEY, same_site="lax")

for r in (auth_router, profile_router, companies_router, applications_router, jobs_router):
    app.include_router(r)

@app.get("/api/health")
def health():
    return {"ok": True, "dev_mode": settings.DEV_MODE,
            "gcs": bool(settings.GCS_BUCKET),
            "llm": settings.GENAI_USE_VERTEXAI}

FRONTEND = pathlib.Path(__file__).resolve().parents[2] / "frontend"
app.mount("/", StaticFiles(directory=str(FRONTEND), html=True), name="frontend")
