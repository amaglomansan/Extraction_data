"""Passage d'une ligne validée vers la table « consultation » (champs standard des rapports).

Les règles paludisme sont volontairement simples et lisibles : adaptez-les ici si besoin.
"""

from __future__ import annotations

import re

from .. import models as m
from .normalisation import (
    lire_age,
    lire_age_grossesse,
    lire_choix,
    lire_date,
    lire_entier,
    simplifier,
    SYNONYMES_SEXE,
)


def _par_concept(colonnes: list[dict], valeurs: dict) -> dict[str, tuple[dict, str]]:
    sortie = {}
    for col in colonnes:
        concept = col.get("concept")
        v = valeurs.get(col["code"], "")
        if concept and v and v != "ILLISIBLE":
            sortie[concept] = (col, v)
    return sortie


def resultat_test(texte: str, motifs: list[str]) -> str | None:
    """Cherche « TDR+ », « TDR : positif », « GE (-) »... dans un texte libre."""
    t = simplifier(texte)
    for motif in motifs:
        mt = re.search(motif + r"\s*[:=]?\s*\(?\s*(\+|-|pos\w*|neg\w*)", t)
        if mt:
            return "+" if mt.group(1).startswith(("+", "pos")) else "-"
    return None


def construire(ligne: m.Ligne, lot: m.Lot, modele_def: dict) -> m.Consultation:
    c = m.Consultation(ligne_id=ligne.id, centre_id=lot.centre_id, modele_id=lot.modele_id, donnees=dict(ligne.valeurs))
    pc = _par_concept(modele_def["colonnes"], ligne.valeurs)

    if "date" in pc:
        c.date_consultation = lire_date(pc["date"][1])
    if "nom" in pc:
        c.nom = pc["nom"][1]
    if "age" in pc:
        col, v = pc["age"]
        age = lire_age(v, col.get("unite_defaut", "annees"))
        c.age_annees, c.age_jours = age.annees, age.jours
    if "sexe" in pc:
        s = lire_choix(pc["sexe"][1], SYNONYMES_SEXE)
        if s == "FE":
            c.sexe, c.enceinte = "F", True
        elif s:
            c.sexe, c.enceinte = s, False if s == "M" else None
    if "age_grossesse" in pc:
        c.ga_jours, _ = lire_age_grossesse(pc["age_grossesse"][1])
    if "nb_contacts" in pc:
        c.nb_contacts = lire_entier(pc["nb_contacts"][1])
    if modele_def.get("code") == "cpn":
        c.enceinte, c.sexe = True, "F"

    c.hypothese = pc.get("hypothese", (None, None))[1]
    c.examens = pc.get("examens", (None, None))[1]
    c.resultats = pc.get("resultats", (None, None))[1]
    c.diagnostic = pc.get("diagnostic", (None, None))[1]

    # --- Paludisme
    examens = simplifier(c.examens)
    resultats = simplifier(c.resultats)
    hypothese = simplifier(c.hypothese)
    diagnostic = simplifier(c.diagnostic)
    c.tdr_resultat = resultat_test(resultats, [r"tdr"]) or resultat_test(examens, [r"tdr"])
    c.ge_resultat = resultat_test(resultats, [r"ge\b", r"goutte epaisse"]) or resultat_test(examens, [r"ge\b", r"goutte epaisse"])
    c.tdr_fait = "tdr" in examens or "tdr" in resultats or c.tdr_resultat is not None
    ge_fait = bool(re.search(r"\bge\b|goutte epaisse", examens)) or c.ge_resultat is not None
    mention_palu = "palu" in hypothese or "palu" in diagnostic
    c.palu_suspect = mention_palu or c.tdr_fait or ge_fait
    c.palu_confirme = c.tdr_resultat == "+" or c.ge_resultat == "+"
    c.palu_grave = c.palu_confirme and "grave" in diagnostic
    return c
