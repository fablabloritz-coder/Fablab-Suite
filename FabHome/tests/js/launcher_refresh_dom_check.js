#!/usr/bin/env node
/**
 * Pilote DOM du rafraîchissement automatique des cartes du lanceur FabHome.
 *
 * Exécute launcher.js en entier sur un DOM minimal, avec fetch simulé et
 * minuteurs contrôlés :
 *   1. un tour toutes les 60 s, par les routes existantes en GET ;
 *   2. onglet masqué : minuteur suspendu, aucun appel, un tour au retour ;
 *   3. échec : valeurs conservées, ⚠️ discret, nouvel essai au tour suivant ;
 *   4. valeurs inchangées : pas de réécriture du DOM, panneau ouvert et focus
 *      conservés, défilement intact.
 *
 * Les assertions sont dans tests/test_launcher_refresh.py.
 */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const launcherPath = process.argv[2]
  || path.resolve(__dirname, "../../static/js/launcher.js");
const source = fs.readFileSync(launcherPath, "utf8");
const INTERVAL = 60000;

// ── Minuteurs simulés ────────────────────────────────────────────────
let now = 0;
let nextTimerId = 1;
const timers = new Map();

function fakeSetTimeout(fn, delay) {
  const id = nextTimerId++;
  timers.set(id, { fn, at: now + (Number(delay) || 0) });
  return id;
}
function fakeClearTimeout(id) {
  timers.delete(id);
}
function pendingDelays() {
  return Array.from(timers.values()).map((timer) => timer.at - now);
}
function advance(ms) {
  const target = now + ms;
  while (true) {
    let due = null;
    for (const [id, timer] of timers) {
      if (timer.at <= target && (!due || timer.at < due.timer.at)) {
        due = { id, timer };
      }
    }
    if (!due) break;
    timers.delete(due.id);
    now = due.timer.at;
    due.timer.fn();
  }
  now = target;
}
async function flush() {
  for (let index = 0; index < 12; index += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}

// ── DOM simulé ───────────────────────────────────────────────────────
function makeElement(tag, options) {
  const opts = options || {};
  const classes = new Set();
  const attributes = Object.assign({}, opts.attributes || {});
  const listeners = {};
  let text = "";
  let textWrites = 0;
  const node = {
    tagName: String(tag || "div").toUpperCase(),
    children: [],
    hidden: Boolean(opts.hidden),
    title: "",
    href: "",
    target: "",
    rel: "",
    replaceCount: 0,
    get textContent() { return text; },
    set textContent(value) {
      const next = String(value);
      if (next !== text) textWrites += 1;
      text = next;
    },
    get textWrites() { return textWrites; },
    get className() { return Array.from(classes).join(" "); },
    set className(value) {
      classes.clear();
      String(value).split(/\s+/).filter(Boolean).forEach((name) => classes.add(name));
    },
    classList: {
      add(...names) { names.forEach((name) => classes.add(name)); },
      remove(...names) { names.forEach((name) => classes.delete(name)); },
      contains(name) { return classes.has(name); },
      toggle(name, force) {
        const want = force === undefined ? !classes.has(name) : Boolean(force);
        if (want) classes.add(name); else classes.delete(name);
        return want;
      },
    },
    setAttribute(name, value) {
      attributes[name] = String(value);
      if (name === "hidden") this.hidden = true;
    },
    getAttribute(name) {
      return Object.prototype.hasOwnProperty.call(attributes, name)
        ? attributes[name] : null;
    },
    hasAttribute(name) {
      return Object.prototype.hasOwnProperty.call(attributes, name);
    },
    removeAttribute(name) {
      delete attributes[name];
      if (name === "hidden") this.hidden = false;
      if (name === "title") this.title = "";
    },
    addEventListener(type, fn) {
      (listeners[type] = listeners[type] || []).push(fn);
    },
    fire(type, event) {
      (listeners[type] || []).forEach((fn) => fn(event || {}));
    },
    appendChild(child) {
      this.children.push(child);
      child.parentNode = this;
      return child;
    },
    replaceChildren() {
      this.replaceCount += 1;
      this.children = [];
    },
    querySelector(selector) {
      return (opts.sub && opts.sub[selector]) || null;
    },
    focus() {
      documentMock.activeElement = this;
    },
    contains(target) {
      return target === this || this.children.includes(target);
    },
  };
  return node;
}

function makeCard(appId, initial) {
  const state = Object.assign({
    online: "0",
    tone: "neutral",
    label: "Inconnu",
    version: "—",
    updateStatus: "unknown",
    updateLatest: "",
  }, initial || {});
  const label = makeElement("span");
  label.textContent = state.label;
  const version = makeElement("span");
  version.textContent = state.version;
  const card = makeElement("div", {
    attributes: {
      "data-tool-app": appId,
      "data-tool-online": state.online,
    },
    sub: {
      ".launchpad-app-status-label": label,
      ".launchpad-app-version": version,
    },
  });
  card.className = "launchpad-app launchpad-status-" + state.tone;
  const badge = makeElement("span", {
    attributes: { "data-tool-app": appId },
    hidden: true,
  });
  badge.className = "launchpad-app-update";
  badge.closest = (selector) => (selector === "[data-tool-card]" ? card : null);
  return { appId, card, badge, label, version };
}

const cards = [
  makeCard("pretgo", { online: "1", tone: "success", label: "En ligne", version: "v1.43.0" }),
  makeCard("fabtrack", { online: "0", tone: "offline", label: "Hors ligne", version: "v2.33.0" }),
  makeCard("fabboard", { online: "1", tone: "success", label: "En ligne", version: "v3.45.0" }),
];

const updateBadge = makeElement("a", { attributes: { "data-lz-update": "" }, hidden: true });
const updateLabel = makeElement("span");
const updateShort = makeElement("span");
const statePrefix = makeElement("span", { hidden: true });
const checkWhen = makeElement("span");
const checkTime = makeElement("span");
const checkSuffix = makeElement("span");
const refreshWarn = makeElement("span", { attributes: { "data-lz-refresh-warn": "" }, hidden: true });

const bell = makeElement("button", { attributes: { "data-lz-bell": "" } });
const bellPanel = makeElement("div", { attributes: { "data-lz-bell-panel": "" }, hidden: true });
const bellCount = makeElement("span", { hidden: true });
const bellList = makeElement("ul", { hidden: true });
const bellEmpty = makeElement("p", { hidden: true });
const bellLoading = makeElement("p", { hidden: true });
const bellError = makeElement("p", { hidden: true });

const singleElements = {
  "[data-lz-update]": updateBadge,
  "[data-lz-update-label]": updateLabel,
  "[data-lz-update-label-short]": updateShort,
  "[data-lz-state-prefix]": statePrefix,
  "[data-lz-check-when]": checkWhen,
  "[data-lz-check-time]": checkTime,
  "[data-lz-check-suffix]": checkSuffix,
  "[data-lz-refresh-warn]": refreshWarn,
  "[data-lz-bell]": bell,
  "[data-lz-bell-panel]": bellPanel,
  "[data-lz-bell-count]": bellCount,
  "[data-lz-bell-list]": bellList,
  "[data-lz-bell-empty]": bellEmpty,
  "[data-lz-bell-loading]": bellLoading,
  "[data-lz-bell-error]": bellError,
};
const listElements = {
  "[data-tool-card]": cards.map((entry) => entry.card),
  "[data-tool-uptodate]": cards.map((entry) => entry.badge),
  "[data-tool-favicon]": [],
  "[data-shortcut-color]": [],
  "[data-shortcut-tile-icon]": [],
  "img.lz-shortcut-image, .lz-shortcut img": [],
};

const docListeners = {};
const documentMock = {
  visibilityState: "visible",
  activeElement: null,
  scrollingElement: { scrollTop: 140 },
  documentElement: makeElement("html"),
  body: makeElement("body"),
  querySelector(selector) {
    return Object.prototype.hasOwnProperty.call(singleElements, selector)
      ? singleElements[selector] : null;
  },
  querySelectorAll(selector) {
    return listElements[selector] || [];
  },
  getElementById() { return null; },
  createElement(tag) { return makeElement(tag); },
  addEventListener(type, fn) {
    (docListeners[type] = docListeners[type] || []).push(fn);
  },
  dispatch(type, event) {
    (docListeners[type] || []).forEach((fn) => fn(event || {}));
  },
};

// ── État serveur simulé et fetch ────────────────────────────────────
const state = {
  apps: [
    { id: 1, app_id: "pretgo", version: "1.43.0", status: "running" },
    { id: 2, app_id: "fabtrack", version: "2.33.0", status: "unreachable" },
    { id: 3, app_id: "fabboard", version: "3.45.0", status: "running" },
  ],
  updates: {
    status: "update_available",
    label: "1 mise à jour disponible",
    checked_at: "2026-12-29T22:00:00+00:00",
    error: "",
    apps: [
      { id: 1, app_id: "pretgo", installed: "1.43.0", latest: "1.43.0", status: "up_to_date", label: "À jour" },
      { id: 2, app_id: "fabtrack", installed: "2.33.0", latest: "2.34.0", status: "update_available", label: "Mise à jour v2.34.0" },
      { id: 3, app_id: "fabboard", installed: "3.45.0", latest: "3.45.0", status: "up_to_date", label: "À jour" },
    ],
  },
  notifications: {
    notifications: [
      { type: "warning", title: "Tour CNC en réparation", message: "Broche", source_name: "Fabtrack" },
    ],
  },
};

const calls = [];
const failing = {};
const pending = {};
function fakeFetch(url, options) {
  const method = (options && options.method) || "GET";
  calls.push(method + " " + url);
  const route = String(url).split("?")[0];
  if (pending[route]) return new Promise(() => {});
  if (failing[route]) return Promise.reject(new Error("réseau indisponible"));
  if (route === "/api/suite/apps/refresh") {
    return Promise.resolve({ ok: true, json: async () => [] });
  }
  if (route === "/api/suite/apps") {
    return Promise.resolve({ ok: true, json: async () => state.apps });
  }
  if (route === "/api/suite/updates") {
    return Promise.resolve({ ok: true, json: async () => state.updates });
  }
  if (route === "/api/suite/notifications") {
    return Promise.resolve({ ok: true, json: async () => state.notifications });
  }
  return Promise.reject(new Error("route inattendue : " + url));
}

const sandbox = {
  document: documentMock,
  window: {},
  fetch: fakeFetch,
  setTimeout: fakeSetTimeout,
  clearTimeout: fakeClearTimeout,
  console: { error() {}, log() {}, warn() {} },
};
vm.runInNewContext(source, sandbox, { filename: "launcher.js" });

function snapshot() {
  const fabtrack = cards[1];
  return {
    label: fabtrack.label.textContent,
    version: fabtrack.version.textContent,
    pretgoVersion: cards[0].version.textContent,
    online: fabtrack.card.getAttribute("data-tool-online"),
    cardClass: fabtrack.card.className,
    badgeText: fabtrack.badge.textContent,
    badgeHidden: fabtrack.badge.hidden,
    badgeClass: fabtrack.badge.className,
    bellCount: bellCount.textContent,
    bellItems: bellList.children.length,
    bellPanelHidden: bellPanel.hidden,
    headerLabel: updateLabel.textContent,
    headerClasses: updateBadge.className,
    warnHidden: refreshWarn.hidden,
    warnText: refreshWarn.textContent,
    warnTitle: refreshWarn.title,
    activeIsPanel: documentMock.activeElement === bellPanel,
    scrollTop: documentMock.scrollingElement.scrollTop,
  };
}
function turnCalls(start) {
  return calls.slice(start);
}

(async function main() {
  await flush();
  const payload = {};

  payload.initial = {
    calls: calls.slice(),
    timers: pendingDelays(),
    snapshot: snapshot(),
  };

  // 1. Premier tour automatique : 60 s, routes existantes en GET.
  // Les valeurs serveur changent pendant l'intervalle.
  state.apps = [
    { id: 1, app_id: "pretgo", version: "1.43.0", status: "running" },
    { id: 2, app_id: "fabtrack", version: "2.34.0", status: "running" },
    { id: 3, app_id: "fabboard", version: "3.45.0", status: "running" },
  ];
  state.updates = {
    status: "update_available",
    label: "1 mise à jour disponible",
    checked_at: "2026-12-29T22:00:00+00:00",
    error: "",
    apps: [
      { id: 1, app_id: "pretgo", installed: "1.43.0", latest: "1.43.0", status: "up_to_date", label: "À jour" },
      { id: 2, app_id: "fabtrack", installed: "2.34.0", latest: "2.35.0", status: "update_available", label: "Mise à jour v2.35.0" },
      { id: 3, app_id: "fabboard", installed: "3.45.0", latest: "3.45.0", status: "up_to_date", label: "À jour" },
    ],
  };
  const beforeTurn1 = calls.length;
  advance(INTERVAL - 1000);
  await flush();
  payload.beforeDue = { calls: calls.slice(beforeTurn1), timers: pendingDelays() };
  advance(1000);
  await flush();
  payload.turn = {
    calls: turnCalls(beforeTurn1),
    timers: pendingDelays(),
    snapshot: snapshot(),
  };

  // 2. Panneau ouvert + focus : un tour identique ne réécrit rien.
  bell.fire("click", { stopPropagation() {} });
  await flush();
  const labelWritesBefore = cards[1].label.textWrites;
  const replaceBefore = bellList.replaceCount;
  const callsBeforeIdentical = calls.length;
  advance(INTERVAL);
  await flush();
  payload.identical = {
    calls: turnCalls(callsBeforeIdentical),
    labelWrites: cards[1].label.textWrites - labelWritesBefore,
    listReplacements: bellList.replaceCount - replaceBefore,
    snapshot: snapshot(),
  };

  // 3. Liste de notifications modifiée : le panneau reste ouvert, focus gardé.
  state.notifications = {
    notifications: [
      { type: "warning", title: "Tour CNC en réparation", message: "Broche", source_name: "Fabtrack" },
      { type: "info", title: "Nouveau prêt", message: "Perceuse", source_name: "PretGo" },
      { type: "info", title: "Stock bas", message: "PLA", source_name: "Fabtrack" },
    ],
  };
  const callsBeforeBell = calls.length;
  const replaceBeforeBell = bellList.replaceCount;
  advance(INTERVAL);
  await flush();
  payload.bellChanged = {
    calls: turnCalls(callsBeforeBell),
    listReplacements: bellList.replaceCount - replaceBeforeBell,
    snapshot: snapshot(),
  };

  // 4. Onglet masqué : minuteur supprimé, aucun appel ; retour = un tour.
  documentMock.visibilityState = "hidden";
  documentMock.dispatch("visibilitychange");
  const callsHidden = calls.length;
  const timersHidden = pendingDelays();
  advance(INTERVAL * 3);
  await flush();
  const callsAfterHidden = calls.slice(callsHidden);
  state.apps = [
    { id: 1, app_id: "pretgo", version: "1.43.0", status: "running" },
    { id: 2, app_id: "fabtrack", version: "2.35.0", status: "running" },
    { id: 3, app_id: "fabboard", version: "3.45.0", status: "running" },
  ];
  documentMock.visibilityState = "visible";
  documentMock.dispatch("visibilitychange");
  await flush();
  payload.visibility = {
    callsWhileHidden: callsAfterHidden,
    timersWhileHidden: timersHidden,
    callsOnReturn: calls.slice(callsHidden),
    timersAfterReturn: pendingDelays(),
    snapshot: snapshot(),
  };

  // 5. Échec réseau : valeurs gardées, ⚠️ visible, nouvel essai au tour suivant.
  failing["/api/suite/apps"] = true;
  failing["/api/suite/updates"] = true;
  failing["/api/suite/notifications"] = true;
  failing["/api/suite/apps/refresh"] = true;
  const callsBeforeFailure = calls.length;
  advance(INTERVAL);
  await flush();
  payload.failure = {
    calls: turnCalls(callsBeforeFailure),
    timers: pendingDelays(),
    snapshot: snapshot(),
  };

  // 6. Réseau revenu + valeurs changées : le tour suivant réessaie et efface ⚠️.
  delete failing["/api/suite/apps"];
  delete failing["/api/suite/updates"];
  delete failing["/api/suite/notifications"];
  delete failing["/api/suite/apps/refresh"];
  state.apps = [
    { id: 1, app_id: "pretgo", version: "1.43.0", status: "running" },
    { id: 2, app_id: "fabtrack", version: "2.35.0", status: "unreachable" },
    { id: 3, app_id: "fabboard", version: "3.45.0", status: "running" },
  ];
  state.updates = {
    status: "up_to_date",
    label: "Suite à jour",
    checked_at: "2026-12-29T22:10:00+00:00",
    error: "",
    apps: [
      { id: 1, app_id: "pretgo", installed: "1.43.0", latest: "1.43.0", status: "up_to_date", label: "À jour" },
      { id: 2, app_id: "fabtrack", installed: "2.35.0", latest: "2.35.0", status: "up_to_date", label: "À jour" },
      { id: 3, app_id: "fabboard", installed: "3.45.0", latest: "3.45.0", status: "up_to_date", label: "À jour" },
    ],
  };
  const callsBeforeRecovery = calls.length;
  advance(INTERVAL);
  await flush();
  payload.recovery = {
    calls: turnCalls(callsBeforeRecovery),
    timers: pendingDelays(),
    snapshot: snapshot(),
  };

  // 7. Requête figée : le délai de 8 s libère le tour, ⚠️ puis tour suivant.
  pending["/api/suite/apps"] = true;
  const callsBeforeHang = calls.length;
  advance(INTERVAL);
  await flush();
  advance(8000);
  await flush();
  payload.hang = {
    calls: turnCalls(callsBeforeHang),
    timers: pendingDelays(),
    snapshot: snapshot(),
  };
  delete pending["/api/suite/apps"];
  state.apps = [
    { id: 1, app_id: "pretgo", version: "1.44.0", status: "running" },
    { id: 2, app_id: "fabtrack", version: "2.35.0", status: "running" },
    { id: 3, app_id: "fabboard", version: "3.45.0", status: "running" },
  ];
  const callsAfterHang = calls.length;
  advance(INTERVAL);
  await flush();
  payload.afterHang = {
    calls: turnCalls(callsAfterHang),
    timers: pendingDelays(),
    snapshot: snapshot(),
  };

  process.stdout.write(JSON.stringify(payload) + "\n");
})().catch((error) => {
  process.stderr.write(String((error && error.stack) || error) + "\n");
  process.exit(1);
});
