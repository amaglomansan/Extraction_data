"""Génère entrainement_gemma_registres.ipynb (lancer : python construire_notebook.py)."""

import json
from pathlib import Path

cellules = []


def md(texte):
    cellules.append({"cell_type": "markdown", "metadata": {}, "source": texte.strip("\n")})


def code(texte):
    cellules.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": texte.strip("\n")})


md("""
# Fine-tuning de Gemma 4 E4B sur les registres de santé

Ce notebook entraîne une LoRA sur le dataset exporté par l'application (`dataset_vN.zip`), puis produit un modèle à charger dans Ollama sur le PC.

**Avant de commencer**
1. Menu **Exécution → Modifier le type d'exécution → GPU T4** (gratuit).
2. Mettre le dernier `dataset_vN.zip` dans un dossier de Google Drive (par défaut `MyDrive/registres`).
3. Lancer les cellules dans l'ordre.

**Étapes** : installation → données → modèle → évaluation avant → entraînement → évaluation après → sauvegarde → modèle Ollama testé dans Colab → zip à copier sur le PC.

Le dataset ne contient aucun nom : les colonnes sensibles sont masquées sur les images et retirées des réponses.
""")

md("## 1. Installation (5 à 10 minutes)")
code("""
%%capture
import os, re
if "COLAB_" not in "".join(os.environ.keys()):
    !pip install unsloth
else:
    !pip install sentencepiece protobuf "datasets==4.3.0" "huggingface_hub>=0.34.0" hf_transfer
    !pip install --no-deps unsloth_zoo bitsandbytes accelerate peft trl triton unsloth
    !unsloth install-kernels
    !pip install --no-deps --upgrade "torchao>=0.16.0"
!pip install --no-deps transformers==5.5.0 "tokenizers>=0.22.0,<=0.23.0"
!pip install "huggingface_hub>=1.5.0,<2.0"
import importlib.metadata as _md
try: _tv = tuple(int(x) for x in _md.version("torch").split("+")[0].split(".")[:2])
except Exception: _tv = (2, 11)
_torchcodec = {(2, 11): "torchcodec>=0.11.0", (2, 10): "torchcodec==0.10.*", (2, 9): "torchcodec==0.9.*", (2, 8): "torchcodec==0.7.*", (2, 7): "torchcodec==0.5.*"}.get(_tv, "torchcodec>=0.12.0" if _tv >= (2, 12) else "torchcodec")
!pip install "{_torchcodec}"
!pip install --no-deps --upgrade timm
import torch; torch._dynamo.config.recompile_limit = 64;
""")

md("## 2. Paramètres")
code("""
DOSSIER_DRIVE = "/content/drive/MyDrive/registres"  # où se trouve dataset_vN.zip (le plus récent est pris)
NOM_MODELE_OLLAMA = "registres-gemma"               # nom à mettre dans GEMMA_MODEL du backend

MODELE_BASE = "unsloth/gemma-4-E4B-it"
EPOQUES = 2                 # passes sur les données d'entraînement
LR = 2e-4                   # taux d'apprentissage
RANG_LORA = 16              # 16 ou 32 (plus grand = plus précis, mais risque de sur-apprentissage)
FINETUNE_VISION = False     # True : entraîne aussi la partie vision (plus de mémoire GPU)
MAX_LENGTH = 6144           # longueur max (tokens) image + consigne + réponse
IMAGE_MAX_COTE = 1800       # identique au backend (IMAGE_MAX_COTE)
N_EVAL = 10                 # nombre d'images de test évaluées (avant / après ; ~1 à 2 min par image sur T4)
QUANTIFICATION_OLLAMA = "q4_K_M"
EVAL_GEMMA_DE_BASE_OLLAMA = False  # True : télécharge aussi gemma4:e4b (9,6 Go) pour comparer dans Ollama
""")

