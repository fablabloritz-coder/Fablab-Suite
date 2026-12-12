#!/usr/bin/env node
/**
 * Pilote le rendu du moteur de reparation du mode simple.
 *
 * Le DOM et Eel sont simules : aucun serveur. Le pilote verifie qu'un seul
 * probleme est en grand, que les autres restent en une ligne, qu'une
 * reparation faite tout seul est dite, et qu'une reparation qui demande un
 * accord affiche le bon bouton.
 */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { createFakeDom } = require("./fake_dom");

const appPath = process.argv[2] || path.resolve(__dirname, "../../web/js/app.js");
const source = fs.readFileSync(appPath, "utf8");
const fauxDom = createFakeDom();
const { document, window, getElement } = fauxDom;

const eel = new Proxy(
  {},
  {
    get(_cible, nom) {
      if (nom === "then") return undefined;
      if (nom === "expose") return () => {};
      return () => () => Promise.resolve({});
    },
  }
);

const contexte = vm.createContext({
  console,
  document,
  window,
  eel,
  bootstrap: {
    Modal: { getOrCreateInstance: () => ({ show() {}, hide() {}, dispose() {} }) },
    Tab: class { show() {} },
    Collapse: class { static getInstance() { return null; } },
  },
  navigator: { clipboard: { writeText: () => Promise.resolve() } },
  setTimeout: () => 0,
  clearTimeout: () => {},
  setInterval: () => 0,
  clearInterval: () => {},
  Promise,
  Date,
  JSON,
  Object,
  Array,
  String,
  Number,
  Math,
  RegExp,
});

vm.runInContext(source, contexte, { filename: appPath });

function texteDe(noeud) {
  if (!noeud) return "";
  if (noeud.children && noeud.children.length) {
    return noeud.children.map(texteDe).join("");
  }
  return noeud.textContent || "";
}

function texte(id) {
  return texteDe(getElement(id));
}

function lignes(id) {
  return (getElement(id).children || []).map(texteDe);
}

const scenarios = {};

// 1. Un probleme repare tout seul : bandeau vert, phrase claire.
contexte.renderSimpleRepair({
  state: "ok",
  problems: [],
  main: null,
  others: [],
  repaired: [
    { id: "docker-engine", message: "Le moteur des applications a été relancé." },
  ],
});
scenarios.repare = {
  visible: !getElement("simpleRepair").classList.contains("d-none"),
  classe: getElement("simpleRepair").className,
  badge: getElement("simpleRepairBadge").textContent,
  main: texte("simpleRepairMain"),
  repare: texte("simpleRepairRepaired"),
};

// 2. Un probleme qui demande une decision : disque plein, action avancee.
contexte.renderSimpleRepair({
  state: "blocked",
  problems: [
    {
      id: "disk-full",
      severity: "blocked",
      title: "Le disque du serveur est presque plein.",
      cause: "Il reste 1 Go libres sur 100 Go (1 %).",
      consequence: "Les sauvegardes et les mises à jour peuvent échouer.",
      action:
        "Ouvre le mode avancé, onglet Nettoyage, pour supprimer les anciennes images et les conteneurs arrêtés. Je ne supprime rien tout seul.",
      auto: false,
      confirm: "",
      details: [],
    },
  ],
  main: null,
  others: [],
  repaired: [],
});
scenarios.decision = {
  badge: getElement("simpleRepairBadge").textContent,
  main: texte("simpleRepairMain"),
  boutons: lignes("simpleRepairActions"),
};

// 3. Plusieurs problemes : un en grand, les autres en une ligne.
contexte.renderSimpleRepair({
  state: "blocked",
  problems: [
    {
      id: "app-stopped-fabtrack",
      severity: "blocked",
      title: "L'application Fabtrack est arrêtée.",
      cause: "Le conteneur fabsuite-fabtrack-1 n'est pas démarré.",
      consequence: "Les utilisateurs ne peuvent pas ouvrir Fabtrack.",
      action: "Je la redémarre une fois, puis je revérifie.",
      auto: true,
      confirm: "",
      details: [],
    },
    {
      id: "disk-full",
      severity: "blocked",
      title: "Le disque du serveur est presque plein.",
      cause: "Il reste 1 Go libres.",
      consequence: "Les sauvegardes peuvent échouer.",
      action: "Ouvre le mode avancé.",
      auto: false,
      confirm: "",
      details: [],
    },
    {
      id: "ports-conflict",
      severity: "attention",
      title: "Deux installations veulent le même port.",
      cause: "Le port 3001 est demandé deux fois.",
      consequence: "Une installation peut ne pas démarrer.",
      action: "Ouvre le mode avancé.",
      auto: false,
      confirm: "",
      details: [],
    },
  ],
  main: null,
  others: [],
  repaired: [],
});
scenarios.plusieurs = {
  badge: getElement("simpleRepairBadge").textContent,
  compte: getElement("simpleRepairCount").textContent,
  autres: lignes("simpleRepairOthers"),
};

// 4. Une application ne repond plus : accord demande avant le redemarrage.
contexte.renderSimpleRepair({
  state: "blocked",
  problems: [
    {
      id: "app-unresponsive-fabtrack",
      severity: "blocked",
      title: "L'application Fabtrack ne répond plus.",
      cause: "Le conteneur tourne, mais l'application ne répond pas.",
      consequence: "Les utilisateurs voient une erreur.",
      action: "Redémarrer les applications ? Ça prend une minute.",
      auto: false,
      confirm: "Redémarrer les applications ? Ça prend une minute.",
      details: [],
    },
  ],
  main: null,
  others: [],
  repaired: [],
});
scenarios.confirmation = {
  main: texte("simpleRepairMain"),
  boutons: lignes("simpleRepairActions"),
};

process.stdout.write(JSON.stringify({ scenarios }));
