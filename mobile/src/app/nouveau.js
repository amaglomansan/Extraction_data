import { useEffect, useState } from "react";
import { Image, Pressable, ScrollView, Switch, Text, TextInput, View } from "react-native";
import { router } from "expo-router";
import * as ImagePicker from "expo-image-picker";
import AsyncStorage from "@react-native-async-storage/async-storage";
import { api } from "../lib/api";
import { ajouterLot, conserverPhoto, synchroniser } from "../lib/fileAttente";
import { Bouton, Carte, Choix, Erreur, s } from "../lib/ui";

const CLE_CACHE = "cache_centres_modeles";

export default function NouveauLot() {
  const [centres, setCentres] = useState([]);
  const [modeles, setModeles] = useState([]);
  const [centreNom, setCentreNom] = useState("");
  const [modeleCode, setModeleCode] = useState(null);
  const [doubles, setDoubles] = useState(false);
  const [pages, setPages] = useState([]); // [[uri], [uriG, uriD]]
  const [erreur, setErreur] = useState("");
  const [encours, setEncours] = useState(false);

  // Listes chargées depuis le PC, gardées en cache pour travailler hors ligne
  useEffect(() => {
    (async () => {
      try {
        const [c, m] = await Promise.all([api.get("/api/centres", 5000), api.get("/api/modeles", 5000)]);
        setCentres(c);
        setModeles(m);
        await AsyncStorage.setItem(CLE_CACHE, JSON.stringify({ centres: c, modeles: m.map(({ code, nom }) => ({ code, nom })) }));
      } catch {
        const cache = await AsyncStorage.getItem(CLE_CACHE);
        if (cache) {
          const d = JSON.parse(cache);
          setCentres(d.centres);
          setModeles(d.modeles);
        } else {
          // Hors ligne au premier lancement : seuls les formulaires connus sont proposés
          setModeles([
            { code: "consultation_generale", nom: "Registre de consultation générale (curative)" },
            { code: "cpn", nom: "Registre de consultation prénatale (CPN)" },
          ]);
        }
      }
    })();
  }, []);

  const prendre = async (ajouterADerniere = false) => {
    setErreur("");
    const perm = await ImagePicker.requestCameraPermissionsAsync();
    if (!perm.granted) {
      setErreur("Autorisez l'appareil photo dans les réglages du téléphone.");
      return;
    }
    const r = await ImagePicker.launchCameraAsync({ mediaTypes: ["images"], quality: 0.85, exif: false });
    if (r.canceled || !r.assets?.length) return;
    const uri = await conserverPhoto(r.assets[0].uri);
    if (ajouterADerniere && pages.length) {
      const copie = [...pages];
      copie[copie.length - 1] = [copie[copie.length - 1][0], uri];
      setPages(copie);
    } else setPages([...pages, [uri]]);
  };

  const galerie = async () => {
    setErreur("");
    const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], allowsMultipleSelection: true, quality: 0.85 });
    if (r.canceled || !r.assets?.length) return;
    const uris = [];
    for (const a of r.assets) uris.push(await conserverPhoto(a.uri));
    if (doubles) {
      const nouvelles = [];
      for (let i = 0; i < uris.length; i += 2) nouvelles.push(uris.slice(i, i + 2));
      setPages([...pages, ...nouvelles]);
    } else setPages([...pages, ...uris.map((u) => [u])]);
  };

  const retirer = (i) => setPages(pages.filter((_, k) => k !== i));

  const envoyer = async () => {
    setErreur("");
    const modele = modeles.find((m) => m.code === modeleCode);
    if (doubles && pages.some((p) => p.length !== 2)) {
      setErreur("Mode pages doubles : chaque page doit avoir sa photo de droite.");
      return;
    }
    setEncours(true);
    try {
      await ajouterLot({ centre: { nom: centreNom.trim().replace(/\s+/g, " ") }, modele: { code: modele.code, nom: modele.nom }, pages });
      synchroniser().catch(() => {});
      router.replace("/file");
    } catch (e) {
      setErreur(e.message);
    } finally {
      setEncours(false);
    }
  };

  const derniereIncomplete = doubles && pages.length > 0 && pages[pages.length - 1].length === 1;

  return (
    <ScrollView style={s.ecran} contentContainerStyle={s.contenu}>
      <Carte>
        <Text style={s.libelle}>Nom du centre de santé</Text>
        <TextInput style={s.champ} value={centreNom} onChangeText={setCentreNom} placeholder="Ex. CMS de Bè" />
        <View style={[s.ligne, { flexWrap: "wrap", marginVertical: 6 }]}>
          {centres
            .filter((c) => !centreNom.trim() || c.nom.toLowerCase().includes(centreNom.trim().toLowerCase()))
            .slice(0, 6)
            .map((c) => (
              <Pressable key={c.id} onPress={() => setCentreNom(c.nom)} style={[s.badge, { paddingVertical: 6, paddingHorizontal: 10 }]}>
                <Text>{c.nom}</Text>
              </Pressable>
            ))}
        </View>
        <Choix libelle="Formulaire cible" valeur={modeleCode} onChange={setModeleCode} options={modeles.map((m) => ({ valeur: m.code, libelle: m.nom }))} />
        <View style={[s.ligne, { justifyContent: "space-between" }]}>
          <Text style={{ flex: 1 }}>Pages doubles en deux photos (gauche puis droite)</Text>
          <Switch value={doubles} onValueChange={setDoubles} />
        </View>
      </Carte>

      {pages.map((p, i) => (
        <Carte key={i}>
          <View style={[s.ligne, { justifyContent: "space-between" }]}>
            <Text style={{ fontWeight: "600" }}>Page {i + 1}</Text>
            <Bouton petit titre="Retirer" onPress={() => retirer(i)} />
          </View>
          <View style={[s.ligne, { marginTop: 8 }]}>
            {p.map((uri, k) => (
              <View key={uri} style={{ alignItems: "center" }}>
                <Image source={{ uri }} style={{ width: 130, height: 100, borderRadius: 6 }} />
                {doubles && <Text style={s.discret}>{k === 0 ? "Gauche" : "Droite"}</Text>}
              </View>
            ))}
          </View>
        </Carte>
      ))}

      {derniereIncomplete ? (
        <Bouton primaire titre="Photographier la page de DROITE" onPress={() => prendre(true)} />
      ) : (
        <Bouton primaire titre={doubles ? "Photographier une page de GAUCHE" : "Prendre une photo"} onPress={() => prendre(false)} />
      )}
      <Bouton titre="Choisir dans la galerie" onPress={galerie} />
      <Erreur message={erreur} />
      <Bouton
        primaire
        titre={encours ? "Ajout…" : `Envoyer ${pages.length} page(s)`}
        desactive={encours || !centreNom.trim() || !modeleCode || pages.length === 0}
        onPress={envoyer}
      />
      <Text style={[s.discret, { marginTop: 8 }]}>
        Si le PC n'est pas joignable, les photos restent dans le téléphone et partent automatiquement dès que le Wi-Fi du centre est disponible.
      </Text>
    </ScrollView>
  );
}