md("## 3. Données")
code("""
from google.colab import drive
drive.mount("/content/drive")

import glob, io, json, random, re, unicodedata, zipfile
from pathlib import Path
from PIL import Image

zips = sorted(glob.glob(f"{DOSSIER_DRIVE}/dataset_v*.zip"), key=lambda p: int(re.search(r"_v(\\d+)", p).group(1)))
assert zips, f"Aucun dataset_vN.zip dans {DOSSIER_DRIVE}"
ZIP = zips[-1]
DOSSIER_DATA = Path("/content/dataset")
if DOSSIER_DATA.exists():
    import shutil; shutil.rmtree(DOSSIER_DATA)
with zipfile.ZipFile(ZIP) as z:
    z.extractall(DOSSIER_DATA)
manifeste = json.loads((DOSSIER_DATA / "manifeste.json").read_text(encoding="utf-8"))
entrees = [json.loads(l) for l in (DOSSIER_DATA / "donnees.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
print("Dataset :", Path(ZIP).name, "| version", manifeste["version"], "|", manifeste["nb_lignes"], "lignes |", len(entrees), "images")
print("Répartition des lignes :", manifeste["repartition_lignes"])
""")

code("""
SYSTEME = manifeste["systeme"]

def preparer_image(chemin):
    \"\"\"Même traitement que le backend : plus grand côté limité, puis JPEG.\"\"\"
    img = Image.open(DOSSIER_DATA / chemin).convert("RGB")
    if max(img.size) > IMAGE_MAX_COTE:
        r = IMAGE_MAX_COTE / max(img.size)
        img = img.resize((round(img.width * r), round(img.height * r)), Image.LANCZOS)
    tampon = io.BytesIO()
    img.save(tampon, format="JPEG", quality=88)
    tampon.seek(0)
    return Image.open(tampon).convert("RGB")

def conversation(e, avec_reponse=True):
    msgs = [
        {"role": "system", "content": [{"type": "text", "text": SYSTEME}]},
        {"role": "user", "content": [{"type": "image", "image": preparer_image(e["image"])}, {"type": "text", "text": e["consigne"]}]},
    ]
    if avec_reponse:
        msgs.append({"role": "assistant", "content": [{"type": "text", "text": e["reponse"]}]})
    return {"messages": msgs}

par_jeu = {"train": [], "val": [], "test": []}
for e in entrees:
    par_jeu.setdefault(e["jeu"], []).append(e)
# Peu de données : le jeu « val » sert aussi à l'entraînement ; « test » reste réservé à l'évaluation
a_entrainer = par_jeu["train"] + par_jeu["val"]
random.Random(3407).shuffle(a_entrainer)
a_tester = par_jeu["test"] or a_entrainer[:N_EVAL]
if not par_jeu["test"]:
    print("Attention : aucune image dans le jeu test ; l'évaluation utilise des images vues à l'entraînement (trop optimiste).")
print(len(a_entrainer), "images d'entraînement,", len(a_tester), "images de test")
""")

md("### Fonctions d'évaluation (cellule par cellule)")
code("""
def simplifier(v):
    v = unicodedata.normalize("NFD", str(v or ""))
    v = "".join(c for c in v if unicodedata.category(c) != "Mn")
    return re.sub(r"\\s+", " ", v).strip().lower()

def lire_json(texte):
    m = re.search(r"\\{.*\\}", texte or "", re.S)
    try:
        return json.loads(m.group()) if m else None
    except json.JSONDecodeError:
        return None

def comparer(predictions, references):
    \"\"\"predictions / references : listes de textes JSON {"lignes": [...]} (dans le même ordre).\"\"\"
    total = justes = json_invalides = lignes_ref = lignes_pred = 0
    par_colonne = {}
    for p, r in zip(predictions, references):
        ref = json.loads(r)["lignes"]
        pred = lire_json(p)
        if pred is None or not isinstance(pred.get("lignes"), list):
            json_invalides += 1
            pred_l = []
        else:
            pred_l = [x for x in pred["lignes"] if isinstance(x, dict)]
        lignes_ref += len(ref)
        lignes_pred += len(pred_l)
        for i, lr in enumerate(ref):
            lp = pred_l[i] if i < len(pred_l) else {}
            for col, val in lr.items():
                ok = simplifier(lp.get(col)) == simplifier(val)
                total += 1
                justes += ok
                c = par_colonne.setdefault(col, [0, 0])
                c[0] += ok
                c[1] += 1
    print(f"Cellules justes : {justes}/{total} = {100 * justes / max(total, 1):.1f} %")
    print(f"Lignes attendues : {lignes_ref} | lignes lues : {lignes_pred} | réponses JSON invalides : {json_invalides}")
    print("Par colonne :")
    for col, (j, n) in sorted(par_colonne.items(), key=lambda x: x[1][0] / x[1][1]):
        print(f"  {col:28s} {100 * j / n:5.1f} %  ({j}/{n})")
    return {"cellules": justes / max(total, 1), "json_invalides": json_invalides, "par_colonne": par_colonne}
""")

