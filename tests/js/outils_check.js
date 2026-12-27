#!/usr/bin/env node
"use strict";

/**
 * Pilote le rendu et les boutons de la carte Outils (DOM et Eel simules).
 * Verifie surtout : un outil absent de la fiche n'apparait pas, un outil non
 * joignable affiche "etat inconnu" et pas "arrete", et aucun mot de passe
 * n'est affiche.
 */

const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { createFakeDom } = require("./fake_dom");

const appPath = process.argv[2] || path.resolve(__dirname, "../../web/js/app.js");
const source = fs.readFileSync(appPath, "utf8");
const fauxDom = createFakeDom();
const { document, window, getElement } = fauxDom;

let statutReponse = { ok: true, tools: [] };
let resetReponse = { ok: true, file: "/home/steven/glitchtip/identifiants-admin.txt", message: "ok" };
let credentialsReponse = {
  ok: true,
  outil: "glitchtip",
  label: "GlitchTip",
  url: "http://192.168.1.65:5800",
  identifiant: "admin@fabsuite.local",
  mot_de_passe: "SECRET-OUTIL-A-NE-PAS-AFFICHER",
  cree_le: "2026-12-27T14:50:00+00:00",
  note: "Compte admin dedie FabLab Suite.",
};
const appels = [];
const copies = [];

const eel = new Proxy(
  {},
  {
    get(_cible, nom) {
      if (nom === "then") return undefined;
      if (nom === "expose") return () => {};
      if (nom === "outils_status") {
        return () => () => Promise.resolve(statutReponse);
      }
      if (nom === "outils_open_url") {
        return (id) => () => {
          appels.push(["outils_open_url", id]);
          return Promise.resolve({ ok: true, url: "http://192.168.1.65:5800" });
        };
      }
      if (nom === "outils_open_logs") {
        return (id) => () => {
          appels.push(["outils_open_logs", id]);
          return Promise.resolve({ ok: true, url: "http://192.168.1.65:5801/show?name=glitchtip-web" });
        };
      }
      if (nom === "outils_restart") {
        return (id) => () => {
          appels.push(["outils_restart", id]);
          return Promise.resolve({ ok: true, message: "redemarre" });
        };
      }
      if (nom === "outils_backup") {
        return (id) => () => {
          appels.push(["outils_backup", id]);
          return Promise.resolve({ ok: true, file: "/tmp/glitchtip.sql", message: "sauvegarde" });
        };
      }
      if (nom === "outils_reset_password") {
        return (id) => () => {
          appels.push(["outils_reset_password", id]);
          return Promise.resolve(resetReponse);
        };
      }
      if (nom === "outils_credentials") {
        return (id) => () => {
          appels.push(["outils_credentials", id]);
          return Promise.resolve(credentialsReponse);
        };
      }
      return () => () => Promise.resolve({});
    },
  }
);

