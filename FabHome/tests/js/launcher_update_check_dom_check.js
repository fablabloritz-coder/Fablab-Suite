#!/usr/bin/env node
/**
 * Pilote du bouton « Vérifier » du lanceur.
 *
 * `checkNow` est extrait de launcher.js et appelle un faux `fetch` : il doit
 * relire les manifestes (POST /api/suite/apps/refresh) avant de forcer la
 * comparaison GitHub (GET /api/suite/updates?refresh=1), et rester utile si la
 * relecture des manifestes échoue.
 *
 * Les assertions sont dans test_launcher_update_controls.py.
 */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const launcherPath = process.argv[2]
  || path.resolve(__dirname, "../../static/js/launcher.js");
const source = fs.readFileSync(launcherPath, "utf8");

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
  throw new Error(`fonction non terminée : ${name}`);
}

const sandbox = {
  // Le POST de vérification doit être accepté par la protection CSRF du
  // serveur : on fournit le jeton que la page rend dans son <meta>.
  document: {
    querySelector() {
      return { getAttribute() { return "jeton-test"; } };
    },
  },
};
const checkNow = vm.runInNewContext(
  `(function () { ${extractFunction(source, "csrfToken")} `
  + `${extractFunction(source, "checkNow")} return checkNow; })()`,
  sandbox,
);

async function run(refreshFails) {
  const calls = [];
  const payload = { checked_at: "2026-12-07T21:10:00+00:00", apps: [] };
  function fakeFetch(url, options) {
    calls.push(`${(options && options.method) || "GET"} ${url}`);
    if (url.indexOf("/api/suite/apps/refresh") === 0 && refreshFails) {
      return Promise.reject(new Error("manifeste lent"));
    }
    return Promise.resolve({
      ok: true,
      json() { return Promise.resolve(payload); },
    });
  }
  const result = await checkNow(fakeFetch);
  return { calls, checkedAt: result.checked_at };
}

(async function main() {
  const ok = await run(false);
  const failedRefresh = await run(true);
  process.stdout.write(JSON.stringify({ ok, failedRefresh }) + "\n");
})().catch((error) => {
  process.stderr.write(String(error && error.stack || error) + "\n");
  process.exit(1);
});
