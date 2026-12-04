#!/usr/bin/env node
/**
 * Pilote DOM minimal du panneau « Mises à jour disponibles ».
 *
 * `FabHome/static/js/app.js` est une IIFE couplee a toute la page. Pour garder
 * ce test petit et cible, on extrait uniquement la fonction de rendu du panneau
 * et on l'execute avec un faux DOM. Les assertions sont dans
 * FabHome/tests/test_launchpad_release_dom.py.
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

const functionSource = extractFunction(source, "renderLaunchpadReleaseNotes");
const createRenderer = vm.runInNewContext(
  `(function (qs, launchpadReleasePanel, launchpadReleaseList, launchpadReleaseTemplate) {
    ${functionSource}
    return renderLaunchpadReleaseNotes;
  })`,
  {},
);

function element(text) {
  return {
    textContent: text || "",
    innerHTML: "",
    hidden: false,
    href: "",
  };
}

function makeRow() {
  const elements = {
    "[data-launchpad-release-app]": element(),
    "[data-launchpad-release-version]": element(),
    "[data-launchpad-release-excerpt]": element("Résumé indisponible"),
    "[data-launchpad-release-link]": element(),
  };
  return {
    querySelector(selector) {
      return elements[selector] || null;
    },
  };
}

function makeStage() {
  const panel = { hidden: true };
  const list = {
    items: [],
    replaceChildren() {
      this.items = [];
    },
    appendChild(node) {
      this.items.push(node);
    },
  };
  const template = {
    content: {
      cloneNode() {
        return makeRow();
      },
    },
  };
  const render = createRenderer(elementQuery, panel, list, template);
  return { panel, list, render };
}

function elementQuery(selector, context) {
  return context && typeof context.querySelector === "function"
    ? context.querySelector(selector)
    : null;
}

const stage = makeStage();
stage.render([
  {
    status: "update_available",
    latest: "2.15.0",
    name: "Fabtrack",
    release_url: "https://github.com/fablabloritz-coder/Fablab-Suite/releases/tag/fabtrack-v2.15.0",
    release_excerpt: "<b>Alerte</b> & suite",
  },
]);
const updateRow = stage.list.items[0];
const updateExcerpt = updateRow.querySelector("[data-launchpad-release-excerpt]");
const updateLink = updateRow.querySelector("[data-launchpad-release-link]");
const updateName = updateRow.querySelector("[data-launchpad-release-app]");
const updateVersion = updateRow.querySelector("[data-launchpad-release-version]");

const visible = {
  hidden: stage.panel.hidden,
  rows: stage.list.items.length,
  name: updateName.textContent,
  version: updateVersion.textContent,
  excerpt: updateExcerpt.textContent,
  excerptHTML: updateExcerpt.innerHTML,
  linkHref: updateLink.href,
  linkHidden: updateLink.hidden,
};

stage.render([{ status: "up_to_date", latest: "2.15.0" }]);
const hidden = {
  hidden: stage.panel.hidden,
  rows: stage.list.items.length,
};

const noUrlStage = makeStage();
noUrlStage.render([
  {
    status: "update_available",
    latest: "2.16.0",
    name: "PretGo",
    release_excerpt: "Note sans lien",
  },
]);
const noUrlRow = noUrlStage.list.items[0];
const noUrlLink = noUrlRow.querySelector("[data-launchpad-release-link]");
const noUrl = {
  hidden: noUrlStage.panel.hidden,
  rows: noUrlStage.list.items.length,
  linkHidden: noUrlLink.hidden,
  linkHref: noUrlLink.href,
};

/* FabHome n'a pas de carte : sa release doit tout de même être listée. */
const selfStage = makeStage();
selfStage.render([
  {
    status: "update_available",
    latest: "1.16.0",
    app_id: "fabhome",
    name: "FabHome",
    release_url: "https://github.com/fablabloritz-coder/Fablab-Suite/releases/tag/fabhome-v1.16.0",
    release_excerpt: "Mise à jour de FabHome.",
  },
]);
const selfRow = selfStage.list.items[0];
const selfName = selfRow.querySelector("[data-launchpad-release-app]");
const selfVersion = selfRow.querySelector("[data-launchpad-release-version]");
const selfLink = selfRow.querySelector("[data-launchpad-release-link]");
const selfUpdate = {
  hidden: selfStage.panel.hidden,
  rows: selfStage.list.items.length,
  name: selfName.textContent,
  version: selfVersion.textContent,
  linkHref: selfLink.href,
};

/* ── applyLaunchpadApps : statut, version et résumé rafraîchis ── */
const applySource = extractFunction(source, "applyLaunchpadApps");
const applyRenderer = vm.runInNewContext(
  `(function (qs, launchpadStatusMap, setLaunchpadUpdated) {
    let launchpadUpdatedAt = "";
    ${applySource}
    return applyLaunchpadApps;
  })`,
  {},
);

const tileLabel = { textContent: "" };
const tileVersion = { textContent: "v0.0.0" };
const tile = {
  className: "launchpad-app launchpad-status-neutral",
  querySelector(selector) {
    if (selector === ".launchpad-app-status-label") return tileLabel;
    if (selector === "[data-launchpad-version]") return tileVersion;
    return null;
  },
};
const summary = { textContent: "" };
let updatedText = "";
let updatedStale = null;
function launchpadQuery(selector, context) {
  if (context === tile) return tile.querySelector(selector);
  if (selector === '.launchpad-app[data-suite-app-id="5"]') return tile;
  if (selector === ".launchpad-summary") return summary;
  return null;
}
const apply = applyRenderer(
  launchpadQuery,
  {
    running: { label: "En ligne", tone: "success" },
    unreachable: { label: "Hors ligne", tone: "offline" },
  },
  (text, stale) => {
    updatedText = text;
    updatedStale = stale;
  },
);
// FabHome n'a pas de carte dans le launchpad : il ne doit pas compter dans
// le résumé. Sans carte correspondante, `qs` renvoie null pour son id.
apply([
  { id: 5, status: "running", version: "2.1.4", enabled: true },
  { id: 1, app_id: "fabhome", status: "running", version: "1.11.1", enabled: true },
]);
const apps = {
  className: tile.className,
  label: tileLabel.textContent,
  version: tileVersion.textContent,
  summary: summary.textContent,
  updated: updatedText,
  stale: updatedStale,
};

process.stdout.write(JSON.stringify({ visible, hidden, noUrl, apps, selfUpdate }) + "\n");
