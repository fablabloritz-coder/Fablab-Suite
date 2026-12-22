#!/usr/bin/env node
/**
 * Pilote du helper d'audit : listes d'applications generees depuis le
 * registre unique du frontend.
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

const select = fauxDom.getElement("maintenanceLogApp");
const localLogs = fauxDom.getElement("localLogsApp");
const sshLogs = fauxDom.getElement("sshLogsApp");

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
const logsAncien = vm.runInContext(
  'libelleApplication("Fabtrack")',
  context,
);

process.stdout.write(
  JSON.stringify({
    options: select.children.map((option) => ({
      value: option.value,
      text: option.textContent,
      selected: Boolean(option.selected),
    })),
    localLogs: localLogs.value,
    sshLogs: sshLogs.value,
    logsAncien,
  }) + "\n",
);
