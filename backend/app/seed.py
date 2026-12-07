"""Données de départ : formulaires connus."""

import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m

DOSSIER_REGISTRES = Path(__file__).parent / "registres"


def charger_modeles(db: Session) -> None:
    for fichier in sorted(DOSSIER_REGISTRES.glob("*.json")):
        d = json.loads(fichier.read_text(encoding="utf-8"))
        existant = db.scalar(select(m.ModeleRegistre).where(m.ModeleRegistre.code == d["code"]))
        if existant:
            existant.nom = d["nom"]
            existant.definition = d
        else:
            db.add(m.ModeleRegistre(code=d["code"], nom=d["nom"], definition=d))


def initialiser(db: Session) -> None:
    charger_modeles(db)
    db.commit()
