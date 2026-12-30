#!/usr/bin/env node
/**
 * Pilote de l'état de la clochette du lanceur.
 *
 * `renderNotifications` est extrait de launcher.js et exécuté sur un DOM
 * minimal : panneau vide (message explicite, aucun compteur), puis deux
 * notifications (compteur visible) et une erreur (ni liste ni message vide).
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

function element(tagName) {
  return {
    tagName: tagName || "div",
    children: [],
    attributes: {},
    className: "",
    textContent: "",
    hidden: false,
    classList: { add() {}, remove() {}, toggle() {} },
    appendChild(child) {
      this.children.push(child);
      return child;
    },
    replaceChildren() {
      this.children = [];
    },
    setAttribute(name, value) {
      this.attributes[name] = String(value);
    },
    removeAttribute(name) {
      delete this.attributes[name];
    },
  };
}

const bell = element("button");
const bellCount = element("span");
const bellList = element("ul");
const bellEmpty = element("p");
const bellLoading = element("p");
const bellError = element("p");

const context = {
  document: { createElement: element },
  bell,
  bellCount,
  bellList,
  bellEmpty,
  bellLoading,
  bellError,
};

const renderNotifications = vm.runInNewContext(
  `(function () {
     var notificationsSignature = null;
     ${extractFunction(source, "setBellCount")}
     ${extractFunction(source, "notificationItem")}
     ${extractFunction(source, "renderNotifications")}
     return renderNotifications;
   })()`,
  context,
);

function collectText(node, output) {
  if (node.textContent) output.push(node.textContent);
  (node.children || []).forEach((child) => collectText(child, output));
  return output;
}

const payload = {};

bellLoading.hidden = false;
renderNotifications([]);
payload.empty = {
  countHidden: bellCount.hidden,
  countText: bellCount.textContent,
  listHidden: bellList.hidden,
  emptyHidden: bellEmpty.hidden,
  loadingHidden: bellLoading.hidden,
  errorHidden: bellError.hidden,
  itemCount: bellList.children.length,
  bellLabel: bell.attributes["aria-label"],
};

bellLoading.hidden = true;
renderNotifications([
  {
    type: "warning",
    title: "Machine en réparation : Tour CNC",
    message: "Broche à remplacer",
    source_name: "Fabtrack",
  },
  {
    type: "info",
    title: "FabSuite à jour",
    message: "",
    source_name: "FabHome",
  },
]);
payload.filled = {
  countHidden: bellCount.hidden,
  countText: bellCount.textContent,
  countLabel: bellCount.attributes["aria-label"] || "",
  listHidden: bellList.hidden,
  emptyHidden: bellEmpty.hidden,
  itemCount: bellList.children.length,
  texts: collectText(bellList, []),
  itemClasses: bellList.children.map((item) => item.className),
};

process.stdout.write(JSON.stringify(payload) + "\n");
