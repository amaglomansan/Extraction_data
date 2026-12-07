import { useEffect, useState } from "react";
import { Image, ScrollView, Text } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { api, urlServeur } from "../../lib/api";
import { Bouton, Carte, Chargement, Choix, Erreur, s } from "../../lib/ui";

export default function Association() {
  const { id } = useLocalSearchParams();
  const [a, setA] = useState(null);
  const [cibles, setCibles] = useState({});
  const [erreur, setErreur] = useState("");
  const [encours, setEncours] = useState(false);

  useEffect(() => {
    api
      .get(`/api/associations/${id}`)
      .then((d) => {
        setA(d);
        setCibles(Object.fromEntries(d.correspondances.map((c) => [c.index, c.cible || ""])));
      })
      .catch((e) => setErreur(e.message));
  }, [id]);

  if (!a) return erreur ? <Erreur message={erreur} /> : <Chargement />;

  const options = [{ valeur: "", libelle: "— aucune (garder dans « autres ») —" }, ...a.modele.colonnes.map((c) => ({ valeur: c.code, libelle: c.libelle }))];
  const utilisees = Object.values(cibles).filter(Boolean);
  const doublon = utilisees.find((c, i) => utilisees.indexOf(c) !== i);

  const valider = async () => {
    setErreur("");
    setEncours(true);
    try {
      await api.put(`/api/associations/${id}`, {
        correspondances: Object.entries(cibles).map(([index, cible]) => ({ index: Number(index), cible: cible || null })),
      });
      router.back();
    } catch (e) {
      setErreur(e.message);
    } finally {
      setEncours(false);
    }
  };

  return (
    <ScrollView style={s.ecran} contentContainerStyle={s.contenu}>
      <Text style={s.discret}>Formulaire inconnu : indiquez où va chaque colonne dans « {a.modele.nom} ». Il sera reconnu automatiquement ensuite.</Text>
      {a.page_id && (
        <Image
          source={{ uri: `${urlServeur()}/api/pages/${a.page_id}/image` }}
          style={{ width: "100%", height: 220, marginVertical: 10, backgroundColor: "#222" }}
          resizeMode="contain"
        />
      )}
      {a.correspondances.map((c) => (
        <Carte key={c.index}>
          <Text style={{ fontWeight: "600", marginBottom: 6 }}>{c.index + 1}. {c.entete || "(en-tête vide)"}</Text>
          <Choix valeur={cibles[c.index] || ""} options={options} onChange={(v) => setCibles({ ...cibles, [c.index]: v })} />
          {c.certitude === "basse" && <Text style={s.discret}>Gemma n'est pas sûr de cette colonne.</Text>}
        </Carte>
      ))}
      {doublon && <Erreur message="Une même colonne cible est utilisée deux fois." />}
      <Erreur message={erreur} />
      <Bouton primaire titre={encours ? "Validation…" : "Valider et lire les lignes"} desactive={encours || !!doublon || !utilisees.length} onPress={valider} />
    </ScrollView>
  );
}
