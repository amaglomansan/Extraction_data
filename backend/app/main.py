"""Point d'entrée de l'API.

Lancer : uvicorn app.main:app --host 0.0.0.0 --port 8000
"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import worker
from .config import settings
from .db import SessionLocal, init_db
from .routers import analyses, base, registres
from .seed import initialiser

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")

DOSSIER_WEB = Path(__file__).resolve().parents[2] / "web" / "dist"


@asynccontextmanager
async def cycle_de_vie(app: FastAPI):
    for d in (settings.dossier_images, settings.dossier_dataset, settings.dossier_exports):
        d.mkdir(parents=True, exist_ok=True)
    init_db()
    with SessionLocal() as db:
        initialiser(db)
    if settings.worker_integre:
        worker.demarrer_en_arriere_plan()
    yield
    worker.arreter()


app = FastAPI(title="Registres de santé — extraction Gemma", lifespan=cycle_de_vie)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

app.include_router(base.router)
app.include_router(registres.router)
app.include_router(analyses.router)


# ---- Application web (build React) servie par FastAPI : http://<ip-du-pc>:8000
if DOSSIER_WEB.exists():
    app.mount("/assets", StaticFiles(directory=DOSSIER_WEB / "assets"), name="assets")

    @app.get("/{chemin:path}", include_in_schema=False)
    def application_web(chemin: str):
        if chemin.startswith("api/"):
            return JSONResponse({"detail": "Introuvable"}, status_code=404)
        fichier = (DOSSIER_WEB / chemin).resolve()
        if chemin and fichier.is_file() and DOSSIER_WEB in fichier.parents:
            return FileResponse(fichier)
        return FileResponse(DOSSIER_WEB / "index.html")
