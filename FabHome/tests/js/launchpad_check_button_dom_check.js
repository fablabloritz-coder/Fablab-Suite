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
      function setLaunchpadUpdateBusy(busy) {
        launchpadUpdateButton.disabled = busy;
        launchpadUpdateButton.classList.toggle('is-spinning', busy);
      }
      ${functionSource}
      return refreshLaunchpadUpdates;
    })`,
    {},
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
    className: "",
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

function scenarioHooks(overrides) {
  return {
    api: (method, url) => Promise.resolve(
      url.startsWith("/api/suite/updates") ? UPDATES : [{ id: 1, status: "running" }],
    ),
    applyLaunchpadApps: () => {},
    renderLaunchpadUpdateBadges: () => {},
    renderLaunchpadReleaseNotes: () => {},
    markLaunchpadBadgesUnknown: () => {},
    ...overrides,
  };
}

async function runScenario(overrides, refresh) {
  const env = { bar: element(), state: element(), detail: element(), button: element() };
  const calls = [];
  const disabledAtCall = [];

  function api(method, url) {
    calls.push(`${method} ${url}`);
    disabledAtCall.push(env.button.disabled);
    return overrides.api(method, url);
  }

  const check = createChecker({
    ...scenarioHooks(overrides),
    api,
    env,
    setLaunchpadUpdateState: (status, label) => { env.state.textContent = label; },
  });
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
  result.rerunCalls = calls.length;
  return result;
}

async function main() {
  const payload = {
    load: await runScenario(scenarioHooks(), false),
    click: await runScenario(scenarioHooks(), true),
    renderError: await runScenario(
      scenarioHooks({
        applyLaunchpadApps: () => { throw new Error("rendu en échec"); },
      }),
      true,
    ),
  };
  process.stdout.write(JSON.stringify(payload));
}

main().catch((error) => {
  process.stderr.write(`${error && error.stack ? error.stack : error}\n`);
  process.exit(1);
});
