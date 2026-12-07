import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { api, LIBELLES_DRAPEAU } from "../api";
import { Erreur, ImageAuth, Info, Statut } from "../composants";

const PRIORITE = ["illisible", "hors_regle", "divergence", "idem_sans_valeur", "idem", "converti_depuis_mois", "corrige"];

function classeCellule(drapeaux) {
  if (!drapeaux || drapeaux.length === 0) return "";
  const d = PRIORITE.find((p) => drapeaux.includes(p));
  return d ? `cellule-${d}` : "";
}

function EditeurZones({ page, onEnregistre, onChange }) {
  const [zones, setZones] = useState(page.zones_masquees || []);
  useEffect(() => setZones(page.zones_masquees || []), [page.zones_masquees]);
  useEffect(() => onChange(zones), [zones, onChange]);
  const maj = (i, cle, v) => setZones(zones.map((z, k) => (k === i ? { ...z, [cle]: Number(v) / 100 } : z)));
  return (
    <div className="carte" id="zones">
      <h3>Zones masquées pour l'entraînement</h3>
      <p className="discret">
        Colonnes sensibles : {page.colonnes_sensibles.map((c) => c.entete).join(", ")}. Elles sont cachées dans les images du dataset.
        Réglez la zone rouge sur l'image ci-dessus pour couvrir ces colonnes, puis enregistrez.
        {page.statut === "validee" && " Inutile de revalider la page : la zone sera utilisée au prochain export."}
      </p>
      {zones.length === 0 && (
        <div className="alerte alerte-attention">
          Zone non détectée automatiquement. Définissez-la, sinon cette page sera exclue du dataset.
        </div>
      )}
      {zones.map((z, i) => (
        <div key={i} className="zone">
          <span>Zone {i + 1}</span>
          <label>début {Math.round(z.x0 * 100)} %
            <input type="range" min="0" max="100" step="0.5" value={z.x0 * 100} onChange={(e) => maj(i, "x0", e.target.value)} />
          </label>
          <label>fin {Math.round(z.x1 * 100)} %
            <input type="range" min="0" max="100" step="0.5" value={z.x1 * 100} onChange={(e) => maj(i, "x1", e.target.value)} />
          </label>
          <button onClick={() => setZones(zones.filter((_, k) => k !== i))}>Supprimer</button>
        </div>
      ))}
      <div className="actions">
        <button onClick={() => setZones([...zones, { x0: 0.1, x1: 0.25 }])}>Ajouter une zone</button>
        <button onClick={() => onEnregistre(zones)}>Enregistrer les zones</button>
      </div>
      <ZonesApercu zones={zones} />
    </div>
  );
}

function ZonesApercu({ zones }) {
  return (
    <div className="apercu-zones">
      {zones.map((z, i) => (
        <div key={i} style={{ left: `${z.x0 * 100}%`, width: `${(z.x1 - z.x0) * 100}%` }} />
      ))}
    </div>
  );
}

