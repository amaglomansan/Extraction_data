"""Faux serveur Ollama pour tester l'interface sans Gemma (développement uniquement).

Lancer :  python tests/faux_ollama.py   (écoute sur le port 11434)
Il ne lit pas les images : il renvoie une structure et des lignes inventées.
"""

import json
import random

import uvicorn
from fastapi import FastAPI, Request

app = FastAPI()


@app.get("/api/tags")
def tags():
    return {"models": [{"name": "gemma4:e4b"}]}


@app.post("/api/chat")
async def chat(request: Request):
    corps = await request.json()
    schema = corps["format"]
    props = schema["properties"]
    if "colonnes" in props:
        cibles = [c for c in props["colonnes"]["items"]["properties"]["cible"]["enum"] if c != "AUCUNE"]
        choisies = cibles[:6]
        contenu = {
            "titre": "Registre (faux Gemma)",
            "colonnes": [{"index": i, "entete": c.replace("_", " ").capitalize(), "cible": c, "certitude": "haute"} for i, c in enumerate(choisies)]
            + [{"index": len(choisies), "entete": "Observation", "cible": "AUCUNE", "certitude": "moyenne"}],
        }
    else:
        champs = props["lignes"]["items"]["properties"]
        lignes = []
        for i in range(random.randint(3, 6)):
            ligne = {}
            for k, v in champs.items():
                if k == "autres":
                    ligne[k] = {a: "obs" for a in v["properties"]}
                elif "age" in k:
                    ligne[k] = str(random.randint(1, 60))
                elif "date" in k:
                    ligne[k] = "02/12/26"
                elif "nom" in k:
                    ligne[k] = "IDEM" if i == 2 else f"PATIENT {i + 1}"
                elif "sexe" in k:
                    ligne[k] = random.choice(["M", "F", "FE"])
                elif "statut" in k:
                    ligne[k] = random.choice(["NC", "AC", "?"])
                else:
                    ligne[k] = random.choice(["", "TDR", "ILLISIBLE", "1"])
            lignes.append(ligne)
        contenu = {"lignes": lignes}
    return {"message": {"role": "assistant", "content": json.dumps(contenu)}}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=11434)
