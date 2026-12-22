#!/usr/bin/env node
/**
 * Pilote de l'audit GUI : textes techniques generes depuis les constantes JS.
 */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { createFakeDom } = require("./fake_dom");

const appPath = process.argv[2] || path.resolve(__dirname, "../../web/js/app.js");
const appSource = fs.readFileSync(appPath, "utf8");

const fauxDom = createFakeDom();
const { document, window } = fauxDom;

const eel = new Proxy(
  {},
  {
    get(_target, prop) {
      if (typeof prop === "symbol" || prop === "then") return undefined;
      if (prop === "expose") return () => {};
      return undefined;
    },
  },
);

const context = vm.createContext({ document, eel, window });
vm.runInContext(appSource, context, { filename: appPath });
vm.runInContext("peuplerListesApplications();", context);

process.stdout.write(
  JSON.stringify({
    portsBeta: fauxDom.getElement("simpleDomainePortsBeta").textContent,
    dossierBeta: fauxDom.getElement("betaDirLabel").textContent,
    heureDefaut: vm.runInContext("FABSUITE_OFFSITE_HEURE_DEFAUT", context),
    cleSsh: vm.runInContext("FABSUITE_CLE_SSH_NOM", context),
  }) + "\n",
);
