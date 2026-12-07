"""Journal des actions (sans comptes utilisateurs pour le moment)."""

from sqlalchemy.orm import Session

from . import models as m


def journaliser(db: Session, action: str, cible: str = "", **details) -> None:
    db.add(m.Journal(action=action, cible=cible, details=details))
