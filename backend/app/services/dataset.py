"""Table d'entraînement + export automatique du dataset en zip.

À chaque validation de page :
  - chaque ligne devient un exemple (table exemple_entrainement) ;
  - les données sont anonymisées (noms fictifs, identifiants et contacts remplacés) ;
  - l'image du segment est masquée (colonnes sensibles) dans data/dataset/images.
Toutes les SEUIL_EXPORT nouvelles lignes, un zip cumulatif est créé dans data/exports.
"""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
import tempfile
import threading
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models as m
from ..config import settings
from ..db import SessionLocal
from . import gemma
from . import images as img_util

log = logging.getLogger("dataset")
_verrou = threading.Lock()

PRENOMS = ["Akossiwa", "Kossi", "Ama", "Kodjo", "Afi", "Komlan", "Adjoa", "Yao", "Abla", "Koffi", "Essi", "Kwami",
           "Mawuli", "Dédé", "Sena", "Elom", "Yawa", "Edem", "Enyonam", "Folly", "Ayaba", "Selom", "Amivi", "Kokou"]
NOMS = ["AGBEKO", "MENSAH", "AMEGAH", "KOUDJO", "ADZOVI", "LAWSON", "AKAKPO", "DOSSOU", "GBEDEMAH", "KPODAR",
        "ATSOU", "AYITE", "DZIDZO", "FIAWOO", "HOUNKPATI", "KLUTSE", "NYAKU", "SODJI", "TETTEH", "WOAYI"]


def _graine(*parts) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest(), 16)


def nom_fictif(*graine) -> str:
    g = _graine(*graine)
    return f"{NOMS[g % len(NOMS)]} {PRENOMS[(g // 97) % len(PRENOMS)]}"


def remplacer_chiffres(valeur: str, *graine) -> str:
    g = _graine(*graine)
    sortie = []
    for i, ch in enumerate(valeur):
        sortie.append(str((g >> (i * 4)) % 10) if ch.isdigit() else ch)
    return "".join(sortie)


def anonymiser_valeurs(valeurs: dict, colonnes: list[dict], ligne_id: int) -> dict:
    sortie = dict(valeurs)
    for col in colonnes:
        code, sens = col["code"], col.get("sensible")
        v = sortie.get(code)
        if not v or v in ("IDEM", "ILLISIBLE"):
            continue
        if sens == "nom":
            sortie[code] = nom_fictif(ligne_id, code)
        elif sens in ("identifiant", "contact"):
            sortie[code] = remplacer_chiffres(v, ligne_id, code)
    return sortie


def jeu_pour_page(page_id: int) -> str:
    r = _graine("jeu", page_id) % 10
    return "test" if r == 0 else "val" if r == 1 else "train"


def _chemin_image_anonyme(segment_id: int) -> Path:
    d = settings.dossier_dataset / "images"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"seg_{segment_id}.jpg"


def preparer_image(page: m.Page, segment: m.Segment, a_masquer: bool) -> str | None:
    """Crée l'image anonymisée du segment. None si le masquage est impossible."""
    if a_masquer and not page.zones_masquees:
        return None
    img = img_util.ouvrir(segment.image_path)
    if a_masquer:
        img = img_util.masquer(img, page.zones_masquees)
    chemin = _chemin_image_anonyme(segment.id)
    img.save(chemin, format="JPEG", quality=90)
    return str(chemin)


def page_a_masquer(page: m.Page, modele_def: dict) -> bool:
    """Vrai si une colonne sensible (nom, identifiant, contact) a été lue sur cette page."""
    sensibles = {c["code"] for c in modele_def["colonnes"] if c.get("sensible")}
    assoc = page.association
    return bool(assoc) and any(c.get("cible") in sensibles for c in assoc.correspondances)


