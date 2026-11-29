#!/usr/bin/env node
/**
 * Pilote fonctionnel du rafraîchissement « Espace & maintenance ».
 *
 * Exécute `refreshMaintenance` de `web/js/app.js` avec un faux DOM et un backend
 * Eel simulé. Le statut contient des blocs valides (disque, sauvegardes,
 * conteneurs) et des erreurs Docker et journal. Deux passages testent ensuite
 * une erreur applicative de logs, puis une exception inattendue de
 * `maintenance_logs`.
 *
 * Sortie JSON sur stdout ; les assertions sont dans
 * tests/test_maintenance_refresh_js.py.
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
const refreshButton = getElement("maintenanceRefresh");
refreshButton.textContent = "Rafraîchir";
fauxDom.sshButtons.push(refreshButton);
getElement("maintenanceLogApp").value = "Fabtrack";

function text(id) {
  return getElement(id).textContent;
}

function html(id) {
  return getElement(id).innerHTML;
}

let appels = 0;
let logsMode = "erreur";
let avantLogs = null;

const statut = {
  disk: { total_bytes: 1000, free_bytes: 400, mount: "/" },
  docker: { error: "docker system df indisponible" },
  containers: { rows: [] },
  backup: { snapshots: 0 },
  journal: { error: "journalctl inaccessible" },
};

const eel = new Proxy(
  {},
  {
    get(_target, prop) {
      if (typeof prop === "symbol" || prop === "then") return undefined;
      if (prop === "expose") return () => {};
      if (prop === "maintenance_status") {
        return () => {
          appels += 1;
          return () => Promise.resolve(statut);
        };
      }
      if (prop === "maintenance_logs") {
        return () => {
          appels += 1;
          // Mesure prise après le rendu du statut, avant l'échec des logs.
          avantLogs = {
            disabled: refreshButton.disabled,
            disk: text("maintenanceDiskValue"),
            backup: text("maintenanceBackupValue"),
            stopped: html("maintenanceStoppedRows"),
          };
          if (logsMode === "exception") {
            // L'exception est levee en lisant la reponse, apres le try local de
            // loadMaintenanceLogs : elle doit atteindre le catch de refresh.
            return () =>
              Promise.resolve({
                get error() {
                  throw new Error("maintenance_logs boom");
                },
              });
          }
          return () =>
            Promise.resolve({
              tab: "apps",
              app: "Fabtrack",
              error: "docker logs inaccessible",
              text: "",
            });
        };
      }
      return undefined;
    },
  },
);

const context = vm.createContext({ document, eel, window });
vm.runInContext(appSource, context, { filename: appPath });
vm.runInContext(
  'currentMode = "ssh"; sshConnected = true; actionsEnabled = true;',
  context,
);

function relever() {
  return {
    texte: {
      disk: text("maintenanceDiskValue"),
      backup: text("maintenanceBackupValue"),
      snapshot: text("maintenanceSnapshotBody"),
      docker: text("maintenanceDockerValue"),
      dockerDetail: text("maintenanceDockerDetail"),
      journal: text("maintenanceJournalValue"),
      journalDetail: text("maintenanceJournalDetail"),
      logs: text("maintenanceLogText"),
    },
    html: {
      dockerRows: html("maintenanceDockerRows"),
      stoppedRows: html("maintenanceStoppedRows"),
    },
  };
}

const scenarios = {};

async function mesurer(nom, mode) {
  logsMode = mode;
  avantLogs = null;
  const avantAppels = appels;
  const promesse = context.refreshMaintenance();
  const pendant = {
    disabled: refreshButton.disabled,
    textContent: refreshButton.textContent,
  };

  await promesse;

  scenarios[nom] = {
    appels: appels - avantAppels,
    pendant,
    avantLogs,
    apres: {
      disabled: refreshButton.disabled,
      textContent: refreshButton.textContent,
    },
    ...relever(),
  };
}

(async () => {
  await mesurer("erreur", "erreur");
  await mesurer("exception", "exception");
  process.stdout.write(JSON.stringify({ scenarios }) + "\n");
})().catch((erreur) => {
  process.stderr.write(String((erreur && erreur.stack) || erreur) + "\n");
  process.exitCode = 1;
});
