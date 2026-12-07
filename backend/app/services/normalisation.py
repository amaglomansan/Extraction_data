"""Lecture et contrôle des valeurs extraites par Gemma.

Gemma recopie le texte tel qu'il est écrit. Ici, on :
- repère les marques spéciales (IDEM, ILLISIBLE) ;
- convertit les valeurs (âge, âge de grossesse, dates, codes O/N...) ;
- signale les valeurs hors règle avec des « drapeaux ».
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

IDEM = "IDEM"
ILLISIBLE = "ILLISIBLE"

MARQUES_IDEM = {"idem", "id", "id.", "-do-", "do", "dito", "ditto", '"', "''", "〃", ",,", ", ,", "″", "«", "»", "„"}


def sans_accents(texte: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texte) if unicodedata.category(c) != "Mn")


def simplifier(texte: str | None) -> str:
    return sans_accents(str(texte or "")).lower().strip()


def est_idem(valeur: str | None) -> bool:
    v = simplifier(valeur)
    return v.upper() == IDEM or v in MARQUES_IDEM


def est_illisible(valeur: str | None) -> bool:
    v = simplifier(valeur)
    return v in {"illisible", "?", "??", "???"}


def est_vide(valeur) -> bool:
    return valeur is None or str(valeur).strip() in {"", "-", "—", "/", "null", "None", "néant", "neant"}


# ---------------------------------------------------------------- conversions


def lire_entier(valeur: str) -> int | None:
    m = re.search(r"\d+", str(valeur))
    return int(m.group()) if m else None


def lire_decimal(valeur: str) -> float | None:
    m = re.search(r"\d+(?:[.,]\d+)?", str(valeur))
    return float(m.group().replace(",", ".")) if m else None


@dataclass
class Age:
    annees: float | None = None
    jours: int | None = None


def lire_age(valeur: str, unite_defaut: str = "annees") -> Age:
    """Lit « 25 », « 25 ans », « 8 mois », « 8m », « 3j », « 2a 6m »."""
    v = simplifier(valeur).replace(",", ".")
    if not v:
        return Age()
    total_jours = 0.0
    trouve = False
    for nombre, unite in re.findall(r"(\d+(?:\.\d+)?)\s*([a-z]*)", v):
        n = float(nombre)
        trouve = True
        if unite.startswith("j") or unite.startswith("d"):
            total_jours += n
        elif unite.startswith("s"):  # semaines
            total_jours += n * 7
        elif unite.startswith("m"):
            total_jours += n * 30.4375
        elif unite.startswith("a") or unite.startswith("an") or unite.startswith("y"):
            total_jours += n * 365.25
        else:
            total_jours += n * (30.4375 if unite_defaut == "mois" else 365.25)
    if not trouve:
        return Age()
    return Age(annees=round(total_jours / 365.25, 2), jours=int(round(total_jours)))


def lire_age_grossesse(valeur: str) -> tuple[int | None, bool]:
    """Retourne (nombre de jours, converti_depuis_mois).

    « 15 SA 5j » -> 110 ; « 15SA+5 » -> 110 ; « 12 SA » -> 84 ; « 4 mois » -> ~121 (signalé).
    """
    v = simplifier(valeur).replace(",", ".")
    if not v:
        return None, False
    m = re.search(r"(\d+(?:\.\d+)?)\s*(sa|s\b|sem)", v)
    if m:
        sa = float(m.group(1))
        jours = 0
        reste = v[m.end():]
        mj = re.search(r"(\d+)\s*(j|jours?)?", reste)
        if mj:
            jours = int(mj.group(1))
        return int(round(sa * 7)) + jours, False
    m = re.search(r"(\d+(?:\.\d+)?)\s*(mois|m\b)", v)
    if m:
        return int(round(float(m.group(1)) * 30.4375)), True
    m = re.fullmatch(r"(\d+(?:\.\d+)?)", v)
    if m:  # nombre seul : on suppose des SA
        return int(round(float(m.group(1)) * 7)), False
    return None, False


FORMATS_DATE = [
    r"(?P<j>\d{1,2})[/\-. ](?P<m>\d{1,2})[/\-. ](?P<a>\d{2,4})",
]


def lire_date(valeur: str) -> date | None:
    v = simplifier(valeur)
    for motif in FORMATS_DATE:
        m = re.search(motif, v)
        if m:
            j, mo, a = int(m["j"]), int(m["m"]), int(m["a"])
            if a < 100:
                a += 2000
            try:
                return date(a, mo, j)
            except ValueError:
                return None
    return None


SYNONYMES_ON = {
    "O": ["o", "oui", "y", "yes", "1", "x", "v", "✓", "✔", "ok"],
    "N": ["n", "non", "no", "0"],
}
SYNONYMES_PLUSMOINS = {
    "+": ["+", "pos", "positif", "positive", "p", "(+)"],
    "-": ["-", "neg", "negatif", "negative", "(-)", "nég", "nég."],
}
SYNONYMES_SEXE = {
    "M": ["m", "masculin", "h", "homme", "garcon"],
    "F": ["f", "feminin", "femme", "fille"],
    "FE": ["fe", "f e", "f.e", "f(e)", "f enceinte", "enceinte", "fe."],
}


def lire_choix(valeur: str, synonymes: dict[str, list[str]]) -> str | None:
    v = simplifier(valeur).replace(" ", "") if valeur else ""
    for code, liste in synonymes.items():
        if v == code.lower() or v in [simplifier(s).replace(" ", "") for s in liste]:
            return code
    return None


def synonymes_colonne(col: dict) -> dict[str, list[str]] | None:
    t = col.get("type")
    if t == "on":
        return SYNONYMES_ON
    if t == "plusmoins":
        return SYNONYMES_PLUSMOINS
    if t == "sexe":
        return SYNONYMES_SEXE
    if t == "choix":
        return {o["valeur"]: o.get("synonymes", []) for o in col.get("options", [])}
    return None


# ---------------------------------------------------------------- contrôle d'une cellule


@dataclass
class ResultatCellule:
    valeur: str
    drapeaux: list[str] = field(default_factory=list)


def controler_cellule(col: dict, valeur) -> ResultatCellule:
    """Contrôle une valeur (déjà résolue pour IDEM) et renvoie la valeur proposée + drapeaux."""
    brut = "" if valeur is None else str(valeur).strip()
    if est_vide(brut):
        return ResultatCellule("")
    if est_illisible(brut):
        return ResultatCellule(ILLISIBLE, ["illisible"])

    t = col.get("type", "texte")
    drapeaux: list[str] = []
    propose = brut

    syn = synonymes_colonne(col)
    if syn is not None:
        code = lire_choix(brut, syn)
        if code is None:
            drapeaux.append("hors_regle")
        else:
            propose = code
    elif t == "entier":
        n = lire_entier(brut)
        if n is None or not _dans_bornes(n, col):
            drapeaux.append("hors_regle")
    elif t == "decimal":
        x = lire_decimal(brut)
        if x is None or not _dans_bornes(x, col):
            drapeaux.append("hors_regle")
    elif t == "date":
        if lire_date(brut) is None:
            drapeaux.append("hors_regle")
    elif t == "age":
        age = lire_age(brut, col.get("unite_defaut", "annees"))
        if age.annees is None or age.annees > 120:
            drapeaux.append("hors_regle")
    elif t == "age_grossesse":
        jours, depuis_mois = lire_age_grossesse(brut)
        if jours is None or jours > 45 * 7:
            drapeaux.append("hors_regle")
        elif depuis_mois:
            drapeaux.append("converti_depuis_mois")
    return ResultatCellule(propose, drapeaux)


def _dans_bornes(x: float, col: dict) -> bool:
    if "min" in col and x < col["min"]:
        return False
    if "max" in col and x > col["max"]:
        return False
    return True


def controler_lignes(colonnes: list[dict], lignes_brutes: list[dict], ligne_precedente: dict | None = None):
    """Résout les IDEM puis contrôle chaque cellule.

    - lignes_brutes : valeurs lues par Gemma (dans l'ordre de la page)
    - ligne_precedente : dernière ligne (valeurs résolues) de la page précédente du lot
    Retourne une liste de (valeurs, drapeaux).
    """
    resultat = []
    precedente = dict(ligne_precedente or {})
    for brute in lignes_brutes:
        valeurs: dict[str, str] = {}
        drapeaux: dict[str, list[str]] = {}
        for col in colonnes:
            code = col["code"]
            v = brute.get(code)
            fl: list[str] = []
            if est_idem(v):
                v = precedente.get(code, "")
                fl.append("idem")
                if est_vide(v):
                    fl.append("idem_sans_valeur")
            r = controler_cellule(col, v)
            valeurs[code] = r.valeur
            fl += r.drapeaux
            if fl:
                drapeaux[code] = fl
        resultat.append((valeurs, drapeaux))
        precedente = valeurs
    return resultat
