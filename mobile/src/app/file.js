import { useEffect, useState } from "react";
import { ScrollView, Text, View } from "react-native";
import { abonner, lire, reessayerErreurs, retirerLot, synchroniser } from "../lib/fileAttente";
import { Bouton, Carte, couleurs, s } from "../lib/ui";

const ETATS = { en_attente: "En attente", envoyee: "Envoyée", erreur: "Erreur" };

export default function FileEnvoi() {
  const [file, setFile] = useState([]);
  const [message, setMessage] = useState("");
  const [encours, setEncours] = useState(false);

  useEffect(() => {
    lire().then(setFile);
    return abonner(setFile);
  }, []);

  const envoyer = async () => {
    setEncours(true);
    setMessage("");
    try {
      const r = await synchroniser();
      setMessage(r.horsLigne ? "PC injoignable. Nouvel essai automatique toutes les 15 secondes." : `${r.envoyees} page(s) envoyée(s).`);
    } catch (e) {
      setMessage(e.message);
    } finally {
      setEncours(false);
    }
  };

  return (
    <ScrollView style={s.ecran} contentContainerStyle={s.contenu}>
      {file.length === 0 && <Text style={s.discret}>Tout a été envoyé. Les pages sont en cours de lecture sur le PC.</Text>}
      {file.map((lot) => (
        <Carte key={lot.id}>
          <Text style={{ fontWeight: "600" }}>{lot.centre.nom} · {lot.modele.nom}</Text>
          <Text style={s.discret}>{new Date(lot.cree_le).toLocaleString("fr-FR")}{lot.lot_serveur ? ` · lot ${lot.lot_serveur}` : ""}</Text>
          {lot.pages.map((p) => (
            <View key={p.ordre} style={{ marginTop: 6 }}>
              <Text style={{ color: p.etat === "erreur" ? couleurs.erreur : couleurs.texte }}>
                Page {p.ordre} ({p.uris.length} photo{p.uris.length > 1 ? "s" : ""}) : {ETATS[p.etat]}
              </Text>
              {p.message ? <Text style={s.discret}>{p.message}</Text> : null}
            </View>
          ))}
          <View style={[s.ligne, { marginTop: 8 }]}>
            {lot.pages.some((p) => p.etat === "erreur") && <Bouton petit titre="Réessayer" onPress={() => reessayerErreurs(lot.id)} />}
            <Bouton petit titre="Supprimer de la file" onPress={() => retirerLot(lot.id)} />
          </View>
        </Carte>
      ))}
      {file.length > 0 && <Bouton primaire titre={encours ? "Envoi…" : "Envoyer maintenant"} desactive={encours} onPress={envoyer} />}
      {message ? <Text style={{ marginTop: 8 }}>{message}</Text> : null}
    </ScrollView>
  );
}
