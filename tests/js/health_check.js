#!/usr/bin/env node
/**
 * Pilote `web/js/app.js` hors navigateur pour la carte « Sante de la suite ».
 *
 * Verifie que le rendu reel cree, pour chaque controle bloque, un bouton portant
 * son action, et que ce bouton appelle bien la fonction Eel correspondante.
 * Le DOM et `eel` sont simules : aucun serveur, aucun Eel reel.
 *
 * Sortie JSON sur stdout ; les assertions sont dans tests/test_health_center.py.
 */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { createFakeDom } = require("./fake_dom");

const appPath = process.argv[2] || path.resolve(__dirname, "../../web/js/app.js");
const source = fs.readFileSync(appPath, "utf8");

const { document, window } = createFakeDom({ sshButtons: [] });
const appels = [];

// `eel.foo(...args)()` : la fonction retournee est le vrai appel asynchrone.
const eel = new Proxy(
  {},
  {
    get(_cible, nom) {
      if (nom === "expose") return () => {};
      return (...args) => {
        appels.push([String(nom), args]);
        return () => Promise.resolve({});
      };
    },
  }
);

const modales = new Map();
const bootstrap = {
  Modal: {
    getOrCreateInstance(el) {
      if (!modales.has(el)) {
        modales.set(el, { show() {}, hide() {}, dispose() {} });
      }
      return modales.get(el);
    },
  },
  Tab: class { show() {} },
  Collapse: class { show() {} hide() {} static getInstance() { return null; } },
};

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

// Fixture de secours si aucun rapport reel n'est fourni. Le test Python
// passe la sortie de `build_health_report` pour verifier le vrai contrat.
const fixtureParDefaut = {
  state: "blocked",
  label_state: "Bloque",
  summary: "Bloque : 1 controle(s) a corriger avant de continuer.",
  generated_at: "2026-12-07T14:05:00+01:00",
  env_file: "/opt/fabsuite/fabsuite-ubuntu.env",
  checks: [
    {
      id: "backup",
      label: "Sauvegarde verifiee",
      state: "blocked",
      label_state: "Bloque",
      cause: "Aucun snapshot valide n'existe.",
      action: "Clique sur Relancer la sauvegarde.",
      detail: "",
      buttons: [
        { id: "backup", label: "Relancer la sauvegarde", danger: false, confirm: "", arg: "" },
        {
          id: "update-no-backup",
          label: "Mettre a jour sans sauvegarde verifiee",
          danger: true,
          confirm: "Cette derogation demande une confirmation explicite.",
          arg: "",
        },
      ],
    },
    {
      id: "container-fabtrack",
      label: "Conteneur Fabtrack",
      state: "blocked",
      label_state: "Bloque",
      cause: "Le conteneur fabsuite-fabtrack-1 n'est pas demarre.",
      action: "Clique sur Redémarrer Fabtrack.",
      detail: "",
      buttons: [
        {
          id: "restart-container",
          label: "Redémarrer Fabtrack",
          danger: false,
          confirm: "Redémarrer le conteneur ?",
          arg: "fabsuite-fabtrack-1",
        },
      ],
    },
    {
      id: "timer-backup",
      label: "Sauvegarde planifiee",
      state: "attention",
      label_state: "Attention",
      cause: "Aucun timer installe.",
      action: "Clique sur Installer le timer de sauvegarde.",
      detail: "",
      buttons: [
        {
          id: "install-backup-timer",
          label: "Installer le timer de sauvegarde",
          danger: false,
          confirm: "",
          arg: "",
        },
      ],
    },
    {
      id: "resources",
      label: "Icones et ressources",
      state: "info",
      label_state: "Information",
      cause: "",
      action: "",
      detail: "Aucune icone personnalisee : ce n'est pas une panne.",
      buttons: [],
    },
  ],
};

const fixturePath = process.argv[3];
const fixture = fixturePath
  ? JSON.parse(fs.readFileSync(fixturePath, "utf8"))
  : fixtureParDefaut;

contexte.renderHealthReport(fixture);

const liste = document.getElementById("healthChecks");
const lignes = liste.children.map(ligne => ({
  check: ligne.dataset.healthCheck,
  className: ligne.className,
  state: (ligne.children[0] && ligne.children[0].children[0].textContent) || "",
  label: (ligne.children[0] && ligne.children[0].children[1].textContent) || "",
  cause: (ligne.children[1] && ligne.children[1].children[0] && ligne.children[1].children[0].textContent) || "",
  buttons: (ligne.children[2] ? ligne.children[2].children : []).map(bouton => ({
    action: bouton.dataset.healthAction,
    vue: bouton.dataset.viewTarget || "",
    arg: bouton.dataset.healthArg,
    label: bouton.textContent,
    danger: /btn-outline-danger/.test(bouton.className),
    confirm: bouton.dataset.healthConfirm || bouton.dataset.confirm || "",
  })),
}));

const resume = document.getElementById("healthSummary");
const dernier = document.getElementById("healthLastRead");

// Un clic sur le premier bouton (sans confirmation) doit appeler action_backup.
contexte
  .runHealthAction({
    dataset: { healthAction: "backup", healthArg: "", healthConfirm: "" },
  })
  .then(() => {
    const sortie = {
      resume: resume.textContent,
      resumeClass: resume.className,
      dernier: dernier.textContent,
      lignes,
      appels: appels.map(([nom, args]) => ({ nom, args })),
    };
    process.stdout.write(JSON.stringify(sortie, null, 2));
  })
  .catch(erreur => {
    process.stderr.write(String(erreur && erreur.stack ? erreur.stack : erreur));
    process.exit(1);
  });
