import { useCallback, useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { router, useFocusEffect } from "expo-router";
import { api } from "../lib/api";
import { useApp } from "../lib/contexte";
import { couleurs } from "../lib/ui";

function Tuile({ titre, valeur, onPress }) {
  return (
    <Pressable onPress={onPress} style={({ pressed }) => [st.tuile, pressed && { opacity: 0.8 }]}>
      <Text style={st.valeur}>{valeur ?? "–"}</Text>
      <Text style={st.libelleTuile}>{titre}</Text>
    </Pressable>
  );
}

export default function Accueil() {
  const { serveur, enAttente } = useApp();
  const [etat, setEtat] = useState(null);
  const [aValider, setAValider] = useState(null);

  useFocusEffect(
    useCallback(() => {
      if (!serveur) {
        setEtat(null);
        setAValider(null);
        return;
      }
      const charger = () => {
        api.get("/api/sante", 4000).then(setEtat).catch(() => setEtat({ ok: false }));
        api
          .get("/api/pages?statut=association_a_valider,a_valider")
          .then((p) => setAValider(p.length))
          .catch(() => setAValider(null));
      };
      charger();
      const t = setInterval(charger, 8000);
      return () => clearInterval(t);
    }, [serveur])
  );

  let texte, ok = false;
  if (!serveur) texte = "Recherche du PC sur le Wi-Fi…";
  else if (!etat) texte = "Vérification…";
  else if (!etat.ok) texte = "PC hors ligne. Les photos sont gardées.";
  else if (!etat.ollama) texte = "PC connecté. Ollama n'est pas lancé.";
  else if (!etat.modele_present) texte = `PC connecté. Modèle ${etat.modele} absent.`;
  else {
    texte = "PC connecté. Gemma prêt.";
    ok = true;
  }
  const introuvable = !serveur || (etat && !etat.ok);

  return (
    <ScrollView style={{ flex: 1, backgroundColor: couleurs.fond }} contentContainerStyle={st.contenu}>
      <View style={st.pastille}>
        <View style={[st.point, { backgroundColor: ok ? "#12b76a" : couleurs.attention }]} />
        <Text style={[st.texteEtat, { color: ok ? couleurs.primaire : couleurs.attention }]}>{texte}</Text>
      </View>

      <Pressable onPress={() => router.push("/nouveau")} style={({ pressed }) => [st.hero, pressed && { opacity: 0.85 }]}>
        <Text style={st.heroTitre}>Photographier des pages</Text>
        <Text style={st.heroSous}>Prendre ou choisir les photos du registre</Text>
      </Pressable>

      <View style={st.rangee}>
        <Tuile titre="À envoyer" valeur={enAttente} onPress={() => router.push("/file")} />
        <Tuile titre="À valider" valeur={aValider} onPress={() => router.push("/a-valider")} />
      </View>

      <Pressable onPress={() => router.push("/rapports")} style={({ pressed }) => [st.ligneRapports, pressed && { opacity: 0.85 }]}>
        <Text style={st.libelleRapports}>Rapports</Text>
        <Text style={st.fleche}>›</Text>
      </Pressable>

      {introuvable ? (
        <Pressable onPress={() => router.push("/reglages")} style={{ marginTop: 24, alignItems: "center" }}>
          <Text style={st.lien}>PC introuvable ? Saisir l'adresse à la main</Text>
        </Pressable>
      ) : null}
    </ScrollView>
  );
}

const st = StyleSheet.create({
  contenu: { padding: 16, paddingBottom: 48 },
  pastille: {
    flexDirection: "row", alignItems: "center", gap: 8, alignSelf: "flex-start",
    backgroundColor: "white", borderRadius: 20, borderWidth: 1, borderColor: couleurs.bord,
    paddingVertical: 8, paddingHorizontal: 14, marginBottom: 16,
  },
  point: { width: 10, height: 10, borderRadius: 5 },
  texteEtat: { fontSize: 14, fontWeight: "600" },
  hero: { backgroundColor: couleurs.primaire, borderRadius: 16, paddingVertical: 28, paddingHorizontal: 20, marginBottom: 14 },
  heroTitre: { color: "white", fontSize: 22, fontWeight: "700" },
  heroSous: { color: "#cdeadf", fontSize: 14, marginTop: 4 },
  rangee: { flexDirection: "row", gap: 12, marginBottom: 12 },
  tuile: {
    flex: 1, backgroundColor: "white", borderRadius: 14, borderWidth: 1, borderColor: couleurs.bord,
    paddingVertical: 20, alignItems: "center",
  },
  valeur: { fontSize: 32, fontWeight: "700", color: couleurs.primaire },
  libelleTuile: { fontSize: 14, color: couleurs.discret, marginTop: 2 },
  ligneRapports: {
    flexDirection: "row", justifyContent: "space-between", alignItems: "center", backgroundColor: "white",
    borderRadius: 14, borderWidth: 1, borderColor: couleurs.bord, paddingVertical: 18, paddingHorizontal: 18,
  },
  libelleRapports: { fontSize: 16, fontWeight: "600", color: couleurs.texte },
  fleche: { fontSize: 24, color: couleurs.discret },
  lien: { color: couleurs.discret, textDecorationLine: "underline", fontSize: 13 },
});