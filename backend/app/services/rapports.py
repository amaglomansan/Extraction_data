"""Définition et calcul des rapports d'indicateurs (en SQL).

Chaque rapport = des lignes (filtres) × des colonnes (ventilation). Total = somme des colonnes.
Pour ajouter un rapport, ajoutez une entrée dans RAPPORTS.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import and_, func, or_, select, true
from sqlalchemy.orm import Session

from .. import models as m

C = m.Consultation

# Conditions disponibles : (champ, opérateur, valeur)
OPERATEURS = {
    "eq": lambda col, v: col == v,
    "lt": lambda col, v: col < v,
    "le": lambda col, v: col <= v,
    "gt": lambda col, v: col > v,
    "ge": lambda col, v: col >= v,
    "vrai": lambda col, v: col.is_(True),
    "pas_vrai": lambda col, v: or_(col.is_(None), col.is_(False)),
    "renseigne": lambda col, v: col.is_not(None),
}


def condition(filtres: list[tuple]):
    if not filtres:
        return true()
    return and_(*[OPERATEURS[op](getattr(C, champ), val) for champ, op, val in filtres])


RAPPORTS: dict[str, dict] = {
    "paludisme": {
        "titre": "Diagnostic et prise en charge des cas de paludisme",
        "modeles": ["consultation_generale"],
        "champs_requis": ["age_annees"],
        "colonnes": [
            {"libelle": "Moins de 5 ans", "filtre": [("age_annees", "lt", 5), ("enceinte", "pas_vrai", None)]},
            {"libelle": "5 ans & + sans FE", "filtre": [("age_annees", "ge", 5), ("enceinte", "pas_vrai", None)]},
            {"libelle": "FE", "filtre": [("enceinte", "vrai", None)]},
        ],
        "lignes": [
            {"section": "Diagnostic"},
            {"libelle": "Nombre de cas suspects de paludisme", "filtre": [("palu_suspect", "vrai", None)]},
            {"libelle": "Nombre de tests de diagnostic rapide (TDR) effectués", "filtre": [("tdr_fait", "vrai", None)]},
            {"libelle": "Nombre de tests de diagnostic rapide (TDR) positifs", "filtre": [("tdr_resultat", "eq", "+")]},
            {"libelle": "Nombre de cas de paludisme confirmé au TDR/GE (simple et grave)", "filtre": [("palu_confirme", "vrai", None)]},
            {"libelle": "Nombre de cas de paludisme simple confirmé au TDR/GE", "filtre": [("palu_confirme", "vrai", None), ("palu_grave", "pas_vrai", None)]},
            {"libelle": "Nombre de cas de paludisme grave confirmé au TDR/GE", "filtre": [("palu_grave", "vrai", None)]},
        ],
    },
    "cpn": {
        "titre": "Consultations prénatales (CPN)",
        "modeles": ["cpn"],
        "champs_requis": ["age_annees", "nb_contacts"],
        "colonnes": [
            {"libelle": "Moins de 15 ans", "filtre": [("age_annees", "lt", 15)]},
            {"libelle": "15 à 19 ans", "filtre": [("age_annees", "ge", 15), ("age_annees", "lt", 20)]},
            {"libelle": "20 à 24 ans", "filtre": [("age_annees", "ge", 20), ("age_annees", "lt", 25)]},
            {"libelle": "25 ans et +", "filtre": [("age_annees", "ge", 25)]},
        ],
        "lignes": [
            {"libelle": "Nombre de femmes vues au premier contact", "filtre": [("nb_contacts", "eq", 1)]},
            {
                "libelle": "Nombre de femmes vues au premier contact de la conception jusqu'à 12 SA",
                "filtre": [("nb_contacts", "eq", 1), ("ga_jours", "le", 84)],
            },
            {"libelle": "Nombre de femmes vues au deuxième contact", "filtre": [("nb_contacts", "eq", 2)]},
            {"libelle": "Nombre de femmes enceintes ayant eu 4 contacts", "filtre": [("nb_contacts", "eq", 4)]},
            {"libelle": "Nombre de femmes enceintes ayant eu plus de 4 contacts", "filtre": [("nb_contacts", "gt", 4)]},
            {"libelle": "Nombre de femmes enceintes ayant eu 8 contacts", "filtre": [("nb_contacts", "eq", 8)]},
            {"libelle": "Nombre total de contacts (CPN)", "filtre": []},
        ],
    },
}


def lister() -> list[dict]:
    return [{"code": k, "titre": v["titre"], "modeles": v["modeles"]} for k, v in RAPPORTS.items()]


def calculer(db: Session, code: str, centre_id: int | None, debut: date | None, fin: date | None) -> dict:
    r = RAPPORTS[code]
    modele_ids = [mo.id for mo in db.scalars(select(m.ModeleRegistre).where(m.ModeleRegistre.code.in_(r["modeles"])))]
    portee = [C.modele_id.in_(modele_ids)]
    if centre_id:
        portee.append(C.centre_id == centre_id)
    sans_date = 0
    if debut or fin:
        base_sans_date = select(func.count()).select_from(C).where(*portee, C.date_consultation.is_(None))
        sans_date = db.scalar(base_sans_date) or 0
    if debut:
        portee.append(C.date_consultation >= debut)
    if fin:
        portee.append(C.date_consultation <= fin)

    # Une seule requête : un COUNT FILTER par cellule
    expressions = []
    for ligne in r["lignes"]:
        if "section" in ligne:
            continue
        for col in r["colonnes"]:
            expressions.append(func.count().filter(and_(condition(ligne["filtre"]), condition(col["filtre"]))))
    expressions.append(func.count())
    for champ in r.get("champs_requis", []):
        expressions.append(func.count().filter(getattr(C, champ).is_(None)))
    valeurs = list(db.execute(select(*expressions).select_from(C).where(*portee)).one())

    lignes_sortie = []
    i = 0
    for ligne in r["lignes"]:
        if "section" in ligne:
            lignes_sortie.append({"section": ligne["section"]})
            continue
        cellules = valeurs[i : i + len(r["colonnes"])]
        i += len(r["colonnes"])
        lignes_sortie.append({"libelle": ligne["libelle"], "valeurs": cellules, "total": sum(cellules)})
    nb_total = valeurs[i]
    manquants = valeurs[i + 1 :]

    avertissements = []
    noms_champs = {"age_annees": "l'âge", "nb_contacts": "le nombre de contacts", "ga_jours": "l'âge de la grossesse"}
    for champ, n in zip(r.get("champs_requis", []), manquants):
        if n:
            avertissements.append(f"{n} ligne(s) sans {noms_champs.get(champ, champ)} : non comptées dans certaines colonnes.")
    if sans_date:
        avertissements.append(f"{sans_date} ligne(s) sans date lisible : exclues de la période.")
    return {
        "code": code,
        "titre": r["titre"],
        "colonnes": [c["libelle"] for c in r["colonnes"]] + ["Total"],
        "lignes": lignes_sortie,
        "nb_consultations": nb_total,
        "avertissements": avertissements,
    }
