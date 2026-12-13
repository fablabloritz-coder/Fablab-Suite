#!/usr/bin/env node
/**
 * Pilote la reprise de connexion au lancement.
 *
 * Le DOM et Eel sont simules : aucune connexion reelle. Le pilote verifie
 * qu'un serveur deja garde rouvre la session sans rien taper, que l'ecran
 * garde l'adresse quand le serveur est injoignable, qu'un mot de passe
 * manquant ouvre le formulaire deja rempli, et qu'une seule tentative part.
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

const appels = [];
let reponses = {};

const eel = new Proxy(
  {},
  {
    get(_cible, nom) {
      if (nom === "then") return undefined;
      if (nom === "expose") return () => {};
      return (...args) => () => {
        appels.push({ nom, args });
        return Promise.resolve(
          Object.prototype.hasOwnProperty.call(reponses, nom) ? reponses[nom] : {}
        );
      };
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
    Tab: class {
      show() {}
    },
    Collapse: { getInstance: () => null },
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
  URL,
});

vm.runInContext(source, contexte, { filename: appPath });

const etatRelance = {
  host: "192.168.1.50",
  user: "fablab",
  target: "fablab@192.168.1.50",
  port: "22",
  auth: "key",
  key_path: "C:\\Users\\svc\\.ssh\\fabsuite_ed25519",
  run_mode: "ssh",
  remote_dir: "~/fabsuite",
};

function visible(id) {
  return !getElement(id).classList.contains("d-none");
}

function texte(id) {
  return getElement(id).textContent || "";
}

function appelsDe(nom) {
  return appels.filter(appel => appel.nom === nom);
}

function reinitialiser() {
  appels.length = 0;
  vm.runInContext("connexionDemarrageTentee = false;", contexte);
  ["firstRun", "firstRunConnect", "firstRunChoice"].forEach(id =>
    getElement(id).classList.add("d-none")
  );
  getElement("simpleConnState").textContent = "";
  getElement("simpleConnRetry").classList.add("d-none");
}

const scenarios = {};

async function principal() {
  // 1. Relance : serveur et cle gardes, la session se rouvre seule.
  reinitialiser();
  reponses = {
    get_state: etatRelance,
    connexion_au_demarrage: {
      ok: true,
      raison: "connecte",
      host: "192.168.1.50",
      user: "fablab",
      port: "22",
      message: "Connecté à fablab@192.168.1.50.",
    },
  };
  await contexte.restaurerPreferencesDuPoste(etatRelance);
  scenarios.relance_connecte = {
    appels: appelsDe("connexion_au_demarrage").length,
    ligne: texte("simpleConnState"),
    boutonCache: getElement("simpleConnRetry").classList.contains("d-none"),
    premierEcranCache: !visible("firstRun"),
    adresse: getElement("target").value,
    cle: getElement("keyPath").value,
    mode: vm.runInContext("currentMode", contexte),
  };

  // 2. Serveur eteint : une phrase, l'adresse reste, un geste propose.
  reinitialiser();
  reponses = {
    get_state: etatRelance,
    connexion_au_demarrage: {
      ok: false,
      raison: "injoignable",
      host: "192.168.1.50",
      user: "fablab",
    },
  };
  await contexte.restaurerPreferencesDuPoste(etatRelance);
  scenarios.injoignable = {
    ligne: texte("simpleConnState"),
    boutonCache: getElement("simpleConnRetry").classList.contains("d-none"),
    bouton: texte("simpleConnRetry"),
    premierEcranCache: !visible("firstRun"),
  };

  // 3. Sans cle gardee : le mot de passe est redemande.
  reinitialiser();
  reponses = {
    get_state: etatRelance,
    connexion_au_demarrage: {
      ok: false,
      raison: "mot-de-passe-requis",
      host: "192.168.1.50",
      user: "fablab",
    },
  };
  await contexte.restaurerPreferencesDuPoste(etatRelance);
  scenarios.mot_de_passe = {
    ligne: texte("simpleConnState"),
    boutonCache: getElement("simpleConnRetry").classList.contains("d-none"),
    bouton: texte("simpleConnRetry"),
  };

  // 4. « Se connecter » ouvre le formulaire, deja rempli, mot de passe vide.
  reponses = { get_state: etatRelance };
  await contexte.boutonConnexionDemarrage();
  scenarios.formulaire = {
    premierEcranVisible: visible("firstRun"),
    vueConnexionVisible: visible("firstRunConnect"),
    motDePasseChoisi: Boolean(getElement("firstRunAuthPassword").checked),
    hote: getElement("firstRunHost").value,
    identifiant: getElement("firstRunUser").value,
    motDePasse: getElement("firstRunPassword").value,
  };

  // 4b. Connexion faite a la main : la ligne suit la session.
  reinitialiser();
  reponses = {
    get_state: etatRelance,
    connexion_au_demarrage: { ok: false, raison: "injoignable" },
  };
  await contexte.restaurerPreferencesDuPoste(etatRelance);
  contexte.set_connection_status("Connecte: fablab@192.168.1.50:22", true);
  scenarios.connexion_manuelle = {
    ligne: texte("simpleConnState"),
    boutonCache: getElement("simpleConnRetry").classList.contains("d-none"),
  };

  // 4c. Puis deconnexion : la session est fermee, l'adresse reste.
  contexte.set_connection_status("Non connecte", false);
  scenarios.deconnexion = {
    ligne: texte("simpleConnState"),
    bouton: texte("simpleConnRetry"),
    boutonCache: getElement("simpleConnRetry").classList.contains("d-none"),
  };

  // 5. Une seule tentative par lancement, meme si l'etat est relu.
  reinitialiser();
  reponses = {
    get_state: etatRelance,
    connexion_au_demarrage: { ok: true, raison: "connecte" },
  };
  await contexte.restaurerPreferencesDuPoste(etatRelance);
  await contexte.restaurerPreferencesDuPoste(etatRelance);
  scenarios.une_tentative = {
    appels: appelsDe("connexion_au_demarrage").length,
  };

  // 6. Mode local : aucune tentative SSH.
  reinitialiser();
  reponses = {
    get_state: Object.assign({}, etatRelance, { run_mode: "local" }),
    connexion_au_demarrage: { ok: true, raison: "connecte" },
  };
  await contexte.restaurerPreferencesDuPoste(
    Object.assign({}, etatRelance, { run_mode: "local" })
  );
  scenarios.mode_local = {
    appels: appelsDe("connexion_au_demarrage").length,
    ligne: texte("simpleConnState"),
  };

  process.stdout.write(JSON.stringify({ scenarios }, null, 2));
}

principal().catch(erreur => {
  process.stderr.write(String((erreur && erreur.stack) || erreur) + "\n");
  process.exit(1);
});
