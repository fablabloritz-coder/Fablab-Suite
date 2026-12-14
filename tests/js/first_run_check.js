#!/usr/bin/env node
/**
 * Pilote `web/js/app.js` pour le premier ecran (serveur ou guide).
 *
 * Verifie sans navigateur : l'affichage selon qu'un serveur est deja connu,
 * les deux choix, le formulaire de connexion et ses quatre echecs, la
 * connexion reussie, le guide et l'appel Eel reellement fait.
 *
 * Le DOM, `localStorage` et `eel` sont simules. Sortie JSON sur stdout ; les
 * assertions sont dans tests/test_first_run.py.
 */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { createFakeDom } = require("./fake_dom");

const appPath = process.argv[2] || path.resolve(__dirname, "../../web/js/app.js");
const source = fs.readFileSync(appPath, "utf8");

const fauxDom = createFakeDom();
const { document, window, getElement } = fauxDom;
const appels = [];
let reponseConnexion = { ok: false, code: "inconnu" };
let reponseOubli = {};

const eel = new Proxy(
  {},
  {
    get(_cible, nom) {
      if (nom === "then") return undefined;
      if (nom === "expose") return () => {};
      return (...args) => {
        appels.push([String(nom), args]);
        if (nom === "test_ssh_connection") {
          return () => Promise.resolve(reponseConnexion);
        }
        if (nom === "oublier_serveur") {
          return () => Promise.resolve(reponseOubli);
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
  bootstrap: {
    Modal: { getOrCreateInstance: () => ({ show() {}, hide() {} }) },
    Tab: class { show() {} },
    Collapse: class { static getInstance() { return null; } },
  },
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

function texteDe(noeud) {
  if (!noeud) return "";
  if (noeud.children && noeud.children.length) {
    return noeud.children.map(texteDe).join("");
  }
  return noeud.textContent || "";
}

function visible(id) {
  return !getElement(id).classList.contains("d-none");
}

const scenarios = {};

// 1. Aucun serveur : le premier ecran s'affiche, choix seul.
contexte.afficherPremierEcran({});
scenarios.premierEcran = {
  visible: visible("firstRun"),
  corps: document.body.className,
  choix: visible("firstRunChoice"),
  connexion: visible("firstRunConnect"),
  tutoriel: visible("firstRunTutorial"),
  succes: visible("firstRunSuccess"),
  necessaire: contexte.premierEcranNecessaire({}),
};

// 2. Serveur deja enregistre : pas de premier ecran.
contexte.masquerPremierEcran();
contexte.demarrerPremierEcran({ host: "192.168.1.50", user: "fablab" });
scenarios.avecServeur = {
  visible: visible("firstRun"),
  necessaire: contexte.premierEcranNecessaire({
    host: "192.168.1.50",
    user: "fablab",
  }),
};

// 3. Formulaire prerempli depuis l'etat enregistre, choix de la cle.
contexte.afficherPremierEcran({
  target: "fablab@192.168.1.50",
  port: "2222",
  auth: "key",
  key_path: "~/.ssh/id_ed25519",
});
scenarios.prerempli = {
  hote: getElement("firstRunHost").value,
  utilisateur: getElement("firstRunUser").value,
  port: getElement("firstRunPort").value,
  cle: getElement("firstRunKeyPath").value,
  radioCle: getElement("firstRunAuthKey").checked,
  blocCle: visible("firstRunKeyRow"),
  blocMotDePasse: visible("firstRunPasswordRow"),
};
contexte.choisirMethodePremierEcran("password");
scenarios.methodeMotDePasse = {
  radioCle: getElement("firstRunAuthKey").checked,
  radioMotDePasse: getElement("firstRunAuthPassword").checked,
  blocCle: visible("firstRunKeyRow"),
  blocMotDePasse: visible("firstRunPasswordRow"),
};
contexte.choisirMethodePremierEcran("key");

// 4. Les quatre echecs distincts, avec une action chaque fois.
const echecs = {
  injoignable: {
    ok: false,
    code: "injoignable",
    titre: "Serveur injoignable",
    message: "Le serveur 192.168.1.50 ne repond pas.",
    action: "Verifie que la machine est allumee et que l'adresse IP est la bonne.",
  },
  sshFerme: {
    ok: false,
    code: "ssh_ferme",
    titre: "SSH n'est pas ouvert",
    message: "Le serveur repond, mais rien n'ecoute en SSH sur le port 22.",
    action: "Active le service SSH sur le serveur, puis reessaie.",
  },
  identifiants: {
    ok: false,
    code: "identifiants",
    titre: "Identifiants refuses",
    message: "Le serveur a refuse l'utilisateur ou le mot de passe.",
    action: "Verifie l'identifiant et le mot de passe.",
  },
  droits: {
    ok: false,
    code: "droits",
    titre: "Droits insuffisants",
    message: "La connexion a reussi, mais ce compte n'a pas les droits.",
    action: "Utilise un compte du groupe sudo.",
  },
};
scenarios.echecs = {};
Object.keys(echecs).forEach(cle => {
  contexte.afficherErreurPremierEcran(echecs[cle]);
  const zone = getElement("firstRunError");
  scenarios.echecs[cle] = {
    visible: !zone.classList.contains("d-none"),
    titre: zone.children[0] ? zone.children[0].textContent : "",
    texte: texteDe(zone),
    action: (zone.children.find(noeud => noeud.className === "first-run-error-action") || {})
      .textContent || "",
  };
});

// 5. Succes : message du serveur, vue de confirmation.
contexte.afficherConnexionReussie({
  ok: true,
  code: "ok",
  message: "Serveur fablab@192.168.1.50 enregistre.",
});
scenarios.succes = {
  vue: visible("firstRunSuccess"),
  texte: getElement("firstRunSuccessServer").textContent,
  choix: visible("firstRunChoice"),
};

// Cle posee : phrase de confort, jamais alarmante.
contexte.afficherConnexionReussie({
  ok: true,
  message: "Serveur fablab@192.168.1.50 enregistre.",
  key_message:
    "C'est bon. La prochaine fois, plus de mot de passe : ce poste a maintenant sa clé.",
});
scenarios.cleInstallee = {
  texte: getElement("firstRunKeyMessage").textContent,
  className: getElement("firstRunKeyMessage").className,
};

// Cle impossible : la connexion reste bonne et le mot de passe reste la.
contexte.afficherConnexionReussie({
  ok: true,
  message: "Serveur fablab@192.168.1.50 enregistre.",
  key_error: "Le serveur n'a pas accepte la cle.",
});
scenarios.cleEchec = {
  texte: getElement("firstRunKeyMessage").textContent,
  className: getElement("firstRunKeyMessage").className,
};

// 6. Appel Eel : les champs partent tels quels, un succes enchaine.
(async () => {
  contexte.afficherPremierEcran({});
  getElement("firstRunHost").value = "192.168.1.50";
  getElement("firstRunUser").value = "fablab";
  getElement("firstRunPort").value = "22";
  getElement("firstRunPassword").value = "secret-de-test";
  contexte.choisirMethodePremierEcran("password");
  appels.length = 0;
  reponseConnexion = {
    ok: true,
    code: "ok",
    message: "Serveur fablab@192.168.1.50 enregistre.",
  };
  const reussi = await contexte.testerConnexionPremierEcran();
  scenarios.appelReussi = {
    resultat: reussi,
    appels: appels.map(([nom, args]) => [nom, args]),
    vue: visible("firstRunSuccess"),
  };

  // 7. Interface avancee : entree « Premier ecran », guide rouvert sans
  // effacement, puis oubli du serveur enregistre.
  contexte.ouvrirGestionPremierEcran();
  scenarios.gestion = {
    visible: visible("firstRun"),
    gestion: visible("firstRunServer"),
    choix: visible("firstRunChoice"),
  };

  getElement("firstRunHost").value = "192.168.1.50";
  appels.length = 0;
  contexte.revoirGuidePremierEcran();
  scenarios.guideDepuisAvance = {
    tutoriel: visible("firstRunTutorial"),
    gestion: visible("firstRunServer"),
    appels: appels.map(([nom]) => nom),
    hote: getElement("firstRunHost").value,
  };

  contexte.afficherVuePremierEcran("firstRunServer");
  getElement("firstRunHost").value = "192.168.1.50";
  getElement("firstRunKeyPath").value = "~/.ssh/id_ed25519";
  getElement("firstRunAuthKey").checked = true;
  appels.length = 0;
  reponseOubli = { ok: true, state: {} };
  scenarios.oubli = {
    resultat: await contexte.oublierServeurEnregistre(),
    appels: appels.map(([nom, args]) => [nom, args]),
    visible: visible("firstRun"),
    choix: visible("firstRunChoice"),
    gestion: visible("firstRunServer"),
    hote: getElement("firstRunHost").value,
  };

  // 8. La cle du poste existe encore : elle est reprise, sans etre recreee.
  contexte.afficherPremierEcran({});
  reponseOubli = {
    ok: true,
    state: { host: "", user: "" },
    cle_locale: "/home/fablab/.ssh/fabsuite_ed25519",
    cle_retiree: false,
    cle_message: "La clé n'a pas pu être retirée du serveur : la clé reste sur le serveur.",
  };
  contexte.afficherVuePremierEcran("firstRunServer");
  appels.length = 0;
  await contexte.oublierServeurEnregistre();
  scenarios.cleReutilisee = {
    appels: appels.map(([nom, args]) => [nom, args]),
    cle: getElement("firstRunKeyPath").value,
    radioCle: getElement("firstRunAuthKey").checked,
    radioMotDePasse: getElement("firstRunAuthPassword").checked,
    noteCle: getElement("firstRunKeyNote").textContent,
    noteCleClasse: getElement("firstRunKeyNote").className,
    noteOubli: getElement("firstRunForgetNote").textContent,
    noteOubliClasse: getElement("firstRunForgetNote").className,
  };

  // 9. Pas de cle sur le poste : champ vide, rien d'invente.
  contexte.afficherPremierEcran({});
  reponseOubli = { ok: true, state: {}, cle_locale: "" };
  contexte.afficherVuePremierEcran("firstRunServer");
  await contexte.oublierServeurEnregistre();
  scenarios.sansCle = {
    cle: getElement("firstRunKeyPath").value,
    radioCle: getElement("firstRunAuthKey").checked,
    noteCle: getElement("firstRunKeyNote").textContent,
    noteCleClasse: getElement("firstRunKeyNote").className,
  };

  // 10. La case « retirer la cle » est lue et transmise.
  contexte.afficherPremierEcran({});
  contexte.afficherVuePremierEcran("firstRunServer");
  getElement("firstRunForgetKey").checked = true;
  reponseOubli = { ok: true, state: {} };
  appels.length = 0;
  await contexte.oublierServeurEnregistre();
  scenarios.retraitCleCoche = {
    appels: appels.map(([nom, args]) => [nom, args]),
  };

  contexte.afficherVuePremierEcran("firstRunConnect");
  getElement("firstRunHost").value = "192.168.1.50";
  getElement("firstRunUser").value = "fablab";
  appels.length = 0;
  reponseConnexion = echecs.injoignable;
  const echoue = await contexte.testerConnexionPremierEcran();
  scenarios.appelEchoue = {
    resultat: echoue,
    appelle: appels.length ? appels[0][0] : "",
    erreur: texteDe(getElement("firstRunError")),
    vueSucces: visible("firstRunSuccess"),
  };

  process.stdout.write(JSON.stringify({ scenarios }, null, 2));
})();
