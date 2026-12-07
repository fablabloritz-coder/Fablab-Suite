#!/usr/bin/env node
/**
 * Pilote de la bascule de thème du lanceur.
 *
 * `applyTheme` et `themeIsDark` sont extraits de launcher.js et exécutés sur
 * un DOM minimal : sombre -> clair -> sombre, avec vérification de
 * `aria-pressed`, du libellé accessible, de l'icône et des classes du body.
 *
 * Les assertions sont dans test_launcher_theme.py.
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

function classList() {
  const values = new Set();
  return {
    toggle(name, force) {
      if (force) values.add(name);
      else values.delete(name);
    },
    has(name) {
      return values.has(name);
    },
    values() {
      return Array.from(values).sort();
    },
  };
}

const documentElement = {
  attrs: {},
  getAttribute(name) {
    return Object.prototype.hasOwnProperty.call(this.attrs, name)
      ? this.attrs[name] : null;
  },
  setAttribute(name, value) {
    this.attrs[name] = String(value);
  },
};
const body = { classList: classList() };
const button = {
  attrs: {},
  setAttribute(name, value) {
    this.attrs[name] = String(value);
  },
};
const icon = { classList: classList() };

const context = {
  document: { documentElement, body },
  themeIcon: icon,
};

const applyTheme = vm.runInNewContext(
  `(function () {
     ${extractFunction(source, "themeIsDark")}
     ${extractFunction(source, "applyTheme")}
     return applyTheme;
   })()`,
  context,
);

function snapshot(theme) {
  applyTheme(theme, button);
  return {
    htmlTheme: documentElement.getAttribute("data-bs-theme"),
    pref: documentElement.getAttribute("data-lz-theme"),
    bodyClasses: body.classList.values(),
    pressed: button.attrs["aria-pressed"],
    label: button.attrs["aria-label"],
    title: button.attrs.title,
    icon: icon.classList.values(),
    isDark: vm.runInNewContext(
      `(${extractFunction(source, "themeIsDark")})()`, context),
  };
}

const payload = {
  dark: snapshot("dark"),
  light: snapshot("light"),
  roundTrip: snapshot(snapshot("dark").isDark ? "light" : "dark"),
};

process.stdout.write(JSON.stringify(payload) + "\n");
