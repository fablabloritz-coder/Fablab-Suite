#!/usr/bin/env node
/**
 * Pilote l'écran de chargement du lanceur (démarrage, « Se reconnecter » et
 * ouverture d'une application).
 *
 * Le DOM et Eel sont simulés : aucune connexion réelle, aucun serveur. Le
 * pilote vérifie qu'une étape = une ligne, une coche ✅ quand elle est passée,
 * un symbole d'attente discret sur celle en cours, qu'une vérification de
 * version lente ou en échec devient un avertissement ⚠️ sans bloquer, et que
 * « Se reconnecter » réutilise le même écran avec les mêmes étapes.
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

const minuteries = [];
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
  setTimeout: (fonction, delai) => {
    minuteries.push({ fonction, delai: Number(delai) || 0 });
    return minuteries.length;
  },
  clearTimeout: id => {
    const entree = minuteries[Number(id) - 1];
    if (entree) entree.annule = true;
  },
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
const connexionOk = {
  ok: true,
  raison: "connecte",
  host: "192.168.1.50",
  user: "fablab",
  port: "22",
  message: "Connecté à fablab@192.168.1.50.",
};

function differe() {
  let resoudre;
  let rejeter;
  const promesse = new Promise((ok, ko) => {
    resoudre = ok;
    rejeter = ko;
  });
  return { promesse, resoudre, rejeter };
}

function tick() {
  return new Promise(resoudre => setImmediate(resoudre));
}

function appelsDe(nom) {
  return appels.filter(appel => appel.nom === nom);
}

function texte(id) {
  return getElement(id).textContent || "";
}

function avancerDelais(delaiMinimum) {
  minuteries.forEach(entree => {
    if (entree.fait || entree.annule || entree.delai < delaiMinimum) return;
    entree.fait = true;
    try {
      entree.fonction();
    } catch (e) {
      // Un minuteur de rendu ne doit pas faire echouer le pilote.
    }
  });
}

function reinitialiser() {
  appels.length = 0;
  minuteries.forEach(entree => {
    entree.annule = true;
  });
  vm.runInContext(
    "connexionDemarrageTentee = false; connexionDemarrage = \"aucun\"; " +
      "etapesChargement = []; elementsChargement = {}; sequenceChargement = 0; " +
      "verificationVersionEtat = \"\"; dernierFocusChargement = null; " +
      "dernierEtatPoste = {}; lectureSanteEnCours = null; lastHealthReport = null; " +
      "sshConnected = false; currentMode = \"ssh\";",
    contexte
  );
  ["simpleShell", "appShell", "firstRun"].forEach(id => {
    getElement(id).inert = false;
  });
  const racine = getElement("chargementLanceur");
  racine.classList.add("d-none");
  racine.dataset.app = "suite";
  getElement("chargementEtapes").innerHTML = "";
  getElement("simpleConnState").textContent = "";
  getElement("simpleConnectionState").textContent = "";
  getElement("simpleConnRetry").classList.add("d-none");
  getElement("simpleConnRetry").textContent = "";
  ["simpleConnIndicator", "simpleConnectionIndicator"].forEach(id => {
    getElement(id).classList.add("d-none");
    getElement(id).classList.remove("indicateur--statique");
    getElement(id).textContent = "";
  });
  getElement("boutonOuvrir").classList.remove("bouton-chargement");
}

function lireEcran() {
  return vm.runInContext(
    `(() => {
      const lignes = etapesChargement.map(e => {
        const els = elementsChargement[e.id] || {};
        return {
          id: e.id,
          libelle: e.libelle,
          etat: e.etat,
          detail: e.detail,
          etatSr: els.etatSr ? els.etatSr.textContent : "",
          ico: els.ico ? els.ico.textContent : "",
          icoClasse: els.ico ? els.ico.className : "",
          ligneClasse: els.ligne ? els.ligne.className : "",
          ariaCourant: els.ligne ? els.ligne.getAttribute("aria-current") : "",
        };
      });
      const racine = document.getElementById("chargementLanceur");
      return {
        visible: !racine.classList.contains("d-none"),
        inertSimple: Boolean(document.getElementById("simpleShell").inert),
        app: racine.dataset.app || "",
        titre: (document.getElementById("chargementTitre") || {}).textContent || "",
        marque: (document.getElementById("chargementMarque") || {}).textContent || "",
        nom: (document.getElementById("chargementApp") || {}).textContent || "",
        texte: (document.getElementById("chargementTexte") || {}).textContent || "",
        lignes,
        nombreLignesListe: document.getElementById("chargementEtapes").children.length,
        ariaBusy: racine.getAttribute("aria-busy"),
      };
    })()`,
    contexte
  );
}

const scenarios = {};

async function principal() {
  // 1. Démarrage : l'écran de chargement s'affiche et montre une ligne par
  // étape, l'attente discrète sur la connexion, les autres en attente.
  reinitialiser();
  const ssh = differe();
  const version = differe();
  reponses = {
    get_state: etatRelance,
    connexion_au_demarrage: ssh.promesse,
    launcher_channel_status: version.promesse,
    health_report: new Promise(() => {}),
  };
  const lancement = contexte.restaurerPreferencesDuPoste(etatRelance);
  await tick();
  scenarios.demarrage_connexion = lireEcran();
  // Le backend annonce la session ouverte : la vérification de la version
  // commence, la connexion porte sa coche.
  contexte.set_connection_status("Connecte: fablab@192.168.1.50:22", true);
  ssh.resoudre(connexionOk);
  await tick();
  await tick();
  await tick();
  scenarios.demarrage_version_en_cours = lireEcran();
  // Version lente (backend muet) : l'avertissement arrive au plafond, puis la
  // lecture de santé muette prend aussi son plafond, sans jamais bloquer.
  avancerDelais(4000);
  await tick();
  await tick();
  scenarios.demarrage_suite_en_cours = lireEcran();
  avancerDelais(8000);
  await lancement;
  await tick();
  await tick();
  scenarios.demarrage_lent_fini = lireEcran();
  scenarios.demarrage_lent_ligne = {
    ligne: texte("simpleConnState"),
    indicateurLigne: !getElement("simpleConnIndicator").classList.contains("d-none"),
  };
  // Après le plafond, le verrou de lecture du canal est libéré : une nouvelle
  // vérification rappelle bien le backend et réussit.
  reponses = Object.assign({}, reponses, {
    launcher_channel_status: { ok: true, channel_label: "stable" },
  });
  const canalRepris = await contexte.refreshChannelCheck();
  scenarios.reprise_canal = {
    appels: appelsDe("launcher_channel_status").length,
    ok: Boolean(canalRepris && canalRepris.ok),
    verrouLibre: vm.runInContext("channelCheckLecture === null", contexte),
    versionEtat: vm.runInContext("verificationVersionEtat", contexte),
  };

  // 2. Démarrage réussi : toutes les étapes portent ✅ puis l'écran se ferme.
  reinitialiser();
  reponses = {
    get_state: etatRelance,
    connexion_au_demarrage: connexionOk,
    launcher_channel_status: { ok: true, channel_label: "stable" },
    health_report: { state: "ok", checks: [] },
  };
  contexte.set_connection_status("Connecte: fablab@192.168.1.50:22", true);
  await contexte.restaurerPreferencesDuPoste(etatRelance);
  await tick();
  await tick();
  await tick();
  scenarios.demarrage_reussi = lireEcran();
  scenarios.demarrage_reussi_ligne = {
    ligne: texte("simpleConnState"),
    boutonCache: getElement("simpleConnRetry").classList.contains("d-none"),
    versionEtat: vm.runInContext("verificationVersionEtat", contexte),
  };

  // 3. Vérification de la version en échec (exception) : avertissement ⚠️
  // dans l'écran, le lanceur continue et se connecte quand même.
  reinitialiser();
  reponses = {
    get_state: etatRelance,
    connexion_au_demarrage: connexionOk,
    launcher_channel_status: Promise.reject(new Error("backend absent")),
    health_report: { state: "attention", checks: [] },
  };
  contexte.set_connection_status("Connecte: fablab@192.168.1.50:22", true);
  await contexte.restaurerPreferencesDuPoste(etatRelance);
  await tick();
  await tick();
  await tick();
  scenarios.version_echec = lireEcran();
  scenarios.version_echec_ligne = {
    ligne: texte("simpleConnState"),
    versionEtat: vm.runInContext("verificationVersionEtat", contexte),
  };

  // 4. Connexion impossible : l'étape porte un avertissement, l'écran se
  // ferme et la phrase existante avec « Se reconnecter » reste.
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
  await tick();
  await tick();
  scenarios.echec_connexion = lireEcran();
  scenarios.echec_connexion_ligne = {
    ligne: texte("simpleConnState"),
    bouton: texte("simpleConnRetry"),
    boutonCache: getElement("simpleConnRetry").classList.contains("d-none"),
  };

  // 5. « Se reconnecter » : même écran, mêmes étapes, titre de reconnexion.
  reinitialiser();
  reponses = {
    get_state: etatRelance,
    connexion_au_demarrage: { ok: false, raison: "injoignable" },
  };
  await contexte.restaurerPreferencesDuPoste(etatRelance);
  await tick();
  const ssh2 = differe();
  reponses = {
    get_state: etatRelance,
    connexion_au_demarrage: ssh2.promesse,
    launcher_channel_status: { ok: true, channel_label: "stable" },
    health_report: { state: "ok", checks: [] },
  };
  const reconnexion = contexte.boutonConnexionDemarrage();
  await tick();
  await tick();
  scenarios.reconnexion_attente = lireEcran();
  contexte.set_connection_status("Connecte: fablab@192.168.1.50:22", true);
  ssh2.resoudre(connexionOk);
  await reconnexion;
  await tick();
  await tick();
  await tick();
  scenarios.reconnexion_finie = lireEcran();
  scenarios.reconnexion_appels = appelsDe("connexion_au_demarrage").length;

  // 6. Mouvement réduit : pas d'anneau animé, le texte « … » le remplace.
  reinitialiser();
  fauxDom.window.matchMedia = () => ({ matches: true });
  const sshReduit = differe();
  reponses = {
    get_state: etatRelance,
    connexion_au_demarrage: sshReduit.promesse,
  };
  const reduit = contexte.restaurerPreferencesDuPoste(etatRelance);
  await tick();
  scenarios.mouvement_reduit = lireEcran();
  sshReduit.resoudre({ ok: false, raison: "injoignable" });
  await reduit;
  await tick();
  delete fauxDom.window.matchMedia;

  // 7. Ouverture d'une application : mêmes étapes, la dernière nomme l'app
  // et l'écran prend sa couleur et son symbole (FabHome jaune 🏠).
  reinitialiser();
  vm.runInContext(
    "sshConnected = true; verificationVersionEtat = \"ok\"; " +
      "lastHealthReport = { state: \"ok\", checks: [] };",
    contexte
  );
  const url = differe();
  reponses = { simple_open_url: url.promesse };
  const ouverture = contexte.ouvrirApplicationDepuisAdresse(
    { id: "fabhome", nom: "FabHome", url: "http://192.168.1.50:3001/" },
    getElement("boutonOuvrir")
  );
  await tick();
  scenarios.ouverture_app = lireEcran();
  scenarios.ouverture_app_appel = appelsDe("simple_open_url").map(a => a.args[0]);
  url.resoudre({ ok: true });
  await ouverture;
  await tick();
  scenarios.ouverture_app_fin = lireEcran();
  avancerDelais(400);
  await tick();
  scenarios.ouverture_app_ferme = lireEcran();

  // 8. Échec d'ouverture : avertissement ⚠️ lisible, puis l'écran se ferme.
  reinitialiser();
  reponses = { simple_open_url: { ok: false, error: "navigateur absent" } };
  await contexte.ouvrirApplicationDepuisAdresse(
    { id: "fabtrack", nom: "FabTrack", url: "http://192.168.1.50:5555/" },
    getElement("boutonOuvrir")
  );
  await tick();
  scenarios.ouverture_echec = lireEcran();
  avancerDelais(1200);
  await tick();
  scenarios.ouverture_echec_ferme = lireEcran();

  // 9. Mode local : aucun serveur à joindre, pas d'écran de chargement.
  reinitialiser();
  reponses = {
    get_state: Object.assign({}, etatRelance, { run_mode: "local" }),
    connexion_au_demarrage: connexionOk,
  };
  await contexte.restaurerPreferencesDuPoste(
    Object.assign({}, etatRelance, { run_mode: "local" })
  );
  await tick();
  scenarios.mode_local = lireEcran();
  scenarios.mode_local_appels = appelsDe("connexion_au_demarrage").length;

  // 10. Identités des cinq applications et libellé « Ouverture de <app>… ».
  scenarios.identites = vm.runInContext(
    "[\"fabhome\", \"fabtrack\", \"pretgo\", \"fabboard\", \"fabinventory\", \"suite\"]" +
      ".map(id => identiteChargement(id))",
    contexte
  );
  scenarios.libelles_app = vm.runInContext(
    "libellesEtapesChargement(\"fabtrack\", \"FabTrack\").map(e => e.libelle)",
    contexte
  );

  process.stdout.write(JSON.stringify({ scenarios }, null, 2));
}

principal().catch(erreur => {
  process.stderr.write(String((erreur && erreur.stack) || erreur) + "\n");
  process.exit(1);
});
