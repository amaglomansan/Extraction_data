"""Traitement complet d'une page : structure (passe 1), puis données (passe 2)."""

from __future__ import annotations

import difflib
import logging
import re
import time
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from ..config import settings
from . import gemma
from . import images as img_util
from .normalisation import controler_lignes, simplifier

log = logging.getLogger("pipeline")

SEUIL_SIMILARITE = 0.85


def definition(modele: m.ModeleRegistre) -> dict:
    d = dict(modele.definition)
    d.setdefault("nom", modele.nom)
    return d


def signature(colonnes: list[dict]) -> str:
    morceaux = [re.sub(r"[^a-z0-9]", "", simplifier(c.get("entete", ""))) for c in colonnes]
    return "|".join(morceaux)


def similarite(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b).ratio()


def trouver_association(db: Session, modele_id: int, sig: str) -> m.Association | None:
    meilleure, score = None, 0.0
    for a in db.scalars(select(m.Association).where(m.Association.modele_id == modele_id, m.Association.validee.is_(True))):
        s = similarite(a.signature, sig)
        if s > score:
            meilleure, score = a, s
    return meilleure if score >= SEUIL_SIMILARITE else None


def indices_sensibles(correspondances: list[dict], modele_def: dict) -> list[int]:
    sensibles = {c["code"] for c in modele_def["colonnes"] if c.get("sensible")}
    return [c["index"] for c in correspondances if c.get("cible") in sensibles]


def chemin_segment(page: m.Page, ordre: int) -> Path:
    dossier = settings.dossier_images / f"lot_{page.lot_id}" / "segments"
    dossier.mkdir(parents=True, exist_ok=True)
    return dossier / f"page_{page.id}_seg_{ordre}.jpg"


# ---------------------------------------------------------------- passe 1


def lire_structure(db: Session, page: m.Page) -> None:
    modele = page.lot.modele
    mdef = definition(modele)
    img = img_util.ouvrir(page.image_path)
    lecture = gemma.lire_structure(img, mdef)
    page.lecture_structure = lecture
    page.bornes_colonnes = img_util.bornes_colonnes(img)
    if not any(c.get("cible") for c in lecture["colonnes"]):
        raise gemma.ErreurGemma(
            "Aucune colonne du formulaire n'a été reconnue. Vérifiez le formulaire choisi ou la qualité de la photo."
        )
    sig = signature(lecture["colonnes"])
    association = trouver_association(db, modele.id, sig)
    if association is None:
        # Plus de vérification manuelle : l'association lue par Gemma est validée d'office
        association = m.Association(
            modele_id=modele.id,
            signature=sig,
            titre_lu=lecture.get("titre", ""),
            correspondances=lecture["colonnes"],
            validee=True,
        )
        db.add(association)
        db.flush()
    page.association_id = association.id
    page.etape = m.ETAPE_DONNEES
    extraire_donnees(db, page, img)

# ---------------------------------------------------------------- passe 2


def _ligne_precedente(db: Session, page: m.Page) -> dict | None:
    precedente = db.scalars(
        select(m.Page)
        .where(m.Page.lot_id == page.lot_id, m.Page.ordre < page.ordre, m.Page.statut != m.REJETEE)
        .order_by(m.Page.ordre.desc())
        .limit(1)
    ).first()
    if precedente and precedente.lignes:
        return precedente.lignes[-1].valeurs
    return None


def _divergences(premiere: list[dict], seconde: list[dict], codes: list[str]) -> dict[int, set[str]]:
    resultat: dict[int, set[str]] = {}
    if len(premiere) != len(seconde):
        return resultat
    for i, (a, b) in enumerate(zip(premiere, seconde)):
        for code in codes:
            if simplifier(a.get(code)) != simplifier(b.get(code)):
                resultat.setdefault(i, set()).add(code)
    return resultat


def extraire_donnees(db: Session, page: m.Page, img=None) -> None:
    modele = page.lot.modele
    mdef = definition(modele)
    assoc = db.get(m.Association, page.association_id)
    correspondances = assoc.correspondances
    codes_mappes = [c["cible"] for c in correspondances if c.get("cible")]
    colonnes = mdef["colonnes"]

    if img is None:
        img = img_util.ouvrir(page.image_path)

    # Nettoyage d'une extraction précédente
    for l in list(page.lignes):
        db.delete(l)
    for s in list(page.segments):
        db.delete(s)
    db.flush()

    bandes = img_util.decouper(img, settings.lignes_par_segment)
    brutes: list[tuple[m.Segment, dict, set[str]]] = []
    for k, bande in enumerate(bandes, start=1):
        chemin = chemin_segment(page, k)
        bande.image.save(chemin, format="JPEG", quality=90)
        seg = m.Segment(page_id=page.id, ordre=k, image_path=str(chemin), y0=bande.y0, y1=bande.y1, hauteur_entete=bande.hauteur_entete)
        db.add(seg)
        db.flush()
        lignes = gemma.lire_donnees(bande.image, mdef, correspondances, avec_entete_en_haut=bande.hauteur_entete > 0)
        divergences: dict[int, set[str]] = {}
        if settings.double_lecture and lignes:
            controle = controler_lignes(colonnes, lignes)
            douteuse = any(any(f in ("illisible", "hors_regle") for fl in d.values() for f in fl) for _, d in controle)
            if douteuse:
                seconde = gemma.lire_donnees(bande.image, mdef, correspondances, bande.hauteur_entete > 0, relecture=True)
                divergences = _divergences(lignes, seconde, codes_mappes)
        for i, l in enumerate(lignes):
            brutes.append((seg, l, divergences.get(i, set())))

    lignes_brutes = [{c: str(l.get(c, "") or "") for c in codes_mappes} for _, l, _ in brutes]
    controle = controler_lignes(colonnes, lignes_brutes, _ligne_precedente(db, page))
    for ordre, ((seg, brute, div), (valeurs, drapeaux)) in enumerate(zip(brutes, controle), start=1):
        for code in div:
            drapeaux.setdefault(code, []).append("divergence")
        autres_brut = brute.get("autres") or {}
        autres = {}
        for c in correspondances:
            if not c.get("cible"):
                v = autres_brut.get(gemma.cle_autre(c["index"]), "")
                if v:
                    autres[c["entete"] or gemma.cle_autre(c["index"])] = v
        db.add(
            m.Ligne(
                page_id=page.id,
                segment_id=seg.id,
                ordre=ordre,
                valeurs_gemma={c: brute.get(c, "") for c in codes_mappes},
                valeurs=valeurs,
                drapeaux=drapeaux,
                autres=autres,
            )
        )

    # Zones à masquer pour l'entraînement (nom, identifiants, contacts)
    sensibles = indices_sensibles(correspondances, mdef)
    if not page.bornes_colonnes:
        page.bornes_colonnes = img_util.bornes_colonnes(img)
    if sensibles:
        zones = img_util.zones_depuis_bornes(page.bornes_colonnes, len(correspondances), sensibles)
        page.zones_masquees = zones or []
    else:
        page.zones_masquees = []
    page.statut = m.A_VALIDER
    page.erreur = ""


# ---------------------------------------------------------------- point d'entrée


def traiter_page(db: Session, page: m.Page) -> None:
    debut = time.monotonic()
    if page.etape == m.ETAPE_STRUCTURE or page.association_id is None:
        lire_structure(db, page)
    else:
        assoc = db.get(m.Association, page.association_id)
        if assoc is None or not assoc.validee:
            page.statut = m.ASSOCIATION_A_VALIDER
        else:
            extraire_donnees(db, page)
    page.duree_traitement_s = round(time.monotonic() - debut, 1)
