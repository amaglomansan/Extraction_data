"""Appels à Gemma (servi en local par Ollama) et construction des consignes.

Passe 1 : lecture de l'en-tête et association des colonnes au formulaire cible.
Passe 2 : lecture des lignes, rangées directement dans les colonnes cibles.
La sortie est imposée par un schéma JSON (sortie structurée d'Ollama).
"""

from __future__ import annotations

import json
import logging
import re

import httpx
from PIL import Image

from ..config import settings
from . import images as img_util

log = logging.getLogger("gemma")

AUCUNE = "AUCUNE"

SYSTEME = (
    "Tu es un assistant de saisie pour des centres de santé au Togo. "
    "Tu lis des photos de registres papier remplis à la main. "
    "Tu recopies fidèlement ce qui est écrit. Tu n'inventes jamais une valeur. "
    "Tu réponds uniquement avec le JSON demandé."
)

# Le client HTTP peut être remplacé (tests).
_transport: httpx.BaseTransport | None = None


def definir_transport(transport: httpx.BaseTransport | None) -> None:
    global _transport
    _transport = transport


class ErreurGemma(RuntimeError):
    pass


def appeler(consigne: str, image: Image.Image, schema: dict) -> dict:
    corps = {
        "model": settings.gemma_model,
        "stream": False,
        "format": schema,
        "keep_alive": "30m",
        "options": {"temperature": 0, "num_ctx": 16384},
        "messages": [
            {"role": "system", "content": SYSTEME},
            {"role": "user", "content": consigne, "images": [img_util.en_base64(image, settings.image_max_cote)]},
        ],
    }
    if not settings.gemma_think:
        corps["think"] = False
    derniere_erreur = None
    with httpx.Client(timeout=settings.gemma_timeout, transport=_transport) as client:
        for _ in range(2):
            try:
                r = client.post(f"{settings.ollama_url.rstrip('/')}/api/chat", json=corps)
            except httpx.HTTPError as e:
                raise ErreurGemma(
                    f"Impossible de joindre Ollama sur {settings.ollama_url}. Vérifiez qu'Ollama est lancé. ({e})"
                ) from e
            if r.status_code == 400 and "think" in corps and "think" in r.text.lower():
                # Modèle sans mode réflexion (ex. modèle fine-tuné importé) : on renvoie sans le paramètre
                corps.pop("think")
                r = client.post(f"{settings.ollama_url.rstrip('/')}/api/chat", json=corps)
            if r.status_code >= 400:
                raise ErreurGemma(f"Ollama a répondu {r.status_code} : {r.text[:300]}")
            contenu = r.json().get("message", {}).get("content", "")
            try:
                return json.loads(_nettoyer_json(contenu))
            except json.JSONDecodeError as e:
                derniere_erreur = e
                log.warning("Réponse JSON invalide, nouvel essai : %s", contenu[:200])
    raise ErreurGemma(f"Réponse de Gemma illisible : {derniere_erreur}")


def _nettoyer_json(texte: str) -> str:
    texte = texte.strip()
    m = re.search(r"\{.*\}", texte, re.S)
    return m.group() if m else texte


# ---------------------------------------------------------------- passe 1 : structure


def _liste_cibles(colonnes: list[dict]) -> str:
    lignes = []
    for c in colonnes:
        d = f" — {c['description']}" if c.get("description") else ""
        lignes.append(f"- {c['code']} : {c['libelle']}{d}")
    return "\n".join(lignes)


def consigne_structure(modele: dict) -> str:
    return f"""Voici la photo d'une page de registre (une ou deux pages côte à côte).

Tâche :
1. Lis le titre du registre.
2. Lis l'en-tête du tableau : liste TOUTES les colonnes de gauche à droite, page de gauche puis page de droite. Numérote-les à partir de 0.
3. Pour chaque colonne, choisis la colonne correspondante du formulaire cible ci-dessous (champ "cible"). Si aucune ne correspond, mets "{AUCUNE}". N'utilise jamais deux fois la même cible.
4. Indique ta certitude : "haute", "moyenne" ou "basse".

Formulaire cible « {modele['nom']} » :
{_liste_cibles(modele['colonnes'])}

Recopie l'en-tête exactement comme il est imprimé ou écrit."""


