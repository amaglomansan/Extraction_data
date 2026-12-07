"""Test de bout en bout avec une vraie base PostgreSQL et un faux Gemma.

Lancer : pytest -q   (variable TEST_DATABASE_URL pour choisir la base de test)
"""

import io
import json
import os
import tempfile
import time
import zipfile

import httpx
import pytest

DOSSIER = tempfile.mkdtemp(prefix="sante_test_")
os.environ.setdefault("TEST_DATABASE_URL", "postgresql+psycopg://postgres@localhost:5432/Sante_test")
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
os.environ["DATA_DIR"] = DOSSIER
os.environ["WORKER_INTEGRE"] = "false"
os.environ["SEUIL_EXPORT"] = "5"
os.environ["LIGNES_PAR_SEGMENT"] = "0"

from PIL import Image, ImageDraw  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from app import worker  # noqa: E402
from app.main import app  # noqa: E402
from app.services import gemma  # noqa: E402


# ---------------------------------------------------------------- images de test


def image_tableau(entetes: list[str], lignes: list[list[str]], largeur=1500) -> bytes:
    n_col = len(entetes)
    h_entete, h_ligne, marge = 90, 45, 40
    hauteur = marge * 2 + h_entete + h_ligne * len(lignes)
    img = Image.new("RGB", (largeur, hauteur), "white")
    d = ImageDraw.Draw(img)
    l_col = (largeur - 2 * marge) // n_col
    x_fin = marge + l_col * n_col
    ys = [marge, marge + h_entete] + [marge + h_entete + h_ligne * (i + 1) for i in range(len(lignes))]
    for y in ys:
        d.line([(marge, y), (x_fin, y)], fill="black", width=3)
    for k in range(n_col + 1):
        x = marge + k * l_col
        d.line([(x, marge), (x, ys[-1])], fill="black", width=3)
    for k, e in enumerate(entetes):
        d.text((marge + k * l_col + 8, marge + 30), e, fill="black")
    for i, l in enumerate(lignes):
        for k, v in enumerate(l):
            d.text((marge + k * l_col + 8, ys[i + 1] + 15), v, fill="blue")
    tampon = io.BytesIO()
    img.save(tampon, format="JPEG", quality=95)
    return tampon.getvalue()


# ---------------------------------------------------------------- faux Gemma

# Réponses préparées : file de « lignes » par appel de la passe 2
REPONSES_DONNEES: list[list[dict]] = []
STRUCTURES: list[list[tuple[str, str]]] = []
APPELS = {"structure": 0, "donnees": 0}
SANS_REFLEXION = False  # simule un modèle fine-tuné importé sans mode réflexion


def faux_ollama(request: httpx.Request) -> httpx.Response:
    corps = json.loads(request.content)
    assert corps["model"] and corps["messages"][1]["images"], "image manquante"
    if SANS_REFLEXION and "think" in corps:
        return httpx.Response(400, json={"error": f'"{corps["model"]}" does not support thinking'})
    assert SANS_REFLEXION or corps.get("think") is False
    schema = corps["format"]
    if "colonnes" in schema["properties"]:
        APPELS["structure"] += 1
        colonnes = STRUCTURES.pop(0)
        contenu = {
            "titre": "Registre",
            "colonnes": [{"index": i, "entete": e, "cible": c, "certitude": "haute"} for i, (e, c) in enumerate(colonnes)],
        }
    else:
        APPELS["donnees"] += 1
        contenu = {"lignes": REPONSES_DONNEES.pop(0)}
    return httpx.Response(200, json={"message": {"role": "assistant", "content": json.dumps(contenu)}})


# ---------------------------------------------------------------- fixtures


@pytest.fixture(scope="module")
def client():
    url = make_url(os.environ["DATABASE_URL"])
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
    admin.dispose()
    gemma.definir_transport(httpx.MockTransport(faux_ollama))
    with TestClient(app) as c:
        yield c
    gemma.definir_transport(None)


def traiter(n=1):
    for _ in range(n):
        assert worker.traiter_une(), "aucune page en file"


