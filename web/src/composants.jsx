import { useEffect, useState } from "react";
import { api, LIBELLES_STATUT } from "./api";

// Image servie par le backend
export function ImageAuth({ src, alt = "", className, style, onClick }) {
  const [erreur, setErreur] = useState(false);
  useEffect(() => setErreur(false), [src]);
  if (erreur) return <div className="image-vide">Image indisponible</div>;
  return <img src={src} alt={alt} className={className} style={style} onClick={onClick} onError={() => setErreur(true)} />;
}

export function Statut({ statut }) {
  return <span className={`badge badge-${statut}`}>{LIBELLES_STATUT[statut] || statut}</span>;
}

export function Erreur({ message }) {
  if (!message) return null;
  return <div className="alerte alerte-erreur">{message}</div>;
}

export function Info({ children }) {
  return <div className="alerte alerte-info">{children}</div>;
}

export function useCentresEtModeles() {
  const [centres, setCentres] = useState([]);
  const [modeles, setModeles] = useState([]);
  useEffect(() => {
    api.get("/api/centres").then(setCentres).catch(() => {});
    api.get("/api/modeles").then(setModeles).catch(() => {});
  }, []);
  return { centres, modeles };
}

export function date(d) {
  if (!d) return "";
  return new Date(d).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
}
