#!/usr/bin/env node
/**
 * Pilote DOM de `FabHome/static/js/suite-tabs.js` (P52).
 *
 * Le script est une IIFE branchee sur `document` : on l'execute dans un
 * contexte `vm` avec un DOM minimal, puis on simule les clics. Les assertions
 * sont dans FabHome/tests/test_suite_tabs_dom.py.
 *
 * Scenarios mesures :
 *   - deux clics sur une tuile : une seule ouverture, puis focus ;
 *   - onglet ferme : un nouveau clic rouvre ;
 *   - Ctrl/Cmd/Maj/Alt et clic milieu : comportement du navigateur conserve ;
 *   - raccourci web (target seul, sans data-suite-tab) : non intercepte ;
 *   - application ouverte par un autre onglet FabHome : focus demande, aucune
 *     ouverture ; si l'autre onglet ne la detient plus, on ouvre ;
 *   - ouverture bloquee par le navigateur : le lien d'origine reprend la main.
 */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const source = fs.readFileSync(
  process.argv[2] || path.resolve(__dirname, "../../static/js/suite-tabs.js"),
  "utf8",
);

const URL_APP = "http://127.0.0.1:5000/";

function creerLien(cle, url) {
  const attributs = { href: url || URL_APP };
  if (cle) attributs["data-suite-tab"] = cle;
  const lien = {
    href: attributs.href,
    clics: 0,
    getAttribute(nom) {
      return Object.prototype.hasOwnProperty.call(attributs, nom)
        ? attributs[nom]
        : null;
    },
    hasAttribute(nom) {
      return Object.prototype.hasOwnProperty.call(attributs, nom);
    },
    closest(selecteur) {
      if (selecteur !== "a[data-suite-tab]") return null;
      return Object.prototype.hasOwnProperty.call(attributs, "data-suite-tab")
        ? lien
        : null;
    },
    click() {
      lien.clics += 1;
    },
  };
  return lien;
}

function creerEnvironnement(options) {
  const opts = options || {};
  const etat = {
    ouvertures: [],
    focus: [],
    preventDefault: 0,
    storage: Object.assign({}, opts.storage || {}),
    messages: [],
    lienClique: 0,
  };
  const fenetres = [];
  let ecouteCanal = null;
  let ecouteClic = null;

  class BroadcastChannelFake {
    constructor() {}
    addEventListener(type, fn) {
      if (type === "message") ecouteCanal = fn;
    }
    postMessage(message) {
      etat.messages.push(message);
      if (opts.reponse && message.type === "focus") {
        ecouteCanal({
          data: {
            type: opts.reponse,
            app: message.app,
            a: message.de,
            reponse: message.reponse,
          },
        });
      }
    }
  }

  const fenetre = {
    BroadcastChannel: opts.sansCanal ? undefined : BroadcastChannelFake,
    localStorage: {
      getItem(cle) {
        return Object.prototype.hasOwnProperty.call(etat.storage, cle)
          ? etat.storage[cle]
          : null;
      },
      setItem(cle, valeur) {
        etat.storage[cle] = String(valeur);
      },
      removeItem(cle) {
        delete etat.storage[cle];
      },
    },
    open(url, nom) {
      etat.ouvertures.push([url, nom]);
      if (opts.bloquer) return null;
      const nouvelle = {
        url,
        nom,
        closed: false,
        focus() {
          etat.focus.push(url);
        },
      };
      fenetres.push(nouvelle);
      return nouvelle;
    },
    addEventListener() {},
    setTimeout,
    clearTimeout,
  };

  const contexte = {
    window: fenetre,
    document: {
      addEventListener(type, fn) {
        if (type === "click") ecouteClic = fn;
      },
    },
    Promise,
    Date,
    JSON,
    Math,
    Object,
    Array,
    String,
    console,
    setTimeout,
    clearTimeout,
  };
  vm.runInNewContext(source, contexte, { filename: "suite-tabs.js" });

  return {
    etat,
    fenetres,
    fenetre,
    cliquer(lien, modificateurs) {
      const evenement = Object.assign(
        {
          target: lien,
          button: 0,
          defaultPrevented: false,
          preventDefault() {
            etat.preventDefault += 1;
            evenement.defaultPrevented = true;
          },
        },
        modificateurs || {},
      );
      ecouteClic(evenement);
      return evenement;
    },
  };
}

