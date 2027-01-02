#!/usr/bin/env node
/**
 * Pilote `web/js/app.js` hors navigateur pour la mise en route du mode simple.
 *
 * Verifie les trois choix d'exposition, le choix de connexion (SSO honnete),
 * le libelle du bouton unique selon l'etat du serveur, la barre de progression,
 * le resultat (succes et echec) et les arguments envoyes a Eel.
 *
 * Le DOM, `localStorage` et `eel` sont simules : aucun serveur, aucun Eel reel.
 * Sortie JSON sur stdout ; les assertions sont dans tests/test_simple_setup.py.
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
let planActuel = { ok: true };
let copieTexte = "";
let apercuBascule = {
  ok: true,
  source: "stable",
  cible: "beta",
  versions: [
    { app: "FabHome", source: "1.2.0", cible: "1.3.0" },
    { app: "FabInventory", source: "1.2.0", cible: "1.3.0" },
  ],
  bases: [
    { app: "FabHome", etat: "compatible", compatible: true, message: "Compatible : aucune mise à jour de la base prévue" },
    { app: "FabInventory", etat: "compatible", compatible: true, message: "Compatible : aucune mise à jour de la base prévue" },
  ],
  messages: [],
  sauvegarde: "Sauvegarde automatique des deux versions avant tout changement.",
};
let raccourciActuel = {
  available: true,
  exists: false,
  path: "C:\\Users\\fablab\\Desktop\\FabLab Suite.lnk",
};
let raccourciCreation = { ok: true, path: raccourciActuel.path };
let canalActuel = {
  ok: true,
  expected_channel: "beta",
  channel_label: "bêta",
  shortcut: { needs_repair: false, message: "" },
  helper: { needs_repair: false, message: "" },
  needs_repair: false,
  problems: [],
};

const eel = new Proxy(
  {},
  {
    get(_cible, nom) {
      if (nom === "then") return undefined;
      if (nom === "expose") return () => {};
      return (...args) => {
        appels.push([String(nom), args]);
        if (nom === "simple_plan") return () => Promise.resolve(planActuel);
        if (nom === "simple_switch_preview") {
          return () => Promise.resolve(apercuBascule);
        }
        if (nom === "desktop_shortcut_status") {
          return () => Promise.resolve(raccourciActuel);
        }
        if (nom === "create_desktop_shortcut") {
          return () => Promise.resolve(raccourciCreation);
        }
        if (nom === "launcher_channel_status") {
          return () => Promise.resolve(canalActuel);
        }
        if (nom === "repair_launcher_helper") {
          return () => Promise.resolve({ ok: true, message: "Helper du serveur mis à jour." });
        }
        return () => Promise.resolve({});
      };
    },
  }
);

const bootstrap = {
  Modal: {
    getOrCreateInstance() {
      return { show() {}, hide() {}, dispose() {} };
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

const contexte = vm.createContext({
  console,
  document,
  window,
  localStorage: window.localStorage,
  eel,
  bootstrap,
  navigator: {
    clipboard: {
      writeText: (texte) => {
        copieTexte = texte;
        return Promise.resolve();
      },
    },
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

function etatBouton() {
  const bouton = getElement("simpleInstallUpdate");
  return { texte: bouton.textContent, disabled: Boolean(bouton.disabled) };
}

function etatChoix() {
  return {
    exposition: contexte.simpleChoixExposition(),
    connexion: contexte.simpleChoixConnexion(),
  };
}

function etatEncart() {
  return {
    className: getElement("simpleStatus").className,
    texte: getElement("simpleStatusText").textContent,
    hint: getElement("simpleStatusHint").textContent,
    extra: getElement("simpleStatusExtra").textContent,
    action: !getElement("simpleStatusAction").classList.contains("d-none"),
  };
}

function lignesAdresses() {
  return (getElement("simpleAddressesList").children || []).map(ligne => ({
    nom: ligne.children[0].textContent,
    url: ligne.children[1].textContent,
    bouton: ligne.children[2].textContent,
    note: ligne.children[3] ? ligne.children[3].textContent : "",
  }));
}

function lignesReadiness() {
  return [
    ["readyServiceIco", "readyServiceState"],
    ["readyAppsIco", "readyAppsState"],
    ["readyAccountIco", "readyAccountState"],
  ].map(([ico, etat]) => ({
    ico: getElement(ico).textContent,
    etat: getElement(etat).textContent,
  }));
}

async function appliquerPlan(plan) {
  planActuel = plan;
  await contexte.refreshSimpleSetup();
  return {
    bouton: etatBouton(),
    note: getElement("simpleSetupNote").textContent,
    ssoDisabled: Boolean(getElement("simpleSsoRadio").disabled),
    ssoTexte: getElement("simpleSsoText").textContent,
    choix: etatChoix(),
    readiness: lignesReadiness(),
  };
}

async function main() {
  const resultat = {};

  // Connexion au serveur : le plan est lu, les choix enregistres sont coches.
  contexte.renderSimpleSetup();
  resultat.avantConnexion = {
    bouton: etatBouton(),
    note: getElement("simpleSetupNote").textContent,
  };
  contexte.set_connection_status("Connecté", true);
  await Promise.resolve();
  await Promise.resolve();
  resultat.raccourciPropose = {
    visible: !getElement("simpleShortcut").classList.contains("d-none"),
    texte: getElement("simpleShortcutText").textContent,
    bouton: getElement("simpleShortcutCreate").textContent,
  };
  contexte.creerRaccourciBureau();
  await Promise.resolve();
  await Promise.resolve();
  await Promise.resolve();
  resultat.raccourciCree = {
    texte: getElement("simpleShortcutText").textContent,
    boutonMasque: getElement("simpleShortcutCreate").classList.contains("d-none"),
    memorise: contexte.localStorage.getItem("fabsuite.raccourciPropose"),
  };

  // Raccourci deja present : le bouton propose de le mettre a jour.
  contexte.localStorage.removeItem("fabsuite.raccourciPropose");
  raccourciActuel = { ...raccourciActuel, exists: true };
  contexte.refreshShortcutProposal();
  await Promise.resolve();
  await Promise.resolve();
  resultat.raccourciExistant = {
    visible: !getElement("simpleShortcut").classList.contains("d-none"),
    texte: getElement("simpleShortcutText").textContent,
    bouton: getElement("simpleShortcutCreate").textContent,
  };

  // Raccourci qui pointe vers un autre canal : le bouton propose de le reparer.
  contexte.localStorage.removeItem("fabsuite.raccourciPropose");
  raccourciActuel = {
    ...raccourciActuel,
    exists: true,
    needs_repair: true,
    message:
      "Le raccourci du Bureau ne suit pas le canal installé : il ouvre le canal stable au lieu du canal bêta.",
  };
  contexte.refreshShortcutProposal();
  await Promise.resolve();
  await Promise.resolve();
  resultat.raccourciAReparer = {
    visible: !getElement("simpleShortcut").classList.contains("d-none"),
    texte: getElement("simpleShortcutText").textContent,
    bouton: getElement("simpleShortcutCreate").textContent,
  };

  // Verification du canal : raccourci a reparer, helper a jour. Plus de
  // bouton ni de ligne pour un cache du lanceur (supprime en v2.70).
  canalActuel = {
    ok: true,
    expected_channel: "beta",
    channel_label: "bêta",
    shortcut: {
      needs_repair: true,
      message:
        "Le raccourci du Bureau ne suit pas le canal installé : il ouvre le canal stable au lieu du canal bêta.",
    },
    helper: { needs_repair: false, message: "" },
    needs_repair: true,
    problems: ["shortcut"],
  };
  await contexte.refreshChannelCheck();
  resultat.canalVerifie = {
    visible: !getElement("simpleChannelCheck").classList.contains("d-none"),
    titre: getElement("simpleChannelCheckTitle").textContent,
    lignes: texteDe(getElement("simpleChannelCheckList")),
    boutonRaccourci: !getElement("simpleShortcutRepair").classList.contains("d-none"),
    boutonHelperCache: getElement("simpleHelperRepair").classList.contains("d-none"),
  };

  // Reparation du raccourci en un clic : le resultat s'affiche et l'ecart disparait.
  canalActuel = {
    ok: true,
    expected_channel: "beta",
    channel_label: "bêta",
    shortcut: { needs_repair: false, message: "" },
    helper: { needs_repair: false, message: "" },
    needs_repair: false,
    problems: [],
  };
  await contexte.reparerCanalLanceur("shortcut");
  resultat.canalRepare = {
    titre: getElement("simpleChannelCheckTitle").textContent,
    resultat: getElement("simpleChannelCheckResult").textContent,
  };

  // Poste non Windows : aucune proposition.
  contexte.localStorage.removeItem("fabsuite.raccourciPropose");
  raccourciActuel = {
    ...raccourciActuel,
    available: false,
    needs_repair: false,
    message: "",
  };
  contexte.refreshShortcutProposal();
  await Promise.resolve();
  await Promise.resolve();
  resultat.raccourciNonWindows = {
    visible: !getElement("simpleShortcut").classList.contains("d-none"),
  };

  // « Plus tard » masque la proposition et la memorise.
  raccourciActuel = {
    ...raccourciActuel,
    available: true,
    exists: false,
    needs_repair: false,
    message: "",
  };
  contexte.refreshShortcutProposal();
  await Promise.resolve();
  await Promise.resolve();
  contexte.plusTardRaccourci();
  resultat.raccourciPlusTard = {
    visible: !getElement("simpleShortcut").classList.contains("d-none"),
    memorise: contexte.localStorage.getItem("fabsuite.raccourciPropose"),
  };

  resultat.rienInstalle = await appliquerPlan({
    ok: true,
    installed: false,
    update_available: false,
    exposition: "local",
    connexion: "local",
    sso_available: false,
  });

  resultat.miseAJour = await appliquerPlan({
    ok: true,
    installed: true,
    update_available: true,
    exposition: "local",
    connexion: "local",
    sso_available: false,
  });

  resultat.aJour = await appliquerPlan({
    ok: true,
    installed: true,
    update_available: false,
    exposition: "local",
    connexion: "local",
    sso_available: false,
    addresses: [
      { nom: "FabHome", url: "http://192.168.1.50:3001", note: "" },
      { nom: "Fabtrack", url: "http://192.168.1.50:5555", note: "" },
      { nom: "PretGo", url: "http://192.168.1.50:5000", note: "" },
      { nom: "FabBoard", url: "http://192.168.1.50:5580", note: "" },
      { nom: "FabInventory", url: "http://192.168.1.50:5590", note: "" },
    ],
  });
  resultat.adresses = {
    lead: getElement("simpleAddressesLead").textContent,
    lignes: lignesAdresses(),
  };
  getElement("simpleAddressesList").children[0].children[2].declencher("click");
  resultat.ouverture = appels.filter(([nom]) => nom === "simple_open_url").pop();
  contexte.copierAdresses();
  await Promise.resolve();
  resultat.copie = copieTexte;

  // Mode local seul : l'adresse est la boucle locale et la phrase le dit.
  await appliquerPlan({
    ok: true,
    installed: true,
    update_available: false,
    exposition: "local-only",
    connexion: "local",
    sso_available: false,
    addresses: [
      { nom: "FabHome", url: "http://127.0.0.1:3001", note: "" },
      { nom: "Fabtrack", url: "http://127.0.0.1:5555", note: "" },
      { nom: "PretGo", url: "http://127.0.0.1:5000", note: "" },
      { nom: "FabBoard", url: "http://127.0.0.1:5580", note: "" },
      { nom: "FabInventory", url: "http://127.0.0.1:5590", note: "" },
    ],
  });
  resultat.adressesLocalSeulement = {
    lead: getElement("simpleAddressesLead").textContent,
    lignes: lignesAdresses(),
  };

  // Encart vert : date de la version active, aucun bouton d'action.
  contexte.setSimpleChannelsFromStatus({
    stable_commit: "abc1234",
    stable_date: "2026-12-12",
    beta_containers: 0,
  });
  contexte.renderSimpleStatus({
    state: "ok",
    icon: "✓",
    text: "Tout va bien · 5 apps en marche",
    hint: "Dernier contrôle : 18:06.",
  });
  resultat.encartVert = etatEncart();

  // Encart ambre : mise a jour disponible, bouton d'action visible.
  resultat.miseAJour = await appliquerPlan({
    ok: true,
    installed: true,
    update_available: true,
    local_seulement: 3,
    exposition: "local",
    connexion: "local",
    sso_available: false,
    addresses: [
      { nom: "FabHome", url: "http://192.168.1.50:3001", note: "" },
    ],
  });
  resultat.encartMiseAJour = etatEncart();

  // Encart rouge : la raison reste dans l'encart, le detail dans le bandeau.
  contexte.renderSimpleStatus({
    state: "blocked",
    icon: "!",
    text: "2 problèmes à régler · 4 apps en marche",
    hint: "Ouvre le journal pour la cause.",
  });
  resultat.encartRouge = etatEncart();

  // Changer l'exposition sans enregistrer : le bouton propose d'appliquer.
  planActuel = {
    ok: true,
    installed: true,
    update_available: false,
    exposition: "local",
    connexion: "local",
    sso_available: false,
  };
  await contexte.refreshSimpleSetup();
  getElement("simpleExpoDomaine").checked = true;
  contexte.renderSimpleSetup();
  resultat.choixModifie = {
    bouton: etatBouton(),
    hint: getElement("simpleRunHint").textContent,
    choix: etatChoix(),
  };

  // SSO reellement disponible : l'option s'active et reste un choix.
  resultat.ssoDisponible = await appliquerPlan({
    ok: true,
    installed: true,
    update_available: false,
    exposition: "local",
    connexion: "local",
    sso_available: true,
  });
  getElement("simpleAuthLocal").checked = false;
  getElement("simpleSsoRadio").checked = true;
  contexte.renderSimpleSetup();
  resultat.ssoChoisi = {
    bouton: etatBouton(),
    choix: etatChoix(),
  };

  // Compte unique deja pret : les trois lignes sont cochees, le bouton
  // n'annonce plus rien a preparer.
  getElement("simpleExpoDomaine").checked = false;
  getElement("simpleExpoLocal").checked = true;
  getElement("simpleAuthLocal").checked = false;
  getElement("simpleSsoRadio").checked = true;
  resultat.compteUniquePret = await appliquerPlan({
    ok: true,
    installed: true,
    update_available: false,
    exposition: "local",
    connexion: "sso",
    connexion_suggeree: "sso",
    sso_available: true,
    keycloak_ready: true,
    keycloak_etat: "pret",
    apps_connected: true,
    first_account_ready: true,
  });

  // Serveur neuf en compte unique : le bouton unique installe la suite puis
  // prepare le service de connexion et le premier compte.
  getElement("simpleExpoLocal").checked = true;
  getElement("simpleAuthLocal").checked = false;
  getElement("simpleSsoRadio").checked = true;
  resultat.compteUniqueASso = await appliquerPlan({
    ok: true,
    installed: false,
    update_available: false,
    exposition: "local",
    connexion: "local",
    connexion_suggeree: "sso",
    sso_available: false,
    keycloak_ready: false,
    keycloak_etat: "arrete",
    apps_connected: false,
    first_account_ready: false,
  });

  // Progression : texte, pourcentage, barre et etapes.
  contexte.simple_progress({
    etape: "fichiers",
    pourcentage: 14,
    texte: "On envoie les fichiers d'installation…",
  });
  contexte.simple_progress({
    etape: "audit",
    pourcentage: 32,
    texte: "On vérifie le serveur…",
  });
  resultat.progression = {
    visible: !getElement("simpleProgress").classList.contains("d-none"),
    texte: getElement("simpleProgressText").textContent,
    pourcentage: getElement("simpleProgressPercent").textContent,
    largeur: getElement("simpleProgressBar").style.width,
    etapes: (getElement("simpleProgressSteps").children || []).map(enfant => ({
      texte: enfant.textContent,
      className: enfant.className,
    })),
  };

  // Fin reussie.
  contexte.simple_done({
    ok: true,
    titre: "C'est prêt",
    message: "La suite est à jour.",
    action: "",
  });
  resultat.succes = {
    className: getElement("simpleResult").className,
    titre: getElement("simpleResult").children[0].textContent,
    message: getElement("simpleResult").children[1].textContent,
  };

  // Fin reussie avec le premier compte : le mot de passe n'est affiche qu'ici.
  contexte.simple_done({
    ok: true,
    titre: "C'est prêt",
    message: "La connexion est prête.",
    action: "",
    compte: {
      utilisateur: "admin",
      mot_de_passe: "Secret42",
      nouveau: true,
    },
  });
  const blocCompte = getElement("simpleResult").children[2];
  resultat.compteResultat = {
    className: getElement("simpleResult").className,
    utilisateur: blocCompte ? blocCompte.children[0].textContent : "",
    alerte: blocCompte && blocCompte.children[1] ? blocCompte.children[1].textContent : "",
    motDePasse: blocCompte && blocCompte.children[2] ? blocCompte.children[2].value : "",
    bouton: blocCompte && blocCompte.children[3] ? blocCompte.children[3].textContent : "",
  };

  // Fin en echec : une phrase et une action, jamais un code brut.
  contexte.simple_done({
    ok: false,
    titre: "L'action n'a pas abouti",
    message: "La connexion au serveur a été coupée.",
    action: "Vérifie le réseau, reconnecte-toi, puis réessaie.",
  });
  resultat.echec = {
    className: getElement("simpleResult").className,
    titre: getElement("simpleResult").children[0].textContent,
    message: getElement("simpleResult").children[1].textContent,
    action: getElement("simpleResult").children[2].textContent,
  };

  // Un clic sur le bouton envoie les deux choix a Eel, apres confirmation.
  planActuel = {
    ok: true,
    installed: false,
    update_available: false,
    exposition: "local",
    connexion: "local",
    sso_available: false,
  };
  await contexte.refreshSimpleSetup();
  getElement("simpleExpoLocalOnly").checked = false;
  getElement("simpleExpoLocal").checked = false;
  getElement("simpleExpoDomaine").checked = false;
  getElement("simpleExpoHttpsLocal").checked = true;
  getElement("simpleSsoRadio").checked = false;
  getElement("simpleAuthLocal").checked = true;
  const promesse = contexte.runSimpleInstallUpdate();
  getElement("confirmOk").declencher("click");
  getElement("confirmModal").declencher("hidden.bs.modal");
  await promesse;
  const appel = appels.filter(([nom]) => nom === "simple_install_update").pop();
  resultat.appel = appel ? appel[1] : null;

  // Fin de l'action precedente puis choix de la beta, domaine et rappel cible.
  contexte.simple_done({ ok: true, titre: "C'est prêt", message: "ok", action: "" });
  planActuel = {
    ok: true,
    installed: true,
    update_available: false,
    exposition: "domaine",
    connexion: "local",
    sso_available: false,
    canal: "stable",
    active: "stable",
    domaine: "mawheart.fr",
    channels: {
      stable: { installed: true, active: true, version: "1.45.5", commit: "aaa1111", date: "2026-12-01" },
      beta: { installed: true, active: false, version: "1.55.1", commit: "bbb2222", date: "2026-12-20" },
    },
  };
  await contexte.refreshSimpleSetup();
  getElement("simpleCanalStable").checked = false;
  getElement("simpleCanalBeta").checked = true;
  ["simpleExpoLocalOnly", "simpleExpoLocal", "simpleExpoHttpsLocal"].forEach(id => {
    getElement(id).checked = false;
  });
  getElement("simpleExpoDomaine").checked = true;
  getElement("simpleAuthLocal").checked = true;
  getElement("simpleSsoRadio").checked = false;
  getElement("simpleDomaine").value = "beta.mawheart.fr";
  contexte.renderSimpleSetup();
  resultat.canalBeta = {
    choix: contexte.simpleChoixCanal(),
    rappel: texteDe(getElement("simpleTargetReminder")),
    bouton: etatBouton(),
    apercu: texteDe(getElement("simpleDomaineApercu")),
    basculeVisible: !getElement("simpleSwitch").classList.contains("d-none"),
    basculeBouton: getElement("simpleSwitchButton").textContent,
  };

  // Le clic sur Appliquer en beta envoie le canal et le domaine.
  planActuel = {
    ok: true,
    installed: true,
    update_available: false,
    exposition: "local",
    connexion: "local",
    canal: "beta",
    active: "stable",
    domaine: "",
    channels: {
      stable: { installed: true, active: true },
      beta: { installed: true, active: false },
    },
  };
  await contexte.refreshSimpleSetup();
  getElement("simpleCanalStable").checked = false;
  getElement("simpleCanalBeta").checked = true;
  ["simpleExpoLocalOnly", "simpleExpoLocal", "simpleExpoHttpsLocal"].forEach(id => {
    getElement(id).checked = false;
  });
  getElement("simpleExpoDomaine").checked = true;
  getElement("simpleAuthLocal").checked = true;
  getElement("simpleSsoRadio").checked = false;
  getElement("simpleDomaine").value = "beta.mawheart.fr";
  const promesseBeta = contexte.runSimpleInstallUpdate();
  getElement("confirmOk").declencher("click");
  getElement("confirmModal").declencher("hidden.bs.modal");
  await promesseBeta;
  const appelBeta = appels.filter(([nom]) => nom === "simple_install_update").pop();
  resultat.appelBeta = appelBeta ? appelBeta[1] : null;
  contexte.simple_done({ ok: true, titre: "C'est prêt", message: "ok", action: "" });

  // Bascule vers la beta : confirmation puis appel simple_switch("beta").
  planActuel.active = "stable";
  planActuel.canal = "beta";
  await contexte.refreshSimpleSetup();
  getElement("simpleCanalStable").checked = false;
  getElement("simpleCanalBeta").checked = true;
  contexte.renderSimpleSetup();
  const appelsAvantBascule = appels.length;
  const promesseBascule = contexte.runSimpleSwitch();
  await Promise.resolve();
  await Promise.resolve();
  await Promise.resolve();
  const corpsBascule = getElement("confirmBody").textContent;
  getElement("confirmOk").declencher("click");
  getElement("confirmModal").declencher("hidden.bs.modal");
  await promesseBascule;
  const appelsBascule = appels.slice(appelsAvantBascule);
  const nomsBascule = appelsBascule.map(([nom]) => nom);
  const appelBascule = appelsBascule.filter(([nom]) => nom === "simple_switch").pop();
  resultat.bascule = {
    appel: appelBascule ? appelBascule[1] : null,
    visible: !getElement("simpleSwitch").classList.contains("d-none"),
    bouton: getElement("simpleSwitchButton").textContent,
    corps: corpsBascule,
    apercuAppele: nomsBascule.includes("simple_switch_preview"),
    ordre: [
      nomsBascule.indexOf("simple_switch_preview"),
      nomsBascule.indexOf("simple_switch"),
    ],
  };

  // Un contrôle refusé n'ouvre pas la bascule : le message reste à l'écran.
  contexte.simple_done({ ok: true, titre: "C'est prêt", message: "ok", action: "" });
  apercuBascule = {
    ok: false,
    titre: "Changement refusé avant la bascule",
    message: "FabHome : la table widgets_disponibles manque dans la base source.",
    action: "Corrige le problème indiqué, puis relance « Changer de version ». Rien n'a été modifié.",
  };
  const avantRefus = appels.filter(([nom]) => nom === "simple_switch").length;
  await contexte.runSimpleSwitch();
  resultat.basculeRefusee = {
    basculeAppelee:
      appels.filter(([nom]) => nom === "simple_switch").length > avantRefus,
    resultat: texteDe(getElement("simpleResult")),
  };
  apercuBascule = {
    ok: true,
    source: "stable",
    cible: "beta",
    versions: [{ app: "FabHome", source: "1.2.0", cible: "1.3.0" }],
    bases: [{ app: "FabHome", etat: "compatible", compatible: true, message: "Compatible" }],
    messages: [],
    sauvegarde: "Sauvegarde automatique des deux versions avant tout changement.",
  };
  // Texte de la confirmation avec les ecarts detailles et le choix de fusion.
  resultat.basculeDonnees = contexte.simpleSwitchApercuTexte(
    {
      ok: true,
      source: "beta",
      cible: "stable",
      versions: [{ app: "FabHome", source: "1.3.0", cible: "1.2.0" }],
      bases: [{ app: "FabHome", etat: "compatible", compatible: true, message: "Compatible" }],
      fusion_proposee: true,
      donnees: [
        "1 humain de plus dans la stable (annuaire, Annuaire).",
        "6 paramètres de plus dans la stable (tableau de bord, FabBoard).",
        "425 fiches de logiciels de plus dans la stable (inventaire, FabInventory).",
      ],
      espace_disque: "Espace disque : 25,0 Mo à copier, 100,0 Mo de marge, 12,0 Go libres sur le serveur.",
      messages: [],
      sauvegarde: "Sauvegarde automatique des deux versions avant tout changement.",
    },
    false
  );

  // Bascule avec ecart de donnees : deux boutons de choix explicites.
  apercuBascule = {
    ok: true,
    source: "stable",
    cible: "beta",
    versions: [{ app: "FabHome", source: "1.2.0", cible: "1.3.0" }],
    bases: [{ app: "FabHome", etat: "compatible", compatible: true, message: "Compatible" }],
    fusion_proposee: true,
    donnees: ["1 humain de plus dans la stable (annuaire, Annuaire)."],
    messages: [],
    sauvegarde: "Sauvegarde automatique des deux versions avant tout changement.",
  };
  planActuel.active = "stable";
  planActuel.canal = "beta";
  await contexte.refreshSimpleSetup();
  getElement("simpleCanalStable").checked = false;
  getElement("simpleCanalBeta").checked = true;
  contexte.renderSimpleSetup();
  const appelsAvantFusion = appels.length;
  const simplesAvantChoix = appels.filter(([nom]) => nom === "simple_switch").length;
  const promesseFusion = contexte.runSimpleSwitch();
  await Promise.resolve();
  await Promise.resolve();
  await Promise.resolve();
  const corpsFusion = getElement("confirmBody").textContent;
  const boutonSource = getElement("confirmOk").textContent;
  const boutonFusion = getElement("confirmFusion").textContent;
  const sansChoixAppele =
    appels.filter(([nom]) => nom === "simple_switch").length > simplesAvantChoix;
  getElement("confirmFusion").declencher("click");
  getElement("confirmModal").declencher("hidden.bs.modal");
  await promesseFusion;
  const appelsFusion = appels.slice(appelsAvantFusion);
  const appelFusion = appelsFusion.filter(([nom]) => nom === "simple_switch").pop();
  resultat.basculeFusion = {
    appel: appelFusion ? appelFusion[1] : null,
    corps: corpsFusion,
    boutonSource,
    boutonFusion,
    apercuAppele: appelsFusion.some(([nom]) => nom === "simple_switch_preview"),
    sansChoixAppele,
  };
  apercuBascule = {
    ok: true,
    source: "stable",
    cible: "beta",
    versions: [{ app: "FabHome", source: "1.2.0", cible: "1.3.0" }],
    bases: [{ app: "FabHome", etat: "compatible", compatible: true, message: "Compatible" }],
    messages: [],
    sauvegarde: "Sauvegarde automatique des deux versions avant tout changement.",
  };

  // Parcours local de la beta : ni domaine, ni DNS, ni NPM. Le champ domaine
  // et l'apercu beta.mawheart.fr restent disponibles quand on choisit domaine.
  contexte.simple_done({ ok: true, titre: "C'est prêt", message: "ok", action: "" });
  planActuel = {
    ok: true,
    installed: true,
    update_available: false,
    exposition: "local",
    connexion: "local",
    canal: "beta",
    active: "beta",
    domaine: "",
    channels: {
      stable: { installed: true, active: false },
      beta: { installed: true, active: true },
    },
    addresses: [
      { nom: "FabHome", url: "http://192.168.1.50:3101", note: "" },
      { nom: "Fabtrack", url: "http://192.168.1.50:5655", note: "" },
      { nom: "PretGo", url: "http://192.168.1.50:5100", note: "" },
      { nom: "FabBoard", url: "http://192.168.1.50:5680", note: "" },
      { nom: "FabInventory", url: "http://192.168.1.50:5690", note: "" },
    ],
  };
  await contexte.refreshSimpleSetup();
  getElement("simpleCanalStable").checked = false;
  getElement("simpleCanalBeta").checked = true;
  getElement("simpleAuthLocal").checked = true;
  getElement("simpleSsoRadio").checked = false;
  getElement("simpleDomaine").value = "";
  // En local, le bloc domaine est masque et les adresses sont en http local.
  ["simpleExpoLocalOnly", "simpleExpoLocal", "simpleExpoHttpsLocal", "simpleExpoDomaine"].forEach(id => {
    getElement(id).checked = false;
  });
  getElement("simpleExpoLocal").checked = true;
  contexte.renderSimpleSetup();
  contexte.renderSimpleAddresses();
  const localBeta = {
    exposition: contexte.simpleChoixExposition(),
    connexion: contexte.simpleChoixConnexion(),
    domaineVisible: !getElement("simpleDomaineBloc").classList.contains("d-none"),
    domaine: getElement("simpleDomaine").value,
    rappel: texteDe(getElement("simpleTargetReminder")),
    bouton: etatBouton(),
    adresses: lignesAdresses().map(ligne => ligne.url),
    apercuDomaine: "",
  };
  // En choisissant « Nom de domaine », le champ et l'apercu beta restent la.
  getElement("simpleExpoLocal").checked = false;
  getElement("simpleExpoDomaine").checked = true;
  getElement("simpleDomaine").value = "beta.mawheart.fr";
  contexte.renderSimpleSetup();
  localBeta.apercuDomaine = texteDe(getElement("simpleDomaineApercu"));
  resultat.localBeta = localBeta;

  // Clic sur Appliquer en local beta : aucun domaine transmis.
  planActuel = {
    ok: true,
    installed: true,
    update_available: false,
    exposition: "domaine",
    connexion: "local",
    canal: "beta",
    active: "beta",
    domaine: "beta.mawheart.fr",
    channels: {
      stable: { installed: true, active: false },
      beta: { installed: true, active: true },
    },
  };
  await contexte.refreshSimpleSetup();
  getElement("simpleCanalStable").checked = false;
  getElement("simpleCanalBeta").checked = true;
  getElement("simpleExpoDomaine").checked = false;
  getElement("simpleExpoLocal").checked = true;
  getElement("simpleAuthLocal").checked = true;
  getElement("simpleSsoRadio").checked = false;
  getElement("simpleDomaine").value = "";
  contexte.renderSimpleSetup();
  const promesseLocal = contexte.runSimpleInstallUpdate();
  getElement("confirmOk").declencher("click");
  getElement("confirmModal").declencher("hidden.bs.modal");
  await promesseLocal;
  const appelLocal = appels.filter(([nom]) => nom === "simple_install_update").pop();
  resultat.appelLocalBeta = appelLocal ? appelLocal[1] : null;

  console.log(JSON.stringify(resultat));
}

main().catch(erreur => {
  console.error(erreur && erreur.stack ? erreur.stack : String(erreur));
  process.exit(1);
});