md("## 4. Modèle et LoRA")
code("""
from unsloth import FastVisionModel, get_chat_template
import torch

model, processor = FastVisionModel.from_pretrained(
    MODELE_BASE,
    load_in_4bit = True,                    # QLoRA : tient dans le GPU T4
    use_gradient_checkpointing = "unsloth",
)
model = FastVisionModel.get_peft_model(
    model,
    finetune_vision_layers     = FINETUNE_VISION,
    finetune_language_layers   = True,
    finetune_attention_modules = True,
    finetune_mlp_modules       = True,
    r = RANG_LORA,
    lora_alpha = RANG_LORA,
    lora_dropout = 0,
    bias = "none",
    random_state = 3407,
    target_modules = "all-linear",
)
processor = get_chat_template(processor, "gemma-4")  # sans mode réflexion, comme le backend
""")

md("## 5. Évaluation AVANT entraînement\nLa LoRA vient d'être créée : elle ne change encore rien. On mesure donc le modèle de base.")
code("""
def generer(e, max_new_tokens=None):
    conv = conversation(e, avec_reponse=False)
    image = conv["messages"][1]["content"][0]["image"]
    messages = [conv["messages"][0], {"role": "user", "content": [{"type": "image"}, {"type": "text", "text": e["consigne"]}]}]
    texte = processor.apply_chat_template(messages, add_generation_prompt=True)
    inputs = processor(image, texte, add_special_tokens=False, return_tensors="pt").to("cuda")
    n = max_new_tokens or int(len(processor.tokenizer(e["reponse"])["input_ids"]) * 1.5) + 64
    with torch.no_grad():
        sortie = model.generate(**inputs, max_new_tokens=n, use_cache=True, do_sample=False)
    return processor.tokenizer.decode(sortie[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True)

FastVisionModel.for_inference(model)
eval_ = a_tester[:N_EVAL]
avant = [generer(e) for e in eval_]
print("Exemple de réponse :", avant[0][:400])
score_avant = comparer(avant, [e["reponse"] for e in eval_])
""")

md("## 6. Entraînement")
code("""
from unsloth.trainer import UnslothVisionDataCollator
from trl import SFTTrainer, SFTConfig

# Les exemples trop longs sont écartés (sinon la mémoire GPU déborde)
def longueur(e):
    return len(processor.tokenizer(e["consigne"] + e["reponse"])["input_ids"])
gardes = [e for e in a_entrainer if longueur(e) + 1200 <= MAX_LENGTH]  # ~1200 tokens réservés à l'image
print(f"{len(gardes)}/{len(a_entrainer)} exemples gardés (les autres dépassent MAX_LENGTH ; utilisez LIGNES_PAR_SEGMENT dans le backend).")
donnees_entrainement = [conversation(e) for e in gardes]

FastVisionModel.for_training(model)
collateur = UnslothVisionDataCollator(
    model, processor,
    resize = "max",                      # garde la résolution choisie ci-dessus
    train_on_responses_only = True,      # la perte ne porte que sur la réponse JSON
    instruction_part = "<|turn>user\\n",
    response_part = "<|turn>model\\n",
)

# Vérification : seule la réponse doit être apprise
lot = collateur([donnees_entrainement[0]])
etiquettes = lot["labels"][0]
appris = processor.tokenizer.decode(etiquettes[etiquettes != -100])
print("Partie apprise (début) :", appris[:300])
assert appris.strip(), "Aucun token appris : vérifier instruction_part / response_part"

trainer = SFTTrainer(
    model = model,
    train_dataset = donnees_entrainement,
    processing_class = processor.tokenizer,
    data_collator = collateur,
    args = SFTConfig(
        per_device_train_batch_size = 1,
        gradient_accumulation_steps = 4,
        max_grad_norm = 0.3,
        warmup_ratio = 0.03,
        num_train_epochs = EPOQUES,
        learning_rate = LR,
        logging_steps = 5,
        save_strategy = "no",
        optim = "adamw_8bit",
        weight_decay = 0.001,
        lr_scheduler_type = "cosine",
        seed = 3407,
        output_dir = "/content/sorties",
        report_to = "none",
        remove_unused_columns = False,          # obligatoire pour la vision
        dataset_text_field = "",                 # obligatoire pour la vision
        dataset_kwargs = {"skip_prepare_dataset": True},
        max_length = MAX_LENGTH,
    ),
)
stats = trainer.train()
print(f"Entraînement : {stats.metrics['train_runtime'] / 60:.1f} min")
""")

