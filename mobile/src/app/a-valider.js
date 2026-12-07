import { useCallback, useState } from "react";
import { Pressable, RefreshControl, ScrollView, Text } from "react-native";
import { router, useFocusEffect } from "expo-router";
import { api, LIBELLES_STATUT } from "../lib/api";
import { Carte, Erreur, couleurs, s } from "../lib/ui";

export default function AValider() {
  const [pages, setPages] = useState([]);
  const [enCours, setEnCours] = useState(0);
  const [erreur, setErreur] = useState("");
  const [charge, setCharge] = useState(false);

  const charger = useCallback(async () => {
    setCharge(true);
    setErreur("");
    try {
      setPages(await api.get("/api/pages?statut=association_a_valider,a_valider,erreur"));
      setEnCours((await api.get("/api/pages?statut=en_file,en_cours")).length);
    } catch (e) {
      setErreur(e.message);
    } finally {
      setCharge(false);
    }
  }, []);

  useFocusEffect(
    useCallback(() => {
      charger();
      const t = setInterval(charger, 8000);
      return () => clearInterval(t);
    }, [charger])
  );

  const ouvrir = (p) => {
    if (p.statut === "association_a_valider") router.push(`/association/${p.association_id}`);
    else if (p.statut === "a_valider") router.push(`/page/${p.id}`);
  };

  return (
    <ScrollView style={s.ecran} contentContainerStyle={s.contenu} refreshControl={<RefreshControl refreshing={charge} onRefresh={charger} />}>
      <Erreur message={erreur} />
      {enCours > 0 && <Text style={[s.discret, { marginBottom: 8 }]}>{enCours} page(s) en cours de lecture par Gemma…</Text>}
      {pages.length === 0 && !erreur && <Text style={s.discret}>Rien à valider pour le moment.</Text>}
      {pages.map((p) => (
        <Pressable key={p.id} onPress={() => ouvrir(p)}>
          <Carte>
            <Text style={{ fontWeight: "600" }}>Lot {p.lot_id} · page {p.ordre}</Text>
            <Text style={s.discret}>{p.centre} · {p.modele}</Text>
            <Text style={{ marginTop: 4, color: p.statut === "erreur" ? couleurs.erreur : couleurs.attention, fontWeight: "600" }}>
              {LIBELLES_STATUT[p.statut]}{p.nb_lignes ? ` · ${p.nb_lignes} ligne(s)` : ""}
            </Text>
            {p.erreur ? <Text style={s.discret}>{p.erreur}</Text> : null}
          </Carte>
        </Pressable>
      ))}
    </ScrollView>
  );
}