function attendre(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function deuxClics() {
  const env = creerEnvironnement();
  const lien = creerLien("pretgo");
  env.cliquer(lien);
  env.cliquer(lien);
  await attendre(20);
  return {
    ouvertures: env.etat.ouvertures,
    focus: env.etat.focus.length,
    preventDefault: env.etat.preventDefault,
  };
}

async function ongletFerme() {
  const env = creerEnvironnement();
  const lien = creerLien("pretgo");
  env.cliquer(lien);
  env.fenetres[0].closed = true;
  env.cliquer(lien);
  await attendre(20);
  return {
    ouvertures: env.etat.ouvertures.length,
    focus: env.etat.focus.length,
  };
}

function modificateurs() {
  const resultats = {};
  ["ctrlKey", "metaKey", "shiftKey", "altKey"].forEach((touche) => {
    const env = creerEnvironnement();
    const lien = creerLien("pretgo");
    const evenement = env.cliquer(lien, { [touche]: true });
    resultats[touche] = {
      ouvertures: env.etat.ouvertures.length,
      preventDefault: env.etat.preventDefault,
      defaultValue: evenement.defaultPrevented,
    };
  });
  const env = creerEnvironnement();
  const lien = creerLien("pretgo");
  env.cliquer(lien, { button: 1 });
  resultats.clicMilieu = {
    ouvertures: env.etat.ouvertures.length,
    preventDefault: env.etat.preventDefault,
  };
  return resultats;
}

function raccourciWeb() {
  const env = creerEnvironnement();
  const raccourci = creerLien("");
  env.cliquer(raccourci);
  return {
    ouvertures: env.etat.ouvertures.length,
    preventDefault: env.etat.preventDefault,
  };
}

async function autreOnglet(reponse) {
  const stockage = {
    "fabhome:suite-onglets": JSON.stringify({
      pretgo: { url: URL_APP, page: "fh-autre", date: Date.now() },
    }),
  };
  const env = creerEnvironnement({ storage: stockage, reponse });
  const lien = creerLien("pretgo");
  env.cliquer(lien);
  await attendre(500);
  return {
    ouvertures: env.etat.ouvertures.length,
    messages: env.etat.messages.map((m) => m.type),
    preventDefault: env.etat.preventDefault,
  };
}

async function sansOuvertureConnue() {
  const env = creerEnvironnement({ reponse: "absent" });
  const lien = creerLien("pretgo");
  env.cliquer(lien);
  await attendre(500);
  return {
    ouvertures: env.etat.ouvertures.length,
    messages: env.etat.messages.length,
  };
}

async function ouvertureBloquee() {
  const env = creerEnvironnement({ bloquer: true });
  const lien = creerLien("pretgo");
  env.cliquer(lien);
  await attendre(20);
  return {
    ouvertures: env.etat.ouvertures.length,
    lienClique: lien.clics,
    preventDefault: env.etat.preventDefault,
  };
}

async function main() {
  process.stdout.write(
    JSON.stringify({
      deuxClics: await deuxClics(),
      ongletFerme: await ongletFerme(),
      modificateurs: modificateurs(),
      raccourciWeb: raccourciWeb(),
      autreOngletRamene: await autreOnglet("ramene"),
      autreOngletAbsent: await autreOnglet("absent"),
      sansOuvertureConnue: await sansOuvertureConnue(),
      ouvertureBloquee: await ouvertureBloquee(),
    }),
  );
}

main().catch((erreur) => {
  process.stderr.write(`${erreur && erreur.stack ? erreur.stack : erreur}\n`);
  process.exit(1);
});