md("## 7. Évaluation APRÈS entraînement")
code("""
FastVisionModel.for_inference(model)
apres = [generer(e) for e in eval_]
score_apres = comparer(apres, [e["reponse"] for e in eval_])
print(f"\\nAvant : {100 * score_avant['cellules']:.1f} %  →  Après : {100 * score_apres['cellules']:.1f} %")
""")

md("## 8. Sauvegarde de la LoRA sur Drive (petit fichier)")
code("""
version = manifeste["version"]
DOSSIER_LORA = f"{DOSSIER_DRIVE}/lora_v{version}"
model.save_pretrained(DOSSIER_LORA)
processor.save_pretrained(DOSSIER_LORA)
json.dump({"dataset": Path(ZIP).name, "avant": score_avant["cellules"], "apres": score_apres["cellules"],
           "epoques": EPOQUES, "lr": LR, "rang": RANG_LORA, "vision": FINETUNE_VISION},
          open(f"{DOSSIER_LORA}/resultats.json", "w"), indent=2)
print("LoRA enregistrée dans", DOSSIER_LORA)
""")

md("## 9. Modèle complet (fusion 16 bits) + Modelfile Ollama\nLa fusion est écrite sur le disque de Colab (environ 16 Go), pas sur Drive.")
code("""
DOSSIER_FUSION = "/content/fusion"
model.save_pretrained_merged(DOSSIER_FUSION, processor)

# Modelfile : modèle de conversation Gemma 4 fourni par Unsloth, sinon Modelfile minimal
modelfile = None
for objet in (processor, getattr(processor, "tokenizer", None)):
    modelfile = getattr(objet, "_ollama_modelfile", None) if objet is not None else None
    if modelfile:
        break
if modelfile:
    modelfile = modelfile.replace("{__FILE_LOCATION__}", ".")
    if "{__EOS_TOKEN__}" in modelfile:
        modelfile = modelfile.replace("{__EOS_TOKEN__}", processor.tokenizer.eos_token)
else:
    modelfile = "FROM ."
if not modelfile.lstrip().startswith("FROM"):
    modelfile = "FROM .\\n" + modelfile
Path(DOSSIER_FUSION, "Modelfile").write_text(modelfile, encoding="utf-8")
print(modelfile[:600])

# Libère le GPU pour Ollama
del trainer, model
import gc; gc.collect(); torch.cuda.empty_cache()
""")

