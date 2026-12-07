import { useEffect, useState } from "react";
import { Navigate, NavLink, Route, Routes } from "react-router-dom";
import { api } from "./api";
import Lots from "./pages/Lots";
import NouveauLot from "./pages/NouveauLot";
import Lot from "./pages/Lot";
import AValider from "./pages/AValider";
import Association from "./pages/Association";
import Validation from "./pages/Validation";
import Rapports from "./pages/Rapports";
import Analyses from "./pages/Analyses";
import Exports from "./pages/Exports";

function EtatGemma() {
  const [etat, setEtat] = useState(null);
  useEffect(() => {
    const lire = () => api.get("/api/sante").then(setEtat).catch(() => setEtat({ ok: false }));
    lire();
    const t = setInterval(lire, 30000);
    return () => clearInterval(t);
  }, []);
  if (!etat) return null;
  if (!etat.ok) return <span className="etat etat-ko">Serveur injoignable</span>;
  if (!etat.ollama) return <span className="etat etat-ko">Ollama non lancé</span>;
  if (!etat.modele_present) return <span className="etat etat-ko" title={`ollama pull ${etat.modele}`}>Modèle {etat.modele} absent</span>;
  return <span className="etat etat-ok">Gemma prêt ({etat.modele})</span>;
}

export default function App() {
  return (
    <div className="app">
      <header className="entete">
        <div className="marque">Registres de santé</div>
        <nav>
          <NavLink to="/lots/nouveau">Envoyer des photos</NavLink>
          <NavLink to="/a-valider">À valider</NavLink>
          <NavLink to="/lots" end>Lots</NavLink>
          <NavLink to="/rapports">Rapports</NavLink>
          <NavLink to="/analyses">Analyses</NavLink>
          <NavLink to="/exports">Dataset</NavLink>
        </nav>
        <div className="droite">
          <EtatGemma />
        </div>
      </header>
      <main className="page">
        <Routes>
          <Route path="/" element={<Navigate to="/a-valider" replace />} />
          <Route path="/a-valider" element={<AValider />} />
          <Route path="/lots" element={<Lots />} />
          <Route path="/lots/nouveau" element={<NouveauLot />} />
          <Route path="/lots/:id" element={<Lot />} />
          <Route path="/associations/:id" element={<Association />} />
          <Route path="/pages/:id" element={<Validation />} />
          <Route path="/rapports" element={<Rapports />} />
          <Route path="/analyses" element={<Analyses />} />
          <Route path="/exports" element={<Exports />} />
          <Route path="*" element={<Navigate to="/a-valider" replace />} />
        </Routes>
      </main>
    </div>
  );
}
