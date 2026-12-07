"""Lots, pages (envoi des photos, validation), associations de colonnes."""

from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models as m
from ..config import settings
from ..db import get_db
from ..journal import journaliser
from ..services import dataset, validation
from ..services import images as img_util
from ..services.pipeline import definition, indices_sensibles

router = APIRouter(prefix="/api")

TAILLE_MAX_STOCKAGE = 3000
TAILLE_MAX_FICHIER = 25 * 1024 * 1024


# ---------------------------------------------------------------- sérialisation


def lot_json(db: Session, lot: m.Lot) -> dict:
    compte = dict(
        db.execute(select(m.Page.statut, func.count()).where(m.Page.lot_id == lot.id).group_by(m.Page.statut)).all()
    )
    return {
        "id": lot.id,
        "centre": {"id": lot.centre.id, "nom": lot.centre.nom},
        "modele": {"code": lot.modele.code, "nom": lot.modele.nom},
        "source": lot.source,
        "commentaire": lot.commentaire,
        "cree_le": lot.cree_le,
        "nb_pages": sum(compte.values()),
        "statuts": compte,
    }


def page_resume(p: m.Page) -> dict:
    return {
        "id": p.id,
        "lot_id": p.lot_id,
        "ordre": p.ordre,
        "statut": p.statut,
        "etape": p.etape,
        "erreur": p.erreur,
        "motif_rejet": p.motif_rejet,
        "duree_traitement_s": p.duree_traitement_s,
        "nb_images": len(p.images_originales or []),
        "cree_le": p.cree_le,
        "association_id": p.association_id,
    }


def page_detail(db: Session, p: m.Page) -> dict:
    mdef = definition(p.lot.modele)
    assoc = p.association
    corr = assoc.correspondances if assoc else []
    sensibles = indices_sensibles(corr, mdef) if corr else []
    d = page_resume(p)
    d.update(
        {
            "centre": {"id": p.lot.centre.id, "nom": p.lot.centre.nom},
            "modele": {"code": p.lot.modele.code, "nom": p.lot.modele.nom, "colonnes": mdef["colonnes"]},
            "association": None
            if assoc is None
            else {"id": assoc.id, "validee": assoc.validee, "titre_lu": assoc.titre_lu, "correspondances": corr},
            "colonnes_mappees": [c["cible"] for c in corr if c.get("cible")],
            "zones_masquees": p.zones_masquees or [],
            "bornes_colonnes": p.bornes_colonnes or [],
            "colonnes_sensibles": [c for c in corr if c["index"] in sensibles],
            "segments": [{"id": s.id, "ordre": s.ordre, "hauteur_entete": s.hauteur_entete} for s in p.segments],
            "lignes": [
                {
                    "id": l.id,
                    "ordre": l.ordre,
                    "segment_id": l.segment_id,
                    "valeurs": l.valeurs,
                    "valeurs_gemma": l.valeurs_gemma,
                    "drapeaux": l.drapeaux,
                    "autres": l.autres,
                }
                for l in p.lignes
            ],
        }
    )
    return d


def charger_page(db: Session, page_id: int) -> m.Page:
    p = db.get(m.Page, page_id)
    if p is None:
        raise HTTPException(404, "Page introuvable")
    return p


# ---------------------------------------------------------------- lots


class LotIn(BaseModel):
    centre_nom: str  # saisi à l'envoi des photos ; le centre est créé s'il n'existe pas
    modele_code: str
    source: str = "web"
    commentaire: str = ""


def centre_par_nom(db: Session, nom: str) -> m.Centre:
    propre = " ".join(nom.split())
    if not propre:
        raise HTTPException(400, "Indiquez le nom du centre")
    centre = db.scalar(select(m.Centre).where(func.lower(m.Centre.nom) == propre.lower()))
    if centre is None:
        centre = m.Centre(nom=propre)
        db.add(centre)
        db.flush()
    return centre


@router.get("/lots")
def lister_lots(centre_id: int | None = None, limit: int = 100, db: Session = Depends(get_db)):
    q = select(m.Lot).order_by(m.Lot.id.desc()).limit(min(limit, 500))
    if centre_id:
        q = q.where(m.Lot.centre_id == centre_id)
    return [lot_json(db, l) for l in db.scalars(q)]


