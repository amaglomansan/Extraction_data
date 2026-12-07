import { useState } from "react";
import { ActivityIndicator, Modal, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";

export const couleurs = {
  primaire: "#0b6e4f",
  fond: "#f4f6f8",
  texte: "#1d2733",
  discret: "#66717d",
  bord: "#d9dee4",
  erreur: "#b42318",
  attention: "#b54708",
};

export const COULEURS_DRAPEAU = {
  illisible: "#fecdca",
  hors_regle: "#fedf89",
  divergence: "#e9d7fe",
  idem_sans_valeur: "#fecdca",
  idem: "#d1e9ff",
  converti_depuis_mois: "#fef0c7",
  corrige: "#d1fadf",
};
const PRIORITE = ["illisible", "hors_regle", "divergence", "idem_sans_valeur", "idem", "converti_depuis_mois", "corrige"];
export function couleurDrapeaux(d) {
  if (!d || !d.length) return "white";
  const p = PRIORITE.find((x) => d.includes(x));
  return p ? COULEURS_DRAPEAU[p] : "white";
}

export function Bouton({ titre, onPress, primaire, desactive, petit, style }) {
  return (
    <Pressable
      onPress={desactive ? undefined : onPress}
      style={({ pressed }) => [
        s.bouton,
        primaire && s.boutonPrimaire,
        petit && s.boutonPetit,
        (desactive || pressed) && { opacity: desactive ? 0.45 : 0.8 },
        style,
      ]}
    >
      <Text style={[s.texteBouton, primaire && { color: "white" }, petit && { fontSize: 14 }]}>{titre}</Text>
    </Pressable>
  );
}

export function Carte({ children, style }) {
  return <View style={[s.carte, style]}>{children}</View>;
}

export function Erreur({ message }) {
  if (!message) return null;
  return <Text style={s.erreur}>{message}</Text>;
}

export function Chargement() {
  return <ActivityIndicator style={{ margin: 24 }} color={couleurs.primaire} />;
}

// Liste de choix simple et fiable (Modal), utilisable dans Expo Go
export function Choix({ libelle, valeur, options, onChange, vide = "— choisir —" }) {
  const [ouvert, setOuvert] = useState(false);
  const courant = options.find((o) => o.valeur === valeur);
  return (
    <View style={{ marginBottom: 12 }}>
      {libelle ? <Text style={s.libelle}>{libelle}</Text> : null}
      <Pressable style={s.champ} onPress={() => setOuvert(true)}>
        <Text style={{ color: courant ? couleurs.texte : couleurs.discret }}>{courant ? courant.libelle : vide}</Text>
      </Pressable>
      <Modal visible={ouvert} transparent animationType="fade" onRequestClose={() => setOuvert(false)}>
        <Pressable style={s.voile} onPress={() => setOuvert(false)}>
          <View style={s.feuille}>
            <ScrollView>
              {options.map((o) => (
                <Pressable
                  key={String(o.valeur)}
                  style={[s.option, o.valeur === valeur && { backgroundColor: "#e6f4ee" }]}
                  onPress={() => {
                    onChange(o.valeur);
                    setOuvert(false);
                  }}
                >
                  <Text>{o.libelle}</Text>
                </Pressable>
              ))}
            </ScrollView>
          </View>
        </Pressable>
      </Modal>
    </View>
  );
}

export const s = StyleSheet.create({
  ecran: { flex: 1, backgroundColor: couleurs.fond },
  contenu: { padding: 16, paddingBottom: 48 },
  titre: { fontSize: 20, fontWeight: "700", color: couleurs.texte, marginBottom: 8 },
  sousTitre: { fontSize: 16, fontWeight: "600", color: couleurs.texte, marginVertical: 8 },
  discret: { color: couleurs.discret },
  libelle: { fontSize: 13, color: couleurs.discret, marginBottom: 4 },
  champ: { borderWidth: 1, borderColor: couleurs.bord, borderRadius: 8, padding: 10, backgroundColor: "white" },
  carte: { backgroundColor: "white", borderRadius: 12, borderWidth: 1, borderColor: couleurs.bord, padding: 14, marginBottom: 12 },
  bouton: {
    borderWidth: 1, borderColor: couleurs.bord, backgroundColor: "white", borderRadius: 10,
    paddingVertical: 12, paddingHorizontal: 16, alignItems: "center", marginVertical: 4,
  },
  boutonPrimaire: { backgroundColor: couleurs.primaire, borderColor: couleurs.primaire },
  boutonPetit: { paddingVertical: 6, paddingHorizontal: 10 },
  texteBouton: { fontSize: 16, color: couleurs.texte, fontWeight: "600" },
  erreur: { color: couleurs.erreur, marginVertical: 8 },
  ligne: { flexDirection: "row", alignItems: "center", gap: 8 },
  voile: { flex: 1, backgroundColor: "rgba(0,0,0,0.35)", justifyContent: "center", padding: 24 },
  feuille: { backgroundColor: "white", borderRadius: 12, maxHeight: "75%", paddingVertical: 6 },
  option: { paddingVertical: 12, paddingHorizontal: 16, borderBottomWidth: 1, borderBottomColor: "#eef1f4" },
  badge: { alignSelf: "flex-start", paddingHorizontal: 8, paddingVertical: 2, borderRadius: 10, backgroundColor: "#eef1f4", overflow: "hidden" },
});
