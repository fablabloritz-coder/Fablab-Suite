#!/usr/bin/env node
/**
 * Pilote `web/js/app.js` pour le parcours d'un utilisateur naif.
 *
 * Le DOM, `localStorage` et Eel sont simules. Le parcours suit l'ordre du
 * document docs/utilisateur-naif.md : premier ecran, guide, connexion,
 * installation, adresses, erreurs provoquees, puis retour un mois plus tard.
 *
 * Sortie JSON sur stdout ; les assertions sont dans tests/test_utilisateur_naif.py.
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

let plan = {
  ok: true,
  installed: false,
  update_available: false,
  exposition: "local-only",
  connexion: "local",
  sso_available: false,
  addresses: [],
};
let connexion = { ok: false, code: "identifiants" };
let reponseInstallation = null;
let planApresInstallation = null;

const eel = new Proxy(
  {},
  {
    get(_cible, nom) {
      if (nom === "then") return undefined;
      if (nom === "expose") return () => {};
      return (...args) => {
        appels.push([String(nom), args]);
        if (nom === "simple_plan") return () => Promise.resolve(plan);
        if (nom === "test_ssh_connection") {
          return () => Promise.resolve(connexion);
        }
        if (nom === "simple_install_update") {
          return () => {
            if (reponseInstallation && reponseInstallation.ok === false) {
              return Promise.resolve(reponseInstallation);
            }
            contexte.simple_progress({
              etape: "fichiers",
              pourcentage: 14,
              texte: "On envoie les fichiers d'installation…",
            });
            contexte.simple_progress({
              etape: "certificat",
              pourcentage: 88,
              texte: "On fabrique le certificat local…",
            });
            if (planApresInstallation) plan = planApresInstallation;
            contexte.simple_done({
              ok: true,
              titre: "C'est prêt",
              message:
                "La suite est installée. Prochaine étape : ouvre FabHome, " +
                "connecte-toi avec admin / 1234, puis choisis ton propre mot de passe.",
              action: "",
            });
            return Promise.resolve({ ok: true, started: true });
          };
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
  localStorage: window.localStorage,
  eel,
  bootstrap: {
    Modal: {
      getOrCreateInstance() {
        return { show() {}, hide() {}, dispose() {} };
      },
    },
    Tab: class {
      show() {}
    },
    Collapse: class {
      static getInstance() {
        return null;
      }
    },
  },
  navigator: {
    clipboard: { writeText: () => Promise.resolve() },
  },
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

function texte(id) {
  return texteDe(getElement(id));
}

async function viderPromesses() {
  await Promise.resolve();
  await Promise.resolve();
  await Promise.resolve();
}

async function demarrerInstallation() {
  const promesse = contexte.runSimpleInstallUpdate();
  getElement("confirmOk").declencher("click");
  getElement("confirmModal").declencher("hidden.bs.modal");
  await promesse;
  await viderPromesses();
}

async function main() {
  const resultat = {};

  // 1. Arrivee : le premier ecran propose deux choix, sans formulaire.
  contexte.afficherPremierEcran({});
  resultat.accueil = {
    visible: visible("firstRun"),
    choixVisible: visible("firstRunChoice"),
    connexionVisible: visible("firstRunConnect"),
    tutorielVisible: visible("firstRunTutorial"),
    textes: [texte("firstRunHasServer"), texte("firstRunNoServer")],
  };

  // 2. « Je n'en ai pas encore » : le guide est lisible sans Linux.
  contexte.afficherVuePremierEcran("firstRunTutorial");
  const etapes = getElement("firstRunTutorial").children
    .filter(noeud => noeud.className === "first-run-steps")
    .map(noeud => noeud.children.map(texteDe))
    .flat();
  const htmlTutoriel = fs.readFileSync(
    path.resolve(__dirname, "../../web/index.html"),
    "utf8"
  );
  resultat.tutoriel = {
    visible: visible("firstRunTutorial"),
    etapes,
    ubuntuLien: htmlTutoriel.includes("ubuntu.com/download/desktop"),
    terminal: htmlTutoriel.includes("Ctrl + Alt + T"),
    ssh: htmlTutoriel.includes("openssh-server"),
  };

  // 3. L'adresse notee est reprise, la connexion par mot de passe est expliquee.
  getElement("tutorialHost").value = "192.168.1.50";
  contexte.afficherVuePremierEcran("firstRunConnect");
  getElement("firstRunHost").value = "192.168.1.50";
  getElement("firstRunUser").value = "fablab";
  getElement("firstRunPassword").value = "mauvais";
  resultat.connexion = {
    visible: visible("firstRunConnect"),
    host: getElement("firstRunHost").value,
    passwordHint: texte("firstRunPasswordRow"),
    boutonActif: !getElement("firstRunTest").disabled,
  };

  // 4. Mauvais mot de passe : phrase claire, aucune trace technique.
  connexion = {
    ok: false,
    code: "identifiants",
    titre: "Identifiants refusés",
    message: "Le serveur a refusé l'utilisateur ou le mot de passe.",
    action: "Vérifie l'identifiant et le mot de passe.",
  };
  await contexte.testerConnexionPremierEcran();
  await viderPromesses();
  const erreurConnexion = getElement("firstRunError");
  const actionConnexion = (erreurConnexion.children || []).find(
    noeud => noeud.className === "first-run-error-action"
  );
  resultat.mauvaisMotDePasse = {
    visible: visible("firstRunError"),
    texte: texte("firstRunError"),
    action: actionConnexion ? actionConnexion.textContent : "",
    technique: /Traceback|Paramiko|SSHException|code \d+/i.test(
      texte("firstRunError")
    ),
  };

  // 5. Bonne connexion : la cle est posee, la suite s'ouvre.
  connexion = {
    ok: true,
    code: "ok",
    message: "Serveur fablab@192.168.1.50 enregistré.",
    key_message:
      "C'est fait : la prochaine fois, vous n'aurez plus besoin de mot de passe.",
  };
  await contexte.testerConnexionPremierEcran();
  await viderPromesses();
  resultat.connexionReussie = {
    successVisible: visible("firstRunSuccess"),
    keyMessage: texte("firstRunKeyMessage"),
    host: getElement("firstRunHost").value,
  };
  contexte.terminerPremierEcran();
  resultat.entree = {
    premierEcranCache: !visible("firstRun"),
    modeSimple: document.body.className.includes("mode-simple"),
    bouton: texte("simpleInstallUpdate"),
  };

  // 6. Choix du chiffrement, conseil visible, puis installation annoncee.
  contexte.set_connection_status("Connecté", true);
  await viderPromesses();
  contexte.simpleSetChoix("https-local", "local");
  contexte.simpleMarquerChoixTouche();
  contexte.renderSimpleSetup();
  resultat.choix = {
    httpsCoche: getElement("simpleExpoHttpsLocal").checked,
    conseil: texte("simpleSetupTip"),
    bouton: texte("simpleInstallUpdate"),
    actif: !getElement("simpleInstallUpdate").disabled,
  };

  plan = {
    ok: true,
    installed: false,
    update_available: false,
    exposition: "local",
    connexion: "local",
    sso_available: false,
    addresses: [],
  };
  await contexte.refreshSimpleSetup();
  planApresInstallation = {
    ok: true,
    installed: true,
    update_available: false,
    exposition: "https-local",
    connexion: "local",
    sso_available: false,
    addresses: [
      { nom: "FabHome", url: "https://192.168.1.50:3443", note: "" },
      { nom: "Fabtrack", url: "https://192.168.1.50:3444", note: "" },
      { nom: "PretGo", url: "https://192.168.1.50:3445", note: "" },
      { nom: "FabBoard", url: "https://192.168.1.50:3446", note: "" },
      { nom: "FabInventory", url: "https://192.168.1.50:3447", note: "" },
    ],
  };
  appels.length = 0;
  await demarrerInstallation();
  resultat.installation = {
    progression: texte("simpleProgressText"),
    etapes: (getElement("simpleProgressSteps").children || []).map(
      noeud => noeud.textContent
    ),
    resultat: texte("simpleResult"),
    prochaineEtapeAdmin: texte("simpleResult").includes("admin / 1234"),
    appels: appels.map(([nom]) => nom),
  };
  resultat.adresses = {
    lead: texte("simpleAddressesLead"),
    lignes: (getElement("simpleAddressesList").children || []).map(ligne => ({
      nom: ligne.children[0].textContent,
      url: ligne.children[1].textContent,
      bouton: ligne.children[2].textContent,
    })),
  };

  // 7. Ouvrir chacune des cinq adresses.
  const ouvertes = [];
  getElement("simpleAddressesList").children.forEach(ligne => {
    ligne.children[2].declencher("click");
    ouvertes.push(ligne.children[1].textContent);
  });
  resultat.ouverture = {
    demandees: ouvertes,
    appels: appels.filter(([nom]) => nom === "simple_open_url").map(a => a[1][0]),
  };

  // 8. Nom vide : le premier ecran refuse avant tout appel reseau.
  contexte.afficherPremierEcran({});
  getElement("firstRunHost").value = "";
  getElement("firstRunUser").value = "";
  appels.length = 0;
  await contexte.testerConnexionPremierEcran();
  resultat.nomVide = {
    texte: texte("firstRunError"),
    appelReseau: appels.some(([nom]) => nom === "test_ssh_connection"),
  };

  // 9. Adresse ou port deja utilise : phrase claire, pas de trace.
  reponseInstallation = {
    ok: false,
    titre: "Un port nécessaire est déjà utilisé par un autre programme.",
    message: "Le serveur n'a pas pu démarrer la suite.",
    action: "Ferme l'autre programme, puis réessaie.",
  };
  await demarrerInstallation();
  resultat.portOccupe = {
    texte: texte("simpleResult"),
    technique: /Traceback|Error|Exception|exit code/i.test(texte("simpleResult")),
  };
  reponseInstallation = null;

  // 10. Retour en arriere : chaque vue reste utilisable.
  contexte.afficherPremierEcran({});
  contexte.afficherVuePremierEcran("firstRunTutorial");
  contexte.afficherVuePremierEcran("firstRunConnect");
  contexte.afficherVuePremierEcran("firstRunChoice");
  resultat.retour = { choixVisible: visible("firstRunChoice") };

  // 11. Un mois plus tard : tout est deja la, aucun nouvel install.
  contexte.masquerPremierEcran();
  contexte.set_connection_status("Connecté", true);
  await contexte.refreshSimpleSetup();
  resultat.retourUnMois = {
    bouton: texte("simpleInstallUpdate"),
    actif: !getElement("simpleInstallUpdate").disabled,
    adresses: (getElement("simpleAddressesList").children || []).length,
    premiereAdresse: getElement("simpleAddressesList").children[0]
      ? getElement("simpleAddressesList").children[0].children[1].textContent
      : "",
    choix: {
      exposition: contexte.simpleChoixExposition(),
      connexion: contexte.simpleChoixConnexion(),
    },
  };

  console.log(JSON.stringify({ scenarios: resultat }, null, 2));
}

main().catch(erreur => {
  console.error(erreur && erreur.stack ? erreur.stack : String(erreur));
  process.exit(1);
});