def enregistrer_exemples(db: Session, page: m.Page, modele_def: dict) -> int:
    a_masquer = page_a_masquer(page, modele_def)
    images_par_segment: dict[int, str | None] = {}
    n = 0
    for ligne in page.lignes:
        ancien = db.scalar(select(m.ExempleEntrainement).where(m.ExempleEntrainement.ligne_id == ligne.id))
        if ancien:
            db.delete(ancien)
            db.flush()
        seg = ligne.segment
        if seg is None:
            continue
        if seg.id not in images_par_segment:
            images_par_segment[seg.id] = preparer_image(page, seg, a_masquer)
        image_anonyme = images_par_segment[seg.id]
        db.add(
            m.ExempleEntrainement(
                ligne_id=ligne.id,
                segment_id=seg.id,
                page_id=page.id,
                modele_code=modele_def["code"],
                image_path=seg.image_path,
                image_anonymisee_path=image_anonyme,
                json_gemma=ligne.valeurs_gemma,
                json_valide=ligne.valeurs,
                json_anonymise=anonymiser_valeurs(ligne.valeurs, modele_def["colonnes"], ligne.id),
                anonymise=image_anonyme is not None,
                jeu=jeu_pour_page(page.id),
            )
        )
        n += 1
    return n


# ---------------------------------------------------------------- export


def reponse_attendue(db: Session, ex: m.ExempleEntrainement, codes: list[str]) -> dict:
    """Ce que Gemma aurait dû répondre : valeurs validées, avec « IDEM » là où le registre dit idem."""
    ligne = db.get(m.Ligne, ex.ligne_id)
    drapeaux = (ligne.drapeaux if ligne else {}) or {}
    sortie = {}
    for c in codes:
        fl = drapeaux.get(c, [])
        sortie[c] = "IDEM" if ("idem" in fl and "corrige" not in fl) else ex.json_valide.get(c, "")
    return sortie


def pages_exclues(db: Session) -> list[dict]:
    """Pages validées exclues du dataset car la zone des colonnes sensibles n'est pas définie."""
    sortie = []
    pages = db.scalars(
        select(m.Page).where(m.Page.id.in_(select(m.ExempleEntrainement.page_id).distinct())).order_by(m.Page.id)
    )
    for page in pages:
        mdef = dict(page.lot.modele.definition)
        if page_a_masquer(page, mdef) and not page.zones_masquees:
            sortie.append({
                "page_id": page.id, "lot_id": page.lot_id, "ordre": page.ordre,
                "centre": page.lot.centre.nom, "nb_lignes": len(page.lignes),
            })
    return sortie


def nouvelles_lignes_depuis_dernier_export(db: Session) -> int:
    dernier = db.scalar(select(func.max(m.ExportDataset.dernier_exemple_id))) or 0
    return db.scalar(select(func.count(m.ExempleEntrainement.id)).where(m.ExempleEntrainement.id > dernier)) or 0


