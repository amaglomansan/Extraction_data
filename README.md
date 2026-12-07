# Registres de santé : extraction par Gemma, en local

Ce projet transforme des photos de registres papier (consultation générale, CPN…) en données et en rapports d'indicateurs.
Tout tourne sur **un seul PC**, sans internet. Le web et le mobile se connectent au PC par le Wi-Fi local.

```
Téléphone (Expo) ──┐                    ┌── Gemma 4 E4B (Ollama)
                   ├─ Wi-Fi local ─ PC ─┼── FastAPI + file de traitement
Navigateur (React) ┘                    └── PostgreSQL « Sante »
```

| Dossier | Contenu |
|---|---|
| `backend/` | API FastAPI, file de traitement, appels Gemma, rapports, export du dataset, tests |
| `web/` | Application web React (Vite). Le build `web/dist` est servi directement par le backend |
| `mobile/` | Application React Native (Expo) : photos, file d'envoi hors ligne, validation ligne par ligne |

---

## 1. Installation sur le PC (Windows)

À faire **une seule fois, avec internet**.

1. Installer **Python 3.11 ou plus**, **Node.js 20 ou plus**, **PostgreSQL 16** et **Ollama pour Windows**.
2. Télécharger le modèle (environ 9,6 Go) :
   ```bat
   ollama pull gemma4:e4b
   ```
3. Installer le backend :
   ```bat
   cd backend
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   copy .env.example .env
   ```
   Ouvrir `.env` et mettre le mot de passe PostgreSQL dans `DATABASE_URL`.
   La base **Sante** et les tables sont créées automatiquement au premier lancement.
4. Construire le site web (déjà fait dans `web/dist`, à refaire seulement si vous modifiez le web) :
   ```bat
   cd web
   npm install
   npm run build
   ```
5. Autoriser le port 8000 dans le pare-feu (invite de commandes **en administrateur**) :
   ```bat
   netsh advfirewall firewall add rule name="Registres Sante" dir=in action=allow protocol=TCP localport=8000
   ```

## 2. Lancer

Double-cliquer sur `demarrer.bat`, ou :
```bat
cd backend
.venv\Scripts\activate
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
Ollama se lance tout seul avec Windows. Vérifiez qu'il tourne (icône dans la barre des tâches).

- **Web** : sur le PC, ouvrir http://localhost:8000. Sur un autre appareil du même Wi-Fi, ouvrir http://IP-DU-PC:8000.
  L'IP du PC s'obtient avec `ipconfig` (ligne « Adresse IPv4 »).
- Pas de compte ni de mot de passe pour le moment : l'application s'ouvre directement.
- Documentation de l'API : http://localhost:8000/docs

## 3. Application mobile

```bat
cd mobile
npm install
npx expo start
```
- **Pour tester** : installer **Expo Go** sur le téléphone (version compatible SDK 58), connecter le téléphone au même Wi-Fi que le PC, puis scanner le QR code.
  Expo Go n'a pas besoin de compte : s'il propose de se connecter, ignorez.
- **Pour un vrai APK** (sans Expo Go) : `npx expo run:android` (Android Studio requis), ou `npx eas-cli@latest build -p android` (compte Expo requis).
- Dans l'application : **Adresse du PC** → saisir l'IP du PC (ex. `192.168.1.10`) → Enregistrer.

Sans réseau, les photos restent dans le téléphone. Elles partent automatiquement dès que le PC est joignable (essai toutes les 15 secondes).

---

## 4. Le parcours (identique sur le web et le mobile)

1. **Créer un lot** : saisir le nom du centre + choisir le formulaire cible (consultation générale ou CPN).
   Un nouveau nom de centre est créé automatiquement. Les noms déjà saisis sont proposés (majuscules et espaces ignorés).
2. **Ajouter les photos** : une photo par page, ou deux photos (gauche + droite) collées automatiquement.
   Une photo déjà envoyée est refusée (doublon).
3. **Traitement en arrière-plan** : `En file → En cours → À valider`.
   - **Passe 1** : Gemma lit l'en-tête et associe chaque colonne lue à une colonne du formulaire cible.
     Si ce formulaire n'a jamais été vu, le statut devient **Colonnes à vérifier** : l'agent corrige l'association une fois.
     Ensuite, ce formulaire est reconnu automatiquement.
   - **Passe 2** : Gemma lit les lignes et range chaque valeur dans la colonne cible. Les colonnes absentes restent vides.
     Les colonnes sans équivalent sont gardées dans « Autres colonnes ».
4. **Valider** (par la personne qui a envoyé les photos, sur le web ou le mobile) : image + tableau éditable (web) ou une carte par ligne (mobile). Les cellules douteuses sont colorées :
   illisible, hors règle, deux lectures différentes, idem (reprise de la ligne du dessus), corrigé.
5. **Rapports** : seules les lignes validées comptent.

## 5. Règles appliquées

**Lecture des valeurs** (`backend/app/services/normalisation.py`)
- `IDEM`, `id`, `〃`, `"`, `-do-` : valeur de la ligne du dessus (ou de la dernière ligne de la page précédente du lot).
- Âge : `25`, `25 ans`, `8 mois`, `3j`. Un nombre seul = années.
- Âge de la grossesse : `15 SA 5j` = 110 jours ; `15SA+5` = 110 jours ; `12 SA` = 84 jours. En mois : converti et signalé.
- Codes : O/N, +/-, M/F/FE, NC/AC, A/H/T/D (avec les variantes courantes : oui, non, positif…).

