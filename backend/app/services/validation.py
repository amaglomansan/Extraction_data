"""Corrections et validation d'une page par l'agent."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import models as m
from . import consultations, dataset
from .normalisation import controler_cellule
from .pipeline import definition

DRAPEAUX_CONSERVES = {"idem", "divergence", "idem_sans_valeur", "converti_depuis_mois"}


def enregistrer_corrections(db: Session, page: m.Page, corrections: list[dict]) -> None:
    """corrections : [{id, valeurs: {code: valeur}}]"""
    mdef = definition(page.lot.modele)
    colonnes = {c["code"]: c for c in mdef["colonnes"]}
    par_id = {l.id: l for l in page.lignes}
    for corr in corrections:
        ligne = par_id.get(corr["id"])
        if ligne is None:
            continue
        nouvelles = dict(ligne.valeurs)
        drapeaux = {k: list(v) for k, v in (ligne.drapeaux or {}).items()}
        for code, valeur in (corr.get("valeurs") or {}).items():
            if code not in colonnes:
                continue
            valeur = "" if valeur is None else str(valeur).strip()
            change = valeur != nouvelles.get(code, "")
            r = controler_cellule(colonnes[code], valeur)
            nouvelles[code] = r.valeur
            garde = [] if change else [f for f in drapeaux.get(code, []) if f in DRAPEAUX_CONSERVES]
            fl = garde + [f for f in r.drapeaux if f not in garde]
            if change:
                fl.append("corrige")
            if fl:
                drapeaux[code] = fl
            else:
                drapeaux.pop(code, None)
        ligne.valeurs = nouvelles
        ligne.drapeaux = drapeaux


def ajouter_ligne(db: Session, page: m.Page) -> m.Ligne:
    ordre = max((l.ordre for l in page.lignes), default=0) + 1
    segment_id = page.segments[-1].id if page.segments else None
    mdef = definition(page.lot.modele)
    ligne = m.Ligne(
        page_id=page.id,
        segment_id=segment_id,
        ordre=ordre,
        valeurs={c["code"]: "" for c in mdef["colonnes"]},
        valeurs_gemma={},
        drapeaux={},
        autres={},
    )
    db.add(ligne)
    db.flush()
    return ligne


def valider(db: Session, page: m.Page) -> int:
    mdef = definition(page.lot.modele)
    ids = [l.id for l in page.lignes]
    if ids:
        db.execute(delete(m.Consultation).where(m.Consultation.ligne_id.in_(ids)))
    for ligne in page.lignes:
        db.add(consultations.construire(ligne, page.lot, mdef))
    n = dataset.enregistrer_exemples(db, page, mdef)
    page.statut = m.VALIDEE
    page.validee_le = datetime.now(timezone.utc)
    return n


def devalider_si_besoin(db: Session, page: m.Page) -> None:
    """Si une page validée est réouverte, ses consultations sortent des rapports."""
    ids = [l.id for l in page.lignes]
    if ids:
        db.execute(delete(m.Consultation).where(m.Consultation.ligne_id.in_(ids)))
        db.execute(delete(m.ExempleEntrainement).where(m.ExempleEntrainement.ligne_id.in_(ids)))


def pages_en_attente_meme_formulaire(db: Session, assoc: m.Association) -> list[m.Page]:
    """Pages en attente d'association dont l'en-tête ressemble à celui qui vient d'être validé."""
    from .pipeline import SEUIL_SIMILARITE, similarite

    resultat = []
    for p in db.scalars(select(m.Page).where(m.Page.statut == m.ASSOCIATION_A_VALIDER)):
        if p.association_id == assoc.id:
            resultat.append(p)
            continue
        autre = db.get(m.Association, p.association_id) if p.association_id else None
        if autre and not autre.validee and autre.modele_id == assoc.modele_id and similarite(autre.signature, assoc.signature) >= SEUIL_SIMILARITE:
            resultat.append(p)
    return resultat