md("## 10. Ollama dans Colab : création du modèle et test réel\nOn teste exactement comme le backend : même consigne, même image, même schéma JSON imposé.")
code("""
!command -v zstd >/dev/null 2>&1 || (apt-get -qq update && apt-get -qq install -y zstd) >/dev/null 2>&1
!curl -fsSL https://ollama.com/install.sh | sh
""")
code("""
import subprocess, time, requests, base64
os.environ["OLLAMA_MODELS"] = "/content/ollama_models"
serveur = subprocess.Popen(["ollama", "serve"], env=dict(os.environ), stdout=open("/content/ollama.log", "w"), stderr=subprocess.STDOUT)
for _ in range(60):
    try:
        if requests.get("http://localhost:11434/api/tags", timeout=2).ok:
            print("Ollama prêt"); break
    except requests.exceptions.RequestException:
        pass
    time.sleep(1)
else:
    raise RuntimeError("Ollama ne démarre pas : voir /content/ollama.log")
""")
code("""
r = subprocess.run(["ollama", "create", NOM_MODELE_OLLAMA, "-q", QUANTIFICATION_OLLAMA, "-f", "Modelfile"],
                   cwd=DOSSIER_FUSION, capture_output=True, text=True, env=dict(os.environ))
print(r.stdout[-2000:], r.stderr[-2000:])
assert r.returncode == 0, (
    "La création du modèle Ollama a échoué. La LoRA est sauvegardée sur Drive (étape 8). "
    "Envoyez ce message d'erreur pour adapter l'export."
)
""")
code("""
def appeler_ollama(nom, e):
    img = preparer_image(e["image"])
    tampon = io.BytesIO(); img.save(tampon, format="JPEG", quality=88)
    corps = {
        "model": nom, "stream": False, "format": e["schema"], "think": False, "keep_alive": "30m",
        "options": {"temperature": 0, "num_ctx": 16384},
        "messages": [
            {"role": "system", "content": SYSTEME},
            {"role": "user", "content": e["consigne"], "images": [base64.b64encode(tampon.getvalue()).decode()]},
        ],
    }
    r = requests.post("http://localhost:11434/api/chat", json=corps, timeout=900)
    if r.status_code == 400 and "think" in r.text.lower():  # modèle importé sans mode réflexion
        corps.pop("think")
        r = requests.post("http://localhost:11434/api/chat", json=corps, timeout=900)
    r.raise_for_status()
    return r.json()["message"]["content"]

t0 = time.time()
reponses = [appeler_ollama(NOM_MODELE_OLLAMA, e) for e in eval_]
print(f"Temps moyen par image (GPU T4) : {(time.time() - t0) / len(eval_):.1f} s")
score_ollama = comparer(reponses, [e["reponse"] for e in eval_])

if EVAL_GEMMA_DE_BASE_OLLAMA:
    subprocess.run(["ollama", "pull", "gemma4:e4b"], check=True, env=dict(os.environ))
    print("\\n--- gemma4:e4b de base, mêmes images ---")
    comparer([appeler_ollama("gemma4:e4b", e) for e in eval_], [e["reponse"] for e in eval_])
""")

md("## 11. Zip du modèle Ollama pour le PC")
code("""
racine = Path(os.environ["OLLAMA_MODELS"])
manifeste_ollama = racine / "manifests" / "registry.ollama.ai" / "library" / NOM_MODELE_OLLAMA / "latest"
m = json.loads(manifeste_ollama.read_text())
digests = [m["config"]["digest"]] + [l["digest"] for l in m["layers"]]
ZIP_MODELE = f"{DOSSIER_DRIVE}/modele_ollama_{NOM_MODELE_OLLAMA}_v{version}.zip"
with zipfile.ZipFile(ZIP_MODELE, "w", zipfile.ZIP_STORED) as z:
    z.write(manifeste_ollama, f"models/manifests/registry.ollama.ai/library/{NOM_MODELE_OLLAMA}/latest")
    for d in digests:
        nom = d.replace(":", "-")
        z.write(racine / "blobs" / nom, f"models/blobs/{nom}")
print("Modèle prêt :", ZIP_MODELE, f"({Path(ZIP_MODELE).stat().st_size / 1e9:.1f} Go)")
""")

md("""
## 12. Installer le modèle sur le PC (Windows)

1. Télécharger `modele_ollama_registres-gemma_vN.zip` depuis Google Drive.
2. Quitter Ollama (icône dans la barre des tâches → *Quit Ollama*).
3. Extraire le zip dans `C:\\Users\\<votre nom>\\.ollama\\` en **fusionnant** avec le dossier `models` existant.
   (Si vous avez défini la variable `OLLAMA_MODELS`, extraire le contenu de `models` dans ce dossier.)
4. Relancer Ollama, puis vérifier : `ollama list` doit afficher `registres-gemma`.
5. Dans `backend/.env` : `GEMMA_MODEL=registres-gemma`, puis relancer le backend.

Pour revenir au modèle d'origine : `GEMMA_MODEL=gemma4:e4b`.

**Conseil** : comparez les deux modèles sur les mêmes pages (durée affichée et nombre de corrections) avant de garder le nouveau.
""")

nb = {
    "cells": cellules,
    "metadata": {
        "accelerator": "GPU",
        "colab": {"provenance": [], "gpuType": "T4"},
        "kernelspec": {"display_name": "Python 3", "name": "python3"},
        "language_info": {"name": "python"},
    },
    "nbformat": 4,
    "nbformat_minor": 0,
}
sortie = Path(__file__).with_name("entrainement_gemma_registres.ipynb")
sortie.write_text(json.dumps(nb, ensure_ascii=False, indent=1), encoding="utf-8")
print("Écrit :", sortie)
