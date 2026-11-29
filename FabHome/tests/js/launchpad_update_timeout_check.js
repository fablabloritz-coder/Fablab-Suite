#!/usr/bin/env node
/**
 * Vérifie le délai de la vérification des versions du launchpad.
 *
 * Le POST de rafraîchissement des manifestes reste volontairement sans
 * réponse : la vérification doit quand même interroger les mises à jour et
 * réactiver le bouton après son délai borné.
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

function AbortControllerStub() {
  this.aborted = false;
  this.signal = {};
}

AbortControllerStub.prototype.abort = function () {
  this.aborted = true;
};

const functionSource = extractFunction(source, "refreshLaunchpadUpdates");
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
  AbortController: AbortControllerStub,
  window: { AbortController: AbortControllerStub },
  launchpadUpdateButton: button,
  launchpadUpdateState: updateState,
  launchpadUpdateDetail: updateDetail,
  launchpadStatusGeneration: 0,
  launchpadUpdatedAt: "",
  api: function (method, url) {
    if (method === "POST") return new Promise(function () {});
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
  renderLaunchpadUpdateBadges: function () {},
  renderLaunchpadReleaseNotes: function () {},
  markLaunchpadBadgesUnknown: function () {},
};

const refreshLaunchpadUpdates = vm.runInNewContext(
  `(function () { ${functionSource} return refreshLaunchpadUpdates; })()`,
  context,
);

const started = Date.now();
const pending = refreshLaunchpadUpdates(false);
const initialLabel = updateState.textContent;
const pendingDisabled = button.disabled;

pending.then(
  function () {
    console.log(JSON.stringify({
      elapsedMs: Date.now() - started,
      initialLabel,
      pendingDisabled,
      state: rendered.last,
      buttonDisabled: button.disabled,
    }));
  },
  function (error) {
    console.error(error && error.stack ? error.stack : String(error));
    process.exit(1);
  },
);
