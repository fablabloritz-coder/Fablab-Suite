#!/usr/bin/env node
/**
 * Pilote DOM minimal du badge d'état d'une carte d'outil.
 *
 * `renderToolBadges` et `showBadge` de launcher.js sont extraits de leur IIFE
 * et exécutés avec quatre cartes : mise à jour disponible, à jour, hors ligne
 * et état inconnu, puis un bandeau à une, deux ou zéro mise à jour.
 * Les assertions sont dans test_launcher_badge_states.py et
 * test_launcher_update_controls.py.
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

function makeBadge(appId, online) {
  const attributes = {
    "data-tool-app": appId,
    "data-tool-online": online ? "1" : "0",
  };
  const card = {
    getAttribute(name) {
      return Object.prototype.hasOwnProperty.call(attributes, name)
        ? attributes[name]
        : null;
    },
  };
  const classes = [];
  const cardClasses = [];
  card.classList = {
    toggle(name, force) {
      const index = cardClasses.indexOf(name);
      if (force && index < 0) cardClasses.push(name);
      if (!force && index >= 0) cardClasses.splice(index, 1);
    },
  };
  const badge = {
    hidden: true,
    className: "launchpad-app-update",
    textContent: "",
    title: "",
    closest(selector) {
      return selector === "[data-tool-card]" ? card : null;
    },
    getAttribute(name) {
      return Object.prototype.hasOwnProperty.call(attributes, name)
        ? attributes[name]
        : null;
    },
    setAttribute(name, value) {
      attributes[name] = value;
    },
    removeAttribute(name) {
      delete attributes[name];
    },
    classList: {
      add(name) {
        classes.push(name);
      },
    },
  };
  return { badge, attributes, classes, cardClasses };
}

const cards = [
  { key: "update", appId: "fabtrack", online: true },
  { key: "upToDate", appId: "pretgo", online: true },
  { key: "offline", appId: "fabboard", online: false },
  { key: "unknown", appId: "fabinventory", online: true },
];

const rendered = cards.map((card) => ({ ...card, ...makeBadge(card.appId, card.online) }));

const context = {
  document: {
    querySelectorAll(selector) {
      if (selector !== "[data-tool-uptodate]") {
        throw new Error(`sélecteur inattendu : ${selector}`);
      }
      return rendered.map((card) => card.badge);
    },
  },
};

const renderToolBadges = vm.runInNewContext(
  `(function () { ${extractFunction(source, "renderToolBadges")} return renderToolBadges; })()`,
  context,
);

renderToolBadges([
  {
    app_id: "fabtrack",
    status: "update_available",
    latest: "2.21.0",
  },
  {
    app_id: "pretgo",
    status: "up_to_date",
    latest: "1.26.0",
  },
  {
    app_id: "fabboard",
    status: "update_available",
    latest: "3.17.0",
  },
  {
    app_id: "fabinventory",
    status: "unknown",
    latest: "",
  },
]);

const payload = {};
rendered.forEach((card) => {
  payload[card.key] = {
    hidden: card.badge.hidden,
    className: card.badge.className,
    classes: card.classes,
    cardClasses: card.cardClasses,
    text: card.badge.textContent,
    title: card.badge.title,
    ariaLabel: card.attributes["aria-label"] || "",
  };
});

// ── Bandeau : résumé global, jamais le tag d'une app ──
const releasesUrl = "https://github.com/fablabloritz-coder/Fablab-Suite/releases";
const badgeClasses = [];
const badge = {
  hidden: true,
  href: "#",
  target: "",
  rel: "",
  classList: {
    add(name) {
      if (!badgeClasses.includes(name)) badgeClasses.push(name);
    },
    remove(name) {
      const index = badgeClasses.indexOf(name);
      if (index >= 0) badgeClasses.splice(index, 1);
    },
  },
  getAttribute(name) {
    return null;
  },
};
const badgeLabel = { textContent: "" };
const shortLabel = { textContent: "" };
const badgeDocument = {
  querySelector(selector) {
    return selector === "[data-lz-update-label-short]" ? shortLabel : null;
  },
};

const showBadge = vm.runInNewContext(
  `(function () { ${extractFunction(source, "showBadge")} return showBadge; })()`,
  { badge, badgeLabel, document: badgeDocument, SUITE_RELEASES_URL: releasesUrl },
);

function bannerState(updates) {
  badge.hidden = true;
  badge.href = "#";
  badgeLabel.textContent = "";
  shortLabel.textContent = "";
  badgeClasses.splice(0, badgeClasses.length);
  showBadge(updates);
  return {
    hidden: badge.hidden,
    href: badge.href,
    label: badgeLabel.textContent,
    short: shortLabel.textContent,
    classes: badgeClasses.slice(),
    target: badge.target,
  };
}

payload.banner = {
  multiple: bannerState([
    { app_id: "fabtrack", latest: "2.21.0", release_url: "https://github.com/x/releases/tag/fabtrack-v2.21.0" },
    { app_id: "fabboard", latest: "3.17.0", release_url: "https://github.com/x/releases/tag/fabboard-v3.17.0" },
  ]),
  single: bannerState([
    { app_id: "fabboard", latest: "3.17.0", release_url: "https://github.com/x/releases/tag/fabboard-v3.17.0" },
  ]),
  none: bannerState([]),
};

process.stdout.write(JSON.stringify(payload) + "\n");