# ---------------------------------------------------------------- scénario consultation générale (formulaire différent)

ENTETES_DIFF = ["Nom et prenom", "Age", "Sexe", "TDR", "Resultat"]
STRUCT_DIFF = [("Nom et prenom", "nom_prenoms"), ("Age", "age"), ("Sexe", "sexe"), ("TDR", "examens_demandes"), ("Resultat", "resultats_examens")]


def test_scenario_complet(client):
    c = client
    assert c.get("/api/sante").json()["ok"] is True

    modeles = {mo["code"] for mo in c.get("/api/modeles").json()}
    assert {"consultation_generale", "cpn"} <= modeles

    # Le centre est saisi à l'envoi ; il est créé s'il n'existe pas, puis réutilisé (casse et espaces ignorés)
    lot = c.post("/api/lots", json={"centre_nom": "CMS  Bè", "modele_code": "consultation_generale"}).json()
    assert lot["centre"]["nom"] == "CMS Bè"
    assert c.post("/api/lots", json={"centre_nom": "cms bè", "modele_code": "cpn"}).json()["centre"]["id"] == lot["centre"]["id"]
    assert c.post("/api/lots", json={"centre_nom": "  ", "modele_code": "cpn"}).status_code == 400
    centre = lot["centre"]

    lignes_img = [["ZINSOU Bertin", "3", "F", "TDR", "TDR+"], ["idem", "8 mois", "M", "TDR", "TDR -"],
                  ["QUENUM Pascal", "34", "FE", "TDR", "TDR+"], ["?", "12", "M", "", ""]]
    photo = image_tableau(ENTETES_DIFF, lignes_img)
    r = c.post(f"/api/lots/{lot['id']}/pages", files=[("images", ("p1.jpg", photo, "image/jpeg"))])
    assert r.status_code == 200, r.text
    page_id = r.json()["id"]

    # Doublon refusé
    r = c.post(f"/api/lots/{lot['id']}/pages", files=[("images", ("p1.jpg", photo, "image/jpeg"))])
    assert r.status_code == 409

    # Passe 1 : formulaire inconnu -> association à valider
    STRUCTURES.append(STRUCT_DIFF)
    traiter()
    p = c.get(f"/api/pages/{page_id}").json()
    assert p["statut"] == "association_a_valider"
    assoc = c.get(f"/api/associations/{p['association_id']}").json()
    assert [x["cible"] for x in assoc["correspondances"]] == [b for _, b in STRUCT_DIFF]

    # L'agent valide l'association -> la page repart en file
    r = c.put(f"/api/associations/{assoc['id']}",
              json={"correspondances": [{"index": x["index"], "cible": x["cible"]} for x in assoc["correspondances"]]})
    assert r.status_code == 200 and page_id in r.json()["pages_relancees"]

    # Passe 2 : lecture des lignes (Gemma recopie, IDEM et ILLISIBLE compris)
    REPONSES_DONNEES.append([
        {"nom_prenoms": "ZINSOU Bertin", "age": "3", "sexe": "F", "examens_demandes": "TDR", "resultats_examens": "TDR+"},
        {"nom_prenoms": "IDEM", "age": "8 mois", "sexe": "M", "examens_demandes": "TDR", "resultats_examens": "TDR -"},
        {"nom_prenoms": "QUENUM Pascal", "age": "34", "sexe": "FE", "examens_demandes": "TDR", "resultats_examens": "TDR+"},
        {"nom_prenoms": "ILLISIBLE", "age": "12", "sexe": "X", "examens_demandes": "", "resultats_examens": ""},
    ])
    traiter()
    p = c.get(f"/api/pages/{page_id}").json()
    assert p["statut"] == "a_valider", p["erreur"]
    L = p["lignes"]
    assert len(L) == 4
    assert L[1]["valeurs"]["nom_prenoms"] == "ZINSOU Bertin" and "idem" in L[1]["drapeaux"]["nom_prenoms"]
    assert "illisible" in L[3]["drapeaux"]["nom_prenoms"]
    assert "hors_regle" in L[3]["drapeaux"]["sexe"]
    assert L[0]["valeurs"]["statut"] == ""  # colonne absente du formulaire soumis : vide
    # 5 colonnes détectées -> zone du nom calculée automatiquement
    assert p["zones_masquees"] and p["zones_masquees"][0]["colonne"] == 0, p["bornes_colonnes"]

    # Image de ligne (mobile)
    assert c.get(f"/api/lignes/{L[0]['id']}/image").status_code == 200

    # Correction par l'agent puis validation
    r = c.put(f"/api/pages/{page_id}/lignes", json={"lignes": [{"id": L[3]["id"], "valeurs": {"nom_prenoms": "BOCCO Rita", "sexe": "m"}}]})
    L = r.json()["lignes"]
    assert L[3]["valeurs"]["sexe"] == "M" and "corrige" in L[3]["drapeaux"]["sexe"]
    r = c.post(f"/api/pages/{page_id}/valider")
    assert r.status_code == 200 and r.json()["statut"] == "validee"

    # Rapport paludisme
    rap = c.get("/api/rapports/paludisme", params={"centre_id": centre["id"]}).json()
    vals = {l["libelle"]: l for l in rap["lignes"] if "libelle" in l}
    tdr = vals["Nombre de tests de diagnostic rapide (TDR) effectués"]
    assert tdr["valeurs"] == [2, 0, 1] and tdr["total"] == 3  # 3 ans, 8 mois, FE
    pos = vals["Nombre de tests de diagnostic rapide (TDR) positifs"]
    assert pos["valeurs"] == [1, 0, 1]
    assert vals["Nombre de cas de paludisme simple confirmé au TDR/GE"]["total"] == 2
    assert c.get("/api/rapports/paludisme/csv").status_code == 200

    # Deuxième page, même formulaire : association reconnue automatiquement ; IDEM en 1re ligne = dernière ligne page 1
    photo2 = image_tableau(ENTETES_DIFF, [["idem", "40", "F", "", ""], ["HOUNSOU Firmin", "2 ans", "F", "TDR", "TDR-"]])
    page2 = c.post(f"/api/lots/{lot['id']}/pages", files=[("images", ("p2.jpg", photo2, "image/jpeg"))]).json()["id"]
    STRUCTURES.append([("Nom et prénom", "nom_prenoms"), ("Age", "age"), ("Sexe", "sexe"), ("TDR", "examens_demandes"), ("Résultat", "resultats_examens")])
    REPONSES_DONNEES.append([
        {"nom_prenoms": "〃", "age": "40", "sexe": "F", "examens_demandes": "", "resultats_examens": ""},
        {"nom_prenoms": "HOUNSOU Firmin", "age": "2 ans", "sexe": "F", "examens_demandes": "TDR", "resultats_examens": "TDR-"},
    ])
    traiter()
    p2 = c.get(f"/api/pages/{page2}").json()
    assert p2["statut"] == "a_valider", p2
    assert p2["lignes"][0]["valeurs"]["nom_prenoms"] == "BOCCO Rita"
    c.post(f"/api/pages/{page2}/valider")

    # 6 lignes validées >= seuil 5 -> export automatique en arrière-plan
    for _ in range(50):
        ex = c.get("/api/exports").json()
        if ex["exports"]:
            break
        time.sleep(0.2)
    assert ex["exports"], "export automatique non créé"
    e = ex["exports"][0]
    zip_octets = c.get(f"/api/exports/{e['id']}/telecharger").content
    with zipfile.ZipFile(io.BytesIO(zip_octets)) as z:
        noms = z.namelist()
        assert "manifeste.json" in noms and "donnees.jsonl" in noms
        entrees = [json.loads(l) for l in z.read("donnees.jsonl").decode().splitlines()]
        tout = json.dumps(entrees, ensure_ascii=False)
        assert "ZINSOU" not in tout and "QUENUM" not in tout and "BOCCO" not in tout and "HOUNSOU" not in tout, "noms non anonymisés"
        assert all(x["image"] in noms for x in entrees)
        reponse = json.loads(entrees[0]["reponse"])
        assert len(reponse["lignes"]) == 4
        assert "nom_prenoms" not in reponse["lignes"][0], "colonne masquée présente dans la réponse"
        assert reponse["lignes"][1]["age"] == "8 mois"
        assert "(colonne masquée)" in entrees[0]["consigne"]
        assert "nom_prenoms" not in entrees[0]["schema"]["properties"]["lignes"]["items"]["properties"]
    assert e["nb_lignes"] == 6 and e["nb_exclues"] == 0

    # Analyses simples
    comp = c.get("/api/analyses/compter", params={"modele": "consultation_generale", "colonne": "sexe"}).json()
    assert comp["total"] == 6
    tab = c.get("/api/analyses/lignes", params={"modele": "consultation_generale"}).json()
    assert tab["total"] == 6

    # Rejet / relance
    assert c.post(f"/api/pages/{page2}/rejeter", json={"motif": "test"}).json()["statut"] == "rejetee"
    assert c.post(f"/api/pages/{page2}/relancer", json={"etape": "donnees"}).json()["statut"] == "en_file"
    REPONSES_DONNEES.append([{"nom_prenoms": "X", "age": "1", "sexe": "M", "examens_demandes": "", "resultats_examens": ""}])
    traiter()
    assert c.get(f"/api/pages/{page2}").json()["statut"] == "a_valider"


