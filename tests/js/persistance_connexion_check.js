#!/usr/bin/env node
/**
 * Pilote la reprise de connexion au lancement.
 *
 * Le DOM et Eel sont simules : aucune connexion reelle. Le pilote verifie
 * qu'un serveur deja garde rouvre la session sans rien taper, que l'ecran
 * garde l'adresse quand le serveur est injoignable, qu'un mot de passe
 * manquant ouvre le formulaire deja rempli, et qu'une seule tentative part.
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
let reponses = {};

const eel = new Proxy(
  {},
  {
    get(_cible, nom) {
      if (nom === "then") return undefined;
      if (nom === "expose") return () => {};
      return (...args) => () => {
        appels.push({ nom, args });
        return Promise.resolve(
          Object.prototype.hasOwnProperty.call(reponses, nom) ? reponses[nom] : {}
        );
      };
    },
  }
);

// Minuteries enregistrees : le pilote peut avancer les delais longs (le
// plafond d'attente de la lecture de sante) sans attendre huit secondes.
const minuteries = [];

const contexte = vm.createContext({
  console,
  document,
  window,
  eel,
  bootstrap: {
    Modal: { getOrCreateInstance: () => ({ show() {}, hide() {}, dispose() {} }) },
    Tab: class {
      show() {}
    },
    Collapse: { getInstance: () => null },
  },
  navigator: { clipboard: { writeText: () => Promise.resolve() } },
  setTimeout: (fonction, delai) => {
    minuteries.push({ fonction, delai: Number(delai) || 0 });
    return minuteries.length;
  },
  clearTimeout: id => {
    const entree = minuteries[Number(id) - 1];
    if (entree) entree.annule = true;
  },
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
  URL,
});

vm.runInContext(source, contexte, { filename: appPath });

const etatRelance = {
  host: "192.168.1.50",
  user: "fablab",
  target: "fablab@192.168.1.50",
  port: "22",
  auth: "key",
  key_path: "C:\\Users\\svc\\.ssh\\fabsuite_ed25519",
  run_mode: "ssh",
  remote_dir: "~/fabsuite",
};

function visible(id) {
  return !getElement(id).classList.contains("d-none");
}

function texte(id) {
  return getElement(id).textContent || "";
}

function appelsDe(nom) {
  return appels.filter(appel => appel.nom === nom);
}

function reinitialiser() {
  appels.length = 0;
  vm.runInContext(
    "connexionDemarrageTentee = false; simpleChannel = \"\";",
    contexte
  );
  ["firstRun", "firstRunConnect", "firstRunChoice"].forEach(id =>
    getElement(id).classList.add("d-none")
  );
  getElement("simpleConnState").textContent = "";
  getElement("simpleConnRetry").classList.add("d-none");
  getElement("simpleConnectionHost").textContent = "";
  getElement("simpleConnectionKey").textContent = "";
  getElement("simpleConnectionState").textContent = "";
  ["simpleConnIndicator", "simpleConnectionIndicator"].forEach(id => {
    getElement(id).classList.add("d-none");
    getElement(id).classList.remove("indicateur--statique");
    getElement(id).textContent = "";
  });
  ["simpleConnRetry", "simpleUpdate", "firstRunTest"].forEach(id =>
    getElement(id).classList.remove("bouton-chargement")
  );
  vm.runInContext("boutonActionEnCours = null; lectureSanteEnCours = null;", contexte);
}

function tick() {
  return new Promise(resoudre => setImmediate(resoudre));
}

function avancerDelaisLongs() {
  minuteries.forEach(entree => {
    if (entree.fait || entree.annule || entree.delai < 5000) return;
    entree.fait = true;
    try {
      entree.fonction();
    } catch (e) {
      // Un minuteur de rendu ne doit pas faire echouer le pilote.
    }
  });
}

const scenarios = {};

async function principal() {
  // 1. Relance : serveur et cle gardes, la session se rouvre seule.
  reinitialiser();
  reponses = {
    get_state: etatRelance,
    connexion_au_demarrage: {
      ok: true,
      raison: "connecte",
      host: "192.168.1.50",
      user: "fablab",
      port: "22",
      message: "Connecté à fablab@192.168.1.50.",
    },
  };
  await contexte.restaurerPreferencesDuPoste(etatRelance);
  scenarios.relance_connecte = {
    appels: appelsDe("connexion_au_demarrage").length,
    ligne: texte("simpleConnState"),
    boutonCache: getElement("simpleConnRetry").classList.contains("d-none"),
    premierEcranCache: !visible("firstRun"),
    adresse: getElement("target").value,
    cle: getElement("keyPath").value,
    mode: vm.runInContext("currentMode", contexte),
    carteServeur: texte("simpleConnectionHost"),
    carteCle: texte("simpleConnectionKey"),
  };

  // 2. Serveur eteint : une phrase, l'adresse reste, un geste propose.
  reinitialiser();
  reponses = {
    get_state: etatRelance,
    connexion_au_demarrage: {
      ok: false,
      raison: "injoignable",
      host: "192.168.1.50",
      user: "fablab",
    },
  };
  await contexte.restaurerPreferencesDuPoste(etatRelance);
  scenarios.injoignable = {
    ligne: texte("simpleConnState"),
    boutonCache: getElement("simpleConnRetry").classList.contains("d-none"),
    bouton: texte("simpleConnRetry"),
    premierEcranCache: !visible("firstRun"),
  };

  // 3. Sans cle gardee : le mot de passe est redemande.
  reinitialiser();
  reponses = {
    get_state: etatRelance,
    connexion_au_demarrage: {
      ok: false,
      raison: "mot-de-passe-requis",
      host: "192.168.1.50",
      user: "fablab",
    },
  };
  await contexte.restaurerPreferencesDuPoste(etatRelance);
  scenarios.mot_de_passe = {
    ligne: texte("simpleConnState"),
    boutonCache: getElement("simpleConnRetry").classList.contains("d-none"),
    bouton: texte("simpleConnRetry"),
  };

  // 4. « Se connecter » ouvre le formulaire, deja rempli, mot de passe vide.
  reponses = { get_state: etatRelance };
  await contexte.boutonConnexionDemarrage();
  scenarios.formulaire = {
    premierEcranVisible: visible("firstRun"),
    vueConnexionVisible: visible("firstRunConnect"),
    motDePasseChoisi: Boolean(getElement("firstRunAuthPassword").checked),
    hote: getElement("firstRunHost").value,
    identifiant: getElement("firstRunUser").value,
    motDePasse: getElement("firstRunPassword").value,
  };

  // 4b. Connexion faite a la main : la ligne suit la session.
  reinitialiser();
  reponses = {
    get_state: etatRelance,
    connexion_au_demarrage: { ok: false, raison: "injoignable" },
  };
  await contexte.restaurerPreferencesDuPoste(etatRelance);
  contexte.set_connection_status("Connecte: fablab@192.168.1.50:22", true);
  scenarios.connexion_manuelle = {
    ligne: texte("simpleConnState"),
    boutonCache: getElement("simpleConnRetry").classList.contains("d-none"),
  };

  // 4c. Puis deconnexion : la session est fermee, l'adresse reste.
  contexte.set_connection_status("Non connecte", false);
  scenarios.deconnexion = {
    ligne: texte("simpleConnState"),
    bouton: texte("simpleConnRetry"),
    boutonCache: getElement("simpleConnRetry").classList.contains("d-none"),
  };

  // 5. Une seule tentative par lancement, meme si l'etat est relu.
  reinitialiser();
  reponses = {
    get_state: etatRelance,
    connexion_au_demarrage: { ok: true, raison: "connecte" },
  };
  await contexte.restaurerPreferencesDuPoste(etatRelance);
  await contexte.restaurerPreferencesDuPoste(etatRelance);
  scenarios.une_tentative = {
    appels: appelsDe("connexion_au_demarrage").length,
  };

  // 6. Mode local : aucune tentative SSH.
  reinitialiser();
  reponses = {
    get_state: Object.assign({}, etatRelance, { run_mode: "local" }),
    connexion_au_demarrage: { ok: true, raison: "connecte" },
  };
  await contexte.restaurerPreferencesDuPoste(
    Object.assign({}, etatRelance, { run_mode: "local" })
  );
  scenarios.mode_local = {
    appels: appelsDe("connexion_au_demarrage").length,
    ligne: texte("simpleConnState"),
  };

  // 7. Mode local garde : le mode simple propose quand meme la connexion,
  // deja remplie, sans passer par le mode avance.
  reinitialiser();
  reponses = {
    get_state: Object.assign({}, etatRelance, { run_mode: "local" }),
  };
  await contexte.restaurerPreferencesDuPoste(
    Object.assign({}, etatRelance, { run_mode: "local" })
  );
  await contexte.ouvrirConnexionSimple();
  scenarios.connexion_simple = {
    carteServeur: texte("simpleConnectionHost"),
    carteCle: texte("simpleConnectionKey"),
    premierEcranVisible: visible("firstRun"),
    vueConnexionVisible: visible("firstRunConnect"),
    hote: getElement("firstRunHost").value,
    identifiant: getElement("firstRunUser").value,
    cleChoisie: Boolean(getElement("firstRunAuthKey").checked),
    motDePasse: getElement("firstRunPassword").value,
  };

  // 8. Le lanceur dit quelle interface il execute : telechargee a chaque
  // lancement depuis le canal, le canal et la version restent visibles avant
  // la connexion, et apres une deconnexion.
  reinitialiser();
  const etatLanceur = Object.assign({}, etatRelance, {
    launch_channel: "beta",
    launch_source: "telecharge",
    launch_version: "2.70",
  });
  reponses = {
    get_state: etatLanceur,
    connexion_au_demarrage: { ok: false, raison: "injoignable" },
  };
  await contexte.restaurerPreferencesDuPoste(etatLanceur);
  scenarios.lanceur = {
    canal: texte("simpleChannel"),
    note: texte("simpleLaunchNote"),
  };
  contexte.setSimpleChannel("bêta");
  contexte.setSimpleChannel("");
  scenarios.lanceur_deconnecte = {
    canal: texte("simpleChannel"),
    note: texte("simpleLaunchNote"),
  };

  // 8b. Hors ligne : le message le dit clairement et signale que l'interface
  // locale n'est pas verifiee.
  reinitialiser();
  const etatHorsLigne = Object.assign({}, etatRelance, {
    launch_channel: "beta",
    launch_source: "offline",
    launch_version: "2.45",
  });
  reponses = {
    get_state: etatHorsLigne,
    connexion_au_demarrage: { ok: false, raison: "injoignable" },
  };
  await contexte.restaurerPreferencesDuPoste(etatHorsLigne);
  scenarios.lanceur_hors_ligne = {
    canal: texte("simpleChannel"),
    note: texte("simpleLaunchNote"),
    alerte: getElement("simpleLaunchNote").classList.contains("text-warning"),
  };

  // 9. Premier ecran -> connexion reussie : la carte ne garde pas
  // « Aucun serveur enregistre » alors que la session est ouverte.
  reinitialiser();
  vm.runInContext("dernierEtatPoste = {};", contexte);
  reponses = {
    test_ssh_connection: {
      ok: true,
      message: "Serveur fablab@192.168.1.65 enregistré.",
      key_message: "C'est bon. La prochaine fois, plus de mot de passe.",
      key: { private_path: "C:\\Users\\svc\\.ssh\\fabsuite_ed25519" },
    },
  };
  contexte.afficherPremierEcran({});
  getElement("firstRunHost").value = "192.168.1.65";
  getElement("firstRunUser").value = "fablab";
  getElement("firstRunPort").value = "22";
  await contexte.testerConnexionPremierEcran();
  scenarios.connexion_reussie_carte = {
    carteServeur: texte("simpleConnectionHost"),
    carteCle: texte("simpleConnectionKey"),
  };

  // 10. Lancement : l'indicateur tourne pendant la tentative SSH, l'etape est
  // ecrite, puis « Verification de la suite… » jusqu'au retour de la sante.
  reinitialiser();
  let repondreSsh = null;
  const sshEnCours = new Promise(resoudre => { repondreSsh = resoudre; });
  let repondreSante = null;
  const santeEnCours = new Promise(resoudre => { repondreSante = resoudre; });
  reponses = {
    get_state: etatRelance,
    connexion_au_demarrage: sshEnCours,
    health_report: santeEnCours,
  };
  const lancement = contexte.restaurerPreferencesDuPoste(etatRelance);
  await tick();
  scenarios.lancement_attente = {
    ligne: texte("simpleConnState"),
    carte: texte("simpleConnectionState"),
    indicateurLigne: visible("simpleConnIndicator"),
    indicateurCarte: visible("simpleConnectionIndicator"),
  };
  // Le backend annonce la session ouverte : la lecture de sante part et ne
  // repond pas encore.
  contexte.set_connection_status("Connecte: fablab@192.168.1.50:22", true);
  repondreSsh({
    ok: true,
    raison: "connecte",
    host: "192.168.1.50",
    user: "fablab",
  });
  await tick();
  await tick();
  scenarios.lancement_verification = {
    ligne: texte("simpleConnState"),
    indicateurLigne: visible("simpleConnIndicator"),
    indicateurCarte: visible("simpleConnectionIndicator"),
  };
  repondreSante({ state: "ok", checks: [] });
  await lancement;
  scenarios.lancement_fini = {
    ligne: texte("simpleConnState"),
    carte: texte("simpleConnectionState"),
    indicateurLigne: visible("simpleConnIndicator"),
    indicateurCarte: visible("simpleConnectionIndicator"),
  };

  // 11. Echec : l'indicateur s'arrete, la phrase existante reste, le geste
  // propose depend de la raison.
  const echecs = [
    ["echec_injoignable", "injoignable"],
    ["echec_mot_de_passe", "mot-de-passe-requis"],
    ["echec_cle_refusee", "cle-refusee"],
  ];
  for (const [nom, raison] of echecs) {
    reinitialiser();
    reponses = {
      get_state: etatRelance,
      connexion_au_demarrage: {
        ok: false,
        raison,
        host: "192.168.1.50",
        user: "fablab",
      },
    };
    await contexte.restaurerPreferencesDuPoste(etatRelance);
    scenarios[nom] = {
      ligne: texte("simpleConnState"),
      indicateurLigne: visible("simpleConnIndicator"),
      indicateurCarte: visible("simpleConnectionIndicator"),
      bouton: texte("simpleConnRetry"),
    };
  }

  // 11b. Exception du backend : meme arret, phrase injoignable.
  reinitialiser();
  reponses = {
    get_state: etatRelance,
    connexion_au_demarrage: Promise.reject(new Error("backend absent")),
  };
  await contexte.restaurerPreferencesDuPoste(etatRelance);
  scenarios.echec_exception = {
    ligne: texte("simpleConnState"),
    indicateurLigne: visible("simpleConnIndicator"),
    indicateurCarte: visible("simpleConnectionIndicator"),
  };

  // 12. Reponse tardive : une tentative plus recente a deja ecrit la ligne,
  // l'ancienne ne doit ni l'ecraser ni rallumer l'indicateur.
  reinitialiser();
  let repondreVieux = null;
  const vieux = new Promise(resoudre => { repondreVieux = resoudre; });
  reponses = { get_state: etatRelance, connexion_au_demarrage: vieux };
  const ancienne = contexte.restaurerPreferencesDuPoste(etatRelance);
  await tick();
  reponses = {
    get_state: etatRelance,
    connexion_au_demarrage: {
      ok: false,
      raison: "injoignable",
      host: "192.168.1.50",
      user: "fablab",
    },
  };
  await contexte.boutonConnexionDemarrage();
  repondreVieux({ ok: true, raison: "connecte" });
  await ancienne;
  scenarios.reponse_tardive = {
    ligne: texte("simpleConnState"),
    indicateurLigne: visible("simpleConnIndicator"),
  };

  // 13. Backend muet : la lecture de sante ne repond jamais, le plafond rend
  // la main et l'indicateur s'arrete quand meme.
  reinitialiser();
  reponses = {
    get_state: etatRelance,
    connexion_au_demarrage: {
      ok: true,
      raison: "connecte",
      host: "192.168.1.50",
      user: "fablab",
    },
    health_report: new Promise(() => {}),
  };
  contexte.set_connection_status("Connecte: fablab@192.168.1.50:22", true);
  const muet = contexte.restaurerPreferencesDuPoste(etatRelance);
  await tick();
  await tick();
  scenarios.muet_avant = {
    ligne: texte("simpleConnState"),
    indicateur: visible("simpleConnIndicator"),
  };
  avancerDelaisLongs();
  await muet;
  scenarios.muet_apres = {
    ligne: texte("simpleConnState"),
    indicateur: visible("simpleConnIndicator"),
    indicateurCarte: visible("simpleConnectionIndicator"),
  };

  // 14. Mouvement reduit : l'animation laisse la place au texte « en cours… ».
  reinitialiser();
  fauxDom.window.matchMedia = () => ({ matches: true });
  let repondreSshReduit = null;
  const sshReduit = new Promise(resoudre => { repondreSshReduit = resoudre; });
  reponses = { get_state: etatRelance, connexion_au_demarrage: sshReduit };
  const reduit = contexte.restaurerPreferencesDuPoste(etatRelance);
  await tick();
  scenarios.mouvement_reduit = {
    indicateurLigne: visible("simpleConnIndicator"),
    texte: texte("simpleConnIndicator"),
    statique: getElement("simpleConnIndicator").classList.contains(
      "indicateur--statique"
    ),
  };
  repondreSshReduit({
    ok: false,
    raison: "injoignable",
    host: "192.168.1.50",
    user: "fablab",
  });
  await reduit;
  delete fauxDom.window.matchMedia;

  // 15. Action longue en file : l'indicateur est sur le bouton pendant
  // l'action, puis le bouton revient a l'etat normal.
  reinitialiser();
  reponses = {
    get_state: etatRelance,
    health_report: { state: "ok", checks: [] },
  };
  vm.runInContext(
    "boutonActionEnCours = document.getElementById('simpleUpdate');",
    contexte
  );
  contexte.set_action_running("Mise à jour de la suite");
  scenarios.action_bouton = {
    classe: getElement("simpleUpdate").classList.contains("bouton-chargement"),
    aria: getElement("simpleUpdate").getAttribute("aria-busy"),
  };
  contexte.set_action_running("");
  scenarios.action_bouton_fin = {
    classe: getElement("simpleUpdate").classList.contains("bouton-chargement"),
    aria: getElement("simpleUpdate").getAttribute("aria-busy"),
  };

  process.stdout.write(JSON.stringify({ scenarios }, null, 2));
}

principal().catch(erreur => {
  process.stderr.write(String((erreur && erreur.stack) || erreur) + "\n");
  process.exit(1);
});
