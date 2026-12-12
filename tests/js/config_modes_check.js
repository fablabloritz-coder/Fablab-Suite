#!/usr/bin/env node
/**
 * Pilote `web/js/app.js` hors navigateur pour la fenetre de configuration du
 * centre de controle : un seul mode de connexion, un seul mode d'exposition.
 *
 * Verifie que chaque mode affiche les bons champs, qu'un changement de mode ne
 * perd aucune valeur saisie, qu'une installation sans `FABSUITE_EXPOSITION` est
 * lue sans erreur et que la cle n'est ecrite que si un mode est clique.
 * Le DOM et `eel` sont simules : aucun serveur, aucune ecriture.
 *
 * Sortie JSON sur stdout ; les assertions sont dans tests/test_config_modes.py.
 */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { createFakeDom } = require("./fake_dom");

const appPath = process.argv[2] || path.resolve(__dirname, "../../web/js/app.js");
const source = fs.readFileSync(appPath, "utf8");

const resultat = { scenarios: {} };

const { document, window } = createFakeDom({ sshButtons: [] });

// Les elements crees par `appendModeChooser` et `appendDomainField` recoivent
// leur `id` apres creation : on les enregistre au moment ou l'id est pose.
const elements = new Map();
const crees = [];
const baseCreate = document.createElement.bind(document);
document.createElement = () => {
  const el = baseCreate();
  crees.push(el);
  let identifiant = "";
  Object.defineProperty(el, "id", {
    get: () => identifiant,
    set(valeur) {
      identifiant = String(valeur || "");
      if (identifiant) elements.set(identifiant, el);
    },
  });
  return el;
};

const baseGet = document.getElementById.bind(document);
document.getElementById = (id) => {
  if (!elements.has(id)) elements.set(id, baseGet(id));
  return elements.get(id);
};

const baseQuery = document.querySelectorAll.bind(document);
document.querySelectorAll = (selecteur) => {
  if (selecteur === "[data-exposition-mode]") {
    return crees.filter((el) => el.dataset && el.dataset.expositionMode);
  }
  if (selecteur === "#healthConfigFields [data-health-key]") {
    return crees.filter((el) => el.dataset && el.dataset.healthKey);
  }
  return baseQuery(selecteur);
};

const modales = new Map();
const bootstrap = {
  Modal: {
    getOrCreateInstance(el) {
      if (!modales.has(el)) {
        modales.set(el, {
          show() {
            el.classList.add("show");
          },
          hide() {
            el.classList.remove("show");
            el.declencher("hidden.bs.modal");
          },
          dispose() {},
        });
      }
      return modales.get(el);
    },
  },
  Tab: class {
    show() {}
  },
  Collapse: class {
    show() {}
    hide() {}
    static getInstance() {
      return null;
    }
  },
};

const appels = [];
const eel = new Proxy(
  {},
  {
    get(_cible, nom) {
      if (typeof nom === "symbol" || nom === "then") return undefined;
      if (nom === "expose") return () => {};
      return (...args) => {
        appels.push({ nom: String(nom), args });
        if (nom === "health_save_env") {
          const valeurs = args[0] || {};
          return () =>
            Promise.resolve({
              ok: true,
              file: "/opt/fabsuite/fabsuite-ubuntu.env",
              changed: Object.keys(valeurs),
              saved: valeurs,
            });
        }
        return () => Promise.resolve({});
      };
    },
  }
);

const contexte = vm.createContext({
  console,
  document,
  window,
  eel,
  bootstrap,
  navigator: { clipboard: { writeText: () => Promise.resolve() } },
  setTimeout: () => 0,
  clearTimeout: () => {},
  setInterval: () => 0,
  clearInterval: () => {},
  Promise,
  Date,
  JSON,
  Object,
  Array,
  String,
  Number,
  Math,
  RegExp,
});

vm.runInContext(source, contexte, { filename: appPath });

const vider = () => new Promise((resolve) => setImmediate(resolve));

function rapport(extra) {
  return Object.assign(
    {
      state: "ok",
      label_state: "OK",
      summary: "OK : tous les controles sont au vert.",
      counts: { total: 0, blocked: 0, attention: 0, ok: 0 },
      generated_at: "2026-12-11T10:00:00+01:00",
      env_file: "/opt/fabsuite/fabsuite-ubuntu.env",
      checks: [],
      domaine: "",
      exposition: "local",
      exposition_explicite: false,
      oidc_enabled: false,
      env_error: "",
    },
    extra
  );
}

// `lastHealthReport` est une variable lexicale du script : on la pose comme le
// ferait `refreshHealthPanel` apres une lecture SSH reussie.
function chargerRapport(valeur) {
  contexte.__rapport = valeur;
  vm.runInContext("lastHealthReport = __rapport;", contexte);
}

// Chaque ouverture vide la zone : le faux DOM ne retire pas les anciens
// enfants, on oublie donc les elements de la fenetre precedente.
function ouvrir(options) {
  crees.length = 0;
  contexte.openHealthConfig("oidc", options);
}

