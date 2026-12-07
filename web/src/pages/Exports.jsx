import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, telecharger } from "../api";
import { date, Erreur, Info } from "../composants";

export default function Exports() {
  const [etat, setEtat] = useState(null);
  const [erreur, setErreur] = useState("");
  const [encours, setEncours] = useState(false);

  const charger = () => api.get("/api/exports").then(setEtat).catch((e) => setErreur(e.message));
  useEffect(() => {
    charger();
  }, []);

  const exporter = async () => {
    setErreur("");
    setEncours(true);
    try {
      await api.post("/api/exports");
      await charger();
    } catch (e) {
      setErreur(e.message);
    } finally {
      setEncours(false);
    }
  };

  if (!etat) return <Erreur message={erreur} />;
  return (
    <>
      <h1>Dataset d'entraînement</h1>
      <Info>
        Chaque ligne validée devient un exemple anonymisé. Un zip cumulatif est créé automatiquement
        toutes les {etat.seuil} nouvelles lignes, dans le dossier : <code>{etat.dossier}</code>.
        Envoyez le dernier zip sur Colab ou Kaggle.
      </Info>
      <p>
        Nouvelles lignes depuis le dernier export : <strong>{etat.nouvelles_lignes}</strong> / {etat.seuil}
      </p>
      <button className="primaire" onClick={exporter} disabled={encours}>
        {encours ? "Export en cours…" : "Exporter maintenant"}
      </button>
      <Erreur message={erreur} />
      {etat.pages_exclues.length > 0 && (
        <div className="carte">
          <h2>Pages exclues du dataset ({etat.pages_exclues.reduce((n, p) => n + p.nb_lignes, 0)} lignes)</h2>
          <p className="discret">
            La zone du nom n'a pas été détectée automatiquement. Ouvrez chaque page, réglez la zone rouge sur la colonne du nom,
            enregistrez, puis cliquez sur « Exporter maintenant ». Inutile de revalider la page.
          </p>
          <table className="tableau">
            <thead><tr><th>Page</th><th>Centre</th><th>Lignes</th><th></th></tr></thead>
            <tbody>
              {etat.pages_exclues.map((p) => (
                <tr key={p.page_id}>
                  <td>Lot {p.lot_id} · page {p.ordre}</td>
                  <td>{p.centre}</td>
                  <td className="nombre">{p.nb_lignes}</td>
                  <td><Link className="bouton" to={`/pages/${p.page_id}#zones`}>Régler la zone</Link></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <h2>Exports</h2>
      <table className="tableau">
        <thead>
          <tr><th>Version</th><th>Date</th><th>Lignes</th><th>Images</th><th>Exclues (non anonymisables)</th><th>Déclenchement</th><th></th></tr>
        </thead>
        <tbody>
          {etat.exports.map((e) => (
            <tr key={e.id}>
              <td>{e.fichier}</td>
              <td>{date(e.cree_le)}</td>
              <td className="nombre">{e.nb_lignes}</td>
              <td className="nombre">{e.nb_images}</td>
              <td className="nombre">{e.nb_exclues}</td>
              <td>{e.declenchement}</td>
              <td>
                <button onClick={() => telecharger(`/api/exports/${e.id}/telecharger`, e.fichier).catch((x) => setErreur(x.message))}>
                  Télécharger
                </button>
              </td>
            </tr>
          ))}
          {etat.exports.length === 0 && <tr><td colSpan={7} className="discret">Aucun export pour le moment.</td></tr>}
        </tbody>
      </table>
    </>
  );
}