@router.post("/lots")
def creer_lot(d: LotIn, db: Session = Depends(get_db)):
    modele = db.scalar(select(m.ModeleRegistre).where(m.ModeleRegistre.code == d.modele_code))
    if modele is None:
        raise HTTPException(400, "Formulaire inconnu")
    centre = centre_par_nom(db, d.centre_nom)
    lot = m.Lot(centre_id=centre.id, modele_id=modele.id, source=d.source, commentaire=d.commentaire)
    db.add(lot)
    db.flush()
    journaliser(db, "creation_lot", f"lot {lot.id}", source=d.source)
    db.commit()
    return lot_json(db, lot)


@router.get("/lots/{lot_id}")
def detail_lot(lot_id: int, db: Session = Depends(get_db)):
    lot = db.get(m.Lot, lot_id)
    if lot is None:
        raise HTTPException(404, "Lot introuvable")
    d = lot_json(db, lot)
    d["pages"] = [page_resume(p) for p in lot.pages]
    return d


@router.post("/lots/{lot_id}/pages")
async def envoyer_page(
    lot_id: int,
    images: list[UploadFile] = File(..., description="1 image, ou 2 images (gauche puis droite)"),
    ordre: int | None = Form(None),
    db: Session = Depends(get_db),
):
    lot = db.get(m.Lot, lot_id)
    if lot is None:
        raise HTTPException(404, "Lot introuvable")
    if not 1 <= len(images) <= 2:
        raise HTTPException(400, "Une page = 1 image, ou 2 images (gauche + droite)")
    contenus = []
    for f in images:
        octets = await f.read()
        if len(octets) > TAILLE_MAX_FICHIER:
            raise HTTPException(413, f"Image trop lourde : {f.filename}")
        contenus.append(octets)
    empreinte = hashlib.sha256(b"".join(contenus)).hexdigest()
    doublon = db.scalar(select(m.Page).where(m.Page.hash == empreinte, m.Page.statut != m.REJETEE))
    if doublon:
        raise HTTPException(409, f"Image déjà envoyée (lot {doublon.lot_id}, page {doublon.ordre})")
    try:
        pil = [img_util.ouvrir(c) for c in contenus]
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "Fichier non reconnu comme image")

    if ordre is None:
        ordre = (db.scalar(select(func.max(m.Page.ordre)).where(m.Page.lot_id == lot.id)) or 0) + 1
    page = m.Page(lot_id=lot.id, ordre=ordre, image_path="", hash=empreinte, statut=m.EN_FILE, etape=m.ETAPE_STRUCTURE)
    db.add(page)
    db.flush()

    dossier = settings.dossier_images / f"lot_{lot.id}"
    dossier.mkdir(parents=True, exist_ok=True)
    originales = []
    for k, (octets, f) in enumerate(zip(contenus, images), start=1):
        ext = Path(f.filename or "").suffix.lower() or ".jpg"
        chemin = dossier / f"page_{page.id}_orig_{k}{ext}"
        chemin.write_bytes(octets)
        originales.append(str(chemin))
    composee = img_util.limiter_taille(img_util.ameliorer(img_util.composer(pil)), TAILLE_MAX_STOCKAGE)
    chemin_page = dossier / f"page_{page.id}.jpg"
    composee.save(chemin_page, format="JPEG", quality=92)
    page.image_path = str(chemin_page)
    page.images_originales = originales
    journaliser(db, "envoi_page", f"page {page.id}", lot=lot.id, nb_images=len(images))
    db.commit()
    return page_resume(page)


# ---------------------------------------------------------------- pages


@router.get("/pages")
def lister_pages(statut: str | None = None, lot_id: int | None = None, centre_id: int | None = None, limit: int = 200,
                 db: Session = Depends(get_db)):
    q = select(m.Page).join(m.Lot).order_by(m.Page.id.desc()).limit(min(limit, 1000))
    if statut:
        q = q.where(m.Page.statut.in_(statut.split(",")))
    if lot_id:
        q = q.where(m.Page.lot_id == lot_id)
    if centre_id:
        q = q.where(m.Lot.centre_id == centre_id)
    sortie = []
    for p in db.scalars(q):
        d = page_resume(p)
        d["centre"] = p.lot.centre.nom
        d["modele"] = p.lot.modele.nom
        d["nb_lignes"] = len(p.lignes)
        sortie.append(d)
    return sortie


