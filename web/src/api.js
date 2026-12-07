// Petit client pour l'API FastAPI (pas de comptes pour le moment).

export class ErreurApi extends Error {
  constructor(message, statut) {
    super(message);
    this.statut = statut;
  }
}

async function requete(methode, chemin, corps, options = {}) {
  const entetes = {};
  let body;
  if (corps instanceof FormData) body = corps;
  else if (corps !== undefined) {
    entetes["Content-Type"] = "application/json";
    body = JSON.stringify(corps);
  }
  let r;
  try {
    r = await fetch(chemin, { method: methode, headers: entetes, body });
  } catch {
    throw new ErreurApi("Serveur injoignable. Vérifiez que le PC et le backend sont allumés.", 0);
  }
  if (!r.ok) {
    let message = `Erreur ${r.status}`;
    try {
      const d = await r.json();
      if (typeof d.detail === "string") message = d.detail;
      else if (Array.isArray(d.detail)) message = d.detail.map((x) => x.msg).join(" ; ");
    } catch {
      /* réponse non JSON */
    }
    throw new ErreurApi(message, r.status);
  }
  if (options.blob) return r.blob();
  if (r.status === 204) return null;
  return r.json();
}

export const api = {
  get: (c) => requete("GET", c),
  post: (c, b) => requete("POST", c, b ?? {}),
  put: (c, b) => requete("PUT", c, b),
  patch: (c, b) => requete("PATCH", c, b),
  del: (c) => requete("DELETE", c),
  envoyer: (c, formData) => requete("POST", c, formData),
  blob: (c) => requete("GET", c, undefined, { blob: true }),
};

export async function telecharger(chemin, nomFichier) {
  const b = await api.blob(chemin);
  const url = URL.createObjectURL(b);
  const a = document.createElement("a");
  a.href = url;
  a.download = nomFichier;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

export function qs(params) {
  const p = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") p.set(k, v);
  });
  const s = p.toString();
  return s ? `?${s}` : "";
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

export const LIBELLES_DRAPEAU = {
  illisible: "Illisible",
  hors_regle: "Valeur hors règle",
  idem: "Reprise de la ligne du dessus (idem)",
  idem_sans_valeur: "Idem sans valeur au-dessus",
  divergence: "Deux lectures différentes",
  converti_depuis_mois: "Converti depuis des mois",
  corrige: "Corrigé par l'agent",
};
