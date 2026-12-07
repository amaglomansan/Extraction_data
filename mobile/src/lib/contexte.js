import { createContext, useContext } from "react";

export const Contexte = createContext({
  serveur: "",
  enAttente: 0,
  setServeur: () => {},
});

export const useApp = () => useContext(Contexte);
