import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import { date, Erreur, Statut } from "../composants";

export function lienPage(p) {
  if (p.statut === "association_a_valider" && p.association_id) return `/associations/${p.association_id}`;
  return `/pages/${p.id}`;
}

export function libelleAction(statut) {
  if (statut === "association_a_valider") return "Vérifier les colonnes";
  if (statut === "a_valider") return "Valider";
  if (statut === "validee") return "Voir / corriger";
  return "Voir";
}

export default function Lot() {
  const { id } = useParams();
  const [lot, setLot] = useState(null);
  const [erreur, setErreur] = useState("");

  const charger = useCallback(() => api.get(`/api/lots/${id}`).then(setLot).catch((e) => setErreur(e.message)), [id]);

  useEffect(() => {
    charger();
  }, [charger]);

  // Rafraîchit tant que des pages sont en traitement
  useEffect(() => {
    if (!lot) return;
    const enAttente = lot.pages.some((p) => p.statut === "en_file" || p.statut === "en_cours");
    if (!enAttente) return;
    const t = setTimeout(charger, 3000);
    return () => clearTimeout(t);
  }, [lot, charger]);

  const relancer = async (pageId) => {
    try {
      await api.post(`/api/pages/${pageId}/relancer`, { etape: "structure" });
      charger();
    } catch (e) {
      setErreur(e.message);
    }
  };

  if (!lot) return <Erreur message={erreur} />;
  return (
    <>
      <h1>Lot {lot.id}</h1>
      <p className="discret">
        {lot.centre.nom} · {lot.modele.nom} · envoyé le {date(lot.cree_le)} ({lot.source})
      </p>
      <Erreur message={erreur} />
      <table className="tableau">
        <thead>
          <tr><th>Page</th><th>Photos</th><th>Statut</th><th>Durée</th><th></th></tr>
        </thead>
        <tbody>
          {lot.pages.map((p) => (
            <tr key={p.id}>
              <td>{p.ordre}</td>
              <td>{p.nb_images === 2 ? "Gauche + droite" : "1 photo"}</td>
              <td>
                <Statut statut={p.statut} />
                {p.erreur && <div className="texte-erreur">{p.erreur}</div>}
                {p.motif_rejet && <div className="discret">Motif : {p.motif_rejet}</div>}
              </td>
              <td>{p.duree_traitement_s ? `${p.duree_traitement_s} s` : ""}</td>
              <td>
                {["association_a_valider", "a_valider", "validee", "rejetee"].includes(p.statut) && (
                  <Link className="bouton" to={lienPage(p)}>{libelleAction(p.statut)}</Link>
                )}
                {["erreur", "rejetee"].includes(p.statut) && (
                  <button onClick={() => relancer(p.id)}>Relancer</button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