const masque = (id) => {
  const el = document.getElementById(id);
  return el.dataset.masque === "1";
};
const actifs = () =>
  crees
    .filter((el) => el.dataset && el.dataset.expositionMode)
    .filter((el) => el.classList.contains("actif"))
    .map((el) => el.dataset.expositionMode);
const bouton = (mode) =>
  crees.find((el) => el.dataset && el.dataset.expositionMode === mode);
const champ = (cle) => document.getElementById("healthConfig-" + cle);

function etatFenetre() {
  return {
    domaineMasque: masque("healthConfigDomaineBloc"),
    oidcMasque: masque("healthConfigOidcFields"),
    actifs: actifs(),
    connexion: document.getElementById("healthConfigConnexion").value,
    domaine: champ("FABSUITE_DOMAINE").value,
    emitter: champ("FABSUITE_OIDC_ISSUER").value,
    note: document.getElementById("healthConfigModeNote").textContent,
  };
}

(async () => {
  // 1. Mode domaine, compte local : le champ du domaine et l'apercu sont la,
  // les champs OIDC sont masques.
  chargerRapport(
    rapport({ domaine: "mawheart.fr", exposition: "domaine", exposition_explicite: true })
  );
  ouvrir();
  const scenario1 = etatFenetre();
  scenario1.boutons = crees.filter((el) => el.dataset && el.dataset.expositionMode).length;
  scenario1.apercu = document.getElementById("healthConfigDomaineApercu").children.length;
  resultat.scenarios.domaine_compte_local = scenario1;

  // 2. Trois modes : le domaine disparait, la valeur saisie reste, et elle
  // revient intacte au retour sur « Nom de domaine ».
  const entree = champ("FABSUITE_DOMAINE");
  entree.value = "mawheart.fr";
  bouton("local").declencher("click");
  const scenario2 = { local: etatFenetre() };
  bouton("https-local").declencher("click");
  scenario2.https_local = etatFenetre();
  bouton("domaine").declencher("click");
  scenario2.retour_domaine = etatFenetre();
  resultat.scenarios.bascule_exposition = scenario2;

  // 3. Connexion : SSO affiche les champs OIDC, Compte local les masque sans
  // perdre la valeur tapee, et le retour la retrouve.
  const select = document.getElementById("healthConfigConnexion");
  select.value = "sso";
  select.declencher("change");
  champ("FABSUITE_OIDC_ISSUER").value = "https://auth.exemple.org/realms/fablab";
  const scenario3 = { sso: etatFenetre() };
  select.value = "local";
  select.declencher("change");
  scenario3.local = etatFenetre();
  select.value = "sso";
  select.declencher("change");
  scenario3.retour = etatFenetre();
  resultat.scenarios.bascule_connexion = scenario3;

  // 4. Installation sans FABSUITE_EXPOSITION : la fenetre s'ouvre sur le mode
  // deduit (domaine renseigne = domaine) et n'ecrit pas la cle.
  // Rapport d'une installation anterieure : la cle d'exposition n'existe pas.
  chargerRapport(rapport({ domaine: "mawheart.fr", exposition: undefined }));
  ouvrir();
  const scenario4 = { ouverture: etatFenetre() };
  await contexte.saveHealthConfig();
  await vider();
  const enregistrement = appels.filter((appel) => appel.nom === "health_save_env");
  const valeurs = enregistrement.length ? enregistrement[enregistrement.length - 1].args[0] : {};
  scenario4.cleEnvoyee = Object.prototype.hasOwnProperty.call(
    valeurs,
    "FABSUITE_EXPOSITION"
  );
  scenario4.oidc = valeurs.FABSUITE_OIDC_ENABLED;
  resultat.scenarios.installation_sans_cle = scenario4;

  // 5. Un mode clique est ecrit, avec la connexion choisie.
  chargerRapport(rapport({ domaine: "" }));
  ouvrir();
  bouton("https-local").declencher("click");
  document.getElementById("healthConfigConnexion").value = "sso";
  document.getElementById("healthConfigConnexion").declencher("change");
  await contexte.saveHealthConfig();
  await vider();
  const enregistrements = appels.filter((appel) => appel.nom === "health_save_env");
  const dernier = enregistrements.length
    ? enregistrements[enregistrements.length - 1].args[0]
    : {};
  resultat.scenarios.mode_choisi = {
    exposition: dernier.FABSUITE_EXPOSITION,
    oidc: dernier.FABSUITE_OIDC_ENABLED,
  };

  // 6. Le bouton « Domaine public » ouvre la meme fenetre sur le mode domaine.
  chargerRapport(rapport({ domaine: "" }));
  ouvrir({ exposition: "domaine", focusDomaine: true });
  resultat.scenarios.bouton_domaine = etatFenetre();

  process.stdout.write(JSON.stringify(resultat));
})().catch((erreur) => {
  console.error(erreur && erreur.stack ? erreur.stack : String(erreur));
  process.exit(1);
});
