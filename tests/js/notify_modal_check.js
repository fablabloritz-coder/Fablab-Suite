#!/usr/bin/env node
/**
 * Pilote `web/js/app.js` hors navigateur pour la modale « Canaux d'alerte ».
 *
 * Regression : la carte de sante ouvrait la modale puis lancait le test apres
 * un delai arbitraire de 150 ms, avant la lecture SSH de la configuration
 * enregistree. Le test partait alors avec le format affiche par defaut
 * (« generic ») vers un webhook Discord, qui repond 400, et l'ecran donnait
 * l'impression que les parametres enregistres avaient saute.
 *
 * Le DOM et `eel` sont simules : aucun serveur, aucun envoi. Les assertions
 * sont dans tests/test_notify_alerts.py ; sortie JSON sur stdout.
 */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { createFakeDom } = require("./fake_dom");

const appPath = process.argv[2] || path.resolve(__dirname, "../../web/js/app.js");
const source = fs.readFileSync(appPath, "utf8");

const resultat = { scenarios: {} };

const { document, window } = createFakeDom({ sshButtons: [] });

// `notifyModalVisible` lit `classList.contains("show")` : le faux DOM ne fournit
// que add/remove, et les modales Bootstrap simulees doivent poser la classe.
const elements = new Map();
const baseGet = document.getElementById.bind(document);
function enveloppe(el) {
  if (!el.classList || typeof el.classList.contains !== "function") {
    const classes = new Set();
    el.classList = {
      add: (nom) => classes.add(nom),
      remove: (nom) => classes.delete(nom),
      contains: (nom) => classes.has(nom),
    };
  }
  return el;
}

// Les elements crees par `appendNotifySettings` recoivent leur `id` apres
// creation : on enregistre l'element au moment ou l'id est pose, pour que
// `getElementById` rende bien le bouton et le champ reellement affiches
// (sinon les etats `disabled` observes ne seraient ceux de personne).
const baseCreate = document.createElement.bind(document);
document.createElement = () => {
  const el = baseCreate();
  let identifiant = "";
  Object.defineProperty(el, "id", {
    get: () => identifiant,
    set(valeur) {
      identifiant = String(valeur || "");
      if (identifiant) elements.set(identifiant, el);
    },
  });
  return el;
};

function enveloppeParId(id) {
  if (!elements.has(id)) elements.set(id, baseGet(id));
  return enveloppe(elements.get(id));
}
document.getElementById = enveloppeParId;

const modales = new Map();
const bootstrap = {
  Modal: {
    getOrCreateInstance(el) {
      if (!modales.has(el)) {
        modales.set(el, {
          show() {
            el.classList.add("show");
          },
          hide() {
            el.classList.remove("show");
            el.declencher("hidden.bs.modal");
          },
          dispose() {},
        });
      }
      return modales.get(el);
    },
  },
  Tab: class {
    show() {}
  },
  Collapse: class {
    show() {}
    hide() {}
    static getInstance() {
      return null;
    }
  },
};

const appels = [];
const attentesStatut = [];

function fournirStatut(valeur) {
  const attente = attentesStatut.shift();
  if (attente) attente(valeur);
}

const eel = new Proxy(
  {},
  {
    get(_cible, nom) {
      if (typeof nom === "symbol" || nom === "then") return undefined;
      if (nom === "expose") return () => {};
      return (...args) => {
        appels.push({ nom: String(nom), args });
        if (nom === "notify_status") {
          return () => new Promise((resolve) => attentesStatut.push(resolve));
        }
        if (nom === "notify_test") {
          const selection = args[0] && typeof args[0] === "object" ? args[0] : null;
          return () =>
            Promise.resolve({
              ok: true,
              http_code: 204,
              format: selection ? selection.FABSUITE_NOTIFY_FORMAT : "discord",
              source: selection ? "selection" : "saved",
            });
        }
        return () => Promise.resolve({});
      };
    },
  }
);

const contexte = vm.createContext({
  console,
  document,
  window,
  eel,
  bootstrap,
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

const vider = () => new Promise((resolve) => setImmediate(resolve));
const appelsDe = (nom) => appels.filter((appel) => appel.nom === nom);
const STATUT_DISCORD = {
  webhook: true,
  email: false,
  format: "discord",
  webhook_kind: "discord",
  mention: "none",
  prefix: "[Atelier]",
  suffix: "",
};

(async () => {
  // 1. Clic sur « Envoyer une alerte de test » avant la lecture serveur : le
  // test doit attendre le format enregistre, jamais partir en generic.
  const scenario1 = {};
  contexte.openHealthConfig("notify");
  const boutonTest = document.getElementById("healthNotifyTest");
  scenario1.desactiveAvantLecture = boutonTest.disabled === true;
  const envoi = contexte.sendNotifyTest();
  await vider();
  scenario1.envoisAvantLecture = appelsDe("notify_test").length;
  fournirStatut(STATUT_DISCORD);
  await envoi;
  await vider();
  const tests1 = appelsDe("notify_test");
  scenario1.envois = tests1.length;
  scenario1.formatEnvoye = tests1[0] && tests1[0].args[0]
    ? tests1[0].args[0].FABSUITE_NOTIFY_FORMAT
    : null;
  scenario1.desactiveApresLecture = boutonTest.disabled === true;
  scenario1.select = document.getElementById("healthNotifyFormat").value;
  scenario1.prefixe = document.getElementById("healthNotifyPrefix").value;
  scenario1.placeholder = document.getElementById(
    "healthConfig-FABSUITE_NOTIFY_WEBHOOK_URL"
  ).placeholder;
  scenario1.resultat = document.getElementById("healthNotifyTestResult").textContent;
  resultat.scenarios.clic_avant_lecture = scenario1;

  // 2. Lecture impossible (SSH perdu) : aucun format devine n'est envoye, le
  // helper relit le fichier ; l'ecran dit que la configuration n'a pas ete lue.
  contexte.openHealthConfig("notify");
  fournirStatut({ error: "Connexion perdue : delai depasse" });
  await vider();
  await vider();
  const scenario2 = {};
  scenario2.desactiveApresEchec = document.getElementById("healthNotifyTest").disabled === true;
  await contexte.sendNotifyTest();
  await vider();
  const tests2 = appelsDe("notify_test");
  scenario2.selectionEnvoyee = tests2.length ? tests2[tests2.length - 1].args[0] : "aucun";
  scenario2.aide = document.getElementById("healthNotifyFormatHint").textContent;
  resultat.scenarios.lecture_echouee = scenario2;

  // 3. Enregistrer sans avoir lu le serveur ecraserait « discord » par
  // « generic » : la modale refuse et explique.
  contexte.openHealthConfig("notify");
  await vider();
  await contexte.saveHealthConfig();
  await vider();
  resultat.scenarios.enregistrement_refuse = {
    appelsEnregistrement: appelsDe("health_save_env").length,
    alerte: document.getElementById("alertTitle").textContent,
  };

  process.stdout.write(JSON.stringify(resultat));
})().catch((erreur) => {
  console.error(erreur && erreur.stack ? erreur.stack : String(erreur));
  process.exit(1);
});
