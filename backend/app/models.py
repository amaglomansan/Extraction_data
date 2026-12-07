from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def maintenant() -> datetime:
    return datetime.now(timezone.utc)


# Statuts d'une page
EN_FILE = "en_file"
EN_COURS = "en_cours"
ASSOCIATION_A_VALIDER = "association_a_valider"
A_VALIDER = "a_valider"
VALIDEE = "validee"
REJETEE = "rejetee"
ERREUR = "erreur"

# Étapes de traitement
ETAPE_STRUCTURE = "structure"
ETAPE_DONNEES = "donnees"


class Journal(Base):
    __tablename__ = "journal"
    id: Mapped[int] = mapped_column(primary_key=True)
    action: Mapped[str] = mapped_column(String(80))
    cible: Mapped[str] = mapped_column(String(160), default="")
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    date: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)


class Centre(Base):
    __tablename__ = "centre"
    id: Mapped[int] = mapped_column(primary_key=True)
    nom: Mapped[str] = mapped_column(String(200), unique=True)
    district: Mapped[str] = mapped_column(String(200), default="")
    region: Mapped[str] = mapped_column(String(200), default="")


class ModeleRegistre(Base):
    """Formulaire cible connu (ex. consultation générale, CPN)."""

    __tablename__ = "modele_registre"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    nom: Mapped[str] = mapped_column(String(200))
    definition: Mapped[dict] = mapped_column(JSONB)


class Association(Base):
    """Correspondance entre les colonnes d'un formulaire soumis et le formulaire cible."""

    __tablename__ = "association"
    id: Mapped[int] = mapped_column(primary_key=True)
    modele_id: Mapped[int] = mapped_column(ForeignKey("modele_registre.id"))
    signature: Mapped[str] = mapped_column(Text)
    titre_lu: Mapped[str] = mapped_column(Text, default="")
    # [{index, entete, cible, certitude}]
    correspondances: Mapped[list] = mapped_column(JSONB, default=list)
    validee: Mapped[bool] = mapped_column(Boolean, default=False)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)

    modele: Mapped[ModeleRegistre] = relationship()


class Lot(Base):
    __tablename__ = "lot"
    id: Mapped[int] = mapped_column(primary_key=True)
    centre_id: Mapped[int] = mapped_column(ForeignKey("centre.id"))
    modele_id: Mapped[int] = mapped_column(ForeignKey("modele_registre.id"))
    source: Mapped[str] = mapped_column(String(20), default="web")
    commentaire: Mapped[str] = mapped_column(Text, default="")
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)

    centre: Mapped[Centre] = relationship()
    modele: Mapped[ModeleRegistre] = relationship()
    pages: Mapped[list["Page"]] = relationship(back_populates="lot", order_by="Page.ordre")


class Page(Base):
    __tablename__ = "page"
    id: Mapped[int] = mapped_column(primary_key=True)
    lot_id: Mapped[int] = mapped_column(ForeignKey("lot.id"), index=True)
    ordre: Mapped[int] = mapped_column(Integer, default=1)
    image_path: Mapped[str] = mapped_column(Text)
    images_originales: Mapped[list] = mapped_column(JSONB, default=list)
    hash: Mapped[str] = mapped_column(String(64), index=True)
    statut: Mapped[str] = mapped_column(String(40), default=EN_FILE, index=True)
    etape: Mapped[str] = mapped_column(String(20), default=ETAPE_STRUCTURE)
    association_id: Mapped[int | None] = mapped_column(ForeignKey("association.id"), nullable=True)
    lecture_structure: Mapped[dict] = mapped_column(JSONB, default=dict)
    # Zones (fractions de largeur) masquées pour l'entraînement : [{x0, x1, colonne}]
    zones_masquees: Mapped[list] = mapped_column(JSONB, default=list)
    bornes_colonnes: Mapped[list] = mapped_column(JSONB, default=list)
    erreur: Mapped[str] = mapped_column(Text, default="")
    motif_rejet: Mapped[str] = mapped_column(Text, default="")
    duree_traitement_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)
    maj_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant, onupdate=maintenant)
    validee_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    lot: Mapped[Lot] = relationship(back_populates="pages")
    association: Mapped[Association | None] = relationship()
    segments: Mapped[list["Segment"]] = relationship(
        back_populates="page", order_by="Segment.ordre", cascade="all, delete-orphan"
    )
    lignes: Mapped[list["Ligne"]] = relationship(
        back_populates="page", order_by="Ligne.ordre", cascade="all, delete-orphan"
    )


class Segment(Base):
    """Morceau d'image envoyé à Gemma (page entière ou bande de lignes avec l'en-tête)."""

    __tablename__ = "segment"
    id: Mapped[int] = mapped_column(primary_key=True)
    page_id: Mapped[int] = mapped_column(ForeignKey("page.id", ondelete="CASCADE"), index=True)
    ordre: Mapped[int] = mapped_column(Integer)
    image_path: Mapped[str] = mapped_column(Text)
    y0: Mapped[int] = mapped_column(Integer, default=0)
    y1: Mapped[int] = mapped_column(Integer, default=0)
    hauteur_entete: Mapped[int] = mapped_column(Integer, default=0)

    page: Mapped[Page] = relationship(back_populates="segments")