**Rapport CPN** (`backend/app/services/rapports.py`)
- Premier contact : nombre de contacts = 1.
- Premier contact jusqu'à 12 SA : contact = 1 **et** âge de la grossesse ≤ 84 jours (12 SA 3j n'est pas compté).
- Tranches d'âge : < 15, 15-19, 20-24, 25 et +. Total des contacts = nombre de lignes.

**Rapport paludisme** (`backend/app/services/consultations.py`, règles simples à ajuster)
- Suspect : « palu » dans l'hypothèse ou le diagnostic, ou TDR/GE demandé.
- TDR effectué : « TDR » dans les examens ou les résultats. TDR positif : « TDR+ », « TDR positif »…
- Confirmé : TDR ou GE positif. Grave : confirmé et « grave » dans le diagnostic.
- Colonnes : moins de 5 ans / 5 ans et + sans FE / FE (sexe noté « FE »).

Les rapports affichent un avertissement quand des lignes n'ont pas l'âge, la date ou le nombre de contacts.

## 6. Dataset pour le fine-tuning

- À chaque validation, chaque ligne devient un exemple (table `exemple_entrainement`) :
  image, JSON de Gemma, JSON validé par l'agent, version anonymisée.
- **Anonymisation** : les colonnes sensibles (nom, identifiants, contacts) sont masquées en blanc sur les images **et** retirées des réponses attendues. Le dataset ne contient donc aucun nom.
  La position des colonnes est détectée automatiquement grâce aux traits du tableau.
  Si la détection échoue, l'agent règle la zone sur l'écran de validation (web). Sinon la page est **exclue** du dataset.
- Les cellules « idem » sont apprises comme `IDEM` (ce que Gemma doit répondre), pas comme la valeur recopiée.
- **Export automatique toutes les 50 nouvelles lignes validées** (`SEUIL_EXPORT`), dans `backend/data/exports/dataset_vN.zip`.
  Le zip est cumulatif : prenez toujours le dernier. Export manuel : bouton **Exporter maintenant** dans **Dataset**, ou `python -m app.scripts.exporter_dataset`.
- Contenu du zip : `images/`, `donnees.jsonl` (une entrée par image : `image`, `consigne`, `schema`, `reponse`, `jeu` train/val/test), `manifeste.json`.

### Entraîner sur Colab

Le notebook est dans `entrainement/entrainement_gemma_registres.ipynb` (ouvrir dans Colab avec un GPU T4).
1. Copier le dernier `dataset_vN.zip` dans `MyDrive/registres`.
2. Lancer les cellules dans l'ordre. Le notebook mesure la précision **avant** et **après** l'entraînement, cellule par cellule.
3. Il crée le modèle Ollama dans Colab, le teste comme le backend, puis écrit `modele_ollama_registres-gemma_vN.zip` sur Drive.
4. Sur le PC : quitter Ollama, extraire ce zip dans `C:\Users\<vous>\.ollama\`, relancer Ollama, puis mettre `GEMMA_MODEL=registres-gemma` dans `backend/.env`.

## 7. Configuration (`backend/.env`)

| Variable | Rôle | Défaut |
|---|---|---|
| `DATABASE_URL` | Base PostgreSQL | `…/Sante` |
| `GEMMA_MODEL` | Modèle Ollama | `gemma4:e4b` |
| `GEMMA_THINK` | Mode réflexion (plus lent) | `false` |
| `LIGNES_PAR_SEGMENT` | 0 = page entière ; N = bandes de N lignes avec l'en-tête répété | `0` |
| `DOUBLE_LECTURE` | Relit les bandes qui ont des cellules douteuses | `false` |
| `IMAGE_MAX_COTE` | Taille max de l'image envoyée à Gemma | `1800` |
| `SEUIL_EXPORT` | Lignes validées entre deux exports | `50` |
| `WORKER_INTEGRE` | Traitement dans le même processus que l'API | `true` |

Pour comparer les réglages, gardez quelques pages de test et regardez la durée affichée et le nombre de corrections.

## 8. Ajouter un formulaire ou un rapport

- **Formulaire** : ajouter un fichier JSON dans `backend/app/registres/` (même format que `cpn.json`), puis redémarrer.
  Champs utiles : `type` (texte, entier, decimal, date, age, age_grossesse, on, plusmoins, sexe, choix),
  `concept` (date, nom, age, sexe, age_grossesse, nb_contacts, hypothese, examens, resultats, diagnostic),
  `sensible` (nom, identifiant, contact).
- **Rapport** : ajouter une entrée dans `RAPPORTS` (`backend/app/services/rapports.py`) : des lignes (filtres) × des colonnes (ventilation).

## 9. Tests

Avec PostgreSQL lancé :
```bat
cd backend
set TEST_DATABASE_URL=postgresql+psycopg://postgres:MOTDEPASSE@localhost:5432/Sante_test
pytest -q
```
Les tests utilisent un faux Gemma. Ils couvrent : envoi, doublon, association, extraction, IDEM, validation, rapports paludisme et CPN, analyses, export zip anonymisé, découpage en bandes et double lecture.

Pour essayer l'interface sans Gemma : `python tests/faux_ollama.py` (remplace Ollama sur le port 11434 ; à arrêter avant de lancer le vrai Ollama).

## 10. Limites connues

- Sans carte graphique, la lecture d'une page prend du temps. Le traitement se fait en arrière-plan : l'agent n'attend pas.
- Le découpage en bandes (`LIGNES_PAR_SEGMENT`) dépend de la détection des traits du tableau. Sur une photo courbée, il revient à la page entière.
- Les règles paludisme sont volontairement simples. Faites-les valider par le service de santé.
