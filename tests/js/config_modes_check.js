#!/usr/bin/env node
/**
 * Pilote `web/js/app.js` hors navigateur pour la fenetre de configuration du
 * centre de controle. Depuis l'interface v2.68, les choix connexion, exposition
 * et domaine se font dans le mode simple, par version : la modale avancee
 * affiche un resume en lecture et un lien vers le mode simple. Les autres
 * reglages (notifications) gardent leurs champs.
 *
 * Le DOM et `eel` sont simules : aucun serveur, aucune ecriture.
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
const elements = new Map();
const crees = [];
const baseCreate = document.createElement.bind(document);
document.createElement = () => {
  const el = baseCreate();
  crees.push(el);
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
const baseGet = document.getElementById.bind(document);
document.getElementById = (id) => {
  if (!elements.has(id)) elements.set(id, baseGet(id));
  return elements.get(id);
};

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

const context = vm.createContext({
  console,
  document,
  window,
  eel: new Proxy(
    {},
    {
      get(_cible, nom) {
        if (typeof nom === "symbol" || nom === "then") return undefined;
        if (nom === "expose") return () => {};
        return () => () => Promise.resolve({});
      },
    }
  ),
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

vm.runInContext(source, context, { filename: appPath });

function rapport(extra) {
  return Object.assign(
    {
      state: "ok",
      label_state: "OK",
      summary: "OK : tous les controles sont au vert.",
      counts: { total: 0, blocked: 0, attention: 0, ok: 0 },
      generated_at: "2026-12-11T10:00:00+01:00",
      env_file: "/opt/fabsuite/fabsuite-ubuntu.env",
      checks: [],
      domaine: "",
      exposition: "local",
      exposition_explicite: false,
      oidc_enabled: false,
      env_error: "",
    },
    extra
  );
}

function chargerRapport(valeur) {
  context.__rapport = valeur;
  vm.runInContext("lastHealthReport = __rapport;", context);
}

function ouvrir(mode, options) {
  crees.length = 0;
  elements.delete("healthConfigSimpleSummary");
  elements.delete("healthConfigGoSimple");
  context.openHealthConfig(mode || "oidc", options);
}

function resume() {
  const bloc = document.getElementById("healthConfigSimpleSummary");
  const texte = bloc && bloc.children && bloc.children[0] ? bloc.children[0].textContent : "";
  const lien = document.getElementById("healthConfigGoSimple");
  return {
    texte,
    lien: lien ? lien.textContent : "",
    boutonsExposition: crees.filter(el => el.dataset && el.dataset.expositionMode).length,
    champs: crees.filter(el => el.dataset && el.dataset.healthKey).map(el => el.dataset.healthKey),
    champDomaine: crees.some(el => el.id === "healthConfig-FABSUITE_DOMAINE"),
  };
}

// 1. Compte local et domaine : resume en lecture, aucun champ de saisie.
chargerRapport(
  rapport({ domaine: "mawheart.fr", exposition: "domaine", oidc_enabled: false })
);
ouvrir("oidc");
resultat.scenarios.resume_local = resume();

// 2. Compte pour tout le monde : le resume le dit aussi.
chargerRapport(
  rapport({ domaine: "mawheart.fr", exposition: "domaine", oidc_enabled: true })
);
ouvrir("oidc");
resultat.scenarios.resume_sso = resume();

// 3. Rapport illisible : resume honnete, toujours sans champ de saisie.
chargerRapport(rapport({ env_error: "lecture impossible" }));
ouvrir("oidc");
resultat.scenarios.resume_illisible = resume();

// 4. Les autres reglages avances gardent leurs champs (notifications).
chargerRapport(rapport({}));
ouvrir("notify");
resultat.scenarios.notify = resume();

process.stdout.write(JSON.stringify(resultat));
