#!/usr/bin/env node
/**
 * Pilote la section « Alertes de sauvegarde » du mode simple.
 *
 * Le DOM et Eel sont simules : aucun envoi reel. Le pilote verifie la case
 * decochee par defaut, le choix Discord avec apercu, l'essai reussi, l'essai
 * refuse et surtout qu'aucun envoi ne part quand la case est decochee.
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

const contexte = vm.createContext({
  console,
  document,
  window,
  eel,
  bootstrap: {
    Modal: { getOrCreateInstance: () => ({ show() {}, hide() {}, dispose() {} }) },
    Tab: class { show() {} },
    Collapse: { getInstance: () => null },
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
  URL,
});

vm.runInContext(source, contexte, { filename: appPath });
vm.runInContext('currentMode = "ssh"; sshConnected = true;', contexte);
contexte.simpleNotifyInit();

function texte(id) {
  return getElement(id).textContent || "";
}

function appelsDe(nom) {
  return appels.filter(appel => appel.nom === nom);
}

function viderAppels() {
  appels.length = 0;
}

const scenarios = {};

async function principal() {
  // 1. Aucune alerte enregistree : case decochee, champs caches.
  reponses = {
    simple_backup_settings: {
      ok: true,
      notify: { webhook: false, email: false, prefix: "", suffix: "" },
      backup_timer: { calendar: "*-*-* 03:30:00" },
      verify_timer: { calendar: "*-*-* 04:30:00" },
    },
  };
  await contexte.refreshSimpleBackupAlerts();
  scenarios.defaut = {
    cochee: Boolean(getElement("simpleNotifyEnabled").checked),
    canal: contexte.simpleNotifyChannel(),
    champsCaches: getElement("simpleNotifyFields").classList.contains("d-none"),
    heureBackup: getElement("simpleBackupTime").value,
    heureVerify: getElement("simpleVerifyTime").value,
    resultat: texte("simpleNotifyTestResult"),
  };

  // 2. Webhook Discord deja enregistre : case cochee, choix Discord, apercu.
  reponses = {
    simple_backup_settings: {
      ok: true,
      notify: {
        webhook: true,
        email: false,
        format: "discord",
        prefix: "[Atelier]",
        suffix: "",
      },
      backup_timer: { calendar: "*-*-* 03:30:00" },
      verify_timer: { calendar: "*-*-* 04:30:00" },
    },
    notify_preview: {
      format: "discord",
      unsaved: false,
      text: "[Atelier] FabLab Suite : la sauvegarde planifiee a echoue (code 1) sur serveur.",
    },
  };
  await contexte.refreshSimpleBackupAlerts();
  await contexte.simpleNotifyPreview();
  scenarios.discord = {
    cochee: Boolean(getElement("simpleNotifyEnabled").checked),
    discord: Boolean(getElement("simpleNotifyDiscord").checked),
    champsVisibles: !getElement("simpleNotifyDiscordFields").classList.contains("d-none"),
    placeholder: getElement("simpleNotifyWebhook").placeholder,
    apercu: texte("simpleNotifyPreview"),
  };

  // 3. Essai reussi : le message part avec la selection affichee.
  viderAppels();
  reponses.notify_test = {
    ok: true,
    http_code: "204",
    detail: "message accepte",
    format: "discord",
  };
  await contexte.simpleNotifyTest();
  scenarios.essai_reussi = {
    resultat: texte("simpleNotifyTestResult"),
    appels: appelsDe("notify_test").length,
    selection: appelsDe("notify_test")[0] ? appelsDe("notify_test")[0].args[0] : null,
  };

  // 4. Essai refuse : la raison est en clair, jamais un code seul.
  reponses.notify_test = {
    ok: false,
    http_code: "404",
    detail: "Unknown Webhook",
    format: "discord",
  };
  await contexte.simpleNotifyTest();
  scenarios.essai_refuse = {
    resultat: texte("simpleNotifyTestResult"),
  };

  // 5. Case decochee : aucun envoi, meme si un webhook est encore affiche.
  getElement("simpleNotifyEnabled").checked = false;
  getElement("simpleNotifyNone").checked = true;
  contexte.simpleNotifyApplyVisibility();
  viderAppels();
  await contexte.simpleNotifyTest();
  scenarios.sans_envoi = {
    resultat: texte("simpleNotifyTestResult"),
    appels: appelsDe("notify_test").length,
  };

  // 6. Enregistrement sans alerte : le payload dit explicitement aucune.
  viderAppels();
  reponses.simple_save_backup_settings = { ok: true };
  getElement("simpleBackupTime").value = "03:30";
  getElement("simpleVerifyTime").value = "04:30";
  await contexte.simpleSaveBackupSettings();
  scenarios.enregistrement_sans_alerte = {
    payload: appelsDe("simple_save_backup_settings")[0]
      ? appelsDe("simple_save_backup_settings")[0].args[0]
      : null,
    resultat: texte("simpleBackupSaveResult"),
  };

  // 7. Heure invalide : rien ne part au serveur.
  viderAppels();
  getElement("simpleBackupTime").value = "25:00";
  await contexte.simpleSaveBackupSettings();
  scenarios.heure_invalide = {
    appels: appelsDe("simple_save_backup_settings").length,
    resultat: texte("simpleBackupSaveResult"),
  };

  // 8. La connexion arrive avant la lecture de l'etat : la valeur est bien sur
  // le serveur, la section doit la montrer quand meme (etat lu en retard).
  reponses.simple_backup_settings = {
    ok: true,
    notify: { webhook: true, email: false, format: "discord", prefix: "", suffix: "" },
    backup_timer: { calendar: "*-*-* 03:30:00" },
    verify_timer: { calendar: "*-*-* 04:30:00" },
  };
  getElement("simpleNotifyEnabled").checked = false;
  getElement("simpleNotifyDiscord").checked = false;
  getElement("simpleNotifyNone").checked = true;
  getElement("simpleNotifyTestResult").textContent = "";
  viderAppels();
  document.body.classList.add("mode-simple");
  vm.runInContext('currentMode = "local"; sshConnected = false;', contexte);
  contexte.set_connection_status("Connecté", true);
  await new Promise(r => setImmediate(r));
  await new Promise(r => setImmediate(r));
  contexte.applyBackendState({ run_mode: "ssh" });
  await new Promise(r => setImmediate(r));
  await new Promise(r => setImmediate(r));
  scenarios.connexion_avant_etat = {
    resultat: texte("simpleNotifyTestResult"),
    cochee: Boolean(getElement("simpleNotifyEnabled").checked),
    discord: Boolean(getElement("simpleNotifyDiscord").checked),
    appels: appelsDe("simple_backup_settings").length,
  };

  // 9. Enregistrement partiel : les alertes sont gardees, seule une heure a
  // echoue. L'ecran doit dire ce qui est garde, pas « impossible ».
  viderAppels();
  reponses.simple_save_backup_settings = {
    ok: false,
    saved: true,
    error: "sudo absent sur le serveur",
    timer_error: "sudo absent sur le serveur",
    timer_service: "backup",
  };
  getElement("simpleBackupTime").value = "03:30";
  getElement("simpleVerifyTime").value = "04:30";
  await contexte.simpleSaveBackupSettings();
  await new Promise(r => setImmediate(r));
  scenarios.enregistrement_partiel = {
    resultat: texte("simpleBackupSaveResult"),
    appels: appelsDe("simple_save_backup_settings").length,
  };

  // 10. Fenetre avancee : la meme phrase, sans jamais montrer l'adresse.
  reponses.notify_status = {
    webhook: true,
    email: false,
    format: "discord",
    prefix: "",
    suffix: "",
    test_at: "",
    test_ok: false,
    test_code: "",
    test_detail: "",
    backup: {},
    verify: {},
  };
  contexte.openHealthConfig("notify");
  await contexte.fillNotifySettings();
  scenarios.avance_etat = {
    texte: texte("healthNotifySavedState"),
    placeholder: getElement("healthConfig-FABSUITE_NOTIFY_WEBHOOK_URL").placeholder,
  };

  // 11. Lecture en echec : la case garde l'etat enregistre et l'ecran le dit.
  // Une case decochee laisserait croire qu'aucune alerte n'est configuree.
  getElement("simpleNotifyEnabled").checked = true;
  getElement("simpleNotifyDiscord").checked = true;
  getElement("simpleNotifyNone").checked = false;
  reponses.simple_backup_settings = {
    ok: true,
    notify: { error: "Connexion perdue" },
    backup_timer: {},
    verify_timer: {},
  };
  await contexte.refreshSimpleBackupAlerts();
  scenarios.lecture_ratee = {
    cochee: Boolean(getElement("simpleNotifyEnabled").checked),
    discord: Boolean(getElement("simpleNotifyDiscord").checked),
    resultat: texte("simpleNotifyTestResult"),
  };

  process.stdout.write(JSON.stringify({ scenarios }));
}

principal().catch(erreur => {
  console.error(erreur && erreur.stack ? erreur.stack : erreur);
  process.exit(1);
});
