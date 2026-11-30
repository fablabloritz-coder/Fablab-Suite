#!/usr/bin/env node
/**
 * Vérifie les fins de la vérification des versions du launchpad.
 *
 * Scénario 1 : au clic, le POST de rafraîchissement ne répond jamais ; la
 * vérification doit se replier après le délai borné et réactiver le bouton.
 * Scénario 2 : le rendu des badges lève ; le texte doit passer à
 * « Vérification impossible » et le bouton être réactivé.
 */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const appPath = process.argv[2] || path.resolve(__dirname, "../../static/js/app.js");
const source = fs.readFileSync(appPath, "utf8");

function extractFunction(code, name) {
  const start = code.indexOf(`function ${name}(`);
  if (start < 0) throw new Error(`fonction introuvable : ${name}`);
  const bodyStart = code.indexOf("{", start);
  let depth = 0;
  for (let index = bodyStart; index < code.length; index += 1) {
    const char = code[index];
    if (char === "{") depth += 1;
    if (char === "}") {
      depth -= 1;
      if (depth === 0) return code.slice(start, index + 1);
    }
  }
  throw new Error(`fonction non terminee : ${name}`);
}

const functionSource = extractFunction(source, "refreshLaunchpadUpdates");

function runScenario(renderError) {
  const rendered = { last: null };
  const button = { disabled: false };
  const updateState = { textContent: "" };
  const updateDetail = { textContent: "" };

  const context = {
    console,
    setTimeout,
    clearTimeout,
    Promise,
    Date,
    launchpadUpdateButton: button,
    launchpadUpdateState: updateState,
    launchpadUpdateDetail: updateDetail,
    launchpadStatusGeneration: 0,
    launchpadUpdatedAt: "",
    launchpadUpdatesPending: false,
    launchpadActiveCheck: null,
    setLaunchpadUpdateBusy: function (busy) { button.disabled = busy; },
    api: function (method, url) {
      if (method === "POST") {
        return renderError ? Promise.resolve([]) : new Promise(function () {});
      }
      if (url.indexOf("/api/suite/updates") === 0) {
        return Promise.resolve({
          status: "up_to_date",
          label: "Suite à jour",
          checked_at: new Date().toISOString(),
          error: "",
          apps: [],
        });
      }
      if (url === "/api/suite/apps") return Promise.resolve([]);
      return Promise.reject(new Error(`appel inattendu : ${method} ${url}`));
    },
    applyLaunchpadApps: function () {},
    setLaunchpadUpdated: function () {},
    setLaunchpadUpdateState: function (status, label, detail) {
      rendered.last = { status, label, detail };
    },
    renderLaunchpadUpdateBadges: function () {
      if (renderError) throw new Error("erreur de rendu simulée");
    },
    renderLaunchpadReleaseNotes: function () {},
    markLaunchpadBadgesUnknown: function () {},
  };

  const refreshLaunchpadUpdates = vm.runInNewContext(
    `(function () { ${functionSource} return refreshLaunchpadUpdates; })()`,
    context,
  );

  const started = Date.now();
  const pending = refreshLaunchpadUpdates(true);
  const initialLabel = updateState.textContent;
  const pendingDisabled = button.disabled;

  return pending.then(function () {
    return {
      elapsedMs: Date.now() - started,
      initialLabel,
      pendingDisabled,
      state: rendered.last,
      buttonDisabled: button.disabled,
    };
  });
}

Promise.all([runScenario(false), runScenario(true)]).then(
  function (results) {
    console.log(JSON.stringify({
      timeout: results[0],
      renderError: results[1],
    }));
  },
  function (error) {
    console.error(error && error.stack ? error.stack : String(error));
    process.exit(1);
  },
);