# ---------------------------------------------------------------- scénario CPN

ENTETES_CPN = ["Date", "Nom et Prenoms", "Age (annee)", "Nombre de contacts", "Age de la grossesse"]
STRUCT_CPN = [("Date", "date"), ("Nom et Prenoms", "nom_prenoms"), ("Age (annee)", "age"),
              ("Nombre de contacts", "nombre_contacts"), ("Age de la grossesse (Mois/SA)", "age_grossesse")]


def test_cpn(client):
    c = client
    centre = c.get("/api/centres").json()[0]
    lot = c.post("/api/lots", json={"centre_nom": centre["nom"], "modele_code": "cpn", "source": "mobile"}).json()
    photo = image_tableau(ENTETES_CPN, [["02/12/26", "A", "14", "1", "12 SA"]], largeur=1400)
    page = c.post(f"/api/lots/{lot['id']}/pages", files=[("images", ("g.jpg", photo, "image/jpeg")), ("images", ("d.jpg", image_tableau(["Obs"], [["x"]]), "image/jpeg"))]).json()["id"]
    STRUCTURES.append(STRUCT_CPN)
    traiter()
    a = c.get(f"/api/pages/{page}").json()["association_id"]
    c.put(f"/api/associations/{a}", json={"correspondances": [{"index": i, "cible": t} for i, (_, t) in enumerate(STRUCT_CPN)]})
    REPONSES_DONNEES.append([
        {"date": "02/12/26", "nom_prenoms": "AGBEKO Afi", "age": "14", "nombre_contacts": "1", "age_grossesse": "12 SA"},
        {"date": "02/12/26", "nom_prenoms": "LAWSON Essi", "age": "19", "nombre_contacts": "1", "age_grossesse": "12 SA 3j"},
        {"date": "02/12/26", "nom_prenoms": "TETTEH Sena", "age": "27", "nombre_contacts": "4", "age_grossesse": "30SA+2"},
        {"date": "03/12/26", "nom_prenoms": "NYAKU Yawa", "age": "22", "nombre_contacts": "2", "age_grossesse": "4 mois"},
    ])
    traiter()
    p = c.get(f"/api/pages/{page}").json()
    assert p["statut"] == "a_valider"
    assert "converti_depuis_mois" in p["lignes"][3]["drapeaux"]["age_grossesse"]
    c.post(f"/api/pages/{page}/valider")
    rap = c.get("/api/rapports/cpn", params={"debut": "2026-12-01", "fin": "2026-12-31"}).json()
    v = {l["libelle"]: l for l in rap["lignes"]}
    assert v["Nombre de femmes vues au premier contact"]["valeurs"] == [1, 1, 0, 0]
    assert v["Nombre de femmes vues au premier contact de la conception jusqu'à 12 SA"]["valeurs"] == [1, 0, 0, 0]
    assert v["Nombre de femmes vues au deuxième contact"]["total"] == 1
    assert v["Nombre de femmes enceintes ayant eu 4 contacts"]["valeurs"] == [0, 0, 0, 1]
    assert v["Nombre total de contacts (CPN)"]["total"] == 4


