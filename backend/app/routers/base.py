"""État du système, centres et formulaires connus."""

import httpx
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from ..config import settings
from ..db import get_db

router = APIRouter(prefix="/api")


@router.get("/sante")
def sante():
    """Permet au web et au mobile de savoir si le PC et Gemma sont prêts."""
    ollama_ok, modele_present = False, False
    try:
        r = httpx.get(f"{settings.ollama_url.rstrip('/')}/api/tags", timeout=2)
        ollama_ok = r.status_code == 200
        noms = [x.get("name", "") for x in r.json().get("models", [])] if ollama_ok else []
        modele_present = any(n == settings.gemma_model or n.startswith(settings.gemma_model + ":") for n in noms)
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True, "ollama": ollama_ok, "modele": settings.gemma_model, "modele_present": modele_present}


@router.get("/centres")
def lister_centres(db: Session = Depends(get_db)):
    """Centres déjà saisis (suggestions à l'envoi et filtres des rapports)."""
    return [{"id": c.id, "nom": c.nom} for c in db.scalars(select(m.Centre).order_by(m.Centre.nom))]


@router.get("/modeles")
def lister_modeles(db: Session = Depends(get_db)):
    return [
        {"id": mo.id, "code": mo.code, "nom": mo.nom, "colonnes": mo.definition["colonnes"]}
        for mo in db.scalars(select(m.ModeleRegistre).order_by(m.ModeleRegistre.nom))
    ]
