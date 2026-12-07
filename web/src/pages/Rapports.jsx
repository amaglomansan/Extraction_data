import { useEffect, useState } from "react";
import { api, qs, telecharger } from "../api";
import { Erreur, useCentresEtModeles } from "../composants";

function debutMois() {
  const d = new Date();
  return new Date(d.getFullYear(), d.getMonth(), 1).toISOString().slice(0, 10);
}
function finMois() {
  const d = new Date();
  return new Date(d.getFullYear(), d.getMonth() + 1, 0).toISOString().slice(0, 10);
}

export default function Rapports() {
  const { centres } = useCentresEtModeles();
  const [liste, setListe] = useState([]);
  const [code, setCode] = useState("");
  const [centreId, setCentreId] = useState("");
  const [debut, setDebut] = useState(debutMois());
  const [fin, setFin] = useState(finMois());
  const [rapport, setRapport] = useState(null);
  const [erreur, setErreur] = useState("");

  useEffect(() => {
    api.get("/api/rapports").then((l) => {
      setListe(l);
      if (l.length) setCode(l[0].code);
    });
  }, []);

  const params = () => qs({ centre_id: centreId, debut, fin });

  const afficher = async () => {
    setErreur("");
    try {
      setRapport(await api.get(`/api/rapports/${code}${params()}`));
    } catch (e) {
      setErreur(e.message);
    }
  };

  useEffect(() => {
    if (code) afficher();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [code]);

  return (
    <>
      <h1>Rapports</h1>
      <div className="carte filtres">
        <label>Rapport
          <select value={code} onChange={(e) => setCode(e.target.value)}>
            {liste.map((r) => <option key={r.code} value={r.code}>{r.titre}</option>)}
          </select>
        </label>
        <label>Centre
          <select value={centreId} onChange={(e) => setCentreId(e.target.value)}>
            <option value="">Tous les centres</option>
            {centres.map((c) => <option key={c.id} value={c.id}>{c.nom}</option>)}
          </select>
        </label>
        <label>Du <input type="date" value={debut} onChange={(e) => setDebut(e.target.value)} /></label>
        <label>Au <input type="date" value={fin} onChange={(e) => setFin(e.target.value)} /></label>
        <button className="primaire" onClick={afficher}>Afficher</button>
        {rapport && (
          <button onClick={() => telecharger(`/api/rapports/${code}/csv${params()}`, `rapport_${code}.csv`).catch((e) => setErreur(e.message))}>
            Télécharger (CSV)
          </button>
        )}
      </div>
      <Erreur message={erreur} />
      {rapport && (
        <>
          <h2>{rapport.titre}</h2>
          <p className="discret">Calculé sur {rapport.nb_consultations} ligne(s) validée(s).</p>
          {rapport.avertissements.map((a) => <div key={a} className="alerte alerte-attention">{a}</div>)}
          <table className="tableau rapport">
            <thead>
              <tr><th>Indicateurs</th>{rapport.colonnes.map((c) => <th key={c}>{c}</th>)}</tr>
            </thead>
            <tbody>
              {rapport.lignes.map((l, i) =>
                l.section ? (
                  <tr key={i} className="section"><td colSpan={rapport.colonnes.length + 1}>{l.section}</td></tr>
                ) : (
                  <tr key={i}>
                    <td>{l.libelle}</td>
                    {l.valeurs.map((v, k) => <td key={k} className="nombre">{v}</td>)}
                    <td className="nombre total">{l.total}</td>
                  </tr>
                )
              )}
            </tbody>
          </table>
        </>
      )}
    </>
  );
}