@router.get("/pages/{page_id}")
def detail_page(page_id: int, db: Session = Depends(get_db)):
    return page_detail(db, charger_page(db, page_id))


@router.get("/pages/{page_id}/image")
def image_page(page_id: int, db: Session = Depends(get_db)):
    p = charger_page(db, page_id)
    return FileResponse(p.image_path, media_type="image/jpeg")


@router.get("/segments/{segment_id}/image")
def image_segment(segment_id: int, db: Session = Depends(get_db)):
    s = db.get(m.Segment, segment_id)
    if s is None:
        raise HTTPException(404, "Segment introuvable")
    return FileResponse(s.image_path, media_type="image/jpeg")


@router.get("/lignes/{ligne_id}/image")
def image_ligne(ligne_id: int, db: Session = Depends(get_db)):
    """Image de la ligne (bande de son segment) : utilisée par le mobile pour la validation ligne par ligne."""
    l = db.get(m.Ligne, ligne_id)
    if l is None:
        raise HTTPException(404, "Ligne introuvable")
    chemin = l.segment.image_path if l.segment else l.page.image_path
    return FileResponse(chemin, media_type="image/jpeg")


class Correction(BaseModel):
    id: int
    valeurs: dict[str, str | None]


class Corrections(BaseModel):
    lignes: list[Correction] = []


def _modifiable(p: m.Page) -> None:
    if p.statut not in (m.A_VALIDER, m.VALIDEE):
        raise HTTPException(409, f"Page non modifiable (statut : {p.statut})")


@router.put("/pages/{page_id}/lignes")
def corriger(page_id: int, c: Corrections, db: Session = Depends(get_db)):
    p = charger_page(db, page_id)
    _modifiable(p)
    if p.statut == m.VALIDEE:
        validation.devalider_si_besoin(db, p)
        p.statut = m.A_VALIDER
    validation.enregistrer_corrections(db, p, [x.model_dump() for x in c.lignes])
    journaliser(db, "correction", f"page {p.id}", nb=len(c.lignes))
    db.commit()
    db.refresh(p)
    return page_detail(db, p)


@router.post("/pages/{page_id}/lignes")
def nouvelle_ligne(page_id: int, db: Session = Depends(get_db)):
    p = charger_page(db, page_id)
    _modifiable(p)
    validation.ajouter_ligne(db, p)
    if p.statut == m.VALIDEE:
        validation.devalider_si_besoin(db, p)
        p.statut = m.A_VALIDER
    db.commit()
    db.refresh(p)
    return page_detail(db, p)


@router.delete("/lignes/{ligne_id}")
def supprimer_ligne(ligne_id: int, db: Session = Depends(get_db)):
    l = db.get(m.Ligne, ligne_id)
    if l is None:
        raise HTTPException(404, "Ligne introuvable")
    p = l.page
    _modifiable(p)
    if p.statut == m.VALIDEE:
        validation.devalider_si_besoin(db, p)
        p.statut = m.A_VALIDER
    db.delete(l)
    journaliser(db, "suppression_ligne", f"page {p.id}")
    db.commit()
    db.refresh(p)
    return page_detail(db, p)


class Zones(BaseModel):
    zones: list[dict]


@router.put("/pages/{page_id}/zones")
def definir_zones(page_id: int, z: Zones, db: Session = Depends(get_db)):
    p = charger_page(db, page_id)
    propres = []
    for zone in z.zones:
        x0, x1 = float(zone.get("x0", 0)), float(zone.get("x1", 0))
        x0, x1 = max(0.0, min(x0, x1)), min(1.0, max(x0, x1))
        if x1 - x0 > 0.002:
            propres.append({"x0": round(x0, 4), "x1": round(x1, 4), "colonne": zone.get("colonne")})
    p.zones_masquees = propres
    db.commit()
    return page_detail(db, p)


