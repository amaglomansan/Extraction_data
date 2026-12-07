"""Rapports d'indicateurs, analyses simples et exports du dataset."""

from __future__ import annotations

import csv
import io
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models as m
from ..config import settings
from ..db import get_db
from ..journal import journaliser
from ..services import dataset, rapports

router = APIRouter(prefix="/api")


def _csv(lignes: list[list], nom: str) -> StreamingResponse:
    tampon = io.StringIO()
    w = csv.writer(tampon, delimiter=";")
    w.writerows(lignes)
    donnees = "﻿" + tampon.getvalue()  # BOM : Excel lit correctement les accents
    return StreamingResponse(
        iter([donnees]), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{nom}"'}
    )


# ---------------------------------------------------------------- rapports


@router.get("/rapports")
def lister_rapports():
    return rapports.lister()


@router.get("/rapports/{code}")
def rapport(code: str, centre_id: int | None = None, debut: date | None = None, fin: date | None = None,
            db: Session = Depends(get_db)):
    if code not in rapports.RAPPORTS:
        raise HTTPException(404, "Rapport inconnu")
    return rapports.calculer(db, code, centre_id, debut, fin)


@router.get("/rapports/{code}/csv")
def rapport_csv(code: str, centre_id: int | None = None, debut: date | None = None, fin: date | None = None,
                db: Session = Depends(get_db)):
    if code not in rapports.RAPPORTS:
        raise HTTPException(404, "Rapport inconnu")
    r = rapports.calculer(db, code, centre_id, debut, fin)
    lignes = [[r["titre"]], ["Indicateurs", *r["colonnes"]]]
    for l in r["lignes"]:
        lignes.append([l["section"]] if "section" in l else [l["libelle"], *l["valeurs"], l["total"]])
    for a in r["avertissements"]:
        lignes.append([f"Attention : {a}"])
    return _csv(lignes, f"rapport_{code}.csv")


# ---------------------------------------------------------------- analyses simples (tout formulaire)


def _portee(db: Session, modele: str, centre_id: int | None, debut: date | None, fin: date | None):
    mo = db.scalar(select(m.ModeleRegistre).where(m.ModeleRegistre.code == modele))
    if mo is None:
        raise HTTPException(404, "Formulaire inconnu")
    C = m.Consultation
    conds = [C.modele_id == mo.id]
    if centre_id:
        conds.append(C.centre_id == centre_id)
    if debut:
        conds.append(C.date_consultation >= debut)
    if fin:
        conds.append(C.date_consultation <= fin)
    return mo, conds


@router.get("/analyses/compter")
def compter(modele: str, colonne: str, centre_id: int | None = None, debut: date | None = None, fin: date | None = None,
            db: Session = Depends(get_db)):
    mo, conds = _portee(db, modele, centre_id, debut, fin)
    if colonne not in {c["code"] for c in mo.definition["colonnes"]}:
        raise HTTPException(400, "Colonne inconnue")
    valeur = func.coalesce(func.nullif(m.Consultation.donnees[colonne].astext, ""), "(vide)")
    lignes = db.execute(
        select(valeur.label("valeur"), func.count().label("nombre")).where(*conds).group_by(valeur).order_by(func.count().desc())
    ).all()
    total = sum(n for _, n in lignes)
    return {"colonne": colonne, "total": total, "valeurs": [{"valeur": v, "nombre": n} for v, n in lignes]}


@router.get("/analyses/lignes")
def lignes_validees(modele: str, centre_id: int | None = None, debut: date | None = None, fin: date | None = None,
                    limit: int = 200, offset: int = 0, db: Session = Depends(get_db)):
    mo, conds = _portee(db, modele, centre_id, debut, fin)
    total = db.scalar(select(func.count()).select_from(m.Consultation).where(*conds))
    rows = db.scalars(
        select(m.Consultation).where(*conds).order_by(m.Consultation.date_consultation.nulls_last(), m.Consultation.id)
        .limit(min(limit, 2000)).offset(offset)
    )
    return {
        "total": total,
        "colonnes": [{"code": c["code"], "libelle": c["libelle"]} for c in mo.definition["colonnes"]],
        "lignes": [{"id": c.id, "valeurs": c.donnees} for c in rows],
    }


@router.get("/analyses/lignes.csv")
def lignes_csv(modele: str, centre_id: int | None = None, debut: date | None = None, fin: date | None = None,
               db: Session = Depends(get_db)):
    mo, conds = _portee(db, modele, centre_id, debut, fin)
    cols = mo.definition["colonnes"]
    lignes = [[c["libelle"] for c in cols]]
    for c in db.scalars(select(m.Consultation).where(*conds).order_by(m.Consultation.id)):
        lignes.append([c.donnees.get(col["code"], "") for col in cols])
    return _csv(lignes, f"lignes_{modele}.csv")


# ---------------------------------------------------------------- exports du dataset


def e_json(e: m.ExportDataset) -> dict:
    return {
        "id": e.id, "version": e.version, "fichier": Path(e.chemin).name, "nb_lignes": e.nb_lignes,
        "nb_images": e.nb_images, "nb_exclues": e.nb_exclues, "declenchement": e.declenchement, "cree_le": e.cree_le,
    }


@router.get("/exports")
def lister_exports(db: Session = Depends(get_db)):
    return {
        "seuil": settings.seuil_export,
        "nouvelles_lignes": dataset.nouvelles_lignes_depuis_dernier_export(db),
        "dossier": str(settings.dossier_exports.resolve()),
        "pages_exclues": dataset.pages_exclues(db),
        "exports": [e_json(e) for e in db.scalars(select(m.ExportDataset).order_by(m.ExportDataset.version.desc()))],
    }


@router.post("/exports")
def exporter_maintenant(db: Session = Depends(get_db)):
    e = dataset.exporter(db, declenchement="manuel")
    if e is None:
        raise HTTPException(400, "Aucune ligne validée à exporter")
    journaliser(db, "export_dataset", f"v{e.version}")
    db.commit()
    return e_json(e)


@router.get("/exports/{export_id}/telecharger")
def telecharger(export_id: int, db: Session = Depends(get_db)):
    e = db.get(m.ExportDataset, export_id)
    if e is None or not Path(e.chemin).exists():
        raise HTTPException(404, "Export introuvable")
    return FileResponse(e.chemin, media_type="application/zip", filename=Path(e.chemin).name)
