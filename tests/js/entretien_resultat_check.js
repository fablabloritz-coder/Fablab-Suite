#!/usr/bin/env node
/**
 * Pilote fonctionnel de la carte Entretien (`web/js/app.js`).
 *
 * Vérifie que le résultat d'une analyse reste affiché après le rafraîchissement
 * d'état qui suit l'action : sans correctif, `refreshEntretien` réécrivait le
 * message avec le rappel « Le passage automatique n'est pas encore installé »
 * dès que le timer n'était pas posé.
 *
 * Sortie JSON sur stdout ; les assertions sont dans
 * tests/test_entretien_resultat_js.py.
 */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { createFakeDom } = require("./fake_dom");

const appPath = process.argv[2] || path.resolve(__dirname, "../../web/js/app.js");
const appSource = fs.readFileSync(appPath, "utf8");

const fauxDom = createFakeDom();
const { getElement, document, window } = fauxDom;
getElement("entretienStatus").textContent = "";

function text(id) {
  return getElement(id).textContent;
}

const RAPPORT = {
  mode: "analyse",
  date: "2026-12-15T08:40:00+01:00",
  snapshots: {
    total: 8,
    valides: 8,
    invalides: 0,
    age_min_jours: 14,
    a_purger: [],
    purgers: [],
    espace: 0,
  },
  images: { filtre: "168h", images_protegees: 12, espace: 0, fait: false },
  journaux: { taille_max: "300M", espace: 0, fait: false, raison: "" },
  services: { en_echec: [], remis: [], raison: "" },
  refusees: [],
  espace_total: 0,
};

// Etat lu par la carte : le timer d'entretien n'est pas encore installe.
let etat = {
  installed: false,
  active: "",
  enabled: "",
  next: "",
  calendar: "Sun *-*-* 04:00:00",
  invalid_age_days: "14",
  journal_max: "300M",
  dernier: {},
  error: "",
};

let reponseRun = { ok: true, rapport: RAPPORT, action: "" };
let reponseSave = {
  ok: true,
  message: "Réglages enregistrés, prochain passage planifié.",
};

const eel = new Proxy(
  {},
  {
    get(_target, prop) {
      if (typeof prop === "symbol" || prop === "then") return undefined;
      if (prop === "expose") return () => {};
      if (prop === "entretien_status") {
        return () => () => Promise.resolve(etat);
      }
      if (prop === "entretien_run") {
        return () => () => Promise.resolve(reponseRun);
      }
      if (prop === "entretien_save_settings") {
        return () => () => Promise.resolve(reponseSave);
      }
      return () => () => Promise.resolve({});
    },
  },
);

const context = vm.createContext({ document, eel, window });
vm.runInContext(appSource, context, { filename: appPath });
vm.runInContext(
  'currentMode = "ssh"; sshConnected = true; actionsEnabled = true;',
  context,
);

const scenarios = {};

async function attendre() {
  await new Promise((resolve) => setTimeout(resolve, 10));
}

(async () => {
  // 1. Ouverture de la carte, timer non installe : le rappel s'affiche.
  await context.refreshEntretien();
  scenarios.avantAnalyse = {
    texte: text("entretienStatus"),
    badge: text("entretienState"),
  };

  // 2. Analyse : le resultat doit rester apres le rafraichissement qui suit.
  await context.entretienLancer(true);
  await attendre();
  await context.refreshEntretien();
  scenarios.apresAnalyse = {
    texte: text("entretienStatus"),
    badge: text("entretienState"),
  };

  // 3. Enregistrement : le message de succes doit rester lui aussi.
  getElement("entretienAge").value = "21";
  getElement("entretienJournal").value = "500M";
  getElement("entretienHeure").value = "05:30";
  await context.entretienEnregistrer();
  await attendre();
  await context.refreshEntretien();
  scenarios.apresEnregistrement = {
    texte: text("entretienStatus"),
    badge: text("entretienState"),
  };

  // 4. Echec d'analyse : le message d'erreur de l'action reste aussi.
  reponseRun = {
    ok: false,
    message: "Le helper ne repond pas.",
    action: "Reessaie dans un instant.",
  };
  await context.entretienLancer(true);
  await attendre();
  await context.refreshEntretien();
  scenarios.apresEchec = {
    texte: text("entretienStatus"),
    badge: text("entretienState"),
  };

  // 5. Retour en mode Local : le message d'action est efface (SSH requis).
  vm.runInContext('currentMode = "local";', context);
  await context.refreshEntretien();
  scenarios.retourLocal = {
    texte: text("entretienStatus"),
    badge: text("entretienState"),
  };

  process.stdout.write(JSON.stringify({ scenarios }) + "\n");
})().catch((erreur) => {
  process.stderr.write(String((erreur && erreur.stack) || erreur) + "\n");
  process.exitCode = 1;
});