const contexte = vm.createContext({
  console,
  document,
  window,
  eel,
  bootstrap: {
    Modal: { getOrCreateInstance: () => ({ show() {}, hide() {}, dispose() {} }) },
    Tab: class { show() {} },
    Collapse: class { static getInstance() { return null; } },
  },
  navigator: {
    clipboard: {
      writeText: (valeur) => {
        copies.push(String(valeur));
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
vm.runInContext('currentMode = "ssh"; sshConnected = true;', contexte);
vm.runInContext("confirmDialog = async () => true;", contexte);

function texteDe(noeud) {
  if (!noeud) return "";
  if (noeud.children && noeud.children.length) {
    return noeud.children.map(texteDe).join(" ");
  }
  return noeud.textContent || "";
}

function parcourir(noeud, resultat) {
  if (!noeud) return resultat;
  resultat.push(noeud);
  (noeud.children || []).forEach((enfant) => parcourir(enfant, resultat));
  return resultat;
}

function boutons(noeud) {
  return parcourir(noeud, []).filter((element) => element.type === "button");
}

function trouverBouton(noeud, libelle) {
  return boutons(noeud).find((bouton) => bouton.textContent === libelle);
}

function descriptionDe(noeud) {
  const elements = parcourir(noeud, []).filter((element) =>
    String(element.className || "").includes("outils-description")
  );
  return {
    count: elements.length,
    texte: elements.map((element) => element.textContent).join(" "),
  };
}

async function attendre() {
  for (let i = 0; i < 15; i += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}

function outil(id, label, etat, extra) {
  return Object.assign(
    {
      id,
      label,
      state: etat,
      state_label: etat === "running" ? "en marche" : etat === "stopped" ? "arrêté" : "état inconnu",
      detail: "",
      version: "1.2.3",
      memory: "10 Mo / 64 Mo",
      can_open: true,
      can_logs: true,
      can_restart: true,
      can_backup: false,
      can_reset_password: false,
    },
    extra || {}
  );
}

const scenarios = {};

(async () => {
  // 1. Etat normal : 5 outils presents, Scrutiny absent n'est pas invente.
  statutReponse = {
    ok: true,
    tools: [
      outil("glitchtip", "GlitchTip", "running", {
        version: "6.2.6",
        memory: "84 Mo / 256 Mo",
        can_backup: true,
        can_reset_password: true,
        description: "Remonte les erreurs des apps pour comprendre ce qui plante.",
      }),
      outil("dozzle", "Dozzle", "running", {
        description: "Affiche les journaux des conteneurs, sans terminal.",
        can_reset_password: true,
        has_credentials: true,
        identifiant: "dozzle_efae43",
      }),
      outil("beszel", "Beszel", "running", {
        description: "Montre la mémoire, le processeur et le disque en direct.",
        can_reset_password: true,
        has_credentials: true,
        identifiant: "admin@servlefchr.local",
      }),
      outil("diun", "Diun", "running", {
        can_open: false,
        description: "Prévient quand une image a une nouvelle version disponible.",
      }),
      outil("healthchecks", "Healthchecks", "running", {
        version: "5.0.3",
        memory: "244 Mo / 384 Mo",
        description: "Surveille les tâches prévues : sauvegardes et reboot.",
        can_reset_password: true,
        has_credentials: true,
        identifiant: "s.lefrancois54@gmail.com",
      }),
    ],
  };
  await contexte.refreshOutils();
  const liste = getElement("outilsList");
  const lignes = liste.children;
  const texteNormal = texteDe(liste);
  const ligneGlitchtip = lignes.find((ligne) => ligne.dataset.outil === "glitchtip");
  const libellesGlitchtip = boutons(ligneGlitchtip).map((bouton) => bouton.textContent);
  const ligneHealthchecks = lignes.find((ligne) => ligne.dataset.outil === "healthchecks");
  const libellesHealthchecks = boutons(ligneHealthchecks).map((bouton) => bouton.textContent);
  const ligneDozzle = lignes.find((ligne) => ligne.dataset.outil === "dozzle");
  const ligneBeszel = lignes.find((ligne) => ligne.dataset.outil === "beszel");
  scenarios.normal = {
    badge: getElement("outilsBadge").textContent,
    nombre: lignes.length,
    ids: lignes.map((ligne) => ligne.dataset.outil),
    contientHealthchecks: /healthchecks/i.test(texteNormal),
    contientScrutiny: /scrutiny/i.test(texteNormal),
    libellesHealthchecks,
    libellesDozzle: boutons(ligneDozzle).map((bouton) => bouton.textContent),
    libellesBeszel: boutons(ligneBeszel).map((bouton) => bouton.textContent),
    pastille: parcourir(ligneGlitchtip, []).find((e) => e.className.includes("outils-dot")).textContent,
    libellesGlitchtip,
    versionVisible: texteNormal.includes("6.2.6") && texteNormal.includes("84 Mo / 256 Mo"),
    descriptions: lignes.map((ligne) => {
      const description = descriptionDe(ligne);
      return { id: ligne.dataset.outil, count: description.count, texte: description.texte };
    }),
  };

  // 2. Un outil arrete : pastille rouge et libelle "arrete".
  statutReponse = {
    ok: true,
    tools: [
      outil("dozzle", "Dozzle", "stopped", {
        detail: "conteneur dozzle arrêté (Exited (0))",
      }),
    ],
  };
  await contexte.refreshOutils();
  const ligneArrete = getElement("outilsList").children[0];
  const texteArrete = texteDe(ligneArrete);
  scenarios.arrete = {
    badge: getElement("outilsBadge").textContent,
    pastille: parcourir(ligneArrete, []).find((e) => e.className.includes("outils-dot")).textContent,
    texte: texteArrete,
  };

  // 3. Outil non joignable : etat inconnu, jamais "arrete".
  statutReponse = {
    ok: true,
    tools: [
      outil("glitchtip", "GlitchTip", "unknown", {
        detail: "État inconnu : conteneurs en marche mais sonde injoignable (URLError).",
      }),
    ],
  };
  await contexte.refreshOutils();
  const ligneInconnue = getElement("outilsList").children[0];
  const texteInconnu = texteDe(ligneInconnue);
  scenarios.inconnu = {
    badge: getElement("outilsBadge").textContent,
    pastille: parcourir(ligneInconnue, []).find((e) => e.className.includes("outils-dot")).textContent,
    contientEtatInconnu: texteInconnu.includes("état inconnu"),
    contientArrete: texteInconnu.includes("arrêté"),
    texte: texteInconnu,
  };

  // 3b. Description vide ou absente : rien de plus, la ligne reste lisible.
  statutReponse = {
    ok: true,
    tools: [
      outil("dozzle", "Dozzle", "running", { description: "" }),
      outil("beszel", "Beszel", "running"),
    ],
  };
  await contexte.refreshOutils();
  const lignesVide = getElement("outilsList").children;
  scenarios.descriptionVide = {
    badge: getElement("outilsBadge").textContent,
    ids: lignesVide.map((ligne) => ligne.dataset.outil),
    descriptions: lignesVide.map((ligne) => descriptionDe(ligne)),
    textes: lignesVide.map((ligne) => texteDe(ligne)),
    boutons: lignesVide.map((ligne) => boutons(ligne).map((bouton) => bouton.textContent)),
  };

  // 3b bis. Outil avec compte mais changement de mot de passe impossible :
  // bouton desactive et raison visible.
  statutReponse = {
    ok: true,
    tools: [
      outil("dozzle", "Dozzle", "running", {
        has_credentials: true,
        can_reset_password: false,
        reset_password_reason:
          "Changement du mot de passe indisponible : méthode absente pour cet outil.",
        identifiant: "dozzle_efae43",
      }),
    ],
  };
  await contexte.refreshOutils();
  const ligneIndispo = getElement("outilsList").children[0];
  const boutonIndispo = trouverBouton(
    ligneIndispo,
    "Réinitialiser le mot de passe Dozzle"
  );
  const raisonIndispo = parcourir(ligneIndispo, []).find((element) =>
    String(element.className || "").includes("outils-reset-raison")
  );
  appels.length = 0;
  if (boutonIndispo) {
    boutonIndispo.declencher("click");
    await attendre();
  }
  scenarios.resetIndisponible = {
    present: Boolean(boutonIndispo),
    disabled: Boolean(boutonIndispo && boutonIndispo.disabled),
    title: boutonIndispo ? boutonIndispo.title : "",
    raisonVisible: raisonIndispo ? raisonIndispo.textContent : "",
    appels: appels.slice(),
  };

  // 3c. Outil inconnu du GUI mais decrit dans la fiche : rendu generique.
  statutReponse = {
    ok: true,
    tools: [
      outil("outil-maison", "Outil maison", "running", {
        description: "Surveille un service maison.",
        can_open: false,
        can_logs: false,
        can_backup: false,
        can_reset_password: false,
      }),
    ],
  };
  await contexte.refreshOutils();
  const ligneMaison = getElement("outilsList").children[0];
  const descriptionMaison = descriptionDe(ligneMaison);
  scenarios.outilInconnu = {
    badge: getElement("outilsBadge").textContent,
    ids: [ligneMaison.dataset.outil],
    description: descriptionMaison.texte,
    nombreDescriptions: descriptionMaison.count,
    texte: texteDe(ligneMaison),
  };

  // 4. Fiche inconnue : pas de fausse panne, proposition de regenerer.
  statutReponse = {
    ok: false,
    unknown: true,
    tools: [],
    error: "État inconnu : la fiche d'état de l'installation est absente ou illisible.",
    action: "Clique sur « Rafraîchir » pour régénérer la fiche d'état.",
  };
  await contexte.refreshOutils();
  const texteFiche = texteDe(getElement("outilsList"));
  scenarios.ficheInconnue = {
    badge: getElement("outilsBadge").textContent,
    pastille: parcourir(getElement("outilsList"), [])
      .find((e) => e.className.includes("outils-dot")).textContent,
    contientEtatInconnu: texteFiche.includes("État inconnu"),
    contientRegenerer: texteFiche.includes("régénérer la fiche d'état"),
    nombreLignes: getElement("outilsList").children.length,
  };

  // 5. Les boutons appellent Eel avec l'identifiant de la fiche, et le mot
  //    de passe n'est jamais affiche.
  appels.length = 0;
  resetReponse = {
    ok: true,
    file: "/home/steven/glitchtip/identifiants-admin.txt",
    message: "Nouveau mot de passe enregistré (droits 600).",
    password: "FUITE-A-NE-JAMAIS-AFFICHER",
  };
  statutReponse = {
    ok: true,
    tools: [
      outil("glitchtip", "GlitchTip", "running", {
        can_backup: true,
        can_reset_password: true,
      }),
    ],
  };
  await contexte.refreshOutils();
  const ligneActions = getElement("outilsList").children.find(
    (ligne) => ligne.dataset.outil === "glitchtip"
  );
  for (const libelle of ["Ouvrir", "Journaux", "Sauvegarder", "Redémarrer"]) {
    const bouton = trouverBouton(ligneActions, libelle);
    if (bouton) {
      bouton.declencher("click");
      await attendre();
    }
  }
  const boutonReset = trouverBouton(ligneActions, "Réinitialiser le mot de passe GlitchTip");
  if (boutonReset) {
    boutonReset.declencher("click");
    await attendre();
  }
  const texteApresReset = getElement("outilsStatus").textContent;
  const ligneApresReset = getElement("outilsList").children.find(
    (ligne) => ligne.dataset.outil === "glitchtip"
  );
  const blocReset = parcourir(ligneApresReset, []).find((element) =>
    String(element.className || "").includes("outils-reset-secret")
  );
  const champReset = parcourir(blocReset, []).find((element) =>
    String(element.className || "")
      .split(/\s+/)
      .includes("outils-reset-password")
  );
  const boutonCopierReset = trouverBouton(blocReset, "Copier le mot de passe");
  if (boutonCopierReset) {
    boutonCopierReset.declencher("click");
    await attendre();
  }
  const texteApresCopieReset = getElement("outilsStatus").textContent;
  const valeurAvantFermeture = champReset ? champReset.value : "";
  const boutonFermerReset = trouverBouton(blocReset, "Fermer");
  if (boutonFermerReset) {
    boutonFermerReset.declencher("click");
    await attendre();
  }
  const blocResetEncoreLa = parcourir(getElement("outilsList"), []).some((element) =>
    String(element.className || "").includes("outils-reset-secret")
  );
  const secretAttendu = "SECRET-OUTIL-A-NE-PAS-AFFICHER";
  scenarios.actions = {
    appels: appels.slice(),
    texteReset: texteApresReset,
    motDePasseAffiche: texteApresReset.includes("FUITE-A-NE-JAMAIS-AFFICHER"),
    fichierAffiche: texteApresReset.includes("/home/steven/glitchtip/identifiants-admin.txt"),
    blocPresent: Boolean(blocReset),
    motDePasseUneFois: valeurAvantFermeture,
    secretUneFoisAttendu: secretAttendu,
    secretDansStatut:
      texteApresReset.includes(secretAttendu) ||
      texteApresCopieReset.includes(secretAttendu),
    copieSecret: copies.includes(secretAttendu),
    blocFerme: !blocResetEncoreLa,
    champVideApresFermeture: champReset ? champReset.value === "" : false,
  };

  // 6. Identifiants : bouton a cote d'Ouvrir, mot de passe masque par defaut,
  //    copie sans affichage, fermeture qui retire le panneau.
  appels.length = 0;
  copies.length = 0;
  statutReponse = {
    ok: true,
    tools: [
      outil("glitchtip", "GlitchTip", "running", {
        can_backup: true,
        can_reset_password: true,
        has_credentials: true,
        identifiant: "admin@fabsuite.local",
      }),
    ],
  };
  await contexte.refreshOutils();
  const ligneCred = getElement("outilsList").children.find(
    (ligne) => ligne.dataset.outil === "glitchtip"
  );
  const boutonsCred = boutons(ligneCred).map((bouton) => bouton.textContent);
  const boutonIdentifiants = trouverBouton(ligneCred, "Identifiants");
  if (boutonIdentifiants) {
    boutonIdentifiants.declencher("click");
    await attendre();
  }
  const panneau = (ligneCred.children || []).find((enfant) =>
    String(enfant.className || "").includes("outils-credentials")
  );
  const textePanneau = texteDe(panneau);
  const champMdp = parcourir(panneau, []).find((element) =>
    String(element.className || "")
      .split(/\s+/)
      .includes("outils-cred-password")
  );
  const etatInitial = {
    champPresent: Boolean(champMdp),
    champMasque: Boolean(champMdp && champMdp.classList.contains("d-none")),
    valeurChamp: champMdp ? champMdp.value : "",
  };
  const boutonAfficher = trouverBouton(panneau, "Afficher le mot de passe");
  if (boutonAfficher) {
    boutonAfficher.declencher("click");
    await attendre();
  }
  const etatAffiche = {
    champMasque: Boolean(champMdp && champMdp.classList.contains("d-none")),
    valeurChamp: champMdp ? champMdp.value : "",
    bouton: boutonAfficher ? boutonAfficher.textContent : "",
  };
  const boutonCopier = trouverBouton(panneau, "Copier le mot de passe");
  if (boutonCopier) {
    boutonCopier.declencher("click");
    await attendre();
  }
  const boutonCopierLogin = trouverBouton(panneau, "Copier l'identifiant");
  if (boutonCopierLogin) {
    boutonCopierLogin.declencher("click");
    await attendre();
  }
  const texteStatutCopie = getElement("outilsStatus").textContent;
  if (boutonIdentifiants) {
    boutonIdentifiants.declencher("click");
    await attendre();
  }
  const panneauApresFermeture = (ligneCred.children || []).find((enfant) =>
    String(enfant.className || "").includes("outils-credentials")
  );
  scenarios.identifiants = {
    boutons: boutonsCred,
    textePanneau: textePanneau,
    motDePasseDansTexte: textePanneau.includes("SECRET-OUTIL-A-NE-PAS-AFFICHER"),
    urlPresente: textePanneau.includes("http://192.168.1.65:5800"),
    identifiantPresent: textePanneau.includes("admin@fabsuite.local"),
    etatInitial: etatInitial,
    etatAffiche: etatAffiche,
    copies: copies.slice(),
    texteStatutCopie: texteStatutCopie,
    secretDansStatut: texteStatutCopie.includes("SECRET-OUTIL-A-NE-PAS-AFFICHER"),
    panneauFerme: !panneauApresFermeture,
    appels: appels.slice(),
  };

  process.stdout.write(JSON.stringify({ scenarios }));
})();
