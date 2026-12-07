// Connexion au backend FastAPI qui tourne sur le PC (même réseau Wi-Fi, sans internet). Pas de compte.
import AsyncStorage from "@react-native-async-storage/async-storage";

const CLE_SERVEUR = "serveur";
const PORT = 8000;
// Réseaux Wi-Fi courants, essayés après le dernier réseau connu
const SOUS_RESEAUX = ["192.168.0", "192.168.1", "192.168.43", "192.168.100", "192.168.8", "10.0.0", "172.20.10"];

let serveur = "";
let dernierEchecRecherche = 0;

export async function chargerReglages() {
  serveur = (await AsyncStorage.getItem(CLE_SERVEUR)) || "";
  return { serveur };
}

export function normaliserUrl(url) {
  let u = (url || "").trim().replace(/\/+$/, "");
  if (u && !/^https?:\/\//.test(u)) u = `http://${u}`;
  if (u && !/:\d+$/.test(u.replace(/^https?:\/\//, ""))) u = `${u}:${PORT}`;
  return u;
}

export async function definirServeur(url) {
  serveur = normaliserUrl(url);
  await AsyncStorage.setItem(CLE_SERVEUR, serveur);
  return serveur;
}

export const urlServeur = () => serveur;

// ---- Découverte automatique du PC (aucune adresse à saisir)
async function sonde(base, delaiMs) {
  const controleur = new AbortController();
  const minuterie = setTimeout(() => controleur.abort(), delaiMs);
  try {
    const r = await fetch(`${base}/api/sante`, { signal: controleur.signal });
    if (!r.ok) return false;
    const d = await r.json();
    return d.ok === true && typeof d.modele === "string";
  } catch {
    return false;
  } finally {
    clearTimeout(minuterie);
  }
}

async function balayer(prefixe) {
  const hotes = Array.from({ length: 254 }, (_, i) => i + 1);
  for (let i = 0; i < hotes.length; i += 60) {
    const paquet = hotes.slice(i, i + 60);
    const res = await Promise.all(
      paquet.map(async (h) => {
        const base = `http://${prefixe}.${h}:${PORT}`;
        return (await sonde(base, 1200)) ? base : null;
      })
    );
    const trouve = res.find(Boolean);
    if (trouve) return trouve;
  }
  return null;
}

// Renvoie l'adresse du PC, ou "" s'il est introuvable. Mémorise l'adresse trouvée.
export async function decouvrirServeur() {
  if (serveur && (await sonde(serveur, 2500))) return serveur;
  if (Date.now() - dernierEchecRecherche < 45000) return "";
  const prefixes = [];
  const m = serveur.match(/^http:\/\/(\d+\.\d+\.\d+)\.\d+/);
  if (m) prefixes.push(m[1]);
  for (const p of SOUS_RESEAUX) if (!prefixes.includes(p)) prefixes.push(p);
  for (const p of prefixes) {
    const trouve = await balayer(p);
    if (trouve) {
      await definirServeur(trouve);
      return trouve;
    }
  }
  dernierEchecRecherche = Date.now();
  return "";
}

export class ErreurApi extends Error {
  constructor(message, statut) {
    super(message);
    this.statut = statut;
  }
}

async function requete(methode, chemin, corps, delaiMs = 30000) {
  if (!serveur) throw new ErreurApi("PC introuvable pour le moment.", 0);
  const controleur = new AbortController();
  const minuterie = setTimeout(() => controleur.abort(), delaiMs);
  const entetes = {};
  let body;
  if (corps instanceof FormData) body = corps;
  else if (corps !== undefined) {
    entetes["Content-Type"] = "application/json";
    body = JSON.stringify(corps);
  }
  let r;
  try {
    r = await fetch(`${serveur}${chemin}`, { method: methode, headers: entetes, body, signal: controleur.signal });
  } catch (e) {
    const cause = e?.name === "AbortError" ? "délai dépassé" : e?.message || "réseau";
    throw new ErreurApi(`PC injoignable (${cause}).`, 0);
  } finally {
    clearTimeout(minuterie);
  }
  if (!r.ok) {
    let message = `Erreur ${r.status}`;
    try {
      const d = await r.json();
      if (typeof d.detail === "string") message = d.detail;
    } catch {
      /* pas de JSON */
    }
    throw new ErreurApi(message, r.status);
  }
  return r.json();
}

export const api = {
  get: (c, delai) => requete("GET", c, undefined, delai),
  post: (c, b) => requete("POST", c, b ?? {}),
  put: (c, b) => requete("PUT", c, b),
  del: (c) => requete("DELETE", c),
  envoyer: (c, fd) => requete("POST", c, fd, 120000),
};

export async function serveurJoignable() {
  try {
    await api.get("/api/sante", 4000);
    return true;
  } catch {
    return false;
  }
}

export function qs(params) {
  const p = Object.entries(params)
    .filter(([, v]) => v !== undefined && v !== null && v !== "")
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`);
  return p.length ? `?${p.join("&")}` : "";
}

export const LIBELLES_STATUT = {
  en_file: "En file",
  en_cours: "En cours",
  association_a_valider: "Colonnes à vérifier",
  a_valider: "À valider",
  validee: "Validée",
  rejetee: "Rejetée",
  erreur: "Erreur",
};