import { useState } from "react";
import { ScrollView, Text, TextInput } from "react-native";
import { router } from "expo-router";
import { api, definirServeur } from "../lib/api";
import { useApp } from "../lib/contexte";
import { Bouton, Carte, Erreur, s } from "../lib/ui";

export default function Reglages() {
  const { serveur, setServeur } = useApp();
  const [adresse, setAdresse] = useState(serveur || "");
  const [erreur, setErreur] = useState("");
  const [info, setInfo] = useState("");
  const [encours, setEncours] = useState(false);

  const enregistrer = async () => {
    setErreur("");
    setInfo("");
    setEncours(true);
    const url = await definirServeur(adresse);
    setServeur(url);
    setAdresse(url);
    try {
      const e = await api.get("/api/sante", 5000);
      setInfo(e.ollama ? "PC joignable. Gemma disponible." : "PC joignable. Ollama n'est pas lancé sur le PC.");
      router.replace("/");
    } catch (x) {
      setErreur(`${x.message} L'adresse est enregistrée : les photos seront envoyées dès que le PC sera joignable.`);
    } finally {
      setEncours(false);
    }
  };

  return (
    <ScrollView style={s.ecran} contentContainerStyle={s.contenu} keyboardShouldPersistTaps="handled">
      <Carte>
        <Text style={s.sousTitre}>Adresse du PC</Text>
        <Text style={s.discret}>
          L'adresse IP du PC sur le Wi-Fi du centre, par exemple 192.168.1.10. Le port 8000 est ajouté automatiquement.
        </Text>
        <TextInput
          style={[s.champ, { marginTop: 8 }]}
          value={adresse}
          onChangeText={setAdresse}
          autoCapitalize="none"
          autoCorrect={false}
          keyboardType="url"
          placeholder="192.168.1.10"
        />
        <Bouton primaire titre={encours ? "Vérification…" : "Enregistrer"} desactive={encours || !adresse.trim()} onPress={enregistrer} />
        {info ? <Text style={{ color: "#05603a" }}>{info}</Text> : null}
      </Carte>
      <Erreur message={erreur} />
    </ScrollView>
  );
}
