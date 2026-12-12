#!/usr/bin/env node
/**
 * Pilote `web/js/app.js` hors navigateur pour le mode simple.
 *
 * Verifie le rendu reel de la couche d'affichage : la ligne d'etat, le bandeau
 * de probleme avec l'action et les lignes de journal concernees, le journal de
 * 5 lignes et son detail, la memoire du choix d'interface et les deux boutons
 * qui appellent les fonctions Eel existantes.
 *
 * Le DOM, `localStorage` et `eel` sont simules : aucun serveur, aucun Eel reel.
 * Sortie JSON sur stdout ; les assertions sont dans tests/test_gui_simple_mode.py.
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

const eel = new Proxy(
  {},
  {
    get(_cible, nom) {
      if (nom === "then") return undefined;
      if (nom === "expose") return () => {};
      return (...args) => {
        appels.push([String(nom), args]);
        return () => Promise.resolve({});
      };
    },
  }
);

const bootstrap = {
  Modal: {
    getOrCreateInstance() {
      return { show() {}, hide() {}, dispose() {} };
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

// Le faux DOM ne concatene pas les enfants : le texte d'un noeud est la somme
// de ses feuilles, dans l'ordre d'insertion.
function texteDe(noeud) {
  if (!noeud) return "";
  if (noeud.children && noeud.children.length) {
    return noeud.children.map(texteDe).join("");
  }
  return noeud.textContent || "";
}

function childrenText(id) {
  return (getElement(id).children || []).map(texteDe);
}

function lignesDe(id) {
  return (getElement(id).children || []).map(ligne => ({
    texte: ligne.textContent,
    className: ligne.className,
  }));
}

function conteneurs(etats) {
  return Object.keys(etats).map(app => ({
    id: `container-${app}`,
    label: `Conteneur ${app}`,
    state: etats[app],
    label_state: etats[app] === "ok" ? "OK" : "Bloqué",
    cause: etats[app] === "ok" ? "" : `Le conteneur fabsuite-${app}-1 n'est pas démarré.`,
    detail: "",
    buttons: [],
  }));
}

const sains = {
  fabhome: "ok",
  fabtrack: "ok",
  pretgo: "ok",
  fabboard: "ok",
  fabinventory: "ok",
};

const rapportSain = {
  state: "ok",
  label_state: "OK",
  summary: "OK",
  generated_at: "2026-12-12T18:06:00+01:00",
  counts: { total: 7, blocked: 0, attention: 0, ok: 7 },
  checks: [
    {
      id: "backup",
      label: "Sauvegarde vérifiée",
      state: "ok",
      label_state: "OK",
      cause: "",
      detail:
        "4 snapshot(s) valide(s), dernier /home/fablab/backups/suite-2026-12-12-180400 (il y a 2 h).",
      buttons: [],
    },
    ...conteneurs(sains),
  ],
};

const rapportProbleme = {
  state: "blocked",
  label_state: "Bloqué",
  summary: "Bloqué : 2 contrôle(s) à corriger.",
  generated_at: "2026-12-12T18:06:00+01:00",
  counts: { total: 7, blocked: 2, attention: 0, ok: 5 },
  checks: [
    {
      id: "backup",
      label: "Sauvegarde vérifiée",
      state: "blocked",
      label_state: "Bloqué",
      cause: "Aucun snapshot valide n'existe : la mise à jour s'arrête.",
      action:
        "Clique sur « Relancer la sauvegarde ». Une fois le snapshot valide, relance « Mettre à jour ». " +
        "Si tu choisis de continuer sans sauvegarde vérifiée, utilise le bouton dédié.",
      detail: "",
      buttons: [],
    },
    ...conteneurs({ ...sains, fabtrack: "blocked" }).map(controle =>
      controle.id === "container-fabtrack"
        ? {
            ...controle,
            cause: "Le conteneur fabsuite-fabtrack-1 n'est pas démarré (état « exited »).",
            action:
              "Clique sur « Redémarrer Fabtrack » : le conteneur repart avec sa configuration actuelle. " +
              "S'il ne redémarre pas, consulte ses journaux dans « Espace & maintenance ».",
          }
        : controle
    ),
  ],
};

const journal = [
  ["18h04 sauvegarde suite-2026-12-12-180400 verifiee (sha256 OK)", "log_ok"],
  ["18h05 audit serveur : 0 erreur", "log_ok"],
  ["18h05 sauvegarde ok", "log_ok"],
  ["18h06 controle sante : 0 blocage", "log_info"],
  ["18h06 canal stable : rien a faire", "log_normal"],
  ["18h07 test complementaire A", "log_normal"],
  ["18h07 test complementaire B", "log_normal"],
  ["[ERREUR] fabsuite-fabtrack-1 est arrete (Exited (1))", "log_err"],
  ["[ERREUR] sauvegarde impossible : aucun snapshot valide", "log_err"],
];

const scenarios = {};

// 1. Etat normal.
contexte.setInterfaceMode(false, false);
journal.forEach(([ligne, tag]) => contexte.log_append(ligne, tag));
contexte.setSimpleChannel("bêta");
contexte.renderHealthReport(rapportSain);
scenarios.normal = {
  corps: document.body.className,
  canal: getElement("simpleChannel").textContent,
  etat: getElement("simpleStatusText").textContent,
  aide: getElement("simpleStatusHint").textContent,
  etatClass: getElement("simpleStatus").className,
  icone: getElement("simpleStatusIcon").textContent,
  alerte: getElement("simpleAlert").className,
  alerteVisible: !getElement("simpleAlert").classList.contains("d-none"),
  apercu: lignesDe("simpleJournalLines"),
  titreBoutonJournal: getElement("simpleJournalToggle").textContent,
  titreMiseAJour: getElement("simpleUpdate").title,
};

// 2. Detail du journal d'un clic.
contexte.toggleSimpleJournal();
scenarios.journalOuvert = {
  ouvert: !getElement("simpleJournalFull").classList.contains("d-none"),
  lignes: lignesDe("simpleJournalFull"),
  titreBoutonJournal: getElement("simpleJournalToggle").textContent,
  aria: getElement("simpleJournalToggle").getAttribute("aria-expanded"),
};
contexte.toggleSimpleJournal();
scenarios.journalReferme = {
  ferme: getElement("simpleJournalFull").classList.contains("d-none"),
  titreBoutonJournal: getElement("simpleJournalToggle").textContent,
};

// 3. Probleme simule : sauvegarde en echec et app arretee.
contexte.renderHealthReport(rapportProbleme);
scenarios.probleme = {
  etat: getElement("simpleStatusText").textContent,
  etatClass: getElement("simpleStatus").className,
  icone: getElement("simpleStatusIcon").textContent,
  alerteVisible: !getElement("simpleAlert").classList.contains("d-none"),
  alerteClass: getElement("simpleAlert").className,
  alerte: childrenText("simpleAlert"),
};

// 3 bis. Un blocage et plusieurs avertissements : les deux comptent, le
// bandeau annonce le total et signale ce qui reste dans l'interface avancee.
const rapportMixte = {
  state: "blocked",
  label_state: "Bloqué",
  summary: "Bloqué : 1 contrôle.",
  generated_at: "2026-12-12T18:06:00+01:00",
  counts: { total: 7, blocked: 1, attention: 5, ok: 1 },
  checks: [
    {
      id: "backup",
      label: "Sauvegarde vérifiée",
      state: "blocked",
      label_state: "Bloqué",
      cause: "Aucun snapshot valide n'existe.",
      action: "Clique sur « Relancer la sauvegarde ».",
      detail: "",
      buttons: [],
    },
    {
      id: "offsite",
      label: "Copie hors-site",
      state: "attention",
      label_state: "Attention",
      cause: "La dernière copie hors-site date de 9 jours.",
      action: "Clique sur « Récupérer la dernière sauvegarde ».",
      detail: "",
      buttons: [],
    },
    ...conteneurs({
      fabhome: "ok",
      fabtrack: "attention",
      pretgo: "attention",
      fabboard: "attention",
      fabinventory: "attention",
    }),
  ],
};
contexte.renderHealthReport(rapportMixte);
scenarios.mixte = {
  etat: getElement("simpleStatusText").textContent,
  alerte: childrenText("simpleAlert"),
  alerteVisible: !getElement("simpleAlert").classList.contains("d-none"),
};

// 3 ter. Versions : quelle version est active, laquelle est la plus
// recente, et ce que cela implique. Memes champs que `beta_status`.
function lireVersions() {
  return {
    actif: getElement("simpleActiveText").textContent,
    point: getElement("simpleActiveDot").className,
    compare: texteDe(getElement("simpleCompare")),
    ecart: getElement("simpleGap").textContent,
    explication: getElement("simpleExplain").textContent,
    classes: (getElement("simpleCompare").children || [])
      .map(noeud => noeud.className)
      .filter(classe => typeof classe === "string" && classe),
  };
}

contexte.setSimpleChannelsFromStatus({
  stable_commit: "0f0fa3d", stable_date: "2026-12-12", stable_installed: true,
  beta_commit: "4f2a9c1", beta_date: "2026-12-11", beta_installed: true,
  beta_containers: 0, beta_ahead: 0, stable_ahead: 1,
});
scenarios.versionsStable = lireVersions();

contexte.setSimpleChannelsFromStatus({
  stable_commit: "0f0fa3d", stable_date: "2026-12-09", stable_installed: true,
  beta_commit: "4f2a9c1", beta_date: "2026-12-12", beta_installed: true,
  beta_containers: 2, beta_ahead: 3, stable_ahead: 0,
});
scenarios.versionsBeta = lireVersions();

contexte.setSimpleChannelsFromStatus({
  stable_commit: "0f0fa3d", stable_date: "2026-12-12", stable_installed: true,
  beta_commit: "0f0fa3d", beta_date: "2026-12-12", beta_installed: true,
  beta_containers: 0, beta_ahead: 0, stable_ahead: 0,
});
scenarios.versionsIdentiques = lireVersions();

contexte.setSimpleChannelsFromStatus({
  stable_commit: "0f0fa3d", stable_date: "2026-12-12", stable_installed: true,
  beta_commit: "", beta_date: "", beta_installed: false,
  beta_containers: 0, beta_ahead: 0, stable_ahead: 0,
});
scenarios.versionsSansBeta = lireVersions();

contexte.setSimpleChannelsFromStatus({ error: "Connexion SSH requise." });
scenarios.versionsNonLues = lireVersions();

// 4. Memoire du choix : cocher puis decocher, sans rechargement.
contexte.setInterfaceMode(true, true);
scenarios.avance = {
  corps: document.body.className,
  memoire: window.localStorage.getItem("fabsuite.modeAvance"),
  simpleCase: getElement("simpleAdvanced").checked,
  menuCase: getElement("sidebarAdvanced").checked,
};
contexte.setInterfaceMode(false, true);
scenarios.retourSimple = {
  corps: document.body.className,
  memoire: window.localStorage.getItem("fabsuite.modeAvance"),
  simpleCase: getElement("simpleAdvanced").checked,
  menuCase: getElement("sidebarAdvanced").checked,
};

// 5. Les deux boutons appellent les fonctions Eel existantes (canal stable).
contexte.setSimpleChannel("stable");
appels.length = 0;
contexte.runSimpleUpdate();
scenarios.miseAJour = {
  appels: appels.map(([nom]) => nom),
  titre: getElement("simpleUpdate").title,
};
appels.length = 0;
contexte.runSimpleBackup();
scenarios.sauvegarde = { appels: appels.map(([nom]) => nom) };

process.stdout.write(JSON.stringify({ scenarios }, null, 2));
