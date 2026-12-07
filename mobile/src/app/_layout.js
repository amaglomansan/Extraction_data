import { useEffect, useState } from "react";
import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { chargerReglages, decouvrirServeur } from "../lib/api";
import { Contexte } from "../lib/contexte";
import { abonner, compterEnAttente, lire, synchroniser } from "../lib/fileAttente";
import { Chargement, couleurs } from "../lib/ui";

export default function Racine() {
  const [pret, setPret] = useState(false);
  const [serveur, setServeur] = useState("");
  const [enAttente, setEnAttente] = useState(0);

  useEffect(() => {
    chargerReglages().then((r) => {
      setServeur(r.serveur);
      setPret(true);
    });
    lire().then((f) => setEnAttente(compterEnAttente(f)));
    return abonner((f) => setEnAttente(compterEnAttente(f)));
  }, []);

  // Cherche le PC tout seul, puis envoie la file dès qu'il est joignable
  useEffect(() => {
    if (!pret) return;
    let actif = true;
    let occupe = false;
    const cycle = async () => {
      if (occupe) return;
      occupe = true;
      try {
        const url = await decouvrirServeur();
        if (!actif || !url) return;
        setServeur(url);
        await synchroniser();
      } catch {
        /* nouvel essai au prochain cycle */
      } finally {
        occupe = false;
      }
    };
    cycle();
    const t = setInterval(cycle, 15000);
    return () => {
      actif = false;
      clearInterval(t);
    };
  }, [pret]);

  if (!pret) return <Chargement />;

  return (
    <Contexte.Provider value={{ serveur, setServeur, enAttente }}>
      <StatusBar style="light" />
      <Stack
        screenOptions={{
          headerStyle: { backgroundColor: couleurs.primaire },
          headerTintColor: "white",
          contentStyle: { backgroundColor: couleurs.fond },
        }}
      >
        <Stack.Screen name="index" options={{ title: "Registres de santé" }} />
        <Stack.Screen name="reglages" options={{ title: "Connexion au PC" }} />
        <Stack.Screen name="nouveau" options={{ title: "Photographier des pages" }} />
        <Stack.Screen name="file" options={{ title: "File d'envoi" }} />
        <Stack.Screen name="a-valider" options={{ title: "Pages à traiter" }} />
        <Stack.Screen name="association/[id]" options={{ title: "Vérifier les colonnes" }} />
        <Stack.Screen name="page/[id]" options={{ title: "Valider la page" }} />
        <Stack.Screen name="rapports" options={{ title: "Rapports" }} />
      </Stack>
    </Contexte.Provider>
  );
}