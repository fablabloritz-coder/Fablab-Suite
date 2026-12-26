#!/usr/bin/env node
/**
 * Pilote le rendu du moteur de reparation du mode simple.
 *
 * Le DOM et Eel sont simules : aucun serveur. Le pilote verifie qu'un seul
 * probleme est en grand, que les autres restent en une ligne, qu'une
 * reparation faite tout seul est dite, et qu'une reparation qui demande un
 * accord affiche le bon bouton.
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

// Reponse de `simple_repair_scan` pour le scenario de l'encart d'etat.
let scanReponse = null;
const eel = new Proxy(
  {},
  {
    get(_cible, nom) {
      if (nom === "then") return undefined;
      if (nom === "expose") return () => {};
      if (nom === "simple_repair_scan") {
        return () => () => Promise.resolve(scanReponse || {});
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

function texte(id) {
  return texteDe(getElement(id));
}

function lignes(id) {
  return (getElement(id).children || []).map(texteDe);
}

const scenarios = {};

// 1. Un probleme repare tout seul : bandeau vert, phrase claire.
contexte.renderSimpleRepair({
  state: "ok",
  problems: [],
  main: null,
  others: [],
  repaired: [
    { id: "docker-engine", message: "Le moteur des applications a été relancé." },
  ],
});
scenarios.repare = {
  visible: !getElement("simpleRepair").classList.contains("d-none"),
  classe: getElement("simpleRepair").className,
  badge: getElement("simpleRepairBadge").textContent,
  main: texte("simpleRepairMain"),
  repare: texte("simpleRepairRepaired"),
};

// 2. Un probleme qui demande une decision : disque plein, action avancee.
contexte.renderSimpleRepair({
  state: "blocked",
  problems: [
    {
      id: "disk-full",
      severity: "blocked",
      title: "Le disque du serveur est presque plein.",
      cause: "Il reste 1 Go libres sur 100 Go (1 %).",
      consequence: "Les sauvegardes et les mises à jour peuvent échouer.",
      action:
        "Ouvre le mode avancé, onglet Nettoyage, pour supprimer les anciennes images et les conteneurs arrêtés. Je ne supprime rien tout seul.",
      auto: false,
      confirm: "",
      details: [],
    },
  ],
  main: null,
  others: [],
  repaired: [],
});
scenarios.decision = {
  badge: getElement("simpleRepairBadge").textContent,
  main: texte("simpleRepairMain"),
  boutons: lignes("simpleRepairActions"),
};

// 3. Plusieurs problemes : un en grand, les autres en une ligne.
contexte.renderSimpleRepair({
  state: "blocked",
  problems: [
    {
      id: "app-stopped-fabtrack",
      severity: "blocked",
      title: "L'application Fabtrack est arrêtée.",
      cause: "Le conteneur fabsuite-fabtrack-1 n'est pas démarré.",
      consequence: "Les utilisateurs ne peuvent pas ouvrir Fabtrack.",
      action: "Je la redémarre une fois, puis je revérifie.",
      auto: true,
      confirm: "",
      details: [],
    },
    {
      id: "disk-full",
      severity: "blocked",
      title: "Le disque du serveur est presque plein.",
      cause: "Il reste 1 Go libres.",
      consequence: "Les sauvegardes peuvent échouer.",
      action: "Ouvre le mode avancé.",
      auto: false,
      confirm: "",
      details: [],
    },
    {
      id: "port-unknown-fabhome",
      severity: "attention",
      title: "Le port 3001 est déjà pris.",
      cause: "Le programme qui tient le port n'est pas connu.",
      consequence: "FabHome ne peut pas démarrer.",
      action: "Ouvre le mode avancé. Je ne touche à rien.",
      auto: false,
      confirm: "",
      details: [],
    },
  ],
  main: null,
  others: [],
  repaired: [],
});
scenarios.plusieurs = {
  badge: getElement("simpleRepairBadge").textContent,
  compte: getElement("simpleRepairCount").textContent,
  autres: lignes("simpleRepairOthers"),
};

// 4. Une application ne repond plus : accord demande avant le redemarrage.
contexte.renderSimpleRepair({
  state: "blocked",
  problems: [
    {
      id: "app-unresponsive-fabtrack",
      severity: "blocked",
      title: "L'application Fabtrack ne répond plus.",
      cause: "Le conteneur tourne, mais l'application ne répond pas.",
      consequence: "Les utilisateurs voient une erreur.",
      action: "Redémarrer les applications ? Ça prend une minute.",
      auto: false,
      confirm: "Redémarrer les applications ? Ça prend une minute.",
      details: [],
    },
  ],
  main: null,
  others: [],
  repaired: [],
});
scenarios.confirmation = {
  main: texte("simpleRepairMain"),
  boutons: lignes("simpleRepairActions"),
};

// 5. Moteur absent, installation refusee faute de droits : la ligne exacte.
contexte.renderSimpleRepair({
  state: "blocked",
  problems: [
    {
      id: "docker-missing",
      severity: "blocked",
      title: "Le moteur des applications n'est pas installé.",
      cause: "Le moteur des applications (Docker) n'est pas présent sur ce serveur.",
      consequence: "Les applications ne peuvent pas tourner.",
      action:
        "L'installation a déjà été tentée. Demande à une personne qui a les droits d'administrateur de lancer la ligne affichée, puis reviens vérifier.",
      auto: false,
      confirm: "",
      exhausted: true,
      command:
        "cd /srv/fablab-suite && NON_INTERACTIVE=1 ./fabsuite-ubuntu.sh prepare-host",
      details: [],
    },
  ],
  main: null,
  others: [],
  repaired: [],
});
scenarios.moteur_sans_droits = {
  main: texte("simpleRepairMain"),
  commande: texte("simpleRepairMain"),
  boutons: lignes("simpleRepairActions"),
};

// 6. Port tenu par la suite inspectee : information, mise a jour proposee,
// aucun arret.
const portSuite = {
  id: "port-suite-running",
  severity: "info",
  title:
    "FabLab Suite est déjà en marche sur les ports 3001, 5555, 5580 et 5590.",
  cause: "C'est la même installation que celle que je regarde.",
  consequence: "Rien n'est à réparer : les applications ont déjà leur place.",
  action:
    "Pour passer à la dernière version, ouvre « Mettre à jour la suite » ci-dessous. Rien n'est arrêté.",
  auto: false,
  repair: "update-suite",
  confirm: "",
  command: "run_fabsuite_ssh.ps1 -Update",
  details: ["FabHome : port 3001.", "Fabtrack : port 5555."],
};
contexte.renderSimpleRepair({
  state: "ok",
  problems: [portSuite],
  main: portSuite,
  others: [],
  repaired: [],
});
scenarios.port_suite = {
  badge: getElement("simpleRepairBadge").textContent,
  main: texte("simpleRepairMain"),
  boutons: lignes("simpleRepairActions"),
};

// 7. Port tenu par un autre logiciel : port libre propose, adresses a jour.
contexte.renderSimpleRepair({
  state: "blocked",
  problems: [
    {
      id: "port-other-fabhome",
      severity: "blocked",
      title: "Le port 3001 est utilisé par Apache.",
      cause: "Le port 3001 est déjà pris par Apache.",
      consequence: "FabHome ne peut pas démarrer sur ce port.",
      action:
        "Je peux choisir le port libre 4001 et mettre à jour les adresses. Rien n'est supprimé.",
      auto: false,
      repair: "change-port",
      confirm: "Changer le port de FabHome ? Les adresses changeront.",
      details: ["Programme : Apache (pid 123)."],
    },
  ],
  main: null,
  others: [],
  repaired: [],
});
scenarios.port_autre = {
  main: texte("simpleRepairMain"),
  boutons: lignes("simpleRepairActions"),
};

// 8. Port inconnu : rien touche, mode avance.
contexte.renderSimpleRepair({
  state: "attention",
  problems: [
    {
      id: "port-unknown-fabhome",
      severity: "attention",
      title: "Le port 3001 est déjà pris.",
      cause: "Le port 3001 est occupé, mais le programme qui le tient n'est pas connu.",
      consequence: "FabHome ne peut pas démarrer sur ce port.",
      action: "Ouvre le mode avancé pour voir ce qui tient le port. Je ne touche à rien.",
      auto: false,
      confirm: "",
      details: [
        "Le programme qui tient le port 3001 n'a pas pu être identifié.",
      ],
    },
  ],
  main: null,
  others: [],
  repaired: [],
});
scenarios.port_inconnu = {
  main: texte("simpleRepairMain"),
  boutons: lignes("simpleRepairActions"),
};

// 9. Domaine non regle : renvoi au champ du centre de controle.
const domaineNonRegle = {
  id: "domain-not-set",
  severity: "attention",
  title: "Le domaine n'est pas réglé.",
  cause: "Aucun nom de domaine n'est enregistré dans le centre de contrôle.",
  consequence: "Le site n'est joignable que par l'adresse IP du serveur.",
  action:
    "Renseigne le domaine dans le centre de contrôle, onglet Accès. Je ne touche à rien.",
  auto: false,
  confirm: "",
  details: [],
};
contexte.renderSimpleRepair({
  state: "attention",
  problems: [
    domaineNonRegle,
    {
      id: "cert-none",
      severity: "info",
      title: "Pas de certificat à surveiller.",
      cause: "Pas de domaine réglé, donc pas de certificat à surveiller.",
      consequence: "Le HTTPS public n'est pas actif.",
      action: "Renseigne le domaine si tu veux HTTPS.",
      auto: false,
      confirm: "",
      details: [],
    },
  ],
  main: domaineNonRegle,
  others: [],
  repaired: [],
});
scenarios.domaine_non_regle = {
  main: texte("simpleRepairMain"),
  autres: lignes("simpleRepairOthers"),
  boutons: lignes("simpleRepairActions"),
};

// 10. Domaine vers une autre adresse : ecrit, rien touche.
const domaineAutre = {
  id: "domain-other-address",
  severity: "blocked",
  title: "Le domaine pointe vers une autre adresse.",
  cause:
    "Le domaine fablab.example résout vers 203.0.113.9, pas vers ce serveur (192.0.2.10).",
  consequence: "Le site ne s'ouvre pas sur ce serveur.",
  action: "Change l'adresse chez l'hébergeur. Je ne touche à rien.",
  auto: false,
  confirm: "",
  details: ["Adresse du serveur : 192.0.2.10."],
};
contexte.renderSimpleRepair({
  state: "blocked",
  problems: [domaineAutre],
  main: domaineAutre,
  others: [],
  repaired: [],
});
scenarios.domaine_autre = {
  main: texte("simpleRepairMain"),
  boutons: lignes("simpleRepairActions"),
};

// 11. Routeur du domaine arrete : accord avant relance.
const routeurArrete = {
  id: "router-stopped",
  severity: "blocked",
  title: "Le routeur du domaine est arrêté.",
  cause: "Le routeur du domaine (NPM, port 81) ne répond pas.",
  consequence: "Le site ne s'ouvre pas, même si la suite tourne.",
  action: "Je peux relancer le routeur. Rien n'est relancé sans ton accord.",
  auto: false,
  repair: "restart-router",
  confirm: "Relancer le routeur du domaine ? Ça prend une minute.",
  details: [],
};
contexte.renderSimpleRepair({
  state: "blocked",
  problems: [routeurArrete],
  main: routeurArrete,
  others: [],
  repaired: [],
});
scenarios.routeur_arrete = {
  main: texte("simpleRepairMain"),
  boutons: lignes("simpleRepairActions"),
};

// 12. Certificat bientot perime : renouvellement propose.
const certBientot = {
  id: "cert-soon",
  severity: "attention",
  title: "Le certificat HTTPS expire bientôt.",
  cause: "Il expire dans 5 jours, le 17/12/2026.",
  consequence: "Le navigateur affichera un avertissement après cette date.",
  action: "Le routeur le renouvelle seul. Je peux lancer le renouvellement maintenant.",
  auto: false,
  repair: "renew-cert",
  confirm: "Renouveler le certificat ? Le routeur peut redémarrer une minute.",
  details: ["Aucune clé privée n'est lue ni affichée."],
};
contexte.renderSimpleRepair({
  state: "attention",
  problems: [certBientot],
  main: certBientot,
  others: [],
  repaired: [],
});
scenarios.cert_bientot = {
  main: texte("simpleRepairMain"),
  boutons: lignes("simpleRepairActions"),
};

// 13. Certificat expire : ce n'est pas une attaque, renouvellement propose.
const certExpire = {
  id: "cert-expired",
  severity: "blocked",
  title: "Le certificat HTTPS a expiré.",
  cause: "Le certificat a expiré le 01/12/2026.",
  consequence:
    "Le navigateur affiche un avertissement. Ce n'est pas une attaque : le certificat doit être renouvelé.",
  action: "Je peux lancer le renouvellement. Rien n'est touché sans ton accord.",
  auto: false,
  repair: "renew-cert",
  confirm: "Renouveler le certificat ? Le routeur peut redémarrer une minute.",
  details: ["Aucune clé privée n'est lue ni affichée."],
};
contexte.renderSimpleRepair({
  state: "blocked",
  problems: [certExpire],
  main: certExpire,
  others: [],
  repaired: [],
});
scenarios.cert_expire = {
  main: texte("simpleRepairMain"),
  boutons: lignes("simpleRepairActions"),
};

// 14. Heure decalee : ecart dit, resynchronisation proposee.
const heureDecalee = {
  id: "time-drift",
  severity: "attention",
  title: "L'heure du serveur est décalée.",
  cause:
    "Le serveur est en retard de 2 minutes par rapport à l'heure de référence (125 secondes).",
  consequence:
    "Les certificats et les connexions peuvent refuser une machine dont l'heure est fausse.",
  action: "Je peux resynchroniser l'heure. Rien n'est changé sans ton accord.",
  auto: false,
  repair: "resync-time",
  confirm: "Resynchroniser l'heure du serveur ?",
  details: ["C'est le problème le plus souvent invisible."],
};
contexte.renderSimpleRepair({
  state: "attention",
  problems: [heureDecalee],
  main: heureDecalee,
  others: [],
  repaired: [],
});
scenarios.heure_decalee = {
  main: texte("simpleRepairMain"),
  boutons: lignes("simpleRepairActions"),
};

// 15. Pronote injoignable : information, pas panne du serveur.
const pronote = {
  id: "pronote-unreachable",
  severity: "info",
  title: "Pronote ne répond pas en ce moment.",
  cause: "Pronote ne répond pas en ce moment, ce n'est pas votre installation.",
  consequence: "Les synchros Pronote de PretGo sont en attente.",
  action: "Rien à faire sur le serveur. Réessaie plus tard dans PretGo.",
  auto: false,
  confirm: "",
  details: ["Dernier état connu : injoignable (journal des dernières 24 h)."],
};
contexte.renderSimpleRepair({
  state: "ok",
  problems: [pronote],
  main: pronote,
  others: [],
  repaired: [],
});
scenarios.pronote = {
  badge: getElement("simpleRepairBadge").textContent,
  main: texte("simpleRepairMain"),
  boutons: lignes("simpleRepairActions"),
};



// 16. Une reparation deja tentee sans commande : on ne la rejoue pas, on
// revérifie apres une correction manuelle.
const epuise = {
  id: "docker-engine",
  title: "Le moteur des applications ne répond pas",
  cause: "La réparation a déjà été tentée et n'a pas suffi.",
  consequence: "Les applications restent arrêtées.",
  action: "La réparation a déjà été tentée. Vérifie le serveur, puis revérifie.",
  severity: "blocked",
  auto: false,
  repair: "restart-docker",
  confirm: "",
  exhausted: true,
  command: "",
  details: [],
};
contexte.renderSimpleRepair({
  state: "blocked",
  problems: [epuise],
  main: epuise,
  others: [],
  repaired: [],
});
scenarios.epuise = {
  main: texte("simpleRepairMain"),
  boutons: lignes("simpleRepairActions"),
};

// 17. Fiche regeneree : l'information reste visible meme sans probleme.
const noteFiche =
  "La fiche d'état de l'installation était absente : elle a été régénérée depuis l'état réel du serveur.";
contexte.renderSimpleRepair({
  state: "ok",
  problems: [],
  main: null,
  others: [],
  repaired: [],
  fiche_note: noteFiche,
});
scenarios.fiche = {
  visible: !getElement("simpleRepair").classList.contains("d-none"),
  badge: getElement("simpleRepairBadge").textContent,
  main: texte("simpleRepairMain"),
  fiche: texte("simpleRepairFiche"),
  ficheVisible: !getElement("simpleRepairFiche").classList.contains("d-none"),
};
contexte.renderSimpleRepair({
  state: "ok",
  problems: [],
  main: null,
  others: [],
  repaired: [],
  fiche_note: "",
});
scenarios.ficheVide = {
  visible: !getElement("simpleRepair").classList.contains("d-none"),
  fiche: texte("simpleRepairFiche"),
  ficheVisible: !getElement("simpleRepairFiche").classList.contains("d-none"),
};

// 15bis. Une simple information ne peint pas l'encart d'etat en rouge.
(async () => {
  vm.runInContext('currentMode = "ssh"; sshConnected = true;', contexte);
  document.body.classList.add("mode-simple");
  scanReponse = {
    state: "ok",
    problems: [pronote],
    main: pronote,
    others: [],
    repaired: [],
  };
  await contexte.refreshSimpleRepairs();
  scenarios.encartInfo = {
    className: getElement("simpleStatus").className,
    icone: getElement("simpleStatusIcon").textContent,
    texte: getElement("simpleStatusText").textContent,
  };

  process.stdout.write(JSON.stringify({ scenarios }));
})();
