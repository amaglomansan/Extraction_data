import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { Erreur, ImageAuth, Info } from "../composants";

export default function Association() {
  const { id } = useParams();
  const [a, setA] = useState(null);
  const [cibles, setCibles] = useState({});
  const [erreur, setErreur] = useState("");
  const [grand, setGrand] = useState(false);
  const naviguer = useNavigate();

  useEffect(() => {
    api
      .get(`/api/associations/${id}`)
      .then((d) => {
        setA(d);
        setCibles(Object.fromEntries(d.correspondances.map((c) => [c.index, c.cible || ""])));
      })
      .catch((e) => setErreur(e.message));
  }, [id]);

  if (!a) return <Erreur message={erreur} />;

  const utilisees = Object.values(cibles).filter(Boolean);
  const doublons = utilisees.filter((c, i) => utilisees.indexOf(c) !== i);
  const libelle = Object.fromEntries(a.modele.colonnes.map((c) => [c.code, c.libelle]));
  const absentes = a.modele.colonnes.filter((c) => !utilisees.includes(c.code));

  const valider = async () => {
    setErreur("");
    try {
      await api.put(`/api/associations/${id}`, {
        correspondances: Object.entries(cibles).map(([index, cible]) => ({ index: Number(index), cible: cible || null })),
      });
      naviguer("/a-valider");
    } catch (e) {
      setErreur(e.message);
    }
  };

  return (
    <>
      <h1>Vérifier les colonnes</h1>
      <Info>
        Ce formulaire n'est pas encore connu. Vérifiez où va chaque colonne dans « {a.modele.nom} ».
        Une fois validé, ce formulaire sera reconnu automatiquement.
      </Info>
      {a.titre_lu && <p className="discret">Titre lu : {a.titre_lu}</p>}
      {a.page_id && (
        <div className={`cadre-image ${grand ? "grand" : ""}`} onClick={() => setGrand(!grand)} title="Cliquer pour agrandir">
          <ImageAuth src={`/api/pages/${a.page_id}/image`} alt="Page" />
        </div>
      )}
      <table className="tableau">
        <thead>
          <tr><th>#</th><th>Colonne lue sur la photo</th><th>Colonne du formulaire cible</th><th>Certitude</th></tr>
        </thead>
        <tbody>
          {a.correspondances.map((c) => (
            <tr key={c.index} className={doublons.includes(cibles[c.index]) ? "ligne-erreur" : ""}>
              <td>{c.index + 1}</td>
              <td>{c.entete || <span className="discret">(vide)</span>}</td>
              <td>
                <select value={cibles[c.index] || ""} onChange={(e) => setCibles({ ...cibles, [c.index]: e.target.value })}>
                  <option value="">— aucune (garder dans « autres ») —</option>
                  {a.modele.colonnes.map((col) => (
                    <option key={col.code} value={col.code}>{col.libelle}</option>
                  ))}
                </select>
              </td>
              <td>{c.certitude === "basse" ? <span className="texte-erreur">basse</span> : c.certitude}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {doublons.length > 0 && <Erreur message={`Colonne cible utilisée deux fois : ${[...new Set(doublons)].map((d) => libelle[d]).join(", ")}`} />}
      {absentes.length > 0 && (
        <p className="discret">Restent vides : {absentes.map((c) => c.libelle).join(", ")}.</p>
      )}
      <Erreur message={erreur} />
      <button className="primaire" disabled={doublons.length > 0 || utilisees.length === 0} onClick={valider}>
        Valider et lancer la lecture des lignes
      </button>
    </>
  );
}
