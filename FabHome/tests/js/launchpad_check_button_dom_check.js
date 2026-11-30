#!/usr/bin/env node
/**
 * Pilote DOM minimal du bouton « Vérifier » du launchpad.
 *
 * `FabHome/static/js/app.js` est une IIFE couplee a toute la page. Pour garder
 * ce test petit et cible, on extrait uniquement `refreshLaunchpadUpdates` et on
 * l'execute avec des requetes simulees : la lecture automatique ne doit pas
 * verrouiller le bouton, un clic ne l'occupe que le temps de la verification,
 * et le bouton est toujours rendu meme si un rendu echoue (sinon il restait
 * desactive, curseur d'attente au survol, impossible a cliquer). Les
 * assertions sont dans FabHome/tests/test_launchpad_check_button_dom.py.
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

function createChecker(hooks) {
  return vm.runInNewContext(
    `(function (api, applyLaunchpadApps, renderLaunchpadUpdateBadges,
                renderLaunchpadReleaseNotes, setLaunchpadUpdateState,
                markLaunchpadBadgesUnknown, env) {
      var launchpadUpdateBar = env.bar;
      var launchpadUpdateState = env.state;
      var launchpadUpdateDetail = env.detail;
      var launchpadUpdateButton = env.button;
      var launchpadStatusGeneration = 0;
      var launchpadUpdatesPending = false;
      var launchpadActiveCheck = null;
      function setLaunchpadUpdateBusy(busy) {
        launchpadUpdateButton.disabled = busy;
        launchpadUpdateButton.classList.toggle('is-spinning', busy);
      }
      ${functionSource}
      return refreshLaunchpadUpdates;
    })`,
    { setTimeout, clearTimeout },
  )(
    hooks.api,
    hooks.applyLaunchpadApps,
    hooks.renderLaunchpadUpdateBadges,
    hooks.renderLaunchpadReleaseNotes,
    hooks.setLaunchpadUpdateState,
    hooks.markLaunchpadBadgesUnknown,
    hooks.env,
  );
}

function element() {
  const classes = new Set();
  return {
    disabled: false,
    textContent: "",
    classList: {
      toggle(name, on) {
        if (on) classes.add(name);
        else classes.delete(name);
        return classes.has(name);
      },
      remove(name) {
        classes.delete(name);
      },
      contains(name) {
        return classes.has(name);
      },
    },
  };
}

const UPDATES = { status: "up_to_date", label: "Suite à jour", apps: [] };

function createScenario(renderError) {
  const env = { bar: element(), state: element(), detail: element(), button: element() };
  const calls = [];
  const disabledAtCall = [];
  const hooks = {
    api(method, url) {
      calls.push(`${method} ${url}`);
      disabledAtCall.push(env.button.disabled);
      return Promise.resolve(
        url.startsWith("/api/suite/updates") ? UPDATES : [{ id: 1, status: "running" }],
      );
    },
    applyLaunchpadApps() {
      if (renderError) throw new Error("rendu en échec");
    },
    renderLaunchpadUpdateBadges() {},
    renderLaunchpadReleaseNotes() {},
    markLaunchpadBadgesUnknown() {},
    setLaunchpadUpdateState(status, label) {
      env.state.textContent = label;
    },
    env,
  };
  return { check: createChecker(hooks), env, calls, disabledAtCall };
}

async function runScenario(refresh, renderError) {
  const { check, env, calls, disabledAtCall } = createScenario(renderError);
  await check(refresh);
  const result = {
    calls: calls.slice(),
    disabledAtCall: disabledAtCall.slice(),
    disabledAfter: env.button.disabled,
    spinningAfter: env.button.classList.contains("is-spinning"),
    state: env.state.textContent,
  };
  // Une vérification terminée doit pouvoir être relancée, même après une erreur.
  await check(refresh);
  result.reran = calls.length > result.calls.length;
  return result;
}

function fakeElement() {
  return {
    disabled: false,
    hidden: false,
    textContent: "",
    className: "",
    classList: { toggle() {} },
    addEventListener() {},
    replaceChildren() {},
  };
}

/**
 * Execute le vrai bloc launchpad (statuts puis mises a jour) en mode strict.
 * Contrairement aux scenarios ci-dessus, `applyLaunchpadApps` n'est pas
 * injectee : si sa declaration reste locale au bloc des statuts, l'appel du
 * bloc des mises a jour leve un ReferenceError et l'etat passe en erreur.
 */
function runLaunchpadRegion() {
  const start = source.indexOf("// ── Launchpad status refresh");
  const end = source.indexOf("initSuiteNotificationPanel();", start);
  if (start < 0 || end < 0) throw new Error("bloc launchpad introuvable");
  const region = source.slice(start, end);

  const nodes = new Map();
  function node(selector) {
    if (!nodes.has(selector)) nodes.set(selector, fakeElement());
    return nodes.get(selector);
  }

  vm.runInNewContext(
    `(function () {\n'use strict';\n${region}\n})();`,
    {
      qs: node,
      qsa() { return []; },
      api(method, url) {
        return Promise.resolve(
          url.indexOf("/api/suite/updates") === 0
            ? { status: "up_to_date", label: "Suite à jour", apps: [], checked_at: "" }
            : [],
        );
      },
      document: { addEventListener() {}, visibilityState: "visible" },
      setInterval() {},
      setTimeout() { return 0; },
      clearTimeout() {},
      navigator: {},
      window: { isSecureContext: false },
    },
  );

  return new Promise((resolve) => {
    setTimeout(() => resolve({
      state: node("[data-launchpad-update-state]").textContent,
      detail: node("[data-launchpad-update-detail]").textContent,
    }), 50);
  });
}

async function main() {
  process.stdout.write(JSON.stringify({
    load: await runScenario(false, false),
    click: await runScenario(true, false),
    renderError: await runScenario(true, true),
    scope: await runLaunchpadRegion(),
  }));
}

main().catch((error) => {
  process.stderr.write(`${error && error.stack ? error.stack : error}\n`);
  process.exit(1);
});
