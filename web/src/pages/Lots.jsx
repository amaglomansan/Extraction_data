import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, LIBELLES_STATUT } from "../api";
import { date, Erreur } from "../composants";

export default function Lots() {
  const [lots, setLots] = useState([]);
  const [erreur, setErreur] = useState("");
  useEffect(() => {
    api.get("/api/lots").then(setLots).catch((e) => setErreur(e.message));
  }, []);

  return (
    <>
      <div className="titre-page">
        <h1>Lots envoyés</h1>
        <Link className="bouton primaire" to="/lots/nouveau">Envoyer des photos</Link>
      </div>
      <Erreur message={erreur} />
      <table className="tableau">
        <thead>
          <tr>
            <th>N°</th><th>Date</th><th>Centre</th><th>Formulaire</th><th>Source</th><th>Pages</th><th>État</th>
          </tr>
        </thead>
        <tbody>
          {lots.map((l) => (
            <tr key={l.id}>
              <td><Link to={`/lots/${l.id}`}>Lot {l.id}</Link></td>
              <td>{date(l.cree_le)}</td>
              <td>{l.centre.nom}</td>
              <td>{l.modele.nom}</td>
              <td>{l.source}</td>
              <td>{l.nb_pages}</td>
              <td>
                {Object.entries(l.statuts).map(([s, n]) => (
                  <span key={s} className={`badge badge-${s}`}>{LIBELLES_STATUT[s] || s} : {n}</span>
                ))}
              </td>
            </tr>
          ))}
          {lots.length === 0 && (
            <tr><td colSpan={7} className="discret">Aucun lot pour le moment.</td></tr>
          )}
        </tbody>
      </table>
    </>
  );
}