@router.post("/pages/{page_id}/valider")
def valider_page(page_id: int, c: Corrections | None = None, db: Session = Depends(get_db)):
    p = charger_page(db, page_id)
    _modifiable(p)
    if p.statut == m.VALIDEE:
        validation.devalider_si_besoin(db, p)
    if c and c.lignes:
        validation.enregistrer_corrections(db, p, [x.model_dump() for x in c.lignes])
        db.flush()
    db.refresh(p)
    n = validation.valider(db, p)
    journaliser(db, "validation", f"page {p.id}", nb_lignes=n)
    db.commit()
    dataset.lancer_verification_en_arriere_plan()
    db.refresh(p)
    return page_detail(db, p)


class Rejet(BaseModel):
    motif: str = ""


@router.post("/pages/{page_id}/rejeter")
def rejeter(page_id: int, r: Rejet, db: Session = Depends(get_db)):
    p = charger_page(db, page_id)
    validation.devalider_si_besoin(db, p)
    p.statut = m.REJETEE
    p.motif_rejet = r.motif
    journaliser(db, "rejet", f"page {p.id}", motif=r.motif)
    db.commit()
    return page_resume(p)


class Relance(BaseModel):
    etape: str = "donnees"  # "structure" = relire aussi l'en-tête


@router.post("/pages/{page_id}/relancer")
def relancer(page_id: int, r: Relance, db: Session = Depends(get_db)):
    p = charger_page(db, page_id)
    if p.statut == m.EN_COURS:
        raise HTTPException(409, "Page en cours de traitement")
    validation.devalider_si_besoin(db, p)
    if r.etape == "structure" or p.association_id is None:
        p.etape = m.ETAPE_STRUCTURE
        p.association_id = None
    else:
        p.etape = m.ETAPE_DONNEES
    p.statut = m.EN_FILE
    p.erreur = ""
    journaliser(db, "relance", f"page {p.id}", etape=p.etape)
    db.commit()
    return page_resume(p)


# ---------------------------------------------------------------- associations


@router.get("/associations/{assoc_id}")
def detail_association(assoc_id: int, db: Session = Depends(get_db)):
    a = db.get(m.Association, assoc_id)
    if a is None:
        raise HTTPException(404, "Association introuvable")
    mdef = definition(a.modele)
    page = db.scalar(select(m.Page).where(m.Page.association_id == a.id).order_by(m.Page.id).limit(1))
    return {
        "id": a.id,
        "validee": a.validee,
        "titre_lu": a.titre_lu,
        "correspondances": a.correspondances,
        "modele": {"code": a.modele.code, "nom": a.modele.nom, "colonnes": mdef["colonnes"]},
        "page_id": page.id if page else None,
    }


class CorrespondanceIn(BaseModel):
    index: int
    cible: str | None = None


class AssociationIn(BaseModel):
    correspondances: list[CorrespondanceIn]


@router.put("/associations/{assoc_id}")
def valider_association(assoc_id: int, d: AssociationIn, db: Session = Depends(get_db)):
    a = db.get(m.Association, assoc_id)
    if a is None:
        raise HTTPException(404, "Association introuvable")
    codes = {c["code"] for c in a.modele.definition["colonnes"]}
    nouvelles = {c.index: c.cible for c in d.correspondances}
    utilisees: set[str] = set()
    corr = []
    for c in a.correspondances:
        cible = nouvelles.get(c["index"], c.get("cible"))
        if cible not in codes:
            cible = None
        if cible:
            if cible in utilisees:
                raise HTTPException(400, f"La colonne cible « {cible} » est utilisée deux fois")
            utilisees.add(cible)
        corr.append({**c, "cible": cible, "certitude": "agent"})
    if not utilisees:
        raise HTTPException(400, "Associez au moins une colonne")
    a.correspondances = corr
    a.validee = True
    db.flush()
    relancees = []
    for p in validation.pages_en_attente_meme_formulaire(db, a):
        p.association_id = a.id
        p.etape = m.ETAPE_DONNEES
        p.statut = m.EN_FILE
        relancees.append(p.id)
    journaliser(db, "validation_association", f"association {a.id}", pages=relancees)
    db.commit()
    return {"id": a.id, "validee": True, "pages_relancees": relancees}
