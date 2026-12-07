import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { date, Erreur, Statut } from "../composants";
import { libelleAction, lienPage } from "./Lot";

export default function AValider() {
  const [pages, setPages] = useState([]);
  const [enCours, setEnCours] = useState([]);
  const [erreur, setErreur] = useState("");

  useEffect(() => {
    const charger = () => {
      api.get("/api/pages?statut=association_a_valider,a_valider,erreur").then(setPages).catch((e) => setErreur(e.message));
      api.get("/api/pages?statut=en_file,en_cours").then(setEnCours).catch(() => {});
    };
    charger();
    const t = setInterval(charger, 5000);
    return () => clearInterval(t);
  }, []);

  return (
    <>
      <h1>Pages à traiter</h1>
      <Erreur message={erreur} />
      {enCours.length > 0 && (
        <p className="discret">{enCours.length} page(s) en cours de lecture par Gemma. Cette liste se met à jour toute seule.</p>
      )}
      <table className="tableau">
        <thead>
          <tr><th>Page</th><th>Centre</th><th>Formulaire</th><th>Envoyée le</th><th>Lignes</th><th>Statut</th><th></th></tr>
        </thead>
        <tbody>
          {pages.map((p) => (
            <tr key={p.id}>
              <td><Link to={`/lots/${p.lot_id}`}>Lot {p.lot_id}</Link> · page {p.ordre}</td>
              <td>{p.centre}</td>
              <td>{p.modele}</td>
              <td>{date(p.cree_le)}</td>
              <td>{p.nb_lignes || ""}</td>
              <td>
                <Statut statut={p.statut} />
                {p.erreur && <div className="texte-erreur">{p.erreur}</div>}
              </td>
              <td>
                {p.statut === "erreur" ? (
                  <Link className="bouton" to={`/lots/${p.lot_id}`}>Voir le lot</Link>
                ) : (
                  <Link className="bouton primaire" to={lienPage(p)}>{libelleAction(p.statut)}</Link>
                )}
              </td>
            </tr>
          ))}
          {pages.length === 0 && (
            <tr><td colSpan={7} className="discret">Rien à valider pour le moment.</td></tr>
          )}
        </tbody>
      </table>
    </>
  );
}