class Ligne(Base):
    """Une ligne patient extraite."""

    __tablename__ = "ligne"
    id: Mapped[int] = mapped_column(primary_key=True)
    page_id: Mapped[int] = mapped_column(ForeignKey("page.id", ondelete="CASCADE"), index=True)
    segment_id: Mapped[int | None] = mapped_column(ForeignKey("segment.id", ondelete="SET NULL"), nullable=True)
    ordre: Mapped[int] = mapped_column(Integer)
    valeurs_gemma: Mapped[dict] = mapped_column(JSONB, default=dict)
    valeurs: Mapped[dict] = mapped_column(JSONB, default=dict)
    # {code_colonne: ["illisible" | "idem" | "hors_regle" | "divergence" | ...]}
    drapeaux: Mapped[dict] = mapped_column(JSONB, default=dict)
    autres: Mapped[dict] = mapped_column(JSONB, default=dict)

    page: Mapped[Page] = relationship(back_populates="lignes")
    segment: Mapped[Segment | None] = relationship()


class Consultation(Base):
    """Ligne validée, avec les champs standard utilisés par les rapports."""

    __tablename__ = "consultation"
    id: Mapped[int] = mapped_column(primary_key=True)
    ligne_id: Mapped[int] = mapped_column(ForeignKey("ligne.id", ondelete="CASCADE"), unique=True)
    centre_id: Mapped[int] = mapped_column(ForeignKey("centre.id"), index=True)
    modele_id: Mapped[int] = mapped_column(ForeignKey("modele_registre.id"), index=True)
    date_consultation: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    nom: Mapped[str | None] = mapped_column(Text, nullable=True)
    age_annees: Mapped[float | None] = mapped_column(Float, nullable=True)
    age_jours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sexe: Mapped[str | None] = mapped_column(String(4), nullable=True)
    enceinte: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    ga_jours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    nb_contacts: Mapped[int | None] = mapped_column(Integer, nullable=True)
    hypothese: Mapped[str | None] = mapped_column(Text, nullable=True)
    examens: Mapped[str | None] = mapped_column(Text, nullable=True)
    resultats: Mapped[str | None] = mapped_column(Text, nullable=True)
    diagnostic: Mapped[str | None] = mapped_column(Text, nullable=True)
    tdr_fait: Mapped[bool] = mapped_column(Boolean, default=False)
    tdr_resultat: Mapped[str | None] = mapped_column(String(2), nullable=True)
    ge_resultat: Mapped[str | None] = mapped_column(String(2), nullable=True)
    palu_suspect: Mapped[bool] = mapped_column(Boolean, default=False)
    palu_confirme: Mapped[bool] = mapped_column(Boolean, default=False)
    palu_grave: Mapped[bool] = mapped_column(Boolean, default=False)
    donnees: Mapped[dict] = mapped_column(JSONB, default=dict)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)


class ExempleEntrainement(Base):
    """Table d'entraînement : une ligne validée = un exemple."""

    __tablename__ = "exemple_entrainement"
    id: Mapped[int] = mapped_column(primary_key=True)
    ligne_id: Mapped[int] = mapped_column(ForeignKey("ligne.id", ondelete="CASCADE"), unique=True)
    segment_id: Mapped[int | None] = mapped_column(ForeignKey("segment.id", ondelete="SET NULL"), nullable=True)
    page_id: Mapped[int] = mapped_column(ForeignKey("page.id", ondelete="CASCADE"), index=True)
    modele_code: Mapped[str] = mapped_column(String(80))
    image_path: Mapped[str] = mapped_column(Text)
    image_anonymisee_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    json_gemma: Mapped[dict] = mapped_column(JSONB, default=dict)
    json_valide: Mapped[dict] = mapped_column(JSONB, default=dict)
    json_anonymise: Mapped[dict] = mapped_column(JSONB, default=dict)
    anonymise: Mapped[bool] = mapped_column(Boolean, default=False)
    jeu: Mapped[str] = mapped_column(String(12), default="train")  # train | val | test
    date_validation: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)


class ExportDataset(Base):
    __tablename__ = "export_dataset"
    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, unique=True)
    chemin: Mapped[str] = mapped_column(Text)
    nb_lignes: Mapped[int] = mapped_column(Integer, default=0)
    nb_images: Mapped[int] = mapped_column(Integer, default=0)
    nb_exclues: Mapped[int] = mapped_column(Integer, default=0)
    dernier_exemple_id: Mapped[int] = mapped_column(Integer, default=0)
    declenchement: Mapped[str] = mapped_column(String(20), default="auto")
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)