def schema_structure(modele: dict) -> dict:
    cibles = [c["code"] for c in modele["colonnes"]] + [AUCUNE]
    return {
        "type": "object",
        "properties": {
            "titre": {"type": "string"},
            "colonnes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "index": {"type": "integer"},
                        "entete": {"type": "string"},
                        "cible": {"type": "string", "enum": cibles},
                        "certitude": {"type": "string", "enum": ["haute", "moyenne", "basse"]},
                    },
                    "required": ["index", "entete", "cible", "certitude"],
                },
            },
        },
        "required": ["titre", "colonnes"],
    }


def lire_structure(image: Image.Image, modele: dict) -> dict:
    brut = appeler(consigne_structure(modele), image, schema_structure(modele))
    codes = {c["code"] for c in modele["colonnes"]}
    vues: set[str] = set()
    colonnes = []
    for i, c in enumerate(brut.get("colonnes", [])):
        cible = c.get("cible")
        if cible not in codes or cible in vues:
            cible = None
        else:
            vues.add(cible)
        colonnes.append(
            {
                "index": i,
                "entete": str(c.get("entete", "")).strip(),
                "cible": cible,
                "certitude": c.get("certitude", "basse"),
            }
        )
    return {"titre": str(brut.get("titre", "")).strip(), "colonnes": colonnes}


# ---------------------------------------------------------------- passe 2 : données


def cle_autre(index: int) -> str:
    return f"src_{index}"


def consigne_donnees(
    modele: dict, correspondances: list[dict], avec_entete_en_haut: bool, avec_autres: bool = True, masquees: set[str] | None = None
) -> str:
    """masquees : colonnes cachées sur l'image (dataset d'entraînement) ; elles ne sont pas demandées."""
    par_code = {c["code"]: c for c in modele["colonnes"]}
    masquees = masquees or set()
    lignes = []
    for c in correspondances:
        if c.get("cible") in masquees:
            lignes.append(f"{c['index']}. (colonne masquée) → à ignorer")
        elif c.get("cible"):
            col = par_code[c["cible"]]
            d = f" ({col['description']})" if col.get("description") else ""
            lignes.append(f"{c['index']}. « {c['entete']} » → champ \"{c['cible']}\"{d}")
        elif avec_autres:
            lignes.append(f"{c['index']}. « {c['entete']} » → champ \"autres.{cle_autre(c['index'])}\"")
    zone = (
        "La bande du haut de l'image est l'en-tête du tableau : ne la recopie pas. Lis seulement les lignes situées dessous."
        if avec_entete_en_haut
        else "Ignore l'en-tête et la ligne de numérotation des colonnes (1, 2, 3...)."
    )
    return f"""Voici une photo d'un registre « {modele['nom']} ».

Colonnes du tableau, de gauche à droite, et champ où ranger chaque valeur :
{chr(10).join(lignes)}

Règles :
- Une entrée par ligne remplie, de haut en bas. Ignore les lignes entièrement vides.
- {zone}
- Recopie le texte tel qu'il est écrit (abréviations comprises). Ne corrige pas, n'interprète pas.
- Cellule vide : "".
- Cellule avec « idem », « id », « 〃 », « " », « -do- » ou des guillemets de répétition : écris "IDEM".
- Cellule impossible à lire : écris "ILLISIBLE".
- Une ligne patient s'étend sur toute la largeur (les deux pages) : garde les valeurs de la même ligne ensemble."""


def schema_donnees(correspondances: list[dict], avec_autres: bool = True, masquees: set[str] | None = None) -> dict:
    proprietes: dict = {}
    masquees = masquees or set()
    for c in correspondances:
        if c.get("cible") and c["cible"] not in masquees:
            proprietes[c["cible"]] = {"type": "string"}
    autres = [cle_autre(c["index"]) for c in correspondances if not c.get("cible")]
    if avec_autres and autres:
        proprietes["autres"] = {
            "type": "object",
            "properties": {k: {"type": "string"} for k in autres},
            "required": autres,
        }
    return {
        "type": "object",
        "properties": {
            "lignes": {
                "type": "array",
                "items": {"type": "object", "properties": proprietes, "required": list(proprietes)},
            }
        },
        "required": ["lignes"],
    }


def lire_donnees(image: Image.Image, modele: dict, correspondances: list[dict], avec_entete_en_haut: bool, relecture: bool = False) -> list[dict]:
    consigne = consigne_donnees(modele, correspondances, avec_entete_en_haut)
    if relecture:
        consigne += "\n- Relecture : sois particulièrement attentif aux chiffres, aux signes + et - et aux lettres O/N."
    brut = appeler(consigne, image, schema_donnees(correspondances))
    lignes = brut.get("lignes", [])
    return [l for l in lignes if isinstance(l, dict)]
