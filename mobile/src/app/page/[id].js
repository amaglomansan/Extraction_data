// Validation ligne par ligne : une carte = une ligne, avec l'image au-dessus des champs.
import { useEffect, useMemo, useState } from "react";
import { Image, KeyboardAvoidingView, Platform, ScrollView, Text, TextInput, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { api, urlServeur } from "../../lib/api";
import { Bouton, Carte, Chargement, couleurDrapeaux, Erreur, s } from "../../lib/ui";

const LIBELLES = {
  illisible: "illisible",
  hors_regle: "hors règle",
  idem: "idem (repris du dessus)",
  idem_sans_valeur: "idem sans valeur",
  divergence: "deux lectures différentes",
  converti_depuis_mois: "converti depuis des mois",
  corrige: "corrigé",
};
const HAUTEUR_IMAGE = 230;

function ImageLigne({ ligneId }) {
  const uri = `${urlServeur()}/api/lignes/${ligneId}/image`;
  const [ratio, setRatio] = useState(2.2);
  useEffect(() => {
    Image.getSize(uri, (w, h) => h && setRatio(w / h), () => {});
  }, [uri]);
  return (
    <ScrollView horizontal style={{ backgroundColor: "#222", borderRadius: 8, marginBottom: 10 }}>
      <Image source={{ uri }} style={{ height: HAUTEUR_IMAGE, width: HAUTEUR_IMAGE * ratio }} resizeMode="contain" />
    </ScrollView>
  );
}

export default function ValidationPage() {
  const { id } = useLocalSearchParams();
  const [page, setPage] = useState(null);
  const [valeurs, setValeurs] = useState({});
  const [modifiees, setModifiees] = useState([]);
  const [index, setIndex] = useState(0);
  const [erreur, setErreur] = useState("");
  const [encours, setEncours] = useState(false);

  const appliquer = (p) => {
    setPage(p);
    setValeurs(Object.fromEntries(p.lignes.map((l) => [l.id, { ...l.valeurs }])));
    setModifiees([]);
    setIndex((i) => Math.min(i, Math.max(0, p.lignes.length - 1)));
  };

  useEffect(() => {
    api.get(`/api/pages/${id}`).then(appliquer).catch((e) => setErreur(e.message));
  }, [id]);

  const colonnes = useMemo(
    () => (page ? page.modele.colonnes.filter((c) => page.colonnes_mappees.includes(c.code)) : []),
    [page]
  );

  if (!page) return erreur ? <Erreur message={erreur} /> : <Chargement />;

  const ligne = page.lignes[index];
  const corrections = () => modifiees.map((lid) => ({ id: lid, valeurs: valeurs[lid] }));
  const changer = (code, v) => {
    setValeurs({ ...valeurs, [ligne.id]: { ...valeurs[ligne.id], [code]: v } });
    if (!modifiees.includes(ligne.id)) setModifiees([...modifiees, ligne.id]);
  };

  const action = async (fn) => {
    setErreur("");
    setEncours(true);
    try {
      return await fn();
    } catch (e) {
      setErreur(e.message);
      return null;
    } finally {
      setEncours(false);
    }
  };

  const enregistrer = () => action(async () => appliquer(await api.put(`/api/pages/${id}/lignes`, { lignes: corrections() })));
  const valider = async () => {
    const r = await action(() => api.post(`/api/pages/${id}/valider`, { lignes: corrections() }));
    if (r) router.back();
  };
  const ajouter = () =>
    action(async () => {
      if (modifiees.length) await api.put(`/api/pages/${id}/lignes`, { lignes: corrections() });
      const p = await api.post(`/api/pages/${id}/lignes`);
      appliquer(p);
      setIndex(p.lignes.length - 1);
    });
  const supprimer = () =>
    action(async () => {
      if (modifiees.length) await api.put(`/api/pages/${id}/lignes`, { lignes: corrections().filter((c) => c.id !== ligne.id) });
      appliquer(await api.del(`/api/lignes/${ligne.id}`));
    });

  const nbDouteuses = page.lignes.reduce(
    (n, l) => n + Object.values(l.drapeaux || {}).filter((d) => d.some((x) => ["illisible", "hors_regle", "divergence", "idem_sans_valeur"].includes(x))).length,
    0
  );

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
      <ScrollView style={s.ecran} contentContainerStyle={s.contenu} keyboardShouldPersistTaps="handled">
        <Text style={s.discret}>
          Lot {page.lot_id} · page {page.ordre} · {page.centre.nom} · {nbDouteuses} cellule(s) à vérifier
        </Text>

        {page.lignes.length === 0 ? (
          <Text style={{ marginVertical: 12 }}>Aucune ligne lue. Ajoutez une ligne ou rejetez la page depuis le web.</Text>
        ) : (
          <Carte style={{ marginTop: 10 }}>
            <View style={[s.ligne, { justifyContent: "space-between", marginBottom: 8 }]}>
              <Bouton petit titre="◀" desactive={index === 0} onPress={() => setIndex(index - 1)} />
              <Text style={{ fontWeight: "700" }}>Ligne {index + 1} / {page.lignes.length}</Text>
              <Bouton petit titre="▶" desactive={index >= page.lignes.length - 1} onPress={() => setIndex(index + 1)} />
            </View>
            <ImageLigne ligneId={ligne.id} />
            {colonnes.map((c) => {
              const dr = ligne.drapeaux?.[c.code];
              const lu = ligne.valeurs_gemma?.[c.code];
              return (
                <View key={c.code} style={{ marginBottom: 10 }}>
                  <Text style={s.libelle}>{c.libelle}</Text>
                  <TextInput
                    style={[s.champ, { backgroundColor: couleurDrapeaux(dr) }]}
                    value={valeurs[ligne.id]?.[c.code] ?? ""}
                    onChangeText={(v) => changer(c.code, v)}
                    autoCorrect={false}
                  />
                  {dr?.length ? (
                    <Text style={[s.discret, { fontSize: 12 }]}>
                      {dr.map((d) => LIBELLES[d] || d).join(" · ")}
                      {lu !== undefined && lu !== "" ? ` · lu : « ${lu} »` : ""}
                    </Text>
                  ) : null}
                </View>
              );
            })}
            {Object.keys(ligne.autres || {}).length > 0 && (
              <Text style={s.discret}>Autres : {Object.entries(ligne.autres).map(([k, v]) => `${k} : ${v}`).join(" · ")}</Text>
            )}
            <Bouton petit titre="Supprimer cette ligne" onPress={supprimer} desactive={encours} />
          </Carte>
        )}

        <Erreur message={erreur} />
        <Bouton titre="Ajouter une ligne" onPress={ajouter} desactive={encours} />
        <Bouton titre="Enregistrer" onPress={enregistrer} desactive={encours || modifiees.length === 0} />
        <Bouton primaire titre={encours ? "Patientez…" : "Valider la page"} onPress={valider} desactive={encours} />
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
