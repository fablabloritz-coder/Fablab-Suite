#!/usr/bin/env node
/**
 * Pilote DOM minimal des cases réservées de la grille (`buildOccupiedMap`).
 *
 * `FabHome/static/js/app.js` est une IIFE couplee a toute la page. Pour garder
 * ce test petit et cible, on extrait uniquement `buildOccupiedMap` et on
 * l'execute avec un faux `qs` : un widget non rendu (ancien widget FabSuite
 * masque par le launchpad) ne doit pas verrouiller ses cases. Les assertions
 * sont dans FabHome/tests/test_grid_occupancy_dom.py.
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

const functionSource = extractFunction(source, "buildOccupiedMap");

const GROUPS = [
  { id: 7, grid_row: 0, grid_col: 0, col_span: 2, row_span: 1 },
];
const WIDGETS = [
  { id: 1, type: "note", grid_row: 0, grid_col: 2, col_span: 1, row_span: 1 },
  { id: 2, type: "fabsuite", grid_row: 1, grid_col: 0, col_span: 2, row_span: 1 },
  { id: 3, type: "note", grid_row: -1, grid_col: 0, col_span: 1, row_span: 1 },
];

function occupiedMapFor(renderedIds) {
  const rendered = new Set(renderedIds);
  const create = vm.runInNewContext(
    `(function (qs, PAGE_DATA) {
      var occupiedMap = {};
      ${functionSource}
      buildOccupiedMap();
      return occupiedMap;
    })`,
    {},
  );
  function qs(selector) {
    const match = /data-grid-widget-id="(\d+)"/.exec(selector);
    return match && rendered.has(Number(match[1])) ? { selector } : null;
  }
  return create(qs, { groups: GROUPS, grid_widgets: WIDGETS });
}

process.stdout.write(JSON.stringify({
  visible: occupiedMapFor([1, 2]),
  hidden: occupiedMapFor([1]),
}));