def exporter(db: Session, declenchement: str = "manuel") -> m.ExportDataset | None:
    """Crée un zip cumulatif avec toutes les lignes validées et anonymisées."""
    with _verrou:
        exemples = list(db.scalars(select(m.ExempleEntrainement).order_by(m.ExempleEntrainement.id)))
        if not exemples:
            return None
        version = (db.scalar(select(func.max(m.ExportDataset.version))) or 0) + 1
        dernier_id = exemples[-1].id
        modeles = {mo.code: mo for mo in db.scalars(select(m.ModeleRegistre))}

        # Regroupement par segment : une image + toutes ses lignes validées.
        # Le masquage est refait ici avec les zones actuelles : une zone réglée après la validation est prise en compte.
        par_segment: dict[int, list[m.ExempleEntrainement]] = {}
        images: dict[int, str | None] = {}
        exclues = 0
        for ex in exemples:
            if ex.segment_id is None:
                exclues += 1
                continue
            if ex.segment_id not in images:
                page = db.get(m.Page, ex.page_id)
                seg = db.get(m.Segment, ex.segment_id)
                mdef = dict(modeles[ex.modele_code].definition)
                images[ex.segment_id] = preparer_image(page, seg, page_a_masquer(page, mdef)) if seg else None
            if images[ex.segment_id] is None:
                exclues += 1
                continue
            par_segment.setdefault(ex.segment_id, []).append(ex)

        settings.dossier_exports.mkdir(parents=True, exist_ok=True)
        nom = f"dataset_v{version}"
        tmp = Path(tempfile.mkdtemp(prefix=nom))
        try:
            (tmp / "images").mkdir()
            repartition = {"train": 0, "val": 0, "test": 0}
            nb_lignes = 0
            with open(tmp / "donnees.jsonl", "w", encoding="utf-8") as f:
                for seg_id, liste in par_segment.items():
                    ex0 = liste[0]
                    page = db.get(m.Page, ex0.page_id)
                    seg = db.get(m.Segment, seg_id)
                    mdef = dict(modeles[ex0.modele_code].definition)
                    corr = page.association.correspondances
                    # Colonnes sensibles : cachées sur l'image ET retirées des réponses (aucun nom dans le dataset)
                    masquees = {c["code"] for c in mdef["colonnes"] if c.get("sensible")}
                    codes = [c["cible"] for c in corr if c.get("cible") and c["cible"] not in masquees]
                    nom_image = f"images/seg_{seg_id}.jpg"
                    shutil.copy(images[seg_id], tmp / nom_image)
                    lignes = [reponse_attendue(db, ex, codes) for ex in sorted(liste, key=lambda e: e.ligne_id)]
                    avec_entete = bool(seg and seg.hauteur_entete)
                    enreg = {
                        "image": nom_image,
                        "modele": ex0.modele_code,
                        "jeu": ex0.jeu,
                        "consigne": gemma.consigne_donnees(mdef, corr, avec_entete, avec_autres=False, masquees=masquees),
                        "schema": gemma.schema_donnees(corr, avec_autres=False, masquees=masquees),
                        "reponse": json.dumps({"lignes": lignes}, ensure_ascii=False),
                    }
                    f.write(json.dumps(enreg, ensure_ascii=False) + "\n")
                    repartition[ex0.jeu] = repartition.get(ex0.jeu, 0) + len(lignes)
                    nb_lignes += len(lignes)
            manifeste = {
                "version": version,
                "date": datetime.now(timezone.utc).isoformat(),
                "nb_lignes": nb_lignes,
                "nb_images": len(par_segment),
                "nb_lignes_exclues_non_anonymisables": exclues,
                "repartition_lignes": repartition,
                "systeme": gemma.SYSTEME,
                "modele_gemma_utilise": settings.gemma_model,
                "format": "donnees.jsonl : une entrée par image ; 'reponse' est le JSON attendu de Gemma.",
            }
            (tmp / "manifeste.json").write_text(json.dumps(manifeste, ensure_ascii=False, indent=2), encoding="utf-8")
            chemin_zip = settings.dossier_exports / f"{nom}.zip"
            with zipfile.ZipFile(chemin_zip, "w", zipfile.ZIP_DEFLATED) as z:
                for p in tmp.rglob("*"):
                    if p.is_file():
                        z.write(p, p.relative_to(tmp).as_posix())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

        export = m.ExportDataset(
            version=version,
            chemin=str(chemin_zip),
            nb_lignes=nb_lignes,
            nb_images=len(par_segment),
            nb_exclues=exclues,
            dernier_exemple_id=dernier_id,
            declenchement=declenchement,
        )
        db.add(export)
        db.commit()
        log.info("Export %s créé (%s lignes)", chemin_zip, nb_lignes)
        return export


def verifier_seuil_et_exporter() -> None:
    """Appelé en arrière-plan après chaque validation."""
    db = SessionLocal()
    try:
        if nouvelles_lignes_depuis_dernier_export(db) >= settings.seuil_export:
            exporter(db, declenchement="auto")
    except Exception:  # noqa: BLE001
        log.exception("Échec de l'export automatique")
    finally:
        db.close()


def lancer_verification_en_arriere_plan() -> None:
    threading.Thread(target=verifier_seuil_et_exporter, daemon=True).start()
