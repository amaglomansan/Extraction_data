// File d'attente hors ligne : les photos restent sur le téléphone tant que le PC n'est pas joignable.
import AsyncStorage from "@react-native-async-storage/async-storage";
import { Directory, File, Paths } from "expo-file-system";
import { api, ErreurApi, serveurJoignable } from "./api";

const CLE = "file_attente";
let enCours = false;
const abonnes = new Set();

export function abonner(fn) {
  abonnes.add(fn);
  return () => abonnes.delete(fn);
}
async function notifier() {
  const f = await lire();
  abonnes.forEach((fn) => fn(f));
}

export async function lire() {
  const brut = await AsyncStorage.getItem(CLE);
  return brut ? JSON.parse(brut) : [];
}

async function ecrire(liste) {
  await AsyncStorage.setItem(CLE, JSON.stringify(liste));
  await notifier();
}

function dossierPhotos() {
  const d = new Directory(Paths.document, "photos_en_attente");
  if (!d.exists) d.create({ intermediates: true });
  return d;
}

// Copie la photo prise dans un dossier permanent de l'application
export async function conserverPhoto(uriTemporaire) {
  const source = new File(uriTemporaire);
  const nom = `photo_${Date.now()}_${Math.round(Math.random() * 1e6)}.jpg`;
  const destination = new File(dossierPhotos(), nom);
  await source.copy(destination);
  return destination.uri;
}

function supprimerPhoto(uri) {
  try {
    const f = new File(uri);
    if (f.exists) f.delete();
  } catch {
    /* déjà supprimée */
  }
}

/**
 * Ajoute un lot à la file.
 * pages : [[uriGauche], [uriGauche, uriDroite], ...]
 */
export async function ajouterLot({ centre, modele, pages }) {
  const liste = await lire();
  liste.push({
    id: `local_${Date.now()}`,
    cree_le: new Date().toISOString(),
    centre,
    modele,
    lot_serveur: null,
    pages: pages.map((uris, i) => ({ ordre: i + 1, uris, etat: "en_attente", message: "" })),
  });
  await ecrire(liste);
}

export async function retirerLot(id) {
  const liste = await lire();
  const lot = liste.find((l) => l.id === id);
  if (lot) lot.pages.forEach((p) => p.uris.forEach(supprimerPhoto));
  await ecrire(liste.filter((l) => l.id !== id));
}

export function compterEnAttente(liste) {
  return liste.reduce((n, l) => n + l.pages.filter((p) => p.etat !== "envoyee").length, 0);
}

// Envoie tout ce qui peut l'être. Sans effet si le PC n'est pas joignable.
export async function synchroniser() {
  if (enCours) return { envoyees: 0 };
  enCours = true;
  let envoyees = 0;
  try {
    let liste = await lire();
    if (compterEnAttente(liste) === 0) return { envoyees };
    if (!(await serveurJoignable())) return { envoyees, horsLigne: true };
    for (const lot of liste) {
      try {
        if (!lot.lot_serveur) {
          const cree = await api.post("/api/lots", { centre_nom: lot.centre.nom, modele_code: lot.modele.code, source: "mobile" });
          lot.lot_serveur = cree.id;
          await ecrire(liste);
        }
        for (const page of lot.pages) {
          if (page.etat === "envoyee") continue;
          try {
            const fd = new FormData();
            page.uris.forEach((uri, k) => {
              const fichier = new File(uri);
              if (!fichier.exists) throw new Error("Photo introuvable sur le téléphone. Supprimez ce lot et reprenez la photo.");
              fd.append("images", fichier, `page${page.ordre}_${k + 1}.jpg`);
            });
            fd.append("ordre", String(page.ordre));
            await api.envoyer(`/api/lots/${lot.lot_serveur}/pages`, fd);
            page.etat = "envoyee";
            page.message = "";
            envoyees += 1;
          } catch (e) {
            if (e instanceof ErreurApi && e.statut === 409) {
              page.etat = "envoyee"; // déjà reçue par le PC
              page.message = e.message;
            } else if (e instanceof ErreurApi && e.statut === 0) {
              page.message = e.message; // réseau perdu : on garde la page en attente
              await ecrire(liste);
              throw e;
            } else {
              page.etat = "erreur";
              page.message = e.message;
            }
          }
          await ecrire(liste);
        }
      } catch (e) {
        if (e instanceof ErreurApi && e.statut === 0) break;
      }
    }
    // Les lots entièrement envoyés quittent la file (et leurs photos sont supprimées)
    liste = await lire();
    const restants = [];
    for (const lot of liste) {
      if (lot.pages.every((p) => p.etat === "envoyee")) lot.pages.forEach((p) => p.uris.forEach(supprimerPhoto));
      else restants.push(lot);
    }
    await ecrire(restants);
    return { envoyees };
  } finally {
    enCours = false;
  }
}


export async function reessayerErreurs(id) {
  const liste = await lire();
  const lot = liste.find((l) => l.id === id);
  if (lot) lot.pages.forEach((p) => p.etat === "erreur" && (p.etat = "en_attente"));
  await ecrire(liste);
}
