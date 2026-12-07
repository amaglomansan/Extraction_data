"""File de traitement : prend les pages « en_file » une par une et les envoie à Gemma.

Lancé automatiquement avec l'API (WORKER_INTEGRE=true),
ou à part : python -m app.worker
"""

from __future__ import annotations

import logging
import threading
import time

from sqlalchemy import select, update

from . import models as m
from .db import SessionLocal, init_db
from .services.gemma import ErreurGemma
from .services.pipeline import traiter_page

log = logging.getLogger("worker")
_arret = threading.Event()


def remettre_en_file_les_pages_interrompues() -> None:
    db = SessionLocal()
    try:
        db.execute(update(m.Page).where(m.Page.statut == m.EN_COURS).values(statut=m.EN_FILE))
        db.commit()
    finally:
        db.close()


def prendre_une_page() -> int | None:
    db = SessionLocal()
    try:
        page = db.scalars(
            select(m.Page).where(m.Page.statut == m.EN_FILE).order_by(m.Page.cree_le, m.Page.id).limit(1).with_for_update(skip_locked=True)
        ).first()
        if page is None:
            return None
        page.statut = m.EN_COURS
        db.commit()
        return page.id
    finally:
        db.close()


def traiter_une() -> bool:
    page_id = prendre_une_page()
    if page_id is None:
        return False
    db = SessionLocal()
    try:
        page = db.get(m.Page, page_id)
        traiter_page(db, page)
        db.commit()
        log.info("Page %s traitée : %s (%ss)", page_id, page.statut, page.duree_traitement_s)
    except Exception as e:  # noqa: BLE001
        db.rollback()
        page = db.get(m.Page, page_id)
        page.statut = m.ERREUR
        page.erreur = str(e) if isinstance(e, ErreurGemma) else f"{type(e).__name__}: {e}"
        db.commit()
        log.exception("Échec du traitement de la page %s", page_id)
    finally:
        db.close()
    return True


def boucle(pause: float = 2.0) -> None:
    remettre_en_file_les_pages_interrompues()
    while not _arret.is_set():
        try:
            if not traiter_une():
                _arret.wait(pause)
        except Exception:  # noqa: BLE001
            log.exception("Erreur dans la boucle du worker")
            _arret.wait(5)


def demarrer_en_arriere_plan() -> threading.Thread:
    _arret.clear()
    t = threading.Thread(target=boucle, name="worker-gemma", daemon=True)
    t.start()
    return t


def arreter() -> None:
    _arret.set()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    init_db()
    log.info("Worker démarré. Ctrl+C pour arrêter.")
    try:
        boucle()
    except KeyboardInterrupt:
        pass
