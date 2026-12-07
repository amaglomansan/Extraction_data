import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { Erreur, useCentresEtModeles } from "../composants";

function Miniature({ fichier }) {
  const [url, setUrl] = useState(null);
  useEffect(() => {
    const u = URL.createObjectURL(fichier);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [fichier]);
  return url ? <img className="miniature" src={url} alt={fichier.name} /> : null;
}

export default function NouveauLot() {
  const { centres, modeles } = useCentresEtModeles();
  const [centreNom, setCentreNom] = useState("");
  const [modele, setModele] = useState("");
  const [doubles, setDoubles] = useState(false);
  const [fichiers, setFichiers] = useState([]);
  const [progression, setProgression] = useState(null);
  const [resultats, setResultats] = useState([]);
  const [erreur, setErreur] = useState("");
  const naviguer = useNavigate();

  // Une page = 1 photo, ou 2 photos consécutives (gauche puis droite)
  const pages = useMemo(() => {
    if (!doubles) return fichiers.map((f) => [f]);
    const p = [];
    for (let i = 0; i < fichiers.length; i += 2) p.push(fichiers.slice(i, i + 2));
    return p;
  }, [fichiers, doubles]);

  const deplacer = (i, sens) => {
    const copie = [...fichiers];
    const j = i + sens;
    if (j < 0 || j >= copie.length) return;
    [copie[i], copie[j]] = [copie[j], copie[i]];
    setFichiers(copie);
  };

  const envoyer = async () => {
    setErreur("");
    setResultats([]);
    if (doubles && fichiers.length % 2 === 1) {
      setErreur("Mode pages doubles : il faut un nombre pair de photos (gauche puis droite).");
      return;
    }
    try {
      const lot = await api.post("/api/lots", { centre_nom: centreNom.trim(), modele_code: modele, source: "web" });
      const res = [];
      for (let i = 0; i < pages.length; i++) {
        setProgression({ fait: i, total: pages.length });
        const fd = new FormData();
        pages[i].forEach((f) => fd.append("images", f, f.name));
        try {
          await api.envoyer(`/api/lots/${lot.id}/pages`, fd);
          res.push({ page: i + 1, ok: true });
        } catch (e) {
          res.push({ page: i + 1, ok: false, message: e.message });
        }
        setResultats([...res]);
      }
      setProgression({ fait: pages.length, total: pages.length });
      if (res.every((r) => r.ok)) naviguer(`/lots/${lot.id}`);
      else setResultats([...res, { lot: lot.id }]);
    } catch (e) {
      setErreur(e.message);
    }
  };

  const lotCree = resultats.find((r) => r.lot);

  return (
    <>
      <h1>Envoyer des photos</h1>
      <div className="carte formulaire">
        <label>
          Nom du centre de santé
          <input
            list="centres-connus"
            value={centreNom}
            onChange={(e) => setCentreNom(e.target.value)}
            placeholder="Ex. CMS de Bè"
          />
          <datalist id="centres-connus">
            {centres.map((c) => <option key={c.id} value={c.nom} />)}
          </datalist>
        </label>
        <label>
          Formulaire cible
          <select value={modele} onChange={(e) => setModele(e.target.value)}>
            <option value="">— choisir —</option>
            {modeles.map((m) => <option key={m.code} value={m.code}>{m.nom}</option>)}
          </select>
        </label>
        <label className="case">
          <input type="checkbox" checked={doubles} onChange={(e) => setDoubles(e.target.checked)} />
          Pages doubles prises en deux photos (gauche puis droite)
        </label>
        <label>
          Photos (une ou plusieurs)
          <input type="file" accept="image/*" multiple onChange={(e) => setFichiers(Array.from(e.target.files || []))} />
        </label>
      </div>

      {pages.length > 0 && (
        <>
          <h2>{pages.length} page(s) à envoyer</h2>
          <div className="grille-pages">
            {pages.map((p, i) => (
              <div key={i} className="carte page-a-envoyer">
                <div className="discret">Page {i + 1}</div>
                <div className="miniatures">
                  {p.map((f, k) => {
                    const index = doubles ? i * 2 + k : i;
                    return (
                      <div key={f.name + k}>
                        <Miniature fichier={f} />
                        <div className="discret">{doubles ? (k === 0 ? "Gauche" : "Droite") : f.name}</div>
                        <div className="petits-boutons">
                          <button onClick={() => deplacer(index, -1)} title="Avancer">◀</button>
                          <button onClick={() => deplacer(index, 1)} title="Reculer">▶</button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        </>
      )}

      <Erreur message={erreur} />
      {progression && <p>Envoi : {progression.fait} / {progression.total}</p>}
      {resultats.filter((r) => !r.ok && !r.lot).map((r) => (
        <div key={r.page} className="alerte alerte-erreur">Page {r.page} : {r.message}</div>
      ))}
      {lotCree && <p><Link to={`/lots/${lotCree.lot}`}>Voir le lot {lotCree.lot}</Link></p>}

      <button className="primaire" disabled={!centreNom.trim() || !modele || pages.length === 0 || (progression && progression.fait < progression.total)} onClick={envoyer}>
        Envoyer
      </button>
    </>
  );
}
