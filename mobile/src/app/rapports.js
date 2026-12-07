import { useEffect, useState } from "react";
import { ScrollView, Text, View } from "react-native";
import { api, qs } from "../lib/api";
import { Bouton, Carte, Choix, Erreur, couleurs, s } from "../lib/ui";

function bornesMois(decalage) {
  const d = new Date();
  const debut = new Date(d.getFullYear(), d.getMonth() + decalage, 1);
  const fin = new Date(d.getFullYear(), d.getMonth() + decalage + 1, 0);
  const iso = (x) => `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}-${String(x.getDate()).padStart(2, "0")}`;
  return { debut: iso(debut), fin: iso(fin), libelle: debut.toLocaleDateString("fr-FR", { month: "long", year: "numeric" }) };
}

export default function Rapports() {
  const [liste, setListe] = useState([]);
  const [centres, setCentres] = useState([]);
  const [code, setCode] = useState(null);
  const [centreId, setCentreId] = useState("");
  const [decalage, setDecalage] = useState(0);
  const [rapport, setRapport] = useState(null);
  const [erreur, setErreur] = useState("");

  useEffect(() => {
    api.get("/api/rapports").then((l) => { setListe(l); if (l.length) setCode(l[0].code); }).catch((e) => setErreur(e.message));
    api.get("/api/centres").then(setCentres).catch(() => {});
  }, []);

  const mois = bornesMois(decalage);

  useEffect(() => {
    if (!code) return;
    setErreur("");
    api
      .get(`/api/rapports/${code}${qs({ centre_id: centreId, debut: mois.debut, fin: mois.fin })}`)
      .then(setRapport)
      .catch((e) => setErreur(e.message));
  }, [code, centreId, mois.debut, mois.fin]);

  const cellule = { width: 78, padding: 6, borderWidth: 1, borderColor: couleurs.bord, textAlign: "right" };
  const libelle = { width: 220, padding: 6, borderWidth: 1, borderColor: couleurs.bord };

  return (
    <ScrollView style={s.ecran} contentContainerStyle={s.contenu}>
      <Carte>
        <Choix libelle="Rapport" valeur={code} onChange={setCode} options={liste.map((r) => ({ valeur: r.code, libelle: r.titre }))} />
        <Choix libelle="Centre" valeur={centreId} onChange={setCentreId} options={[{ valeur: "", libelle: "Tous les centres" }, ...centres.map((c) => ({ valeur: c.id, libelle: c.nom }))]} />
        <View style={[s.ligne, { justifyContent: "space-between" }]}>
          <Bouton petit titre="◀ Mois précédent" onPress={() => setDecalage(decalage - 1)} />
          <Text style={{ fontWeight: "600" }}>{mois.libelle}</Text>
          <Bouton petit titre="Suivant ▶" onPress={() => setDecalage(decalage + 1)} desactive={decalage >= 0} />
        </View>
      </Carte>
      <Erreur message={erreur} />
      {rapport && (
        <>
          <Text style={s.sousTitre}>{rapport.titre}</Text>
          <Text style={s.discret}>{rapport.nb_consultations} ligne(s) validée(s)</Text>
          {rapport.avertissements.map((a) => <Text key={a} style={{ color: couleurs.attention, marginTop: 4 }}>{a}</Text>)}
          <ScrollView horizontal style={{ marginTop: 10 }}>
            <View style={{ backgroundColor: "white" }}>
              <View style={{ flexDirection: "row", backgroundColor: "#cfe8dc" }}>
                <Text style={[libelle, { fontWeight: "700" }]}>Indicateurs</Text>
                {rapport.colonnes.map((c) => <Text key={c} style={[cellule, { fontWeight: "700", textAlign: "center" }]}>{c}</Text>)}
              </View>
              {rapport.lignes.map((l, i) =>
                l.section ? (
                  <Text key={i} style={{ padding: 6, fontWeight: "700", backgroundColor: "#f2f7f5" }}>{l.section}</Text>
                ) : (
                  <View key={i} style={{ flexDirection: "row" }}>
                    <Text style={libelle}>{l.libelle}</Text>
                    {l.valeurs.map((v, k) => <Text key={k} style={cellule}>{v}</Text>)}
                    <Text style={[cellule, { fontWeight: "700" }]}>{l.total}</Text>
                  </View>
                )
              )}
            </View>
          </ScrollView>
        </>
      )}
    </ScrollView>
  );
}