def test_normalisation():
    from app.services.normalisation import lire_age, lire_age_grossesse, controler_cellule

    assert lire_age_grossesse("15 SA 5j") == (110, False)
    assert lire_age_grossesse("15SA+5") == (110, False)
    assert lire_age_grossesse("12 SA") == (84, False)
    assert lire_age("8 mois").annees < 1 and lire_age("3j").jours == 3 and lire_age("25").annees == 25
    assert controler_cellule({"type": "on"}, "oui").valeur == "O"
    assert controler_cellule({"type": "plusmoins"}, "positif").valeur == "+"
    assert "hors_regle" in controler_cellule({"type": "entier", "min": 1, "max": 20}, "45").drapeaux


def test_decoupage_en_bandes_et_double_lecture(client):
    """Mode LIGNES_PAR_SEGMENT=5 : 12 lignes -> 3 bandes ; relecture des bandes douteuses."""
    from app.config import settings

    c = client
    ancien = (settings.lignes_par_segment, settings.double_lecture)
    settings.lignes_par_segment, settings.double_lecture = 5, True
    try:
        centre = c.get("/api/centres").json()[0]
        lot = c.post("/api/lots", json={"centre_nom": centre["nom"], "modele_code": "consultation_generale"}).json()
        photo = image_tableau(ENTETES_DIFF, [[f"N{i}", str(20 + i), "M", "", ""] for i in range(12)])
        page = c.post(f"/api/lots/{lot['id']}/pages", files=[("images", ("b.jpg", photo, "image/jpeg"))]).json()["id"]
        STRUCTURES.append(STRUCT_DIFF)  # formulaire déjà connu : association réutilisée
        ligne = lambda i, age: {"nom_prenoms": f"N{i}", "age": age, "sexe": "M", "examens_demandes": "", "resultats_examens": ""}
        REPONSES_DONNEES.append([ligne(i, str(20 + i)) for i in range(5)])
        REPONSES_DONNEES.append([ligne(5, "ILLISIBLE")] + [ligne(i, str(20 + i)) for i in range(6, 10)])  # bande douteuse
        REPONSES_DONNEES.append([ligne(5, "25")] + [ligne(i, str(20 + i)) for i in range(6, 10)])  # relecture
        REPONSES_DONNEES.append([ligne(i, str(20 + i)) for i in range(10, 12)])
        avant = APPELS["donnees"]
        traiter()
        p = c.get(f"/api/pages/{page}").json()
        assert p["statut"] == "a_valider", p["erreur"]
        assert len(p["segments"]) == 3 and all(s["hauteur_entete"] > 0 for s in p["segments"])
        assert len(p["lignes"]) == 12
        assert APPELS["donnees"] - avant == 4  # 3 bandes + 1 relecture
        assert "divergence" in p["lignes"][5]["drapeaux"]["age"]
        assert not REPONSES_DONNEES
    finally:
        settings.lignes_par_segment, settings.double_lecture = ancien


def test_modele_sans_mode_reflexion():
    """Un modèle importé qui refuse « think » : le backend renvoie la requête sans ce paramètre."""
    global SANS_REFLEXION
    from PIL import Image as Img

    SANS_REFLEXION = True
    try:
        REPONSES_DONNEES.append([{"age": "3"}])
        lignes = gemma.lire_donnees(Img.new("RGB", (50, 50), "white"), {"nom": "Test", "colonnes": [{"code": "age", "libelle": "Âge"}]},
                                    [{"index": 0, "entete": "Age", "cible": "age"}], avec_entete_en_haut=False)
        assert lignes == [{"age": "3"}]
    finally:
        SANS_REFLEXION = False
