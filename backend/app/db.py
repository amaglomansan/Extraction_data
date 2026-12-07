from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


engine = create_engine(settings.database_url, pool_pre_ping=True, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def creer_base_si_absente() -> None:
    """Crée la base (ex. "Sante") si elle n'existe pas encore."""
    url = make_url(settings.database_url)
    nom_base = url.database
    url_admin = url.set(database="postgres")
    moteur_admin = create_engine(url_admin, isolation_level="AUTOCOMMIT")
    try:
        with moteur_admin.connect() as conn:
            existe = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": nom_base}
            ).scalar()
            if not existe:
                conn.execute(text(f'CREATE DATABASE "{nom_base}"'))
    finally:
        moteur_admin.dispose()


def init_db() -> None:
    from . import models  # noqa: F401  (enregistre les tables)

    creer_base_si_absente()
    Base.metadata.create_all(engine)
    # Mise à niveau d'une base créée par la première version (avec comptes utilisateurs)
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE exemple_entrainement DROP COLUMN IF EXISTS agent"))


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
