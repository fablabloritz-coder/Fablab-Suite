#!/usr/bin/env node
/**
 * Pilote fonctionnel de l'etat des etapes de l'onglet Installation.
 *
 * Charge `web/js/app.js` avec un faux DOM et un Eel simule, neutralise le
 * rendu (`refreshInstallFlow`) puis rejoue les transitions : succes, echec
 * apres succes, reprise, action annulee, et reconnaissance du tag `log_err`.
 *
 * Sortie JSON sur stdout ; les assertions sont dans
 * tests/test_installation_flow.py.
 */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { createFakeDom } = require("./fake_dom");

const appPath = process.argv[2] || path.resolve(__dirname, "../../web/js/app.js");
const appSource = fs.readFileSync(appPath, "utf8");

const fauxDom = createFakeDom();
const { document, window } = fauxDom;
const rep = () => () => Promise.resolve({});
const eel = new Proxy({}, { get: () => rep });

const context = vm.createContext({ document, eel, window });
vm.runInContext(appSource, context, { filename: appPath });
// Le rendu DOM n'est pas le sujet : seule la machine d'etat est mesuree.
vm.runInContext("refreshInstallFlow = () => {};", context);

function exec(code) {
  return vm.runInContext(code, context);
}

function finir(cle, echec) {
  exec(
    `installStepPending = { key: ${JSON.stringify(cle)}, started: true, ` +
      `sawError: ${Boolean(echec)} }; finishInstallStep(installStepPending);`,
  );
  return {
    faite: exec(`installStepsDone.has(${JSON.stringify(cle)})`),
    aRevoir: exec(`installStepsFailed.has(${JSON.stringify(cle)})`),
  };
}

function annuler(cle) {
  exec(
    `installStepPending = { key: ${JSON.stringify(cle)}, started: false, ` +
      `sawError: true }; finishInstallStep(installStepPending);`,
  );
  return {
    faite: exec(`installStepsDone.has(${JSON.stringify(cle)})`),
    aRevoir: exec(`installStepsFailed.has(${JSON.stringify(cle)})`),
  };
}

function tagDetecte(tag, demarree) {
  return exec(
    `installStepPending = { key: "audit", started: ${Boolean(demarree)}, ` +
      `sawError: false }; noteInstallStepLog(${JSON.stringify(tag)}); ` +
      `installStepPending.sawError`,
  );
}

const scenarios = {
  succes: finir("audit", false),
  echec_apres_succes: finir("audit", true),
  reprise: finir("audit", false),
  annulation: annuler("upload"),
  tag_erreur: tagDetecte("log_err", true),
  tag_tiret: tagDetecte("log-err", true),
  tag_avertissement: tagDetecte("log_warn", true),
  tag_sans_action: tagDetecte("log_err", false),
};

process.stdout.write(JSON.stringify({ scenarios }));
