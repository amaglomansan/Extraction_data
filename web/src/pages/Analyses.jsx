import { useEffect, useState } from "react";
import { api, qs, telecharger } from "../api";
import { Erreur, useCentresEtModeles } from "../composants";

const PAR_PAGE = 100;

export default function Analyses() {
  const { centres, modeles } = useCentresEtModeles();
  const [modele, setModele] = useState("");
  const [colonne, setColonne] = useState("");
  const [centreId, setCentreId] = useState("");
  const [debut, setDebut] = useState("");
  const [fin, setFin] = useState("");
  const [comptage, setComptage] = useState(null);
  const [lignes, setLignes] = useState(null);
  const [decalage, setDecalage] = useState(0);
  const [erreur, setErreur] = useState("");

  useEffect(() => {
    if (!modele && modeles.length) setModele(modeles[0].code);
  }, [modeles, modele]);

  const colonnes = modeles.find((m) => m.code === modele)?.colonnes || [];
  const filtres = { modele, centre_id: centreId, debut, fin };

  const compter = async () => {
    setErreur("");
    try {
      setComptage(await api.get(`/api/analyses/compter${qs({ ...filtres, colonne })}`));
    } catch (e) {
      setErreur(e.message);
    }
  };

  const voirLignes = async (dec = 0) => {
    setErreur("");
    try {
      setLignes(await api.get(`/api/analyses/lignes${qs({ ...filtres, limit: PAR_PAGE, offset: dec })}`));
      setDecalage(dec);
    } catch (e) {
      setErreur(e.message);
    }
  };

  return (
    <>
      <h1>Analyses</h1>
      <p className="discret">Fonctionne pour tout formulaire : comptez les valeurs d'une colonne ou consultez les lignes validées.</p>
      <div className="carte filtres">
        <label>Formulaire
          <select value={modele} onChange={(e) => { setModele(e.target.value); setColonne(""); setComptage(null); setLignes(null); }}>
            {modeles.map((m) => <option key={m.code} value={m.code}>{m.nom}</option>)}
          </select>
        </label>
        <label>Centre
          <select value={centreId} onChange={(e) => setCentreId(e.target.value)}>
            <option value="">Tous</option>
            {centres.map((c) => <option key={c.id} value={c.id}>{c.nom}</option>)}
          </select>
        </label>
        <label>Du <input type="date" value={debut} onChange={(e) => setDebut(e.target.value)} /></label>
        <label>Au <input type="date" value={fin} onChange={(e) => setFin(e.target.value)} /></label>
      </div>

      <div className="carte filtres">
        <label>Colonne à compter
          <select value={colonne} onChange={(e) => setColonne(e.target.value)}>
            <option value="">— choisir —</option>
            {colonnes.map((c) => <option key={c.code} value={c.code}>{c.libelle}</option>)}
          </select>
        </label>
        <button className="primaire" disabled={!colonne} onClick={compter}>Compter</button>
        <button onClick={() => voirLignes(0)}>Voir les lignes validées</button>
        <button onClick={() => telecharger(`/api/analyses/lignes.csv${qs(filtres)}`, `lignes_${modele}.csv`).catch((e) => setErreur(e.message))}>
          Télécharger les lignes (CSV)
        </button>
      </div>
      <Erreur message={erreur} />

      {comptage && (
        <table className="tableau etroit">
          <thead><tr><th>Valeur</th><th>Nombre</th><th>%</th></tr></thead>
          <tbody>
            {comptage.valeurs.map((v) => (
              <tr key={v.valeur}>
                <td>{v.valeur}</td>
                <td className="nombre">{v.nombre}</td>
                <td className="nombre">{comptage.total ? Math.round((100 * v.nombre) / comptage.total) : 0}</td>
              </tr>
            ))}
            <tr className="total"><td>Total</td><td className="nombre">{comptage.total}</td><td></td></tr>
          </tbody>
        </table>
      )}

      {lignes && (
        <>
          <p className="discret">{lignes.total} ligne(s). Affichage {decalage + 1} à {Math.min(decalage + PAR_PAGE, lignes.total)}.</p>
          <div className="defilement">
            <table className="tableau petit">
              <thead><tr>{lignes.colonnes.map((c) => <th key={c.code}>{c.libelle}</th>)}</tr></thead>
              <tbody>
                {lignes.lignes.map((l) => (
                  <tr key={l.id}>{lignes.colonnes.map((c) => <td key={c.code}>{l.valeurs[c.code]}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="actions">
            <button disabled={decalage === 0} onClick={() => voirLignes(Math.max(0, decalage - PAR_PAGE))}>Précédent</button>
            <button disabled={decalage + PAR_PAGE >= lignes.total} onClick={() => voirLignes(decalage + PAR_PAGE)}>Suivant</button>
          </div>
        </>
      )}
    </>
  );
}