export default function Validation() {
  const { id } = useParams();
  const naviguer = useNavigate();
  const [page, setPage] = useState(null);
  const [valeurs, setValeurs] = useState({}); // {ligneId: {code: valeur}}
  const [modifiees, setModifiees] = useState(new Set());
  const [toutesColonnes, setToutesColonnes] = useState(false);
  const [grand, setGrand] = useState(false);
  const [motif, setMotif] = useState("");
  const [erreur, setErreur] = useState("");
  const [message, setMessage] = useState("");
  const [encours, setEncours] = useState(false);
  const [zonesEdition, setZonesEdition] = useState(null);
  const location = useLocation();

  const appliquer = useCallback((p) => {
    setPage(p);
    setValeurs(Object.fromEntries(p.lignes.map((l) => [l.id, { ...l.valeurs }])));
    setModifiees(new Set());
  }, []);

  useEffect(() => {
    api.get(`/api/pages/${id}`).then(appliquer).catch((e) => setErreur(e.message));
  }, [id, appliquer]);

  // Lien depuis l'onglet Dataset : aller directement au réglage de la zone
  useEffect(() => {
    if (page && location.hash === "#zones") setTimeout(() => document.getElementById("zones")?.scrollIntoView(), 100);
  }, [page, location.hash]);

  const colonnes = useMemo(() => {
    if (!page) return [];
    if (toutesColonnes) return page.modele.colonnes;
    return page.modele.colonnes.filter((c) => page.colonnes_mappees.includes(c.code));
  }, [page, toutesColonnes]);

  if (!page) return <Erreur message={erreur} />;

  const editable = page.statut === "a_valider" || page.statut === "validee";
  const aMasquer = page.colonnes_sensibles && page.colonnes_sensibles.length > 0;
  const nbDouteuses = page.lignes.reduce(
    (n, l) => n + Object.values(l.drapeaux || {}).filter((d) => d.some((x) => ["illisible", "hors_regle", "divergence", "idem_sans_valeur"].includes(x))).length,
    0
  );

  const changer = (ligneId, code, v) => {
    setValeurs({ ...valeurs, [ligneId]: { ...valeurs[ligneId], [code]: v } });
    setModifiees(new Set([...modifiees, ligneId]));
  };

  const corrections = () =>
    [...modifiees].map((lid) => ({ id: lid, valeurs: valeurs[lid] }));

  const action = async (fn, texte) => {
    setErreur("");
    setMessage("");
    setEncours(true);
    try {
      const r = await fn();
      if (r && r.lignes) appliquer(r);
      if (texte) setMessage(texte);
      return r;
    } catch (e) {
      setErreur(e.message);
    } finally {
      setEncours(false);
    }
  };

  const enregistrer = () => action(() => api.put(`/api/pages/${id}/lignes`, { lignes: corrections() }), "Corrections enregistrées.");
  const valider = async () => {
    const r = await action(() => api.post(`/api/pages/${id}/valider`, { lignes: corrections() }), "Page validée.");
    if (r) naviguer("/a-valider");
  };
  const ajouter = () => action(async () => {
    if (modifiees.size) await api.put(`/api/pages/${id}/lignes`, { lignes: corrections() });
    return api.post(`/api/pages/${id}/lignes`);
  });
  const supprimer = (lid) => action(async () => {
    if (modifiees.size) await api.put(`/api/pages/${id}/lignes`, { lignes: corrections().filter((c) => c.id !== lid) });
    return api.del(`/api/lignes/${lid}`);
  });
  const rejeter = async () => {
    const r = await action(() => api.post(`/api/pages/${id}/rejeter`, { motif }));
    if (r) naviguer("/a-valider");
  };
  const relancer = async (etape) => {
    const r = await action(() => api.post(`/api/pages/${id}/relancer`, { etape }));
    if (r) naviguer(`/lots/${page.lot_id}`);
  };
  const enregistrerZones = async (zones) => {
    setErreur("");
    try {
      const p = await api.put(`/api/pages/${id}/zones`, { zones });
      setPage((ancienne) => ({ ...ancienne, zones_masquees: p.zones_masquees }));
      setMessage("Zones enregistrées.");
    } catch (e) {
      setErreur(e.message);
    }
  };

  return (
    <>
      <div className="titre-page">
        <h1>
          Lot {page.lot_id} · page {page.ordre} <Statut statut={page.statut} />
        </h1>
        <Link to={`/lots/${page.lot_id}`}>Retour au lot</Link>
      </div>
      <p className="discret">
        {page.centre.nom} · {page.modele.nom} · {page.lignes.length} ligne(s)
        {page.duree_traitement_s ? ` · lue en ${page.duree_traitement_s} s` : ""}
      </p>
      {page.erreur && <Erreur message={page.erreur} />}
      {nbDouteuses > 0 && <Info>{nbDouteuses} cellule(s) à vérifier (surlignées). Survolez une cellule pour voir la lecture de Gemma.</Info>}

      <div className={`cadre-image ${grand ? "grand" : ""}`} onClick={() => setGrand(!grand)} title="Cliquer pour agrandir / réduire">
        <ImageAuth src={`/api/pages/${id}/image`} alt="Page du registre" />
        {aMasquer && <ZonesApercu zones={zonesEdition ?? page.zones_masquees} />}
      </div>

      <div className="legende">
        <span className="cellule-illisible">Illisible</span>
        <span className="cellule-hors_regle">Hors règle</span>
        <span className="cellule-divergence">Deux lectures différentes</span>
        <span className="cellule-idem">Idem (repris du dessus)</span>
        <span className="cellule-corrige">Corrigé</span>
        <label className="case">
          <input type="checkbox" checked={toutesColonnes} onChange={(e) => setToutesColonnes(e.target.checked)} />
          Afficher toutes les colonnes du formulaire
        </label>
      </div>

      <div className="defilement">
        <table className="tableau tableau-saisie">
          <thead>
            <tr>
              <th>#</th>
              {colonnes.map((c) => <th key={c.code} title={c.description || ""}>{c.libelle}</th>)}
              <th>Autres colonnes</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {page.lignes.map((l) => (
              <tr key={l.id}>
                <td>{l.ordre}</td>
                {colonnes.map((c) => {
                  const dr = l.drapeaux?.[c.code];
                  const titre = [
                    l.valeurs_gemma?.[c.code] !== undefined ? `Lu par Gemma : « ${l.valeurs_gemma[c.code]} »` : "",
                    ...(dr || []).map((d) => LIBELLES_DRAPEAU[d] || d),
                  ].filter(Boolean).join("\n");
                  return (
                    <td key={c.code} className={classeCellule(dr)} title={titre}>
                      <input
                        value={valeurs[l.id]?.[c.code] ?? ""}
                        disabled={!editable}
                        onChange={(e) => changer(l.id, c.code, e.target.value)}
                      />
                    </td>
                  );
                })}
                <td className="discret petit">
                  {Object.entries(l.autres || {}).map(([k, v]) => <div key={k}>{k} : {v}</div>)}
                </td>
                <td>{editable && <button className="lien" onClick={() => supprimer(l.id)}>Supprimer</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <Erreur message={erreur} />
      {message && <div className="alerte alerte-succes">{message}</div>}

      {editable && (
        <div className="actions">
          <button onClick={ajouter} disabled={encours}>Ajouter une ligne</button>
          <button onClick={enregistrer} disabled={encours || modifiees.size === 0}>Enregistrer</button>
          <button className="primaire" onClick={valider} disabled={encours}>
            {page.statut === "validee" ? "Valider à nouveau" : "Valider la page"}
          </button>
        </div>
      )}

      {editable && aMasquer && <EditeurZones page={page} onEnregistre={enregistrerZones} onChange={setZonesEdition} />}

      <div className="carte">
        <h3>Autres actions</h3>
        <div className="actions">
          <input placeholder="Motif du rejet (photo floue...)" value={motif} onChange={(e) => setMotif(e.target.value)} />
          <button onClick={rejeter} disabled={encours}>Rejeter la page</button>
          <button onClick={() => relancer("donnees")} disabled={encours}>Relire les lignes</button>
          <button onClick={() => relancer("structure")} disabled={encours}>Relire aussi les colonnes</button>
        </div>
      </div>
    </>
  );
}
