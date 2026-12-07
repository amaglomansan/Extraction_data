"""Export manuel du dataset : python -m app.scripts.exporter_dataset"""

from ..db import SessionLocal, init_db
from ..services.dataset import exporter

if __name__ == "__main__":
    init_db()
    with SessionLocal() as db:
        e = exporter(db, declenchement="manuel")
        print("Aucune ligne validée." if e is None else f"Export créé : {e.chemin} ({e.nb_lignes} lignes, {e.nb_exclues} exclues)")
