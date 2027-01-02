/* ═══ FabSuite Installer — Frontend Logic ═══ */

const DEFAULT_HELP = "Survole un bouton pour voir precisement ce qu'il fait.";
let selectedDirPath = "";
let currentMode = "local";

/* ─── Registre des applications et valeurs d'exemple ─── */
// Miroir de fabsuite_modes.APPS ; un test verifie la synchronisation.
const FABSUITE_APPS = [
  { id: "fabhome", prefix: "FABHOME", label: "FabHome", oidcLabel: "FabHome", port: 3001 },
  { id: "fabtrack", prefix: "FABTRACK", label: "FabTrack", oidcLabel: "FabTrack", port: 5555 },
  { id: "pretgo", prefix: "PRETGO", label: "PretGo", oidcLabel: "PretGo", port: 5000 },
  { id: "fabboard", prefix: "FABBOARD", label: "FabBoard", oidcLabel: "FabBoard", port: 5580 },
  { id: "fabinventory", prefix: "FABINVENTORY", label: "FabInventory", oidcLabel: "FabInventory", port: 5590 },
];
// Identité de l'écran de chargement : un nom et un symbole par application,
// miroir de docs/STYLE-FABSUITE.md §5.3. Les couleurs restent en CSS
// (`.chargement[data-app="…"]`), seul propriétaire de la charte visuelle.
const CHARGEMENT_IDENTITES = {
  fabhome: { nom: "FabHome", emoji: "\u{1F3E0}" },
  fabtrack: { nom: "FabTrack", emoji: "\u{1F6E0}\u{FE0F}" },
  pretgo: { nom: "PretGo", emoji: "\u{1F4E6}" },
  fabboard: { nom: "FabBoard", emoji: "\u{1F4FA}" },
  fabinventory: { nom: "FabInventory", emoji: "\u{1F4BB}" },
};
const FABSUITE_APP_IDS = FABSUITE_APPS.map(app => app.id);
const FABSUITE_APP_LABELS = Object.fromEntries(FABSUITE_APPS.map(app => [app.id, app.label]));
const PRETGO_LABEL = FABSUITE_APP_LABELS.pretgo;
const FABSUITE_OIDC_CALLBACK_PATH = "/oidc/callback";
const FABSUITE_EXEMPLE_HOTE = "192.168.1.65";
const FABSUITE_EXEMPLE_KEYCLOAK_PORT = 8080;
const FABSUITE_REALM_DEFAUT = "fabsuite";
const FABSUITE_ENV_FILE = "fabsuite-ubuntu.env";
const FABSUITE_HELPER_SCRIPT = "fabsuite-ubuntu.sh";
const FABSUITE_STABLE_DIR = "$HOME/fablab-suite";
const FABSUITE_BETA_DIR = "$HOME/fablab-suite-beta";
const FABSUITE_PORT_OFFSET_BETA = 100;
const FABSUITE_OFFSITE_HEURE_DEFAUT = "12:30";
const FABSUITE_CLE_SSH_NOM = "fabsuite_ed25519";

function libelleApplication(nom) {
  const cle = String(nom || "").trim().toLowerCase();
  const trouve = FABSUITE_APPS.find(
    app => app.id.toLowerCase() === cle || app.label.toLowerCase() === cle
  );
  return trouve ? trouve.label : nom;
}

function listeApplicationsOidc() {
  const noms = FABSUITE_APPS.map(app => app.oidcLabel);
  return noms.slice(0, -1).join(", ") + " et " + noms[noms.length - 1];
}

function exempleIssuer() {
  return `http://${FABSUITE_EXEMPLE_HOTE}:${FABSUITE_EXEMPLE_KEYCLOAK_PORT}/realms/${FABSUITE_REALM_DEFAUT}`;
}

function peuplerListesApplications() {
  const select = document.getElementById("maintenanceLogApp");
  if (select) {
    select.innerHTML = "";
    FABSUITE_APPS.forEach(app => {
      const option = document.createElement("option");
      option.value = app.label;
      option.textContent = app.label;
      if (app.id === "fabtrack") option.selected = true;
      select.appendChild(option);
    });
  }
  ["localLogsApp", "sshLogsApp"].forEach(id => {
    const champ = document.getElementById(id);
    if (champ && !champ.value) champ.value = FABSUITE_APP_LABELS.fabtrack;
  });
  const portsBeta = document.getElementById("simpleDomainePortsBeta");
  if (portsBeta) {
    const ports = FABSUITE_APPS.map(app => app.port + FABSUITE_PORT_OFFSET_BETA);
    portsBeta.textContent = ports.slice(0, -1).join(", ") + " et " + ports[ports.length - 1];
  }
  const dossierBeta = document.getElementById("betaDirLabel");
  if (dossierBeta) dossierBeta.textContent = FABSUITE_BETA_DIR;
}

/* ─── Eel-exposed functions (called from Python) ─── */

// Le journal garde les dernieres lignes en memoire pour l'apercu replie de la
// vue Sante. La vue Journal affiche le terminal complet, sans seconde source.
const logLines = [];
const LOG_LINE_LIMIT = 300;

eel.expose(log_append);
function log_append(text, tag) {
  const terminal = document.getElementById("terminal");
  const line = document.createElement("div");
  line.className = "log-line " + (tag || "log-normal").replace(/_/g, "-");
  line.textContent = text;
  terminal.appendChild(line);
  terminal.scrollTop = terminal.scrollHeight;
  logLines.push({ text: String(text), tag: tag || "log-normal" });
  while (logLines.length > LOG_LINE_LIMIT) logLines.shift();
  // Frise Installation : l'erreur est retenue a son arrivee, avant que le
  // journal ne soit tronque (une installation depasse 300 lignes).
  noteInstallStepLog(tag || "log-normal");
  renderJournalPreview();
}

function renderJournalPreview() {
  // Le mode simple lit les memes lignes, sans seconde source de journal.
  // La vue Journal affiche le terminal complet ; Sante n'a plus d'apercu.
  renderSimpleJournal();
}

// Boutons actifs seulement en mode Serveur SSH et une fois connecte.
let actionsEnabled = false;
// Connexion SSH reelle : les lignes d'etat de la carte Sauvegarde ne sont
// valables que dans ce cas (mode Local ou deconnecte = etat inconnu).
let sshConnected = false;
// Libelle de l'action en cours, pousse par le backend (vide = aucune action) :
// il alimente la barre d'etat (avec la duree ecoulee) et l'avertissement avant
// fermeture, qui doit nommer l'action interrompue.
let actionLabel = "";
let actionStartedAt = 0;
let actionTimer = null;
// Bouton qui a lance l'action longue en file : l'indicateur y tourne jusqu'a
// la fin du worker, puis disparait.
let boutonActionEnCours = null;
// Frise de la procedure d'installation : etapes faites ou a revoir pendant
// cette session, et action en cours lancee depuis une etape.
let installStepPending = null;
const installStepsDone = new Set();
const installStepsFailed = new Set();

function formatElapsed(ms) {
  const total = Math.max(0, Math.floor(ms / 1000));
  const minutes = Math.floor(total / 60);
  const seconds = total % 60;
  return minutes
    ? `${minutes} min ${String(seconds).padStart(2, "0")} s`
    : `${total} s`;
}

function renderActionState() {
  const el = document.getElementById("actionState");
  if (!el) return;
  el.textContent = actionLabel
    ? `Action en cours : ${actionLabel} (${formatElapsed(Date.now() - actionStartedAt)})`
    : "";
}

eel.expose(set_action_running);
function set_action_running(label) {
  // Frise Installation : le debut puis la fin du worker donnent le resultat
  // de l'etape, lu dans le journal (aucune ligne d'erreur = etape faite).
  if (installStepPending) {
    if (label) {
      installStepPending.started = true;
    } else {
      finishInstallStep(installStepPending);
      installStepPending = null;
    }
  }
  // Un seul intervalle a la fois : un nouveau libelle repart de zero sans
  // laisser tourner celui de l'action precedente.
  clearInterval(actionTimer);
  actionTimer = null;
  actionLabel = label || "";
  if (actionLabel) {
    actionStartedAt = Date.now();
    actionTimer = setInterval(renderActionState, 1000);
  }
  const cancel = document.getElementById("cancelActionBtn");
  if (cancel && cancel.classList) {
    if (actionLabel) cancel.classList.remove("d-none");
    else cancel.classList.add("d-none");
  }
  // Le bouton du test de restauration dit « Test en cours… » pendant le drill
  // (long) et reprend son libelle des que le worker a termine.
  const restoreTestLabel = document.getElementById("restoreTestLabel");
  if (
    restoreTestLabel &&
    (!actionLabel || actionLabel === "Test de restauration")
  ) {
    restoreTestLabel.textContent = actionLabel
      ? "Test en cours…"
      : "Tester la restauration";
  }
  renderActionState();
  // Actions longues en file : l'indicateur tourne sur le bouton qui a lance
  // l'action, puis revient a l'etat normal des que le worker a fini.
  if (actionLabel) {
    indicateurSurBouton(boutonActionEnCours, true);
  } else if (boutonActionEnCours) {
    indicateurSurBouton(boutonActionEnCours, false);
    boutonActionEnCours = null;
  }
  // Une seule action a la fois : les boutons du journal suivent le meme
  // garde-fou que les autres boutons SSH pendant une operation.
  document.querySelectorAll("[data-health-action]").forEach(bouton => {
    bouton.disabled = !!actionLabel;
  });
  // Fin d'action : le journal de sante est relu pour montrer le resultat
  // (conteneur relance, snapshot cree, timer installe) sans clic supplementaire.
  if (!actionLabel && sshConnected) refreshHealthPanel();
  if (!actionLabel && sshConnected && currentView === "installation") refreshBetaStatus();
}

async function cancelCurrentAction() {
  try {
    await eel.cancel_current_action()();
  } catch (e) {
    show_alert("Annulation", "Impossible de demander l'annulation: " + e);
  }
}

window.addEventListener("beforeunload", (e) => {
  if (!actionLabel) return;
  e.preventDefault();
  e.returnValue = `Une action est en cours (${actionLabel}). Fermer maintenant l'interromprait.`;
});

eel.expose(set_actions_enabled);
function set_actions_enabled(enabled) {
  actionsEnabled = enabled;
  document.querySelectorAll(".action-btn").forEach(btn => {
    btn.disabled = !enabled;
  });
  refreshModeUI();
}

eel.expose(set_connection_status);
function set_connection_status(text, connected) {
  document.getElementById("connectionText").textContent = text;
  document.getElementById("connectionDot").className =
    "status-dot " + (connected ? "text-success" : "text-danger");
  sshConnected = !!connected;
  // Le backend ne connecte qu'en mode Serveur SSH : l'etat lu avant la
  // connexion peut encore dire « local ». Sans cette ligne, la section des
  // alertes croyait le mode Local et restait sur « Connecte-toi » alors que
  // le webhook etait bien enregistre sur le serveur.
  if (connected) currentMode = "ssh";
  // La ligne de reprise suit la session, quel que soit le bouton utilise.
  // Sans cela, « Serveur injoignable » resterait affiche apres une connexion
  // faite a la main depuis l'interface avancee.
  if (connected) {
    connexionDemarrage = "connecte";
    const cible = String((document.getElementById("target") || {}).value || "").trim();
    // Une connexion faite a la main met aussi la carte a jour : elle ne
    // garde jamais l'adresse d'avant la session.
    if (cible) {
      const cle = String((document.getElementById("keyPath") || {}).value || "").trim();
      dernierEtatPoste = Object.assign({}, dernierEtatPoste, {
        target: cible,
        auth: cle ? "key" : "password",
        key_path: cle,
        run_mode: "ssh",
      });
      renderSimpleConnection(dernierEtatPoste);
    }
    etatConnexionAuDemarrage(
      cible ? `✓ Connecté à ${cible}.` : "✓ Connecté au serveur.",
      "ok",
      ""
    );
  } else if (connexionDemarrage === "connecte") {
    const cible = String((document.getElementById("target") || {}).value || "").trim();
    connexionDemarrage = "deconnecte";
    etatConnexionAuDemarrage(
      cible ? `Serveur enregistré : ${cible}. La session est fermée.` : "La session est fermée.",
      "note",
      "Se reconnecter"
    );
  }
  refreshModeUI();
  refreshSuiteAdminState();
  // Etats de la carte Sauvegarde : lecture des la connexion ; a la
  // deconnexion on repasse a inconnu, sans appel au backend (plus de cible).
  refreshBackupCardStates();
  // La lecture de sante qui suit la session : son retour sert a l'etape
  // « Verification de la suite… », sans bloquer si elle ne repond pas.
  lectureSanteEnCours = refreshHealthPanel();
  if (connected) {
    refreshDiskCardFromServer();
    refreshBetaStatus();
    // Le mode simple lit les reparations et les alertes des la connexion :
    // sans cela, la section restait sur « Connecte-toi » jusqu'a un clic.
    if (document.body.classList.contains("mode-simple")) {
      // refreshSimpleRepairs relit aussi les alertes apres son scan : un seul
      // appel, pas deux lectures du meme etat.
      refreshSimpleRepairs();
    }
  }
  if (!connected) resetBetaCard();
  // Mise en route : l'etat du serveur (installe, a jour, SSO) est relu a
  // chaque connexion. Sans connexion, le bouton reste inactif.
  refreshSimpleSetup();
  refreshShortcutProposal();
  refreshChannelCheck();
}

const SHORTCUT_KEY = "fabsuite.raccourciPropose";
let shortcutBusy = false;

/* ─── Verification du canal du lanceur (raccourci, helper) ───
   Au demarrage et a chaque changement de session, le backend compare le
   raccourci du Bureau et le helper distant au canal installe. L'interface
   elle-meme est toujours retéléchargée depuis le canal, sans cache local.
   Un ecart s'affiche en clair, avec un bouton qui repare sans terminal. */
let channelCheckBusy = false;
let channelCheckMessage = "";
// Une seule lecture du canal à la fois : le démarrage et la connexion
// partagent le même appel au backend. Le verrou est libéré au plafond pour
// qu'un backend figé n'empêche jamais une nouvelle vérification.
const DELAI_VERIFICATION_VERSION = 4000;
let channelCheckLecture = null;
let verificationVersionEtat = "";

const CHANNEL_CHECK_BLOCKS = [
  {
    zone: "simpleChannelCheck",
    title: "simpleChannelCheckTitle",
    list: "simpleChannelCheckList",
    result: "simpleChannelCheckResult",
    buttons: {
      shortcut: "simpleShortcutRepair",
      helper: "simpleHelperRepair",
    },
  },
  {
    zone: "channelCheckAvance",
    title: "channelCheckAvanceTitle",
    list: "channelCheckAvanceList",
    result: "channelCheckAvanceResult",
    buttons: {
      shortcut: "channelCheckRepairShortcut",
      helper: "channelCheckRepairHelper",
    },
  },
];

function renderChannelCheck(etat) {
  const canal = etat && etat.channel_label ? String(etat.channel_label) : "";
  const raccourci = (etat && etat.shortcut) || {};
  const helper = (etat && etat.helper) || {};
  const lignes = [];
  if (raccourci.needs_repair) {
    lignes.push({
      code: "shortcut",
      texte:
        raccourci.message ||
        "Le raccourci du Bureau ne suit pas le canal installé.",
    });
  }
  if (helper.needs_repair) {
    lignes.push({
      code: "helper",
      texte:
        helper.message || "Le helper du serveur ne correspond pas au canal installé.",
    });
  }
  CHANNEL_CHECK_BLOCKS.forEach(bloc => {
    const zone = document.getElementById(bloc.zone);
    if (!zone) return;
    if (!lignes.length && !channelCheckMessage) {
      zone.classList.add("d-none");
      return;
    }
    const titre = document.getElementById(bloc.title);
    if (titre) {
      titre.textContent = lignes.length
        ? `Le lanceur ne suit pas le canal installé (${canal}).`
        : `Le lanceur suit le canal installé (${canal}).`;
    }
    const liste = document.getElementById(bloc.list);
    if (liste) {
      liste.innerHTML = "";
      lignes.forEach(ligne => {
        const item = document.createElement("li");
        item.textContent = ligne.texte;
        liste.appendChild(item);
      });
    }
    Object.keys(bloc.buttons).forEach(code => {
      const bouton = document.getElementById(bloc.buttons[code]);
      if (!bouton) return;
      const actif = lignes.some(ligne => ligne.code === code);
      bouton.classList.toggle("d-none", !actif);
      bouton.disabled = false;
    });
    const resultat = document.getElementById(bloc.result);
    if (resultat) resultat.textContent = channelCheckMessage;
    zone.classList.remove("d-none");
  });
}

async function refreshChannelCheck(garderMessage = false) {
  if (!garderMessage) channelCheckMessage = "";
  if (!sshConnected) {
    // Deconnecte : aucun appel au backend, le bandeau se masque.
    renderChannelCheck(null);
    return null;
  }
  if (typeof eel === "undefined" || typeof eel.launcher_channel_status !== "function") return null;
  if (channelCheckLecture) return channelCheckLecture;
  const lecture = (async () => {
    let etat = null;
    try {
      etat = await eel.launcher_channel_status()();
    } catch (e) {
      etat = null;
    }
    if (!etat || etat.ok === false) {
      renderChannelCheck(null);
      return null;
    }
    renderChannelCheck(etat);
    return etat;
  })();
  channelCheckLecture = lecture;
  const liberation = setTimeout(() => {
    if (channelCheckLecture === lecture) channelCheckLecture = null;
  }, DELAI_VERIFICATION_VERSION);
  try {
    const etat = await lecture;
    verificationVersionEtat = etat && etat.ok !== false ? "ok" : "attention";
    return etat;
  } finally {
    clearTimeout(liberation);
    if (channelCheckLecture === lecture) channelCheckLecture = null;
  }
}

async function reparerCanalLanceur(code) {
  if (channelCheckBusy) return;
  channelCheckBusy = true;
  channelCheckMessage = "";
  CHANNEL_CHECK_BLOCKS.forEach(bloc => {
    const resultat = document.getElementById(bloc.result);
    if (resultat) resultat.textContent = "Réparation en cours…";
  });
  let reponse = null;
  try {
    if (code === "shortcut") {
      reponse = await eel.create_desktop_shortcut()();
    } else if (code === "helper") {
      reponse = await eel.repair_launcher_helper()();
    }
  } catch (e) {
    reponse = { ok: false, error: String(e) };
  }
  channelCheckBusy = false;
  if (reponse && reponse.ok) {
    channelCheckMessage =
      reponse.message ||
      (code === "shortcut"
        ? "Le raccourci du Bureau est réparé."
        : "C'est réparé.");
  } else {
    channelCheckMessage =
      (reponse && reponse.error) || "La réparation n'a pas pu être faite.";
  }
  await refreshChannelCheck(true);
}


function masquerRaccourci() {
  const bloc = document.getElementById("simpleShortcut");
  if (bloc) bloc.classList.add("d-none");
}

// Proposition unique : sur Windows seulement, apres une connexion reussie.
function refreshShortcutProposal() {
  const bloc = document.getElementById("simpleShortcut");
  if (!bloc) return;
  let deja = false;
  try {
    deja = localStorage.getItem(SHORTCUT_KEY) === "1";
  } catch (e) {
    deja = false;
  }
  if (!sshConnected || deja) {
    masquerRaccourci();
    return;
  }
  eel.desktop_shortcut_status()()
    .then(etat => {
      if (!etat || !etat.available) {
        masquerRaccourci();
        return;
      }
      const bouton = document.getElementById("simpleShortcutCreate");
      const texte = document.getElementById("simpleShortcutText");
      if (etat.exists && etat.needs_repair) {
        if (texte) {
          texte.textContent =
            etat.message ||
            "Le raccourci du bureau ne suit pas le canal installé. Tu peux le réparer.";
        }
        if (bouton) {
          bouton.textContent = "Réparer le raccourci";
          bouton.classList.remove("d-none");
          bouton.disabled = false;
        }
      } else if (etat.exists) {
        if (texte) {
          texte.textContent =
            "Le raccourci est déjà sur le bureau. Tu peux le mettre à jour.";
        }
        if (bouton) {
          bouton.textContent = "Mettre à jour le raccourci sur le bureau";
          bouton.classList.remove("d-none");
          bouton.disabled = false;
        }
      } else {
        if (texte) {
          texte.textContent =
            "Double-clique ensuite sur l'icône du bureau. La ligne va toujours chercher la dernière version.";
        }
        if (bouton) {
          bouton.textContent = "Poser un raccourci sur le bureau";
          bouton.classList.remove("d-none");
          bouton.disabled = false;
        }
      }
      bloc.classList.remove("d-none");
    })
    .catch(() => masquerRaccourci());
}

function creerRaccourciBureau() {
  if (shortcutBusy) return;
  const bouton = document.getElementById("simpleShortcutCreate");
  const texte = document.getElementById("simpleShortcutText");
  shortcutBusy = true;
  if (bouton) {
    bouton.disabled = true;
    bouton.textContent = "Création…";
  }
  eel.create_desktop_shortcut()()
    .then(rep => {
      if (rep && rep.ok) {
        if (texte) texte.textContent = "C'est fait. Le raccourci est sur le bureau.";
        if (bouton) bouton.classList.add("d-none");
        try {
          localStorage.setItem(SHORTCUT_KEY, "1");
        } catch (e) {
          /* stockage indisponible : la proposition reviendra */
        }
      } else {
        if (texte) {
          texte.textContent =
            (rep && rep.error) ||
            "Le raccourci n'a pas pu être posé. Tu peux réessayer plus tard.";
        }
        if (bouton) {
          bouton.disabled = false;
          bouton.textContent = "Réessayer";
        }
      }
    })
    .catch(() => {
      if (texte) {
        texte.textContent =
          "Le raccourci n'a pas pu être posé. Tu peux réessayer plus tard.";
      }
      if (bouton) {
        bouton.disabled = false;
        bouton.textContent = "Réessayer";
      }
    })
    .finally(() => {
      shortcutBusy = false;
    });
}

function plusTardRaccourci() {
  masquerRaccourci();
  try {
    localStorage.setItem(SHORTCUT_KEY, "1");
  } catch (e) {
    /* stockage indisponible : rien a faire */
  }
}

eel.expose(set_dir_rows);
function set_dir_rows(rows) {
  const tbody = document.getElementById("dirTableBody");
  tbody.innerHTML = "";
  rows.forEach((row, idx) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${esc(row.size || "?")}</td><td>${esc(row.mtime || "?")}</td><td>${esc(row.path || "")}</td>`;
    tr.addEventListener("click", () => selectDirRow(tr, row.path));
    tbody.appendChild(tr);
    if (idx === 0) selectDirRow(tr, row.path);
  });
  document.getElementById("scanInfo").textContent =
    rows.length ? `${rows.length} dossier(s) trouve(s)` : "Aucun dossier detecte";
}

eel.expose(set_scan_info);
function set_scan_info(text) {
  document.getElementById("scanInfo").textContent = text;
}

eel.expose(show_pretgo_reset_result);
function show_pretgo_reset_result(result) {
  result = result || {};
  const ok = !!(result && result.ok);
  const summary = document.getElementById("pretgoResetResultSummary");
  summary.className = "alert py-2 mb-2 " + (ok ? "alert-success" : "alert-danger");
  summary.textContent = ok
    ? `Le mot de passe du compte admin ${PRETGO_LABEL} a été réinitialisé.`
    : "La réinitialisation a échoué ; consultez le détail avant de réessayer.";

  const password = ok && result.password ? String(result.password) : "";
  const passwordBlock = document.getElementById("pretgoResetResultPasswordBlock");
  const passwordInput = document.getElementById("pretgoResetResultPassword");
  passwordBlock.classList.toggle("d-none", !password);
  passwordInput.value = password;
  const copyBtn = document.getElementById("pretgoResetCopy");
  copyBtn.disabled = !password;
  copyBtn.textContent = "Copier";

  const meta = [];
  if (result.version) meta.push("Version : " + result.version);
  if (result.sauvegarde) meta.push("Sauvegarde : " + result.sauvegarde);
  document.getElementById("pretgoResetResultMeta").textContent = meta.join("\n");

  const detail = document.getElementById("pretgoResetResultDetail");
  detail.textContent = result.detail || "";
  detail.classList.toggle("d-none", !detail.textContent);
  getModal("pretgoResetResultModal").show();
}

function clearPretgoResetResult() {
  document.getElementById("pretgoResetResultPassword").value = "";
  document.getElementById("pretgoResetResultSummary").textContent = "";
  document.getElementById("pretgoResetResultMeta").textContent = "";
  document.getElementById("pretgoResetResultDetail").textContent = "";
  document.getElementById("pretgoResetResultPasswordBlock").classList.add("d-none");
}

// Une seule instance Bootstrap par modale : deux instances sur le meme
// element laissent un fond gris apres fermeture, qui bloque tous les clics.
function getModal(id) {
  return bootstrap.Modal.getOrCreateInstance(document.getElementById(id));
}

// Une alerte ne doit jamais s'ouvrir par-dessus une autre modale encore
// affichee (confirmation en cours de fermeture) : c'est ce cas qui laisse un
// backdrop bloquant.
function closeOtherModals(id) {
  document.querySelectorAll(".modal.show").forEach(el => {
    if (el.id !== id) getModal(el.id).hide();
  });
}

eel.expose(show_alert);
function show_alert(title, msg) {
  closeOtherModals("alertModal");
  document.getElementById("alertTitle").textContent = title;
  document.getElementById("alertBody").textContent = msg;
  getModal("alertModal").show();
}

/* ─── Dir table ─── */

function selectDirRow(tr, path) {
  document.querySelectorAll("#dirTableBody tr").forEach(r => r.classList.remove("selected"));
  tr.classList.add("selected");
  selectedDirPath = path;
  document.getElementById("selectedDir").textContent = "Selection: " + path;
}

/* ─── Confirm / Prompt helpers ─── */

function confirmDialog(title, msg) {
  return new Promise(resolve => {
    const modalEl = document.getElementById("confirmModal");
    const modal = getModal("confirmModal");
    const okBtn = document.getElementById("confirmOk");
    let accepte = false;
    const onOk = () => { accepte = true; modal.hide(); };
    // La reponse n'arrive qu'une fois la modale fermee : l'action ne demarre
    // jamais pendant l'animation de fermeture, sinon une alerte de fin peut
    // s'ouvrir par-dessus et laisser un fond bloquant.
    const onHidden = () => {
      okBtn.removeEventListener("click", onOk);
      modalEl.removeEventListener("hidden.bs.modal", onHidden);
      resolve(accepte);
    };
    document.getElementById("confirmTitle").textContent = title;
    document.getElementById("confirmBody").textContent = msg;
    okBtn.addEventListener("click", onOk);
    modalEl.addEventListener("hidden.bs.modal", onHidden);
    modal.show();
  });
}

function choixFusionDialog(title, msg, libelleSource, libelleFusion) {
  return new Promise(resolve => {
    const modalEl = document.getElementById("confirmModal");
    const modal = getModal("confirmModal");
    const okBtn = document.getElementById("confirmOk");
    const fusionBtn = document.getElementById("confirmFusion");
    let choix = null; // "source" | "fusion" | null
    const onOk = () => { choix = "source"; modal.hide(); };
    const onFusion = () => { choix = "fusion"; modal.hide(); };
    const onHidden = () => {
      okBtn.removeEventListener("click", onOk);
      fusionBtn.removeEventListener("click", onFusion);
      modalEl.removeEventListener("hidden.bs.modal", onHidden);
      okBtn.textContent = "Confirmer";
      fusionBtn.classList.add("d-none");
      resolve(choix);
    };
    document.getElementById("confirmTitle").textContent = title;
    document.getElementById("confirmBody").textContent = msg;
    okBtn.textContent = libelleSource;
    fusionBtn.textContent = libelleFusion;
    fusionBtn.classList.remove("d-none");
    okBtn.addEventListener("click", onOk);
    fusionBtn.addEventListener("click", onFusion);
    modalEl.addEventListener("hidden.bs.modal", onHidden);
    modal.show();
  });
}

function promptDialog(title, msg) {
  return new Promise(resolve => {
    const modalEl = document.getElementById("promptModal");
    const modal = getModal("promptModal");
    const input = document.getElementById("promptInput");
    const okBtn = document.getElementById("promptOk");
    let valeur = null;
    const onOk = () => { valeur = input.value; modal.hide(); };
    const onHidden = () => {
      okBtn.removeEventListener("click", onOk);
      modalEl.removeEventListener("hidden.bs.modal", onHidden);
      resolve(valeur);
    };
    document.getElementById("promptTitle").textContent = title;
    document.getElementById("promptBody").textContent = msg;
    input.value = "";
    okBtn.addEventListener("click", onOk);
    modalEl.addEventListener("hidden.bs.modal", onHidden);
    modal.show();
  });
}

/* ─── Mode / UI refresh ─── */

function refreshModeUI() {
  const isLocal = currentMode === "local";
  document.querySelectorAll(".ssh-btn").forEach(btn => {
    // Recalcule a chaque bascule d'onglet : sinon les boutons restent
    // desactives apres un passage par le mode Local.
    if (btn.id === "cleanupDelete") {
      btn.disabled = isLocal || !actionsEnabled || cleanupSelectedCount() === 0;
    } else {
      btn.disabled = isLocal || !actionsEnabled;
    }
  });
  if (isLocal || !sshConnected) {
    resetMaintenanceDisplay();
    resetCleanupDisplay();
  }
}

/* ─── Installation : frise de la procedure ─── */

// Une etape correspond a une action existante : la frise ne duplique ni le
// bouton ni l'appel backend.
function installStepForButton(btn) {
  if (!btn || !btn.closest("#sshPane")) return null;
  const action = btn.dataset.action;
  if (!action) return null;
  return document.querySelector(
    `#installFlowPrep .install-step[data-action="${action}"], ` +
    `#installFlowCanal .install-step[data-action="${action}"]`
  );
}

function beginInstallStep(step) {
  installStepPending = {
    key: step.dataset.step,
    started: false,
    sawError: false,
  };
}

// Le backend journalise les erreurs avec le tag `log_err` (underscore).
function noteInstallStepLog(tag) {
  if (installStepPending && installStepPending.started && tag === "log_err") {
    installStepPending.sawError = true;
  }
}

function finishInstallStep(pending) {
  if (!pending.started) return; // action annulee avant de demarrer
  installStepsDone.delete(pending.key);
  installStepsFailed.delete(pending.key);
  if (pending.sawError) {
    installStepsFailed.add(pending.key);
  } else {
    installStepsDone.add(pending.key);
  }
  refreshInstallFlow();
}

function refreshInstallFlow() {
  const etapes = Array.from(document.querySelectorAll("#installFlow .install-step"));
  if (!etapes.length) return;
  etapes.forEach(etape => {
    const fait = installStepsDone.has(etape.dataset.step);
    const rate = installStepsFailed.has(etape.dataset.step);
    etape.classList.toggle("is-done", fait);
    etape.classList.toggle("is-failed", rate);
    const etat = etape.querySelector(".install-step-state");
    if (etat) etat.textContent = fait ? "Etape faite." : rate ? "A revoir." : "A faire.";
  });

  const canal = document.getElementById("installFlowCanal");
  const canalFait = installStepsDone.has("install") || installStepsDone.has("update");
  const prochaine = canalFait
    ? null
    : etapes.find(e => e.dataset.required === "true" && !installStepsDone.has(e.dataset.step));

  etapes.forEach(e => e.classList.remove("is-next"));
  if (prochaine) {
    prochaine.classList.add("is-next");
  } else if (canal && !canalFait) {
    canal.querySelectorAll(".install-step").forEach(e => e.classList.add("is-next"));
  }

  const info = document.getElementById("installFlowNext");
  if (!info) return;
  if (canalFait) {
    info.textContent =
      "Procedure terminee pour cette session. « Mettre a jour » reste " +
      "disponible pour les prochaines versions.";
  } else if (prochaine) {
    const numero = prochaine.querySelector(".install-step-num");
    const libelle = prochaine.querySelector(".install-step-label");
    info.textContent = `Prochaine etape : ${numero ? numero.textContent : "?"}. ${libelle ? libelle.textContent : ""}`;
  } else {
    info.textContent =
      "Prochaine etape : installe (7) ou mets a jour (8), selon l'etat du serveur.";
  }
}

/* ─── Nettoyage : inventaire d'abord ─── */

let cleanupInventory = null;
let cleanupRequest = 0;

function cleanupSelectedCount() {
  return document.querySelectorAll("#cleanupRows .cleanup-check:checked").length;
}

function formatCleanupDate(valeur) {
  if (!valeur) return "Inconnue";
  const date = new Date(valeur);
  if (Number.isNaN(date.getTime())) return String(valeur);
  return date.toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
}

function cleanupStateBadge(state) {
  if (state === "legacy") return '<span class="badge bg-warning text-dark">Reste legacy</span>';
  if (state === "sain") return '<span class="badge maintenance-ok">Sain</span>';
  if (state === "a_conserver") return '<span class="badge maintenance-count">À conserver</span>';
  return '<span class="badge maintenance-badge">À vérifier</span>';
}

function cleanupTableMessage(message, colspan = 7) {
  const tbody = document.getElementById("cleanupRows");
  if (tbody) {
    tbody.innerHTML = `<tr><td colspan="${colspan}" class="text-muted">${esc(message)}</td></tr>`;
  }
}

function resetCleanupDisplay() {
  cleanupInventory = null;
  cleanupTableMessage("Non lu. Clique sur Analyser.");
  maintenanceSet("cleanupSummary", "Inventaire non lu.");
  maintenanceSet("cleanupSource", "Source de vérité : connecte-toi puis clique sur Analyser. Aucun volume Docker ni dossier de données ne sera supprimé.");
  updateCleanupDeleteButton();
}

function updateCleanupDeleteButton() {
  const bouton = document.getElementById("cleanupDelete");
  if (!bouton) return;
  bouton.disabled = currentMode === "local" || !actionsEnabled || cleanupSelectedCount() === 0;
  bouton.textContent = cleanupSelectedCount()
    ? `Supprimer la sélection (${cleanupSelectedCount()})`
    : "Supprimer la sélection";
}

function renderCleanupInventory(data) {
  cleanupInventory = data || null;
  const source = data && data.source_of_truth ? data.source_of_truth : {};
  const sourceEl = document.getElementById("cleanupSource");
  if (sourceEl) {
    const morceaux = [];
    if (source.install_dir) morceaux.push(`données et services : ${source.install_dir}`);
    if (source.script_dir) morceaux.push(`installeur : ${source.script_dir}`);
    sourceEl.textContent = morceaux.length
      ? "Source de vérité — " + morceaux.join(" · ")
      : "Source de vérité : non lue.";
  }

  if (!data || data.error) {
    maintenanceSet("cleanupSummary", (data && data.error) || "Lecture impossible.");
    cleanupTableMessage((data && data.error) || "Lecture impossible.");
    updateCleanupDeleteButton();
    return;
  }

  const items = data.items || [];
  const supprimables = data.deletable_count || 0;
  const proteges = data.protected_count || 0;
  const journal = data.log_path || "";
  maintenanceSet(
    "cleanupSummary",
    `${items.length} élément(s) · ${supprimables} supprimable(s) · ${proteges} à conserver ou vérifier` +
      (journal ? ` · Journal : ${journal}` : "")
  );

  const tbody = document.getElementById("cleanupRows");
  if (!tbody) return;
  tbody.innerHTML = "";
  if (!items.length) {
    cleanupTableMessage("Aucun élément lu. Vérifie la connexion puis relance l'analyse.");
    updateCleanupDeleteButton();
    return;
  }

  items.forEach(item => {
    const tr = document.createElement("tr");
    if (!item.deletable) tr.className = "text-muted";

    const caseTd = document.createElement("td");
    if (item.deletable) {
      const input = document.createElement("input");
      input.type = "checkbox";
      input.className = "form-check-input cleanup-check";
      input.value = item.id;
      input.setAttribute("aria-label", `Sélectionner ${item.label}`);
      caseTd.appendChild(input);
    } else {
      caseTd.innerHTML = '<span class="text-muted">—</span>';
    }
    tr.appendChild(caseTd);

    const labelTd = document.createElement("td");
    labelTd.innerHTML = `<div>${esc(item.label)}</div><div class="small text-muted">${esc(item.path || "")}</div>`;
    tr.appendChild(labelTd);

    const typeTd = document.createElement("td");
    typeTd.innerHTML = `${cleanupStateBadge(item.state)}<div class="small text-muted mt-1">${esc(item.type)}</div>`;
    tr.appendChild(typeTd);

    const sizeTd = document.createElement("td");
    sizeTd.textContent = item.size_bytes === null || item.size_bytes === undefined
      ? "Inconnue"
      : formatMaintenanceBytes(item.size_bytes);
    tr.appendChild(sizeTd);

    const dateTd = document.createElement("td");
    dateTd.textContent = formatCleanupDate(item.last_used_at);
    tr.appendChild(dateTd);

    const reasonTd = document.createElement("td");
    reasonTd.innerHTML = `<div>${esc(item.reason || "")}</div>` +
      (item.recommendation ? `<div class="small text-muted mt-1">${esc(item.recommendation)}</div>` : "");
    tr.appendChild(reasonTd);

    const actionTd = document.createElement("td");
    actionTd.innerHTML = item.deletable
      ? '<span class="badge bg-danger">Supprimable</span>'
      : '<span class="badge maintenance-count">Signalé seulement</span>';
    tr.appendChild(actionTd);

    tbody.appendChild(tr);
  });

  const erreurs = data.errors || [];
  if (erreurs.length) {
    const ligne = document.createElement("tr");
    ligne.innerHTML = `<td colspan="7" class="text-warning">${esc(erreurs.join(" · "))}</td>`;
    tbody.appendChild(ligne);
  }
  updateCleanupDeleteButton();
}

async function refreshCleanupInventory() {
  const bouton = document.getElementById("cleanupScan");
  const libelle = bouton ? bouton.textContent : "";
  if (bouton) {
    bouton.disabled = true;
    bouton.textContent = "Lecture...";
  }
  maintenanceSet("cleanupSummary", "Lecture de l'inventaire en cours...");
  cleanupTableMessage("Lecture en cours...");
  const request = ++cleanupRequest;
  let data;
  try {
    data = await eel.cleanup_inventory()();
  } catch (e) {
    data = { error: String(e) };
  } finally {
    if (bouton) {
      bouton.textContent = libelle;
      bouton.disabled = currentMode === "local" || !actionsEnabled;
    }
  }
  if (request !== cleanupRequest) return;
  renderCleanupInventory(data);
}

async function deleteCleanupSelection() {
  const coches = Array.from(document.querySelectorAll("#cleanupRows .cleanup-check:checked"));
  if (!coches.length) return;
  const labels = coches.map(c => {
    const ligne = c.closest("tr");
    return ligne ? ligne.querySelector("td:nth-child(2) div")?.textContent || c.value : c.value;
  });
  const ok = await confirmDialog(
    "Confirmer la suppression",
    "Ces éléments seront supprimés : " + labels.join(" • ") +
      ". Les volumes Docker et les dossiers de données ne sont jamais supprimés. " +
      "Chaque suppression est journalisée. Continuer ?"
  );
  if (!ok) return;
  try {
    await eel.action_cleanup_delete(coches.map(c => c.value))();
    cleanupTableMessage("Suppression lancée. Clique sur Analyser pour relire l'inventaire.");
    maintenanceSet("cleanupSummary", "Suppression en cours ; relis l'inventaire après l'alerte.");
    updateCleanupDeleteButton();
  } catch (e) {
    show_alert("Nettoyage impossible", String(e));
  }
}

/* ─── Vues : une seule fenetre, menu fixe ─── */

const VIEW_TITLES = {
  sante: "Sant\u00e9",
  installation: "Installation",
  connexion: "Connexion",
  sauvegardes: "Sauvegardes",
  alertes: "Alertes",
  entretien: "Entretien",
  journal: "Journal",
};

let currentView = "sante";

function showView(name) {
  if (!VIEW_TITLES[name]) name = "sante";
  currentView = name;
  document.querySelectorAll(".view").forEach(vue => {
    vue.classList.toggle("active", vue.id === "view-" + name);
  });
  document.querySelectorAll("#mainNav [data-view]").forEach(bouton => {
    bouton.classList.toggle("active", bouton.dataset.view === name);
  });
  const titre = document.getElementById("viewTitle");
  if (titre) titre.textContent = VIEW_TITLES[name];
  const zone = document.getElementById("viewContainer");
  if (zone) zone.scrollTop = 0;
  closeSidebar();
  if (name === "installation" && sshConnected) refreshBetaStatus();
  if (name === "entretien") {
    if (!cleanupInventory && sshConnected) refreshCleanupInventory();
    if (sshConnected && typeof refreshOutils === "function") refreshOutils();
  }
  if (name === "sauvegardes" && sshConnected) refreshBackupCardStates();
  if (name === "alertes" && sshConnected) {
    refreshNotificationState();
    // La case du mode simple relit le serveur a l'ouverture de l'onglet
    // Alertes : elle ne garde jamais une valeur d'avant la connexion.
    refreshSimpleBackupAlerts();
  }
  if (name === "sante") {
    if (!lastHealthReport && sshConnected) refreshHealthPanel();
  }
  if (name === "connexion") {
    refreshPostes();
    refreshKeycloak();
    if (typeof refreshSuiteAdminState === "function") refreshSuiteAdminState();
  }
}

/* ─── Connexion (Keycloak), interface avancée ─── */

let keycloakLoaded = false;

const KEYCLOAK_APP_NAMES = FABSUITE_APP_LABELS;

const KEYCLOAK_STATE_LABELS = {
  arrete: "Arrêté",
  demarrage: "En démarrage",
  pret: "Prêt",
  erreur: "Erreur",
  inconnu: "État inconnu",
};

function keycloakAfficherEtat(etat) {
  const badge = document.getElementById("keycloakStateBadge");
  if (badge) {
    const code = KEYCLOAK_STATE_LABELS[etat] ? etat : "erreur";
    badge.textContent = KEYCLOAK_STATE_LABELS[code];
    badge.className = "badge keycloak-state keycloak-state--" + code;
  }
}

function keycloakRenderClients(clients) {
  const corps = document.getElementById("keycloakClients");
  if (!corps) return;
  if (!Array.isArray(clients) || !clients.length) {
    corps.innerHTML = '<tr><td colspan="4" class="text-muted">Aucun client Keycloak local (bascule externe ou non installé).</td></tr>';
    return;
  }
  corps.innerHTML = clients.map(client => {
    const uris = (client.redirect_uris || []).map(uri => esc(uri)).join("<br>");
    return `<tr>
      <td>${esc(KEYCLOAK_APP_NAMES[client.app] || client.app)}</td>
      <td><code>${esc(client.client_id)}</code></td>
      <td>${client.secret_configure ? '<span class="text-success">Généré</span>' : '<span class="text-danger">Absent</span>'}</td>
      <td class="small">${uris || "—"}</td>
    </tr>`;
  }).join("");
}

let keycloakModeCourant = null;

async function refreshKeycloak(force = false) {
  const carte = document.getElementById("keycloakCard");
  if (!carte) return;
  if (keycloakLoaded && !force) return;
  const message = document.getElementById("keycloakMessage");
  const erreur = document.getElementById("keycloakStatus");
  if (erreur) erreur.textContent = "";
  if (!window.eel || typeof eel.keycloak_state !== "function") {
    if (message) message.textContent = "Centre de contrôle non initialisé.";
    return;
  }
  keycloakLoaded = true;
  if (message) message.textContent = "Lecture de l'état…";
  let reponse = {};
  try {
    reponse = await eel.keycloak_state()();
  } catch (e) {
    reponse = { ok: false, error: "Le centre de contrôle n'a pas répondu." };
  }
  if (!reponse || !reponse.ok) {
    keycloakLoaded = false;
    keycloakAfficherEtat("erreur");
    if (message) message.textContent = (reponse && reponse.error) || "État Keycloak illisible.";
    return;
  }
  keycloakAfficherEtat(reponse.etat || "inconnu");
  if (message) message.textContent = reponse.message || "";
  keycloakModeCourant = reponse.mode === "externe" ? "externe" : "local";
  const mode = document.getElementById("keycloakMode");
  if (mode) {
    mode.textContent = reponse.mode === "externe" ? "Keycloak existant (bascule)" : "Keycloak interne (conteneurs)";
  }
  const consoleEl = document.getElementById("keycloakConsole");
  if (consoleEl) consoleEl.textContent = reponse.console_url || "—";
  const externe = reponse.mode === "externe";
  const consoleUser = reponse.console_username || (externe ? "—" : "kcadmin");
  for (const id of ["keycloakConsoleUser", "keycloakConsoleBoxUser"]) {
    const champ = document.getElementById(id);
    if (champ) champ.textContent = consoleUser;
  }
  const partageUser = document.getElementById("keycloakSharedUser");
  if (partageUser) partageUser.textContent = reponse.shared_username || (externe ? "—" : "admin");
  const consoleBox = document.getElementById("keycloakConsoleBox");
  if (consoleBox) consoleBox.classList.toggle("d-none", externe);
  const noteEl = document.getElementById("keycloakConsoleNote");
  if (noteEl) {
    noteEl.textContent = reponse.console_note || "";
    noteEl.classList.toggle("d-none", !reponse.console_note);
  }
  const realmEl = document.getElementById("keycloakRealm");
  if (realmEl) realmEl.textContent = reponse.realm || "fabsuite";
  keycloakRenderClients(reponse.clients || []);
  const url = document.getElementById("keycloakExternalUrl");
  if (url && !url.value && reponse.mode === "externe") url.value = reponse.console_url || "";
  const realm = document.getElementById("keycloakExternalRealm");
  if (realm && !realm.value && reponse.mode === "externe") realm.value = reponse.realm || "";
  const client = document.getElementById("keycloakExternalClient");
  if (client && !client.value && reponse.mode === "externe") client.value = reponse.client_id || "";
  const issuer = document.getElementById("keycloakIssuer");
  if (issuer && !issuer.value) {
    issuer.value = reponse.issuer || reponse.issuer_local || "";
  }
  const noteIssuer = document.getElementById("keycloakAppEnvNote");
  if (noteIssuer && reponse.mode !== "externe") {
    const actuel = reponse.issuer || reponse.issuer_local || "";
    const defaut = reponse.issuer_local || "";
    const consoleLocale = reponse.hostname_admin ? " · console locale : " + reponse.hostname_admin : "";
    noteIssuer.textContent =
      "Émetteur actuel du realm : " + (actuel || "non réglé") +
      (reponse.hostname_public ? " · adresse publique : " + reponse.hostname_public : "") +
      consoleLocale +
      (reponse.hostname_public ? "" : (defaut ? " · défaut local : " + defaut : "")) +
      ". Le domaine public règle automatiquement KC_HOSTNAME (découverte OIDC, jetons et endpoints) " +
      "et KC_HOSTNAME_ADMIN garde la console locale. Brancher les applications enregistre l'émetteur, " +
      `les clients ${listeApplicationsOidc()}, et leurs secrets côté serveur, ` +
      "règle le frontendUrl du realm, puis redémarre les applications pour appliquer. En cas de panne " +
      "de Keycloak, le compte local de secours prend le relais.";
  }
}

async function lancerKeycloak(action, params = {}, libelle = "") {
  const statut = document.getElementById("keycloakStatus");
  const message = document.getElementById("keycloakMessage");
  if (statut) {
    statut.className = "small text-muted mt-1";
    statut.textContent = (libelle || "Action Keycloak") + " en cours…";
  }
  let reponse = {};
  try {
    reponse = await eel.keycloak_action(action, params)();
  } catch (e) {
    reponse = { ok: false, error: "Le centre de contrôle n'a pas répondu." };
  }
  if (!reponse || !reponse.ok) {
    if (statut) {
      statut.className = "small text-danger mt-1";
      statut.textContent = (reponse && reponse.error) || "Action Keycloak impossible.";
    }
    if (message && reponse && reponse.error) message.textContent = reponse.error;
    keycloakLoaded = false;
    refreshKeycloak(true);
    return reponse || {};
  }
  if (statut) {
    statut.className = "small text-success mt-1";
    statut.textContent = reponse.message || "Action terminée.";
  }
  if (reponse.password) {
    const versConsole = reponse.password_target === "console" || reponse.username === "kcadmin";
    if (versConsole) {
      const champConsole = document.getElementById("keycloakConsolePassword");
      if (champConsole) {
        champConsole.value = reponse.password;
        champConsole.classList.remove("d-none");
      }
      const boutonReveal = document.getElementById("keycloakConsoleReveal");
      if (boutonReveal) boutonReveal.textContent = "Masquer le mot de passe de la console";
    } else {
      const zone = document.getElementById("keycloakPasswordZone");
      const champ = document.getElementById("keycloakPasswordValue");
      const utilisateur = document.getElementById("keycloakPasswordUser");
      if (utilisateur) utilisateur.textContent = reponse.username || "admin";
      if (champ) champ.value = reponse.password;
      if (zone) zone.classList.remove("d-none");
    }
  }
  if (reponse.log) {
    const journal = document.getElementById("keycloakLog");
    if (journal) {
      journal.classList.remove("d-none");
      journal.textContent = reponse.log;
    }
  }
  keycloakLoaded = false;
  await refreshKeycloak(true);
  return reponse;
}

async function keycloakConsoleReveal() {
  const champ = document.getElementById("keycloakConsolePassword");
  const bouton = document.getElementById("keycloakConsoleReveal");
  if (champ && !champ.classList.contains("d-none")) {
    champ.value = "";
    champ.classList.add("d-none");
    if (bouton) bouton.textContent = "Afficher le mot de passe de la console";
    return;
  }
  await lancerKeycloak("console_password", {}, "Lecture du mot de passe de la console");
}

async function keycloakConsoleCopier() {
  const statut = document.getElementById("keycloakStatus");
  const champ = document.getElementById("keycloakConsolePassword");
  let valeur = champ && !champ.classList.contains("d-none") ? champ.value : "";
  if (!valeur) {
    const reponse = await lancerKeycloak("console_password", {}, "Lecture du mot de passe de la console");
    valeur = (reponse && reponse.password) || "";
  }
  if (!valeur) return;
  let copie = false;
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(valeur);
      copie = true;
    }
  } catch (e) {
    copie = false;
  }
  if (!copie && champ) {
    champ.classList.remove("d-none");
    champ.value = valeur;
    champ.focus();
    champ.select();
    try {
      copie = document.execCommand("copy");
    } catch (e) {
      copie = false;
    }
  }
  if (statut) {
    statut.className = copie ? "small text-success mt-1" : "small text-danger mt-1";
    statut.textContent = copie
      ? "Mot de passe de la console copié."
      : "Copie impossible : sélectionne le texte affiché, puis fais Ctrl+C.";
  }
}

async function keycloakLogs() {
  const journal = document.getElementById("keycloakLog");
  if (journal) {
    journal.classList.remove("d-none");
    journal.textContent = "Lecture du journal…";
  }
  const reponse = await lancerKeycloak("logs", {}, "Lecture du journal");
  if (reponse && reponse.ok && journal) {
    journal.textContent = reponse.log || "Journal vide.";
  }
}

async function keycloakExterne() {
  const url = (document.getElementById("keycloakExternalUrl")?.value || "").trim();
  const realm = (document.getElementById("keycloakExternalRealm")?.value || "").trim();
  const client = (document.getElementById("keycloakExternalClient")?.value || "").trim();
  const secretChamp = document.getElementById("keycloakExternalSecret");
  const secret = (secretChamp?.value || "").trim();
  const statut = document.getElementById("keycloakStatus");
  if (!url || !realm || !client || !secret) {
    if (statut) {
      statut.className = "small text-danger mt-1";
      statut.textContent = "URL, realm, client et secret sont obligatoires.";
    }
    return;
  }
  if (!window.confirm(`Basculer vers le Keycloak existant ${url} (realm ${realm}) ?`)) return;
  const reponse = await lancerKeycloak(
    "external",
    { url, realm, client_id: client, secret },
    "Bascule vers le Keycloak existant"
  );
  if (reponse && reponse.ok && secretChamp) secretChamp.value = "";
}

function initKeycloak() {
  const refresh = document.getElementById("keycloakRefresh");
  if (refresh) refresh.addEventListener("click", () => refreshKeycloak(true));
  const actions = [
    ["keycloakInstall", "install", "Installation de Keycloak"],
    ["keycloakReinstall", "reinstall", "Réinstallation de Keycloak"],
    ["keycloakStart", "start", "Démarrage de Keycloak"],
    ["keycloakStop", "stop", "Arrêt de Keycloak"],
    ["keycloakRepair", "repair", "Réparation de Keycloak"],
    ["keycloakResetPassword", "reset_password", "Changement du mot de passe partagé"],
    ["keycloakBackup", "backup", "Sauvegarde de Keycloak"],
    ["keycloakRestore", "restore", "Restauration de Keycloak"],
  ];
  for (const [id, action, libelle] of actions) {
    const bouton = document.getElementById(id);
    if (!bouton) continue;
    bouton.addEventListener("click", async () => {
      let question = "";
      if (action === "reinstall") {
        question = "Réinstaller les conteneurs Keycloak ? Les volumes, le realm et les comptes sont conservés.";
      } else if (action === "restore") {
        question = "Restaurer la base et le realm Keycloak depuis le dernier snapshot valide ? Les comptes Keycloak actuels seront remplacés.";
      } else if (action === "reset_password") {
        question = "Changer le mot de passe du compte admin partagé Keycloak ? L'ancien ne sera plus valable.";
      }
      if (question && !window.confirm(question)) return;
      let params = {};
      if (action === "install" || action === "reinstall") {
        const champ = document.getElementById("keycloakAdminPassword");
        const motDePasse = champ ? champ.value : "";
        if (motDePasse) params = { password: motDePasse };
        const reponse = await lancerKeycloak(action, params, libelle);
        if (reponse && reponse.ok && champ) champ.value = "";
        return;
      }
      await lancerKeycloak(action, params, libelle);
    });
  }
  const update = document.getElementById("keycloakUpdate");
  if (update) {
    update.addEventListener("click", async () => {
      const version = (document.getElementById("keycloakVersion")?.value || "").trim();
      await lancerKeycloak("update", version ? { version } : {}, "Mise à jour de Keycloak");
    });
  }
  const reveal = document.getElementById("keycloakConsoleReveal");
  if (reveal) reveal.addEventListener("click", keycloakConsoleReveal);
  const copier = document.getElementById("keycloakConsoleCopy");
  if (copier) copier.addEventListener("click", keycloakConsoleCopier);
  const resetConsole = document.getElementById("keycloakConsoleReset");
  if (resetConsole) {
    resetConsole.addEventListener("click", async () => {
      const question = "Réinitialiser le mot de passe de la console Keycloak (compte kcadmin) ? L'ancien ne sera plus valable. Le realm fabsuite, les clients et le compte partagé admin ne changent pas.";
      if (!window.confirm(question)) return;
      const champ = document.getElementById("keycloakConsolePassword");
      if (champ) {
        champ.value = "";
        champ.classList.add("d-none");
      }
      await lancerKeycloak("console_reset_password", {}, "Réinitialisation du mot de passe de la console");
    });
  }
  const logs = document.getElementById("keycloakLogs");
  if (logs) logs.addEventListener("click", keycloakLogs);
  const externe = document.getElementById("keycloakExternalSwitch");
  if (externe) externe.addEventListener("click", keycloakExterne);
  const brancher = document.getElementById("keycloakAppEnv");
  if (brancher) {
    brancher.addEventListener("click", async () => {
      const champ = document.getElementById("keycloakIssuer");
      const issuer = (champ?.value || "").trim();
      if (!issuer || !/^https?:\/\//i.test(issuer)) {
        show_alert(
          "Émetteur invalide",
          `Saisis l'émetteur OIDC complet, par exemple ${exempleIssuer()}.`
        );
        return;
      }
      if (keycloakModeCourant === null) await refreshKeycloak(true);
      const externe = keycloakModeCourant === "externe";
      const apps = externe ? [FABSUITE_APP_IDS[0]] : FABSUITE_APP_IDS;
      const cible = externe
        ? `${FABSUITE_APPS[0].oidcLabel} (client externe unique)`
        : listeApplicationsOidc();
      if (!window.confirm(`Brancher ${cible} sur Keycloak avec l'émetteur ${issuer} ? Le realm et les environnements seront mis à jour.`)) return;
      const reponse = await lancerKeycloak(
        "app_env",
        { issuer, apps },
        externe
          ? `Branchement de ${FABSUITE_APP_LABELS.fabhome}`
          : "Branchement des applications"
      );
      if (reponse && reponse.ok) {
        show_alert(
          externe
            ? `${FABSUITE_APP_LABELS.fabhome} branché sur Keycloak`
            : "Applications branchées sur Keycloak",
          (reponse.message || "Émetteur enregistré.") +
            "\n\nCompte admin partagé : admin (realm fabsuite). Compte local de secours : " +
            "utilisé seulement si Keycloak ne répond pas."
        );
      }
    });
  }
}

/* ─── Postes de comptoir (interface avancée) ─── */

let postesLoaded = false;

function posteEchappe(valeur) {
  return String(valeur == null ? "" : valeur).replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function posteDateCourte(valeur) {
  const texte = String(valeur || "").trim();
  return texte ? texte.replace(" ", " · ") : "—";
}

async function refreshPostes(force = false) {
  const corps = document.getElementById("posteRows");
  if (!corps) return;
  if (postesLoaded && !force) return;
  if (!window.eel || typeof eel.postes_list !== "function") {
    corps.innerHTML = '<tr><td colspan="5" class="text-muted">Centre de contrôle non initialisé.</td></tr>';
    return;
  }
  postesLoaded = true;
  corps.innerHTML = '<tr><td colspan="5" class="text-muted">Lecture…</td></tr>';
  let reponse = {};
  try {
    reponse = await eel.postes_list()();
  } catch (erreur) {
    reponse = { ok: false, error: "Le centre de contrôle n'a pas répondu." };
  }
  const dernier = document.getElementById("posteLastRead");
  if (reponse && reponse.error) {
    postesLoaded = false;
    corps.innerHTML = `<tr><td colspan="5" class="text-muted">${posteEchappe(reponse.error)}</td></tr>`;
    if (dernier) dernier.textContent = "Non lu";
    return;
  }
  if (dernier) {
    dernier.textContent = "Lu à " + new Date().toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
  }
  const postes = (reponse && reponse.postes) || [];
  if (!postes.length) {
    corps.innerHTML = '<tr><td colspan="5" class="text-muted">Aucun poste déclaré.</td></tr>';
    return;
  }
  corps.innerHTML = postes.map(poste => {
    const revoque = Boolean(poste.revoque_le);
    const etat = revoque
      ? `<span class="text-danger">Révoqué le ${posteEchappe(posteDateCourte(poste.revoque_le))}</span>`
      : '<span class="text-success">Actif</span>';
    const liens = !revoque && Array.isArray(poste.liens) && poste.liens.length
      ? poste.liens.map(lien => `<button type="button" class="btn btn-link btn-sm p-0 me-2 poste-copier" data-lien="${posteEchappe(lien.url)}" title="Copier le lien d'activation">${posteEchappe(lien.app)}</button>`).join("")
      : '<span class="text-muted">Révoqué</span>';
    const action = revoque
      ? ""
      : `<button type="button" class="btn btn-outline-danger btn-sm poste-revoquer" data-id="${posteEchappe(poste.id)}" data-nom="${posteEchappe(poste.nom)}">Révoquer</button>`;
    return `<tr>
      <td>${posteEchappe(poste.nom)}</td>
      <td>${etat}</td>
      <td>${posteEchappe(poste.cree_par || "—")}</td>
      <td>${liens}</td>
      <td class="text-end">${action}</td>
    </tr>`;
  }).join("");
}

async function ajouterPoste() {
  const champ = document.getElementById("posteNom");
  const erreur = document.getElementById("posteError");
  const nom = champ ? champ.value.trim() : "";
  if (erreur) erreur.textContent = "";
  if (!nom) {
    if (erreur) erreur.textContent = "Donnez un nom au poste.";
    return;
  }
  let reponse = {};
  try {
    reponse = await eel.poste_add(nom)();
  } catch (e) {
    reponse = { ok: false, error: "Le centre de contrôle n'a pas répondu." };
  }
  if (!reponse || !reponse.ok) {
    if (erreur) erreur.textContent = (reponse && reponse.error) || "Enregistrement impossible.";
    return;
  }
  if (champ) champ.value = "";
  refreshPostes(true);
}

async function revoquerPoste(id, nom) {
  if (!id) return;
  const question = `Révoquer « ${nom || id} » ? Ce poste perdra l'accès immédiatement.`;
  if (!window.confirm(question)) return;
  let reponse = {};
  try {
    reponse = await eel.poste_revoke(id)();
  } catch (e) {
    reponse = { ok: false, error: "Le centre de contrôle n'a pas répondu." };
  }
  const erreur = document.getElementById("posteError");
  if (!reponse || !reponse.ok) {
    if (erreur) erreur.textContent = (reponse && reponse.error) || "Révocation impossible.";
    return;
  }
  if (erreur) erreur.textContent = "";
  refreshPostes(true);
}

async function copierLienPoste(lien) {
  if (!lien) return;
  try {
    await navigator.clipboard.writeText(lien);
    const info = document.getElementById("posteLastRead");
    if (info) info.textContent = "Lien copié. Ouvrez-le sur le navigateur du poste.";
  } catch (e) {
    window.prompt("Copiez ce lien d'activation :", lien);
  }
}

function openSidebar() {
  document.body.classList.add("sidebar-open");
  const bouton = document.getElementById("sidebarToggle");
  if (bouton) bouton.setAttribute("aria-expanded", "true");
}

function closeSidebar() {
  document.body.classList.remove("sidebar-open");
  const bouton = document.getElementById("sidebarToggle");
  if (bouton) bouton.setAttribute("aria-expanded", "false");
}

/* ─── Espace & maintenance (lecture seule) ─── */

const MAINTENANCE_DOCKER_LABELS = {
  Images: "Images",
  Containers: "Conteneurs",
  "Local Volumes": "Volumes locaux",
  "Build Cache": "Cache de build",
};

let maintenanceTab = "apps";
let maintenanceLogRequest = 0;

function formatMaintenanceBytes(octets) {
  const valeur = Number(octets) || 0;
  if (valeur <= 0) return "0 o";
  const unites = ["o", "Kio", "Mio", "Gio", "Tio"];
  let index = 0;
  let reste = valeur;
  while (reste >= 1024 && index < unites.length - 1) {
    reste /= 1024;
    index += 1;
  }
  return index === 0 ? `${Math.round(reste)} o` : `${reste.toFixed(1)} ${unites[index]}`;
}

function maintenanceSet(id, texte) {
  const el = document.getElementById(id);
  if (el) el.textContent = texte;
}

const MAINTENANCE_STAT_PAIRS = [
  ["maintenanceDiskValue", "maintenanceDiskDetail"],
  ["maintenanceDockerValue", "maintenanceDockerDetail"],
  ["maintenanceBackupValue", "maintenanceBackupDetail"],
  ["maintenanceJournalValue", "maintenanceJournalDetail"],
];

function maintenanceUnavailable(valueId, detailId, message) {
  maintenanceSet(valueId, "Indisponible");
  maintenanceSet(detailId, message);
}

function maintenanceTableMessage(tbodyId, message) {
  const tbody = document.getElementById(tbodyId);
  if (!tbody) return;
  tbody.innerHTML =
    `<tr><td colspan="4" class="text-muted">${esc(message)}</td></tr>`;
}

function resetMaintenanceStats() {
  for (const [valueId, detailId] of MAINTENANCE_STAT_PAIRS) {
    maintenanceSet(valueId, "—");
    maintenanceSet(detailId, "Non lu");
  }
}

function resetMaintenanceDisplay() {
  if (!document.getElementById("maintenanceDiskValue")) return;
  resetMaintenanceStats();
  setHealthCard("healthDiskValue", "healthDiskDetail", "\u2014", "Non lu");
  maintenanceSet("maintenanceLastRead", "Non lu — clique sur Rafraîchir.");
  maintenanceSet("maintenanceDockerMode", "docker system df");
  maintenanceTableMessage("maintenanceDockerRows", "Non lu.");
  maintenanceSet("maintenanceStoppedCount", "—");
  maintenanceTableMessage("maintenanceStoppedRows", "Non lu.");
  maintenanceSet("maintenanceSnapshotBadge", "—");
  document.getElementById("maintenanceSnapshotBody").textContent = "Non lu.";
  document.getElementById("maintenanceLogText").textContent = "Non lu.";
  maintenanceSet("maintenanceLogSource", "Applications · Timers");
  maintenanceSet(
    "maintenanceLogFoot",
    "Applications : docker logs --tail 60 · Timers : journalctl -n 60"
  );
}

function maintenanceBadge(el, texte, classe) {
  if (!el) return;
  el.textContent = texte;
  el.className = "badge " + classe;
}

function formatMaintenanceAge(jours) {
  if (jours === null || jours === undefined) return "âge inconnu";
  const nombre = Number(jours);
  if (!Number.isFinite(nombre)) return "âge inconnu";
  if (nombre >= 1) return `il y a ${Math.floor(nombre)} j`;
  const heures = Math.floor(nombre * 24);
  return heures >= 1 ? `il y a ${heures} h` : "il y a moins d'une heure";
}

function renderMaintenance(data) {
  refreshDiskCard(data);
  if (!data || data.error) {
    const erreur = (data && data.error) ? data.error : "Lecture impossible.";
    maintenanceSet("maintenanceLastRead", "Lecture impossible.");
    for (const [valueId, detailId] of MAINTENANCE_STAT_PAIRS) {
      maintenanceUnavailable(valueId, detailId, erreur);
    }
    maintenanceTableMessage("maintenanceDockerRows", erreur);
    maintenanceTableMessage("maintenanceStoppedRows", erreur);
    maintenanceSet("maintenanceStoppedCount", "—");
    maintenanceSet("maintenanceDockerMode", "indisponible");
    maintenanceBadge(
      document.getElementById("maintenanceSnapshotBadge"), "—", "maintenance-count"
    );
    document.getElementById("maintenanceSnapshotBody").textContent = erreur;
    return;
  }

  const lu = data.read_at ? new Date(data.read_at) : new Date();
  maintenanceSet(
    "maintenanceLastRead",
    "Lu à " + (Number.isNaN(lu.getTime()) ? "l'instant" : lu.toLocaleTimeString())
  );

  const disque = data.disk || {};
  if (disque.error) {
    maintenanceUnavailable(
      "maintenanceDiskValue",
      "maintenanceDiskDetail",
      "Disque indisponible : " + disque.error
    );
  } else {
    const total = Number(disque.total_bytes) || 0;
    const libre = Number(disque.free_bytes) || 0;
    const utilise = Math.max(0, total - libre);
    const pourcentage = total ? Math.round((utilise / total) * 100) : 0;
    maintenanceSet("maintenanceDiskValue", `${pourcentage} %`);
    maintenanceSet(
      "maintenanceDiskDetail",
      `${formatMaintenanceBytes(libre)} libres sur ${formatMaintenanceBytes(total)}${disque.mount ? " · " + disque.mount : ""}`
    );
  }

  const docker = data.docker || {};
  if (docker.error) {
    const erreurDocker = "Docker indisponible : " + docker.error;
    maintenanceUnavailable(
      "maintenanceDockerValue", "maintenanceDockerDetail", erreurDocker
    );
    maintenanceSet("maintenanceDockerMode", "indisponible");
    maintenanceTableMessage("maintenanceDockerRows", erreurDocker);
  } else {
    maintenanceSet("maintenanceDockerValue", docker.total_label || "0 o");
    const mode = docker.mode === "compatibilite" ? "mode compatibilité" : "JSON";
    const detailDocker = (docker.rows || [])
      .map(row => {
        const libelle = MAINTENANCE_DOCKER_LABELS[row.type] || row.type || "?";
        return `${libelle} ${row.size || "—"}`;
      })
      .join(" · ");
    maintenanceSet("maintenanceDockerDetail", detailDocker || "Aucune donnée");
    maintenanceSet("maintenanceDockerMode", mode);
    const lignes = (docker.rows || []).map(row => {
      const libelle = MAINTENANCE_DOCKER_LABELS[row.type] || row.type || "?";
      return `<tr><td>${esc(libelle)}</td><td>${esc(row.count || "—")}</td><td>${esc(row.size || "—")}</td><td>${esc(row.reclaimable || "—")}</td></tr>`;
    });
    if (lignes.length) {
      document.getElementById("maintenanceDockerRows").innerHTML = lignes.join("");
    } else {
      maintenanceTableMessage("maintenanceDockerRows", "Aucune donnée Docker.");
    }
  }

  const conteneurs = data.containers || {};
  maintenanceSet("maintenanceStoppedCount", conteneurs.error ? "—" : String(conteneurs.count || 0));
  if (conteneurs.error) {
    maintenanceTableMessage(
      "maintenanceStoppedRows",
      "Conteneurs indisponibles : " + conteneurs.error
    );
  } else {
    const lignes = (conteneurs.rows || []).map(row =>
      `<tr><td>${esc(row.name || "?")}</td><td>${esc(row.status || row.state || "?")}</td><td>${esc(row.image || "?")}</td><td>${esc(row.size || "—")}</td></tr>`
    );
    if (lignes.length) {
      document.getElementById("maintenanceStoppedRows").innerHTML = lignes.join("");
    } else {
      maintenanceTableMessage("maintenanceStoppedRows", "Aucun conteneur arrêté.");
    }
  }

  const backup = data.backup || {};
  if (backup.error) {
    const erreurBackup = "Sauvegardes indisponibles : " + backup.error;
    maintenanceUnavailable(
      "maintenanceBackupValue", "maintenanceBackupDetail", erreurBackup
    );
    maintenanceBadge(document.getElementById("maintenanceSnapshotBadge"), "—", "maintenance-count");
    document.getElementById("maintenanceSnapshotBody").textContent = erreurBackup;
  } else {
    maintenanceSet("maintenanceBackupValue", `${backup.snapshots || 0} snapshot(s)`);
    maintenanceSet(
      "maintenanceBackupDetail",
      backup.last
        ? `${backup.volume || "volume inconnu"} · dernier ${formatMaintenanceAge(backup.age_days)}`
        : "Aucun snapshot valide"
    );
    const badge = document.getElementById("maintenanceSnapshotBadge");
    if (!backup.last) {
      maintenanceBadge(badge, "AUCUN", "maintenance-count");
      document.getElementById("maintenanceSnapshotBody").textContent = "Aucun snapshot valide.";
    } else {
      const ok = String(backup.status || "").toLowerCase() === "ok";
      maintenanceBadge(badge, ok ? "VALIDE" : "ATTENTION", ok ? "maintenance-ok" : "maintenance-warn");
      const age = formatMaintenanceAge(backup.age_days);
      document.getElementById("maintenanceSnapshotBody").innerHTML =
        `<div class="maintenance-snapshot-name">${esc(backup.last_name || "snapshot")}</div>` +
        `<div class="maintenance-snapshot-meta">${esc(age)}${backup.last_size ? " · " + esc(backup.last_size) : ""}</div>` +
        `<div class="maintenance-path">${esc(backup.last)}</div>` +
        `<div class="maintenance-snapshot-meta">Copie hors-site : ${esc(backup.offsite || "non configurée")}</div>` +
        `<div class="maintenance-snapshot-meta">${esc(backup.valid || 0)} valide(s) · ${esc(backup.invalid || 0)} invalide(s)${backup.quarantined ? " · " + esc(backup.quarantined) + " mis de côté" : ""}${backup.stale ? " · " + esc(backup.stale) + " périmé(s)" : ""}</div>`;
    }
  }

  const journal = data.journal || {};
  const erreurJournal = journal.error || (!journal.size ? "aucune donnée." : "");
  if (erreurJournal) {
    maintenanceUnavailable(
      "maintenanceJournalValue",
      "maintenanceJournalDetail",
      "Journal inaccessible : " + erreurJournal
    );
  } else {
    maintenanceSet("maintenanceJournalValue", journal.size);
    maintenanceSet("maintenanceJournalDetail", "Journal systemd · 60 lignes Docker");
  }
}

function setMaintenanceTab(tab) {
  maintenanceTab = tab === "timers" ? "timers" : "apps";
  document.querySelectorAll("[data-maintenance-tab]").forEach(btn => {
    btn.classList.toggle("active", btn.dataset.maintenanceTab === maintenanceTab);
  });
  const select = document.getElementById("maintenanceLogApp");
  if (select) select.style.display = maintenanceTab === "apps" ? "" : "none";
  maintenanceSet(
    "maintenanceLogFoot",
    maintenanceTab === "apps"
      ? "Applications : docker logs --tail 60 · Timers : journalctl -n 60"
      : "Timers : journalctl -n 60 (backup + verify) · Applications : docker logs"
  );
}

async function loadMaintenanceLogs(tab = maintenanceTab) {
  setMaintenanceTab(tab);
  const pre = document.getElementById("maintenanceLogText");
  if (!pre) return;
  if (currentMode === "local" || !sshConnected) {
    pre.textContent = "Non connecté : logs indisponibles.";
    return;
  }
  const request = ++maintenanceLogRequest;
  pre.textContent = "Lecture des logs...";
  const app = document.getElementById("maintenanceLogApp").value;
  let data;
  try {
    data = await eel.maintenance_logs(app, maintenanceTab)();
  } catch (e) {
    if (request === maintenanceLogRequest) pre.textContent = "Logs indisponibles : " + e;
    return;
  }
  if (request !== maintenanceLogRequest) return;
  if (currentMode === "local" || !sshConnected) return;
  if (data && data.error) {
    pre.textContent = "Logs indisponibles : " + data.error;
    return;
  }
  pre.textContent = (data && data.text) || "Aucun log récent.";
  if (maintenanceTab === "apps") {
    maintenanceSet("maintenanceLogSource", `Applications · ${app}`);
  } else {
    maintenanceSet("maintenanceLogSource", "Timers · backup + verify");
  }
}

async function refreshMaintenance() {
  if (currentMode === "local" || !sshConnected) {
    resetMaintenanceDisplay();
    return;
  }
  const bouton = document.getElementById("maintenanceRefresh");
  const libelle = bouton ? bouton.textContent : "";
  if (bouton) {
    bouton.disabled = true;
    bouton.textContent = "Lecture...";
  }
  try {
    const data = await eel.maintenance_status()();
    if (currentMode === "local" || !sshConnected) return;
    renderMaintenance(data);
    if (!data || !data.error) {
      try {
        await loadMaintenanceLogs(maintenanceTab);
      } catch (e) {
        // Une erreur de logs ne doit pas effacer les metriques deja rendues.
        maintenanceSet("maintenanceLogText", "Logs indisponibles : " + e);
      }
    }
  } catch (e) {
    renderMaintenance({ error: "Lecture impossible : " + e });
  } finally {
    if (bouton) {
      bouton.textContent = libelle;
      bouton.disabled = false;
    }
    refreshModeUI();
  }
}

/* ─── Sync form → Python state ─── */

function syncField(id, key) {
  const el = document.getElementById(id);
  if (!el) return;
  el.addEventListener("change", () => eel.set_state(key, el.value));
  el.addEventListener("blur", () => eel.set_state(key, el.value));
}

/* ─── Etats de la carte Sauvegarde ─── */

const BACKUP_STATE_TITLES = {
  verifyTimerState: "Vérification planifiée",
  backupTimerState: "Sauvegarde planifiée",
  backupFreshness: "Dernier snapshot valide",
  notifyState: "Notifications d'échec",
};

// Un seul point de decision : une ligne d'etat n'est valable que pour un
// serveur SSH connecte. Hors de ce cas elle repasse a "inconnu" sans appel au
// backend, et l'appelant doit s'arreter. Retourne `false` dans ce cas.
function backupStateAvailable(el) {
  if (currentMode !== "local" && sshConnected) return true;
  const detail =
    currentMode === "local"
      ? "mode Local, cible serveur SSH requise"
      : "serveur SSH non connecté";
  el.className = "text-muted";
  el.textContent = `${BACKUP_STATE_TITLES[el.id]} : état inconnu (${detail}).`;
  return false;
}

function refreshBackupCardStates() {
  // Chaque lecture verifie elle-meme la disponibilite : les appels venant de
  // Python (fin de backup/verify) passent par les memes fonctions et tombent
  // donc sur la meme regle, sans decision dupliquee ici.
  refreshVerifyTimerState();
  refreshBackupTimerState();
  refreshNotificationState();
  refreshBackupFreshness();
}

const BACKUP_FRESHNESS_LIMIT_DAYS = 7;

function formatAge(secondes) {
  if (secondes === null || secondes === undefined) return "date inconnue";
  const jours = Math.floor(secondes / 86400);
  if (jours >= 1) return `il y a ${jours} j`;
  const heures = Math.floor(secondes / 3600);
  if (heures >= 1) return `il y a ${heures} h`;
  return "il y a moins d'une heure";
}

eel.expose(refreshBackupFreshness);
async function refreshBackupFreshness() {
  const el = document.getElementById("backupFreshness");
  if (!el) return;
  if (!backupStateAvailable(el)) return;
  el.className = "text-muted";
  el.textContent = "Dernier snapshot valide — lecture...";
  let etat;
  try {
    etat = await eel.backup_freshness()();
  } catch (e) {
    el.className = "text-danger";
    el.textContent = "Dernier snapshot valide — erreur (" + e + ")";
    setHealthCard("healthBackupValue", "healthBackupDetail", "Indisponible", String(e), "danger");
    return;
  }
  if (etat.error) {
    el.className = "text-danger";
    el.textContent = etat.error;
    setHealthCard("healthBackupValue", "healthBackupDetail", "Indisponible", etat.error, "danger");
    return;
  }
  if (!etat.snapshots) {
    el.className = "text-warning";
    el.textContent =
      "Dernier snapshot valide — aucun. Lance une sauvegarde des maintenant.";
    setHealthCard(
      "healthBackupValue", "healthBackupDetail",
      "Aucune", "Aucun snapshot valide : lance une sauvegarde.", "warning"
    );
    return;
  }
  const perime =
    etat.age_seconds !== null &&
    etat.age_seconds > BACKUP_FRESHNESS_LIMIT_DAYS * 86400;
  el.className = perime ? "text-danger" : "text-muted";
  el.textContent =
    `Dernier snapshot valide — ${etat.last || "inconnu"} (${formatAge(etat.age_seconds)})` +
    (perime
      ? ` — plus de ${BACKUP_FRESHNESS_LIMIT_DAYS} jours : verifie la sauvegarde planifiee.`
      : "");
  setHealthCard(
    "healthBackupValue", "healthBackupDetail",
    formatAge(etat.age_seconds),
    etat.last || "snapshot",
    perime ? "warning" : "ok"
  );
}

/* ─── Copie hors-site (tiree par ce poste) ─── */

// L'etat est lu localement : aucun appel SSH, la ligne reste juste meme
// serveur eteint. `fraicheur.state` vient du backend deja borne (7 / 30 j).

eel.expose(refreshOffsiteState);
async function refreshOffsiteState() {
  const ligne = document.getElementById("offsiteFreshness");
  if (!ligne) return;
  let etat;
  try {
    etat = await eel.offsite_status()();
  } catch (e) {
    ligne.className = "text-muted";
    ligne.textContent = "Dernière copie hors-site : état inconnu (lecture locale impossible).";
    return;
  }
  if (!etat || etat.error) {
    ligne.className = "text-muted";
    ligne.textContent = "Dernière copie hors-site : " + ((etat && etat.error) || "état inconnu") + ".";
    return;
  }

  const champ = document.getElementById("offsiteDir");
  if (champ && (document.activeElement === undefined || document.activeElement !== champ)) {
    champ.value = etat.dest || "";
  }
  const heure = document.getElementById("offsiteHour");
  if (heure && !heure.value) heure.value = etat.hour || FABSUITE_OFFSITE_HEURE_DEFAUT;

  const fraicheur = etat.freshness || {};
  const snapshot = fraicheur.snapshot ? ` (${fraicheur.snapshot})` : "";
  if (fraicheur.state === "ok") {
    ligne.className = "text-success";
    ligne.textContent = `Dernière copie hors-site : ${formatAge(fraicheur.age_seconds)}${snapshot}.`;
  } else if (fraicheur.state === "attention") {
    ligne.className = "text-warning";
    ligne.textContent =
      `Dernière copie hors-site : ${formatAge(fraicheur.age_seconds)}${snapshot} — ` +
      "plus de 7 jours : relance la copie automatique ou « Récupérer la dernière sauvegarde ».";
  } else if (fraicheur.at) {
    ligne.className = "text-danger";
    ligne.textContent =
      `Dernière copie hors-site : ${formatAge(fraicheur.age_seconds)}${snapshot} — ` +
      "trop ancienne : le serveur seul ne protège pas les données.";
  } else {
    ligne.className = "text-danger";
    ligne.textContent =
      "Aucune copie hors-site : le serveur sauvegarde, mais rien n'a encore " +
      "quitté le serveur. Choisis un dossier, puis clique sur « Récupérer la dernière sauvegarde ».";
  }
  if (etat.last_error) {
    ligne.textContent += " Dernier essai en échec : " + String(etat.last_error).split("\n")[0];
  }

  const tache = document.getElementById("offsiteTaskState");
  if (!tache) return;
  let t = null;
  try {
    t = await eel.offsite_task_status()();
  } catch (e) {
    t = null;
  }
  t = t || {};
  if (t.message) {
    // Texte deja mis en forme par le lanceur : statut et dates en francais,
    // date zero et code 267011 remplaces par « jamais executee ».
    tache.className =
      t.niveau === "erreur" ? "text-danger" :
      t.niveau === "attention" ? "text-warning" : "text-muted";
    tache.textContent = t.message;
  } else if (!t.available) {
    tache.className = "text-muted";
    tache.textContent =
      "Copie automatique : " + (t.detail || "état indisponible (Windows n'a pas répondu)") + ".";
  } else if (!t.installed) {
    tache.className = "text-warning";
    tache.textContent = "Copie automatique : inactive (aucune tâche planifiée Windows).";
  } else {
    const echec = t.result !== null && t.result !== undefined &&
      ![0, 267009, 267011].includes(Number(t.result));
    tache.className = echec ? "text-danger" : "text-muted";
    tache.textContent =
      `Copie automatique : tâche ${t.state || "inconnue"} — ` +
      `dernière exécution ${t.last || "inconnue"}, ` +
      `prochaine ${t.next || "inconnue"}, résultat ${t.result}.` +
      (echec ? " Ouvre le journal de la tâche dans Windows pour la cause." : "");
  }
}

/* ─── Mode simple : couche d'affichage au-dessus du GUI existant ─── */

// Le choix est memorise dans le navigateur : "1" = interface avancee.
const SIMPLE_MODE_KEY = "fabsuite.modeAvance";
const SIMPLE_JOURNAL_PREVIEW = 5;
const SIMPLE_ALERT_MAX = 3;
let simpleJournalOpen = false;
let simpleChannel = "";
// Canal et version de l'interface que le lanceur Windows execute vraiment.
// Ils restent affiches avant la connexion, et apres une deconnexion.
let simpleLaunchChannel = "";
let simpleLaunchSource = "";
let simpleUnknownMessage = "";

function simpleStorageRead() {
  try {
    return window.localStorage.getItem(SIMPLE_MODE_KEY);
  } catch (e) {
    return null;
  }
}

function simpleStorageWrite(valeur) {
  try {
    window.localStorage.setItem(SIMPLE_MODE_KEY, valeur);
  } catch (e) {
    // Stockage indisponible (navigation privee, fichier local) : le choix
    // vaut pour la session, sans bloquer l'interface.
  }
}

// Bascule unique : la case du mode simple et celle du menu partagent le meme
// etat. L'interface avancee n'est ni simplifiee ni amputee.
function setInterfaceMode(advanced, persist) {
  const avance = !!advanced;
  document.body.classList.toggle("mode-simple", !avance);
  const simpleBox = document.getElementById("simpleAdvanced");
  const sidebarBox = document.getElementById("sidebarAdvanced");
  if (simpleBox) simpleBox.checked = avance;
  if (sidebarBox) sidebarBox.checked = avance;
  if (persist) simpleStorageWrite(avance ? "1" : "0");
  if (avance) {
    showView(currentView || "sante");
  } else {
    renderSimpleMode(lastHealthReport);
    // Un seul scan relit aussi les alertes de sauvegarde.
    refreshSimpleRepairs();
  }
}

function setSimpleChannel(valeur) {
  const normalise = String(valeur || "").trim();
  simpleChannel = normalise === "beta" ? "bêta" : normalise;
  renderSimpleChannel();
  renderSimpleActions();
}

function renderSimpleChannel() {
  const el = document.getElementById("simpleChannel");
  if (!el) return;
  if (simpleChannel) {
    el.textContent = `Canal ${simpleChannel}`;
    el.title = "Canal installé sur le serveur.";
  } else if (simpleLaunchChannel) {
    el.textContent = `Canal ${simpleLaunchChannel} (lanceur)`;
    el.title =
      simpleLaunchSource === "offline"
        ? "Canal du secours hors ligne utilisé par le lanceur. La connexion SSH lit le canal installé."
        : "Canal de l'interface téléchargée par le lanceur. La connexion SSH lit le canal installé.";
  } else {
    el.textContent = "Canal non lu";
    el.title = "Connecte-toi en SSH pour lire le canal installé.";
  }
}

// Le lanceur dit quelle interface il execute : telechargee depuis le canal
// a chaque lancement, ou secours hors ligne clairement signale.
function appliquerInfosLancement(state) {
  const donnees = state || {};
  const canal = String(donnees.launch_channel || "").trim();
  simpleLaunchChannel = canal === "beta" ? "bêta" : canal;

  const note = document.getElementById("simpleLaunchNote");
  const version = String(donnees.launch_version || "").trim();
  const source = String(donnees.launch_source || "").trim();
  simpleLaunchSource = source;
  // La version affichee distingue le canal : un numero identique sur main et
  // sur beta ne peut plus faire croire que la bonne interface est chargee.
  const canalAffiche = simpleLaunchChannel || "";
  if (note) {
    if (!version && !source) {
      note.textContent = "";
      note.classList.add("d-none");
      note.classList.remove("text-warning");
    } else if (source === "offline") {
      const libelle = version ? `interface locale ${version}` : "interface locale";
      let texte = `Pas de réseau : ${libelle} utilisée`;
      if (canalAffiche) texte += ` · ${canalAffiche}`;
      note.textContent = texte + " (non vérifiée).";
      note.classList.remove("d-none");
      note.classList.add("text-warning");
    } else {
      let texte = version ? `Interface ${version} utilisée` : "Interface utilisée";
      if (version && canalAffiche) texte += ` · ${canalAffiche}`;
      if (source === "telecharge") texte += " (téléchargée à chaque lancement)";
      note.textContent = texte + ".";
      note.classList.remove("d-none");
      note.classList.remove("text-warning");
    }
  }
  if (version && typeof document.querySelectorAll === "function") {
    const libelle = canalAffiche
      ? `interface v${version} · ${canalAffiche}`
      : `interface v${version}`;
    document.querySelectorAll(".simple-version").forEach(el => {
      el.textContent = libelle;
    });
    const badge = document.getElementById("sidebarVersion");
    if (badge) badge.textContent = canalAffiche ? `v${version} ${canalAffiche}` : `v${version}`;
  }
  renderSimpleChannel();
}

// Versions installees des deux canaux : lues une fois avec le canal beta.
// `beta_status` les renvoie deja ; aucune deduction depuis une date d'ecran.
let simpleChannels = null;
const SIMPLE_CHANNEL_NAMES = { stable: "Stable", beta: "Bêta" };

function simpleChannelInfo(canal) {
  return simpleChannels && simpleChannels[canal] ? simpleChannels[canal] : null;
}

// Date ISO du commit de la version installee, ecrite en jour/mois.
function simpleDateCourte(iso) {
  const correspondance = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || "").trim());
  if (!correspondance) return "";
  return `${correspondance[3]}/${correspondance[2]}`;
}

// Jamais de date inventee : sans date, seule la version est affichee.
function simpleChannelLabel(canal) {
  const nom = SIMPLE_CHANNEL_NAMES[canal];
  const info = simpleChannelInfo(canal);
  if (!info) return { texte: `${nom} non lue`, complet: "Canal non lu." };
  if (!info.installed) {
    return {
      texte: `${nom} non installée`,
      complet: `Aucune installation ${nom.toLowerCase()} sur le serveur.`,
    };
  }
  const date = simpleDateCourte(info.date);
  if (date) {
    return {
      texte: `${nom} du ${date}`,
      complet: (info.date || "") + (info.commit ? ` · commit ${info.commit}` : ""),
    };
  }
  if (info.commit) {
    return {
      texte: `${nom} · ${info.commit}`,
      complet: "Date de version inconnue : seule la version est affichée.",
    };
  }
  return { texte: `${nom} non lue`, complet: "Version non lue." };
}

// Enregistre la lecture serveur. L'actif vient des conteneurs beta en marche,
// comme la carte avancee ; un echec de lecture ne laisse aucune valeur devinee.
function setSimpleChannelsFromStatus(etat) {
  if (!etat || etat.error) {
    simpleChannels = null;
    renderSimpleVersions();
    return;
  }
  const actif = Number(etat.beta_containers) > 0;
  const lire = prefixe => {
    const commit = etat[prefixe + "_commit"] || "";
    const date = etat[prefixe + "_date"] || "";
    const drapeau = etat[prefixe + "_installed"];
    return {
      installed: drapeau === false ? false : Boolean(commit || date || drapeau === true),
      commit,
      date,
      // Commits que cet autre dossier n'a pas : comparaison locale, jamais
      // une preuve que le depot a avance.
      localSeulement: Number(etat[prefixe + "_local_seulement"]) || 0,
    };
  };
  simpleChannels = {
    active: actif ? "beta" : "stable",
    stable: lire("stable"),
    beta: lire("beta"),
  };
  renderSimpleVersions();
}

// "same" : les deux revisions sont identiques ; "differ" : chacune a des
// changements que l'autre n'a pas (aucune affirmation sur la plus recente).
function simpleNewestChannel() {
  const stable = simpleChannelInfo("stable");
  const beta = simpleChannelInfo("beta");
  if (!stable || !beta) return "";
  // Une installation absente n'a pas de date : aucune comparaison.
  if (!stable.installed || !beta.installed) return "";
  if (stable.localSeulement === 0 && beta.localSeulement === 0) return "same";
  if (beta.localSeulement === 0) return "stable";
  if (stable.localSeulement === 0) return "beta";
  if (stable.date && beta.date && stable.date !== beta.date) {
    return stable.date > beta.date ? "stable" : "beta";
  }
  return "differ";
}

function renderSimpleCanalCards() {
  ["stable", "beta"].forEach(canal => {
    const suffixe = canal === "beta" ? "Beta" : "Stable";
    const info = simpleChannels && simpleChannels[canal];
    const active = Boolean(simpleChannels && simpleChannels.active === canal);
    const carte = document.getElementById("simpleCanalCard-" + canal);
    if (carte) {
      carte.classList.toggle("simple-canal-card--active", active);
      carte.classList.toggle("simple-canal-card--chosen", simpleChoixCanal() === canal);
    }
    const badge = document.getElementById("simpleCanal" + suffixe + "Badge");
    if (badge) {
      badge.textContent = info ? (active ? "active en ce moment" : "installée") : "non lue";
      badge.className =
        "simple-canal-badge" +
        (active ? " simple-canal-badge--active" : "") +
        (!info ? " simple-canal-badge--unread" : "");
    }
    const etat = document.getElementById("simpleCanal" + suffixe + "Etat");
    if (etat) {
      if (!info) etat.textContent = "Installée : non lue";
      else if (!info.installed) etat.textContent = "Non installée";
      else etat.textContent = active ? "Installée et active" : "Installée, arrêtée";
    }
    const version = document.getElementById("simpleCanal" + suffixe + "Version");
    if (version) {
      if (!info) version.textContent = "Version non lue";
      else if (!info.installed) version.textContent = "Version : aucune";
      else {
        const noms = FABSUITE_APP_LABELS;
        const versions = info.versions || {};
        const apps = Object.keys(noms)
          .filter(id => versions[id])
          .map(id => `${noms[id]} ${versions[id]}`);
        const morceaux = [];
        if (apps.length) morceaux.push(apps.join(" · "));
        else if (info.version) morceaux.push("version " + info.version);
        if (info.commit) morceaux.push(info.commit);
        if (info.date) morceaux.push(info.date);
        version.textContent = morceaux.length ? morceaux.join(" · ") : "Version non lue";
      }
    }
  });
  const rappel = document.getElementById("simpleTargetReminder");
  if (rappel) {
    const canal = simpleChoixCanal();
    rappel.innerHTML = "";
    rappel.appendChild(document.createTextNode("Les réglages suivants s'appliquent à : "));
    const fort = document.createElement("strong");
    fort.textContent = simpleNomCanal(canal);
    rappel.appendChild(fort);
    rappel.className = "simple-target-reminder simple-target-reminder--" + canal;
  }
}

function renderSimpleVersions() {
  renderSimpleCanalCards();
  const texteActif = document.getElementById("simpleActiveText");
  const point = document.getElementById("simpleActiveDot");
  const compare = document.getElementById("simpleCompare");
  const ecart = document.getElementById("simpleGap");
  const explication = document.getElementById("simpleExplain");
  if (!texteActif || !compare) return;

  const actif = simpleChannels ? simpleChannels.active : "";
  if (actif) {
    const libelle = simpleChannelLabel(actif);
    texteActif.textContent = libelle.texte;
    texteActif.title = libelle.complet;
    if (point) point.className = `simple-active-dot simple-active-dot--${actif}`;
  } else {
    texteActif.textContent = "non lue";
    texteActif.title = "Connectez-vous en SSH pour lire quelle version est active.";
    if (point) point.className = "simple-active-dot simple-active-dot--unread";
  }

  compare.innerHTML = "";
  if (!simpleChannels) {
    compare.textContent = "Stable et bêta non lues.";
  } else {
    ["stable", "beta"].forEach((canal, index) => {
      if (index) compare.appendChild(document.createTextNode(" · "));
      const libelle = simpleChannelLabel(canal);
      const span = document.createElement("span");
      span.className =
        "simple-version" +
        (canal === actif ? " simple-version--active" : " simple-version--inactive");
      span.textContent = libelle.texte;
      span.title = libelle.complet;
      compare.appendChild(span);
    });
    const recente = simpleNewestChannel();
    if (recente === "stable" || recente === "beta") {
      compare.appendChild(document.createTextNode(" → la plus récente : "));
      const nom = document.createElement("strong");
      nom.textContent = SIMPLE_CHANNEL_NAMES[recente];
      compare.appendChild(nom);
    }
  }

  if (ecart) {
    const recente = simpleNewestChannel();
    if (!simpleChannels) {
      ecart.textContent = "";
    } else if (!simpleChannels.beta.installed && simpleChannels.stable.installed) {
      ecart.textContent = "La bêta n'est pas installée.";
    } else if (!simpleChannels.stable.installed && simpleChannels.beta.installed) {
      ecart.textContent = "Le stable n'est pas installé.";
    } else if (recente === "same") {
      ecart.textContent = "Les deux versions sont identiques.";
    } else if (recente === "beta") {
      ecart.textContent =
        `La bêta a ${simplePlural(simpleChannels.beta.localSeulement, "nouveauté", "nouveautés")} ` +
        "que le stable n'a pas encore.";
    } else if (recente === "stable") {
      ecart.textContent =
        `Le stable a ${simplePlural(simpleChannels.stable.localSeulement, "changement", "changements")} ` +
        "que la bêta n'a pas encore.";
    } else if (recente === "differ") {
      ecart.textContent = "Les deux canaux ont des changements différents.";
    } else {
      ecart.textContent = "Aucune version installée n'est lisible.";
    }
  }

  if (explication) {
    if (actif === "stable") {
      explication.textContent =
        "Vous êtes sur le stable. C'est la version que vous gardez au lycée.";
    } else if (actif === "beta") {
      explication.textContent =
        "Vous êtes sur la bêta. Elle peut casser, elle sert à tester les nouveautés.";
    } else {
      explication.textContent =
        "Connectez-vous en SSH pour savoir quelle version est active.";
    }
  }
}

// Heure du dernier snapshot valide, lue dans son nom (`...-180400`).
function simpleBackupHour(controle) {
  if (!controle || controle.state !== "ok") return "";
  const nom = `${controle.detail || ""} ${controle.label || ""}`;
  const correspondance = /-(\d{2})(\d{2})(\d{2})(?!\d)/.exec(nom);
  if (!correspondance) return "";
  return `${correspondance[1]}h${correspondance[2]}`;
}

function simpleStateLabel(rapport) {
  if (!rapport || !rapport.state) return "unknown";
  if (rapport.state === "ok") return "ok";
  if (rapport.state === "attention") return "attention";
  if (rapport.state === "blocked") return "blocked";
  return "unknown";
}

// Trois informations au plus : est-ce que ca marche, combien d'apps, quelle
// sauvegarde. Aucune valeur inventee : une lecture absente est dite absente.
function analyseSimple(rapport) {
  const analyse = {
    state: "unknown",
    icon: "\u25CF",
    text: "",
    hint: "",
    problems: [],
    totalProblems: 0,
    blockedCount: 0,
    attentionCount: 0,
  };
  if (!rapport) {
    analyse.text = simpleUnknownMessage || "État non lu.";
    analyse.hint = sshConnected
      ? "Clique sur « Vérifier » dans l'interface avancée."
      : "Connecte-toi au serveur en SSH depuis l'interface avancée.";
    return analyse;
  }

  const controles = Array.isArray(rapport.checks) ? rapport.checks : [];
  const conteneurs = controles.filter(c => String(c.id || "").startsWith("container-"));
  const containersLus = !controles.some(c => c.id === "containers");
  const enMarche = conteneurs.filter(c => c.state === "ok").length;
  const heureBackup = simpleBackupHour(controles.find(c => c.id === "backup"));
  const bloques = controles.filter(c => c.state === "blocked");
  // Un blocage ne doit pas cacher les avertissements : les deux sont comptes
  // et listes, les blocages d'abord.
  const attentions = controles.filter(c => c.state === "attention");
  const problemes = bloques.concat(attentions);

  analyse.state = simpleStateLabel(rapport);
  analyse.totalProblems = problemes.length;
  analyse.blockedCount = bloques.length;
  analyse.attentionCount = attentions.length;
  analyse.problems = problemes.slice(0, SIMPLE_ALERT_MAX);
  analyse.icon = analyse.state === "ok" ? "\u2713" : analyse.state === "unknown" ? "\u25CF" : "!";

  const parties = [];
  if (analyse.state === "ok") {
    parties.push("Tout va bien");
  } else if (analyse.state === "unknown") {
    parties.push("État inconnu");
  }
  if (bloques.length) {
    parties.push(simplePlural(bloques.length, "problème à régler", "problèmes à régler"));
  }
  if (attentions.length) {
    parties.push(simplePlural(attentions.length, "point à surveiller", "points à surveiller"));
  }
  if (!containersLus) {
    parties.push("Docker injoignable");
  } else if (conteneurs.length) {
    parties.push(`${enMarche} app${enMarche > 1 ? "s" : ""} en marche`);
  }
  if (heureBackup) parties.push(`sauvegarde de ${heureBackup} vérifiée`);
  analyse.text = parties.join(" \u00b7 ");

  if (analyse.state !== "ok") {
    analyse.hint = "Un problème est signalé ci-dessus, avec l'action à faire.";
  } else if (rapport.generated_at) {
    analyse.hint = `Dernier contrôle : ${rapport.generated_at.slice(11, 16)}.`;
  } else {
    analyse.hint = "Tous les contrôles sont au vert.";
  }
  // La beta vit a cote : l'etat et la sauvegarde lus ici sont ceux du stable.
  // Le dire evite de faire croire que la beta elle-meme est sauvegardee.
  if (simpleChannel === "bêta") {
    analyse.hint +=
      " La bêta tourne à côté : l'état et la sauvegarde concernent le stable.";
  }
  return analyse;
}

function simplePlural(nombre, singulier, pluriel) {
  return `${nombre} ${nombre > 1 ? pluriel : singulier}`;
}

function simpleActiveDateLabel() {
  if (!simpleChannels) return "";
  const actif = simpleChannels.active;
  const info = simpleChannelInfo(actif);
  if (!info || !info.date) return "";
  const [annee, mois, jour] = String(info.date).split("-");
  if (!annee || !mois || !jour) return "";
  return `${jour}/${mois}/${annee}`;
}

// Encart d'etat : vert (a jour), ambre (mise a jour ou point a surveiller),
// rouge (blocage). Le bandeau de probleme reste la reference pour le detail :
// l'encart ne le double pas.
function renderSimpleStatus(analyse) {
  const bloc = document.getElementById("simpleStatus");
  const icone = document.getElementById("simpleStatusIcon");
  const texte = document.getElementById("simpleStatusText");
  const aide = document.getElementById("simpleStatusHint");
  const extra = document.getElementById("simpleStatusExtra");
  const action = document.getElementById("simpleStatusAction");
  const plan = simplePlan;
  const date = simpleActiveDateLabel();
  let etat = analyse.state;
  let titre = analyse.text;
  let hint = analyse.hint;
  let complement = date ? `Version active : ${date}.` : "";
  let montrerAction = false;
  const problemesRepair =
    lastRepairReport && Array.isArray(lastRepairReport.problems)
      ? lastRepairReport.problems
      : [];

  if (lastRepairReport && lastRepairReport.error) {
    etat = "attention";
    titre = "La vérification n'a pas pu être faite.";
    hint = lastRepairReport.error;
    montrerAction = false;
  } else if (lastRepairReport && !problemesRepair.length) {
    etat = "ok";
    titre = "Tout va bien.";
    hint = "Le contrôle est terminé.";
    montrerAction = false;
  } else if (problemesRepair.length) {
    // Le bandeau de reparation porte deja la cause et l'action : l'encart
    // d'etat reste un resume, sans recompter les memes problemes. Une simple
    // information ne doit pas peindre l'ecran en rouge.
    const bloquant = problemesRepair.some(p => p.severity === "blocked");
    const aSurveiller = problemesRepair.some(p => p.severity === "attention");
    if (bloquant) {
      etat = "blocked";
      titre = "Un problème est signalé.";
      hint = "La cause et l'action sont dans le bandeau ci-dessus.";
    } else if (aSurveiller) {
      etat = "attention";
      titre = "Un point à surveiller.";
      hint = "La cause et l'action sont dans le bandeau ci-dessus.";
    } else {
      etat = "ok";
      titre = "Tout va bien.";
      hint = "Un point d'information est affiché ci-dessus.";
    }
    montrerAction = false;
  } else if (analyse.state === "blocked") {
    // Un vrai probleme passe avant une mise a jour : on ne propose pas de
    // mettre a jour une suite qui ne tourne pas.
    etat = "blocked";
    titre = analyse.text;
    hint = "La raison et l'action sont dans le bandeau ci-dessous.";
  } else if (sshConnected && plan && plan.ok && plan.update_available) {
    etat = "attention";
    titre = "Une mise à jour est disponible.";
    hint =
      "La version publiée est plus récente que celle du serveur. Le bouton « Mettre à jour la suite » est actif plus bas.";
    montrerAction = true;
  } else if (sshConnected && plan && plan.ok && plan.remote_error) {
    etat = "attention";
    titre = "La version distante n'a pas pu être vérifiée.";
    hint = "Tu peux quand même mettre à jour avec le bouton plus bas.";
    montrerAction = true;
  } else if (analyse.state === "attention") {
    etat = "attention";
    titre = analyse.text;
    hint = "Le détail est dans le bandeau ci-dessous.";
  } else if (sshConnected && plan && plan.ok) {
    etat = "ok";
    titre = "Tout va bien, la suite est à jour.";
    hint = plan.state_mismatch_message || analyse.hint;
  }

  if (bloc) {
    bloc.className =
      "simple-status" + (etat === "unknown" ? "" : ` simple-status--${etat}`);
  }
  let iconeTexte = analyse.icon;
  if (lastRepairReport) {
    const inquietant =
      lastRepairReport.error ||
      problemesRepair.some(p => p.severity !== "info");
    iconeTexte = inquietant ? "!" : "✓";
  }
  if (icone) icone.textContent = iconeTexte;
  if (texte) texte.textContent = titre;
  if (aide) aide.textContent = hint;
  if (extra) extra.textContent = complement;
  if (action) action.classList.toggle("d-none", !montrerAction);
}

// L'action complete reste dans l'interface avancee : le bandeau garde la
// premiere phrase, celle qui dit quoi faire tout de suite.
function simpleActionSentence(texte) {
  const complet = String(texte || "").trim();
  if (!complet) return "";
  const fin = complet.indexOf(". ");
  return fin > 0 ? complet.slice(0, fin + 1) : complet;
}

function simpleLogEntry(entree) {
  const ligne = document.createElement("div");
  ligne.className = "log-line " + String(entree.tag || "log-normal").replace(/_/g, "-");
  ligne.textContent = entree.text;
  return ligne;
}

// Les dernieres lignes d'erreur ou d'avertissement : elles accompagnent le
// bandeau avec sa cause, jamais seules. Le tag vient deja du backend ; aucune
// ligne n'est inventee ni reformulee.
function simpleProblemLines() {
  return logLines.filter(e => /^log_(err|warn)$/.test(String(e.tag || ""))).slice(-3);
}

function renderSimpleAlert(analyse) {
  const zone = document.getElementById("simpleAlert");
  if (!zone) return;
  zone.innerHTML = "";
  zone.className = "simple-alert d-none";
  // Le moteur de reparation a deja la main : son bandeau montre un probleme
  // principal et les autres en une ligne. L'ancien bandeau ne le double pas.
  if (lastRepairReport) {
    return;
  }
  if (!analyse.problems.length) return;

  zone.className =
    "simple-alert" + (analyse.state === "attention" ? " simple-alert--attention" : "");

  const titre = document.createElement("div");
  titre.className = "simple-alert-title";
  const titres = [];
  if (analyse.blockedCount) {
    titres.push(simplePlural(analyse.blockedCount, "problème à régler", "problèmes à régler"));
  }
  if (analyse.attentionCount) {
    titres.push(simplePlural(analyse.attentionCount, "point à surveiller", "points à surveiller"));
  }
  titre.textContent = titres.join(" \u00b7 ");
  zone.appendChild(titre);

  analyse.problems.forEach(controle => {
    const item = document.createElement("div");
    item.className = "simple-alert-item";
    const nom = document.createElement("strong");
    nom.textContent = controle.label || controle.id || "Contrôle";
    item.appendChild(nom);
    item.appendChild(
      document.createTextNode(
        " — " + (controle.cause || controle.detail || "Ce contrôle n'est pas au vert.")
      )
    );
    if (controle.action) {
      const action = document.createElement("div");
      action.className = "simple-alert-action";
      action.textContent = "À faire : " + simpleActionSentence(controle.action);
      item.appendChild(action);
    }
    zone.appendChild(item);
  });

  const lignes = simpleProblemLines();
  if (lignes.length) {
    const pre = document.createElement("pre");
    pre.className = "simple-alert-log";
    lignes.forEach(entree => pre.appendChild(simpleLogEntry(entree)));
    zone.appendChild(pre);
  } else {
    const note = document.createElement("div");
    note.className = "simple-alert-more";
    note.textContent =
      "Le journal n'a pas encore de ligne pour ce problème. " +
      "Ouvre les contrôles pour relancer la lecture.";
    zone.appendChild(note);
  }

  if (analyse.totalProblems > analyse.problems.length) {
    const reste = document.createElement("div");
    reste.className = "simple-alert-more";
    reste.textContent =
      `Et ${analyse.totalProblems - analyse.problems.length} autre(s) dans l'interface avancée.`;
    zone.appendChild(reste);
  }

  const lien = document.createElement("a");
  lien.href = "#";
  lien.className = "simple-alert-link";
  lien.textContent = "Voir le détail et agir dans l'interface avancée";
  lien.addEventListener("click", evenement => {
    evenement.preventDefault();
    // Agir demande l'interface complete : ce choix est memorise, et la case
    // du menu permet de revenir au mode simple.
    setInterfaceMode(true, true);
  });
  zone.appendChild(lien);
}

let lastRepairReport = null;
let repairRequest = 0;
let repairBusy = false;
let simpleNotifyState = { loaded: false, notify: null };

function simpleRepairBadgeText(problemes) {
  const bloques = problemes.filter(p => p.severity === "blocked").length;
  const attentions = problemes.filter(p => p.severity === "attention").length;
  const parties = [];
  if (bloques) {
    parties.push(`${bloques} problème${bloques > 1 ? "s" : ""} à régler`);
  }
  if (attentions) {
    parties.push(`${attentions} point${attentions > 1 ? "s" : ""} à surveiller`);
  }
  if (!bloques && !attentions && problemes.length) {
    // Chaque etat colore garde un symbole : ✓ pour une information.
    return "✓ Information";
  }
  return parties.join(" · ") || "Vérification terminée";
}

function simpleRepairButton(texte, action, principal) {
  const bouton = document.createElement("button");
  bouton.type = "button";
  bouton.className =
    "simple-repair-button" + (principal ? " simple-repair-button--primary" : "");
  bouton.textContent = texte;
  bouton.addEventListener("click", evenement => {
    evenement.preventDefault();
    action();
  });
  return bouton;
}

// Un seul probleme en grand : le plus grave. Les autres restent visibles en
// une ligne, pour ne pas noyer la premiere action.
function renderSimpleRepair(rapport) {
  const zone = document.getElementById("simpleRepair");
  if (!zone) return;
  const alerte = document.getElementById("simpleAlert");
  const main = document.getElementById("simpleRepairMain");
  const others = document.getElementById("simpleRepairOthers");
  const repaired = document.getElementById("simpleRepairRepaired");
  const actions = document.getElementById("simpleRepairActions");
  const badge = document.getElementById("simpleRepairBadge");
  const count = document.getElementById("simpleRepairCount");
  const fiche = document.getElementById("simpleRepairFiche");
  if (!main || !others || !repaired || !actions || !badge || !count) return;

  main.innerHTML = "";
  others.innerHTML = "";
  repaired.innerHTML = "";
  actions.innerHTML = "";
  others.classList.add("d-none");
  repaired.classList.add("d-none");
  const ficheNote =
    rapport && !rapport.loading ? String(rapport.fiche_note || "").trim() : "";
  if (fiche) {
    fiche.textContent = ficheNote;
    fiche.classList.toggle("d-none", !ficheNote);
  }

  zone.classList.remove("simple-repair--ok", "simple-repair--info");

  if (!rapport || rapport.loading) {
    zone.classList.remove("d-none");
    if (alerte) alerte.classList.add("d-none");
    badge.className = "simple-repair-badge";
    badge.textContent = "Vérification…";
    count.textContent = "Je regarde le moteur, les applications et le disque.";
    main.textContent = "Je répare tout seul ce qui peut l'être sans risque.";
    return;
  }

  if (rapport.error) {
    zone.classList.remove("d-none");
    if (alerte) alerte.classList.add("d-none");
    badge.className = "simple-repair-badge simple-repair-badge--attention";
    badge.textContent = "Vérification impossible";
    count.textContent = "";
    main.textContent = rapport.error;
    actions.appendChild(
      simpleRepairButton("Voir le mode avancé", () => setInterfaceMode(true, true), false)
    );
    return;
  }

  const problemes = Array.isArray(rapport.problems) ? rapport.problems : [];
  if (!problemes.length && rapport.repaired && rapport.repaired.length) {
    zone.classList.remove("d-none");
    zone.classList.add("simple-repair--ok");
    if (alerte) alerte.classList.add("d-none");
    badge.className = "simple-repair-badge simple-repair-badge--ok";
    badge.textContent = "Réparé tout seul";
    count.textContent = "";
    main.textContent = "Le problème est réglé. Tu peux continuer.";
    repaired.classList.remove("d-none");
    repaired.textContent =
      "Réparé tout seul : " + rapport.repaired.map(item => item.message).join(" ");
    return;
  }

  if (!problemes.length) {
    if (ficheNote) {
      // Fiche regeneree : l'information reste visible meme sans probleme.
      zone.classList.remove("d-none");
      zone.classList.add("simple-repair--ok");
      if (alerte) alerte.classList.add("d-none");
      badge.className = "simple-repair-badge simple-repair-badge--ok";
      badge.textContent = "Tout va bien.";
      count.textContent = "";
      main.textContent = "";
      return;
    }
    zone.classList.add("d-none");
    if (alerte && alerte.children.length) alerte.classList.remove("d-none");
    return;
  }

  zone.classList.remove("d-none");
  if (alerte) alerte.classList.add("d-none");
  const principal = rapport.main || problemes[0];
  const bloques = problemes.filter(p => p.severity === "blocked").length;
  const attentions = problemes.filter(p => p.severity === "attention").length;
  if (!bloques && !attentions) zone.classList.add("simple-repair--info");
  // Une simple information garde l'encart vert : rien n'est casse.
  badge.className =
    "simple-repair-badge simple-repair-badge--" +
    (bloques ? "blocked" : attentions ? "attention" : "ok");
  badge.textContent = simpleRepairBadgeText(problemes);
  count.textContent =
    problemes.length > 1 ? `+ ${problemes.length - 1} autre${problemes.length > 2 ? "s" : ""}` : "";

  const titre = document.createElement("h3");
  titre.className = "simple-repair-title";
  titre.textContent = principal.title || "Un problème est signalé.";
  main.appendChild(titre);

  const cause = document.createElement("p");
  cause.className = "simple-repair-cause";
  cause.textContent = principal.cause || "";
  main.appendChild(cause);

  if (principal.consequence) {
    const consequence = document.createElement("p");
    consequence.className = "simple-repair-consequence";
    consequence.textContent = principal.consequence;
    main.appendChild(consequence);
  }

  if (principal.action) {
    const action = document.createElement("p");
    action.className = "simple-repair-action";
    action.textContent = principal.action;
    main.appendChild(action);
  }

  (principal.details || []).forEach(texte => {
    const detail = document.createElement("div");
    detail.className = "simple-repair-detail";
    detail.textContent = texte;
    main.appendChild(detail);
  });

  if (principal.command) {
    const commande = document.createElement("pre");
    commande.className = "simple-repair-command";
    commande.textContent = principal.command;
    main.appendChild(commande);
  }

  if (principal.confirm) {
    if (principal.confirm !== principal.action) {
      const note = document.createElement("p");
      note.className = "simple-repair-confirm";
      note.textContent = principal.confirm;
      main.appendChild(note);
    }
    const libelles = {
      "update-suite": "Mettre à jour la suite",
      "change-port": "Choisir un port libre",
      "restart-router": "Relancer le routeur",
      "renew-cert": "Renouveler le certificat",
      "resync-time": "Resynchroniser l'heure",
      "run-backup": "Lancer une sauvegarde",
    };
    const libelle = libelles[principal.repair] || "Redémarrer les applications";
    actions.appendChild(
      simpleRepairButton(libelle, () => confirmerReparation(principal), true)
    );
    actions.appendChild(
      simpleRepairButton("Pas maintenant", () => setInterfaceMode(true, true), false)
    );
  } else if (principal.exhausted && principal.command) {
    actions.appendChild(
      simpleRepairButton("J'ai lancé la ligne, revérifier", () => relancerVerificationDocker(), true)
    );
    actions.appendChild(
      simpleRepairButton("Voir le mode avancé", () => setInterfaceMode(true, true), false)
    );
  } else if (principal.exhausted) {
    // La réparation a déjà été tentée : on ne la rejoue pas en boucle. Un
    // simple « Revérifier » relit l'état après une correction faite à la main.
    actions.appendChild(
      simpleRepairButton("Revérifier", () => relancerVerificationDocker(), true)
    );
    actions.appendChild(
      simpleRepairButton("Voir le mode avancé", () => setInterfaceMode(true, true), false)
    );
  } else if (principal.repair === "update-suite") {
    // La suite tourne deja : on ne propose ni arret ni changement de port,
    // seulement la mise a jour. Le bouton amene au bouton d'installation.
    actions.appendChild(
      simpleRepairButton("Mettre à jour la suite", () => {
        const cible = document.getElementById("simpleInstallUpdate");
        if (cible && cible.scrollIntoView)
          cible.scrollIntoView({ block: "center" });
        if (cible && cible.focus) cible.focus();
      }, true)
    );
    actions.appendChild(
      simpleRepairButton("Voir le mode avancé", () => setInterfaceMode(true, true), false)
    );
  } else if (!principal.auto) {
    actions.appendChild(
      simpleRepairButton("Voir le mode avancé", () => setInterfaceMode(true, true), false)
    );
  }

  const autres =
    Array.isArray(rapport.others) && rapport.others.length
      ? rapport.others
      : problemes.slice(1);
  if (autres.length) {
    others.classList.remove("d-none");
    autres.forEach(probleme => {
      const ligne = document.createElement("div");
      ligne.className =
        "simple-repair-other simple-repair-other--" + (probleme.severity || "attention");
      ligne.textContent = probleme.title || "Autre problème";
      others.appendChild(ligne);
    });
  }

  if (rapport.repaired && rapport.repaired.length) {
    repaired.classList.remove("d-none");
    repaired.textContent =
      "Réparé tout seul : " + rapport.repaired.map(item => item.message).join(" ");
  }
}

/* ─── Alertes de sauvegarde du mode simple ─── */

function simpleNotifyChannel() {
  // « Aucune alerte » gagne : un navigateur decoche les autres radios, mais
  // un DOM simule peut les laisser cochees. Le choix explicite reste prioritaire.
  if (document.getElementById("simpleNotifyNone").checked) return "none";
  if (document.getElementById("simpleNotifyDiscord").checked) return "discord";
  if (document.getElementById("simpleNotifyEmailChoice").checked) return "email";
  return "none";
}

function simpleNotifySelection() {
  if (!simpleNotifyState.loaded) return null;
  const actif = document.getElementById("simpleNotifyEnabled").checked;
  const canal = simpleNotifyChannel();
  if (!actif || canal === "none") return null;
  const webhook = document.getElementById("simpleNotifyWebhook");
  return {
    FABSUITE_NOTIFY_FORMAT: canal === "discord" ? "discord" : "generic",
    FABSUITE_NOTIFY_MENTION: "none",
    FABSUITE_NOTIFY_PREFIX: (document.getElementById("simpleNotifyPrefix").value || "").trim(),
    FABSUITE_NOTIFY_SUFFIX: (document.getElementById("simpleNotifySuffix").value || "").trim(),
    FABSUITE_NOTIFY_WEBHOOK_URL:
      canal === "discord" && webhook ? (webhook.value || "").trim() : "",
  };
}

function simpleNotifyApplyVisibility() {
  const canal = simpleNotifyChannel();
  const champs = document.getElementById("simpleNotifyFields");
  const discord = document.getElementById("simpleNotifyDiscordFields");
  const email = document.getElementById("simpleNotifyEmailFields");
  // Les trois choix restent visibles meme decoches : l'utilisateur voit ce
  // qu'il pourra choisir, et rien ne part tant qu'il n'enregistre pas.
  if (champs) champs.classList.remove("d-none");
  if (discord) discord.classList.toggle("d-none", canal !== "discord");
  if (email) email.classList.toggle("d-none", canal !== "email");
  const actif = document.getElementById("simpleNotifyEnabled").checked && canal !== "none";
  const apercu = document.getElementById("simpleNotifyPreviewBtn");
  const test = document.getElementById("simpleNotifyTest");
  if (apercu) apercu.disabled = !actif;
  if (test) test.disabled = !actif;
}

function simpleNotifyResult(texte, classe) {
  const zone = document.getElementById("simpleNotifyTestResult");
  if (!zone) return;
  zone.className = "simple-backup-result" + (classe ? " " + classe : "");
  zone.textContent = texte;
}

function simpleBackupResult(texte, classe) {
  const zone = document.getElementById("simpleBackupSaveResult");
  if (!zone) return;
  zone.className = "simple-backup-result" + (classe ? " " + classe : "");
  zone.textContent = texte;
}

function simpleNotifyReason(reponse) {
  const detail = String((reponse && reponse.detail) || "").trim();
  const code = String((reponse && reponse.http_code) || "").trim();
  const bas = detail.toLowerCase();
  if (/aucune cible/i.test(detail)) {
    return "Aucune adresse n'est enregistrée. Choisis Discord ou e-mail, puis enregistre avant l'essai.";
  }
  if (/url de webhook invalide/i.test(detail)) {
    return "L'adresse du webhook est refusée. Vérifie qu'elle commence par https:// et qu'elle est complète.";
  }
  if (/resolve|name or service|dns|inconnu|introuvable/i.test(bas)) {
    return "Le serveur n'a pas trouvé l'adresse. Vérifie Internet ou le filtrage du lycée.";
  }
  if (/timeout|timed out|délai/i.test(bas)) {
    return "Le service n'a pas répondu à temps. Le réseau du lycée bloque peut-être l'envoi.";
  }
  if (code === "401" || code === "403" || code === "404") {
    return `Le service a refusé le message (HTTP ${code}). Vérifie que le webhook est encore valide.`;
  }
  if (detail) return detail;
  return "L'essai a échoué sans raison lisible. Vérifie l'adresse et le réseau, puis réessaie.";
}

async function refreshSimpleBackupAlerts() {
  const section = document.getElementById("simpleBackupAlerts");
  if (!section) return;
  const actif = Boolean(sshConnected) && currentMode !== "local";
  const boutonTest = document.getElementById("simpleNotifyTest");
  const boutonApercu = document.getElementById("simpleNotifyPreviewBtn");
  const boutonSave = document.getElementById("simpleBackupSave");
  if (!actif) {
    simpleNotifyState = { loaded: false, notify: null };
    if (boutonTest) boutonTest.disabled = true;
    if (boutonApercu) boutonApercu.disabled = true;
    if (boutonSave) boutonSave.disabled = true;
    simpleNotifyResult("Connecte-toi au serveur pour régler les alertes.", "text-muted");
    return;
  }
  let reponse;
  try {
    reponse = await eel.simple_backup_settings()();
  } catch (e) {
    reponse = { error: String(e) };
  }
  if (!reponse || reponse.error) {
    simpleNotifyState = { loaded: false, notify: null };
    if (boutonTest) boutonTest.disabled = false;
    if (boutonApercu) boutonApercu.disabled = false;
    if (boutonSave) boutonSave.disabled = false;
    simpleNotifyResult(
      "Configuration non lue : " + ((reponse && reponse.error) || "réponse vide") +
        " L'essai utilise la configuration du serveur.",
      "text-danger"
    );
    return;
  }
  const notify = reponse.notify || {};
  simpleNotifyState = { loaded: !notify.error, notify };
  if (!notify.error) {
    // Seule une lecture reussie change la case. Un echec laisse la case et
    // les champs tels quels : « non lue » ne veut pas dire « decochee ».
    const webhook = Boolean(notify.webhook);
    const email = Boolean(notify.email);
    const canal = webhook ? "discord" : email ? "email" : "none";
    document.getElementById("simpleNotifyEnabled").checked = canal !== "none";
    document.getElementById("simpleNotifyDiscord").checked = canal === "discord";
    document.getElementById("simpleNotifyEmailChoice").checked = canal === "email";
    document.getElementById("simpleNotifyNone").checked = canal === "none";
    document.getElementById("simpleNotifyPrefix").value = notify.prefix || "";
    document.getElementById("simpleNotifySuffix").value = notify.suffix || "";
    const champWebhook = document.getElementById("simpleNotifyWebhook");
    if (champWebhook) {
      champWebhook.placeholder = webhook
        ? "Webhook déjà enregistré — laisser vide pour le garder"
        : "https://discord.com/api/webhooks/...";
    }
    const champEmail = document.getElementById("simpleNotifyEmail");
    if (champEmail && email) {
      champEmail.placeholder = "Adresse déjà enregistrée — laisser vide pour la garder";
    }
  }
  const heureBackup = timeFromCalendar(
    (reponse.backup_timer || {}).calendar,
    TIMER_DEFAULT_TIME.backup
  );
  const heureVerify = timeFromCalendar(
    (reponse.verify_timer || {}).calendar,
    TIMER_DEFAULT_TIME.verify
  );
  document.getElementById("simpleBackupTime").value = heureBackup;
  document.getElementById("simpleVerifyTime").value = heureVerify;
  if (boutonSave) boutonSave.disabled = false;
  // L'apercu et l'essai restent inactifs tant qu'aucune alerte n'est choisie.
  simpleNotifyApplyVisibility();
  if (notify.error) {
    simpleNotifyResult(
      "Configuration des alertes non lue : " + notify.error,
      "text-danger"
    );
  } else {
    const enregistre = notifySavedState(notify);
    simpleNotifyResult(enregistre.text, enregistre.ok ? "text-success" : "text-muted");
  }
}

// Une seule phrase pour dire ce que le serveur a enregistre. Elle ne contient
// jamais l'adresse du webhook : le mode simple et la fenetre avancee lisent
// exactement le meme texte.
function notifySavedState(notify) {
  const etat = notify || {};
  if (etat.webhook) {
    const format = NOTIFY_FORMAT_LABELS[etat.format] || "JSON générique";
    return {
      ok: true,
      text:
        format === "Discord" || format === "Slack"
          ? `✓ Webhook ${format} enregistré sur le serveur.`
          : "✓ Webhook enregistré sur le serveur (format JSON générique).",
    };
  }
  if (etat.email) {
    return { ok: true, text: "✓ Adresse e-mail enregistrée sur le serveur." };
  }
  return { ok: false, text: "Aucune alerte enregistrée sur le serveur." };
}

async function simpleNotifyPreview() {
  const bloc = document.getElementById("simpleNotifyPreview");
  if (!bloc) return;
  bloc.classList.remove("d-none");
  bloc.textContent = "Lecture de l'aperçu...";
  let reponse;
  try {
    reponse = await eel.notify_preview(simpleNotifySelection())();
  } catch (e) {
    bloc.textContent = "Aperçu impossible : " + e;
    return;
  }
  if (!reponse || reponse.error) {
    bloc.textContent =
      (reponse && reponse.error) || "Aperçu impossible : aucune configuration enregistrée.";
    return;
  }
  const entete = reponse.unsaved
    ? "Aperçu de la sélection en cours — pas encore enregistrée"
    : "Aperçu du message qui partirait";
  bloc.textContent = `${entete}\n\n${reponse.text || "(message vide)"}`;
}

async function simpleNotifyTest() {
  const actif = document.getElementById("simpleNotifyEnabled").checked;
  const canal = simpleNotifyChannel();
  if (!actif || canal === "none") {
    simpleNotifyResult(
      "Aucune alerte choisie : rien n'a été envoyé. Coche la case et choisis Discord ou e-mail.",
      "text-muted"
    );
    return;
  }
  const bouton = document.getElementById("simpleNotifyTest");
  if (bouton) bouton.disabled = true;
  simpleNotifyResult("Envoi du message d'essai...", "text-muted");
  let reponse;
  try {
    reponse = await eel.notify_test(simpleNotifySelection())();
  } catch (e) {
    simpleNotifyResult("Essai impossible : " + e, "text-danger");
    if (bouton) bouton.disabled = false;
    return;
  }
  if (bouton) bouton.disabled = false;
  if (reponse && reponse.ok) {
    simpleNotifyResult(
      "Message d'essai envoyé" +
        (reponse.http_code ? ` (HTTP ${reponse.http_code})` : "") +
        (reponse.detail ? ` — ${reponse.detail}` : "") +
        ".",
      "text-success"
    );
    return;
  }
  simpleNotifyResult("Message d'essai refusé : " + simpleNotifyReason(reponse), "text-danger");
}

async function simpleSaveBackupSettings() {
  const heureBackup = (document.getElementById("simpleBackupTime").value || "").trim();
  const heureVerify = (document.getElementById("simpleVerifyTime").value || "").trim();
  if (!validTimerTime(heureBackup)) {
    simpleBackupResult(
      "Heure de sauvegarde invalide : écris HH:MM entre 00:00 et 23:59. Rien n'a été modifié.",
      "text-danger"
    );
    return;
  }
  if (!validTimerTime(heureVerify)) {
    simpleBackupResult(
      "Heure de contrôle invalide : écris HH:MM entre 00:00 et 23:59. Rien n'a été modifié.",
      "text-danger"
    );
    return;
  }
  const bouton = document.getElementById("simpleBackupSave");
  if (bouton) bouton.disabled = true;
  simpleBackupResult("Enregistrement en cours...", "text-muted");
  const payload = {
    enabled: document.getElementById("simpleNotifyEnabled").checked,
    channel: simpleNotifyChannel(),
    webhook: (document.getElementById("simpleNotifyWebhook").value || "").trim(),
    email: (document.getElementById("simpleNotifyEmail").value || "").trim(),
    prefix: (document.getElementById("simpleNotifyPrefix").value || "").trim(),
    suffix: (document.getElementById("simpleNotifySuffix").value || "").trim(),
    backup_time: heureBackup,
    verify_time: heureVerify,
  };
  let reponse;
  try {
    reponse = await eel.simple_save_backup_settings(payload)();
  } catch (e) {
    reponse = { error: String(e) };
  }
  if (bouton) bouton.disabled = false;
  const sansAlerte = !payload.enabled || payload.channel === "none";
  if (reponse && reponse.error && reponse.saved) {
    // L'alerte est enregistree, seule une heure a echoue : le dire clairement,
    // sinon l'operateur croit que le webhook a ete perdu.
    const libelle = reponse.timer_service === "verify" ? "contrôle" : "sauvegarde";
    simpleBackupResult(
      (sansAlerte
        ? "Enregistré : aucune alerte ne sera envoyée. "
        : "Enregistré : les alertes sont gardées sur le serveur. ") +
        `Seule l'heure de ${libelle} n'a pas pu être réglée : ${reponse.error}`,
      "text-warning"
    );
    await refreshSimpleBackupAlerts();
    refreshSimpleRepairs(false);
    return;
  }
  if (!reponse || reponse.error) {
    simpleBackupResult(
      "Enregistrement impossible : " + ((reponse && reponse.error) || "réponse vide"),
      "text-danger"
    );
    return;
  }
  simpleBackupResult(
    sansAlerte
      ? "Enregistré. Aucune alerte ne sera envoyée."
      : "Enregistré. Les alertes et les deux heures sont à jour.",
    "text-success"
  );
  await refreshSimpleBackupAlerts();
  refreshSimpleRepairs(false);
}

function simpleNotifyInit() {
  const caseAlerte = document.getElementById("simpleNotifyEnabled");
  const none = document.getElementById("simpleNotifyNone");
  const discord = document.getElementById("simpleNotifyDiscord");
  if (!caseAlerte || !none || !discord) return;
  caseAlerte.addEventListener("change", () => {
    if (!caseAlerte.checked) {
      none.checked = true;
    } else if (simpleNotifyChannel() === "none") {
      discord.checked = true;
    }
    simpleNotifyApplyVisibility();
  });
  ["simpleNotifyDiscord", "simpleNotifyEmailChoice", "simpleNotifyNone"].forEach(id => {
    const radio = document.getElementById(id);
    if (!radio) return;
    radio.addEventListener("change", () => {
      if (id === "simpleNotifyNone") caseAlerte.checked = false;
      else caseAlerte.checked = true;
      simpleNotifyApplyVisibility();
    });
  });
  const apercu = document.getElementById("simpleNotifyPreviewBtn");
  if (apercu) apercu.addEventListener("click", simpleNotifyPreview);
  const test = document.getElementById("simpleNotifyTest");
  if (test) test.addEventListener("click", simpleNotifyTest);
  const save = document.getElementById("simpleBackupSave");
  if (save) save.addEventListener("click", simpleSaveBackupSettings);
  simpleNotifyApplyVisibility();
}

async function refreshSimpleRepairs(refreshAlerts = true) {
  const zone = document.getElementById("simpleRepair");
  if (!zone) return;
  if (
    !sshConnected ||
    currentMode === "local" ||
    !document.body.classList.contains("mode-simple")
  ) {
    zone.classList.add("d-none");
    lastRepairReport = null;
    return;
  }
  const request = ++repairRequest;
  renderSimpleRepair({ loading: true });
  let rapport;
  try {
    rapport = await eel.simple_repair_scan()();
  } catch (e) {
    rapport = { error: "La vérification n'a pas pu être faite : " + e };
  }
  if (request !== repairRequest) return;
  // Les alertes suivent le scan meme si celui-ci ne rend pas de rapport
  // (ancien cache ou reponse vide) : un seul appel par bascule.
  if (refreshAlerts) refreshSimpleBackupAlerts();
  // Une reponse vide (ancien cache, test sans backend) ne doit pas effacer
  // l'ancien bandeau : seul un vrai rapport prend la main.
  if (
    !rapport ||
    (!rapport.problems && !rapport.error && !rapport.repaired && !rapport.fiche_note)
  ) {
    return;
  }
  lastRepairReport = rapport;
  renderSimpleRepair(rapport);
  renderSimpleStatus(analyseSimple(lastHealthReport));
  if (
    Array.isArray(rapport.repaired) &&
    rapport.repaired.some(item => item.kind === "port")
  ) {
    refreshSimpleSetup();
  }
}

async function relancerVerificationDocker() {
  if (repairBusy) return;
  repairBusy = true;
  renderSimpleRepair({ loading: true });
  let rapport;
  try {
    rapport = await eel.simple_repair_scan(true)();
  } catch (e) {
    rapport = { error: "La vérification n'a pas pu être faite : " + e };
  }
  repairBusy = false;
  lastRepairReport = rapport;
  renderSimpleRepair(rapport);
  renderSimpleStatus(analyseSimple(lastHealthReport));
}

async function confirmerReparation(probleme) {
  if (repairBusy) return;
  repairBusy = true;
  const actions = document.getElementById("simpleRepairActions");
  const action =
    probleme.repair === "restart-app"
      ? "restart-apps"
      : probleme.repair || "restart-apps";
  const progress = {
    "change-port": "Changement de port en cours…",
    "restart-router": "Relance du routeur en cours…",
    "renew-cert": "Renouvellement du certificat en cours…",
    "resync-time": "Resynchronisation de l'heure en cours…",
  };
  if (actions) {
    actions.textContent =
      progress[action] || "Redémarrage en cours… Cela peut prendre une minute.";
  }
  let rapport;
  try {
    rapport = await eel.simple_repair_action(
      action,
      probleme.app || "",
      probleme.id || ""
    )();
  } catch (e) {
    rapport = { error: "La réparation n'a pas pu être faite : " + e };
  }
  repairBusy = false;
  lastRepairReport = rapport;
  renderSimpleRepair(rapport);
  if (
    rapport &&
    Array.isArray(rapport.repaired) &&
    rapport.repaired.some(item => item.kind === "port")
  ) {
    refreshSimpleSetup();
  }
}

function simple_repair_progress(texte) {
  const badge = document.getElementById("simpleRepairBadge");
  const count = document.getElementById("simpleRepairCount");
  const main = document.getElementById("simpleRepairMain");
  if (badge) {
    badge.className = "simple-repair-badge";
    badge.textContent = "Réparation en cours…";
  }
  if (count) count.textContent = "";
  if (main) main.textContent = texte || "Je répare tout seul ce qui peut l'être.";
}

eel.expose(simple_repair_progress);

function renderSimpleActions() {
  const sauvegarde = document.getElementById("simpleBackup");
  if (sauvegarde) {
    sauvegarde.title = "Crée un snapshot daté des bases et des fichiers, vérifié avant validation.";
  }
}

function renderSimpleJournal() {
  const zone = document.getElementById("simpleJournalLines");
  if (!zone) return;
  zone.innerHTML = "";
  if (!logLines.length) {
    const vide = document.createElement("span");
    vide.className = "simple-journal-empty";
    vide.textContent = "Aucune ligne pour l'instant.";
    zone.appendChild(vide);
  } else {
    logLines.slice(-SIMPLE_JOURNAL_PREVIEW).forEach(entree => {
      zone.appendChild(simpleLogEntry(entree));
    });
  }

  const plein = document.getElementById("simpleJournalFull");
  if (plein) {
    plein.innerHTML = "";
    if (!logLines.length) {
      plein.textContent = "Aucune ligne.";
    } else {
      logLines.forEach(entree => plein.appendChild(simpleLogEntry(entree)));
    }
    plein.classList.toggle("d-none", !simpleJournalOpen);
  }

  const bascule = document.getElementById("simpleJournalToggle");
  if (bascule) {
    bascule.textContent = simpleJournalOpen ? "réduire" : "tout afficher";
    bascule.setAttribute("aria-expanded", String(simpleJournalOpen));
  }
}

function toggleSimpleJournal() {
  simpleJournalOpen = !simpleJournalOpen;
  renderSimpleJournal();
}

function renderSimpleMode(rapport) {
  renderSimpleChannel();
  renderSimpleVersions();
  renderSimpleConnection();
  renderSimpleActions();
  const analyse = analyseSimple(rapport);
  renderSimpleStatus(analyse);
  renderSimpleAlert(analyse);
  renderSimpleJournal();
}

// Reutilise le bouton de l'interface avancee quand il existe : confirmation,
// aide et action restent definies a un seul endroit.
function simpleAdvancedButton(action) {
  const boutons = document.querySelectorAll(`[data-action="${action}"]`);
  return boutons.length ? boutons[0] : null;
}

function runSimpleAction(action, bouton) {
  const cible = simpleAdvancedButton(action) || bouton;
  // Le clic simple garde la main sur l'indicateur, meme quand l'action part
  // du bouton de l'interface avancee.
  if (boutonActionEnCours && boutonActionEnCours !== (bouton || cible)) {
    indicateurSurBouton(boutonActionEnCours, false);
  }
  boutonActionEnCours = bouton || cible;
  dispatchAction(action, cible).catch(e => {
    indicateurSurBouton(boutonActionEnCours, false);
    boutonActionEnCours = null;
    show_alert("Erreur", "Action interrompue: " + e);
  });
}

function runSimpleBackup() {
  runSimpleAction("action_backup", document.getElementById("simpleBackup"));
}

/* ─── Mise en route : exposition, connexion, un seul bouton ─── */

// Les trois modes reels du serveur. Les phrases disent ce que chacun change,
// sans jargon : le detail reste dans « En savoir plus ».
const SIMPLE_EXPOSITION_IDS = {
  "local-only": "simpleExpoLocalOnly",
  local: "simpleExpoLocal",
  "https-local": "simpleExpoHttpsLocal",
  domaine: "simpleExpoDomaine",
};

let simplePlan = null;
let simplePlanLoaded = false;
let simpleChoixTouche = false;
let simpleRunning = false;
let simpleProgressSeen = [];
let simpleCanalChoisi = "";

function simpleNomCanal(canal) {
  return canal === "beta" ? "BÊTA" : "STABLE";
}

function simpleLibelleCanal(canal) {
  return canal === "beta" ? "la bêta" : "la stable";
}

function simpleChoixCanal() {
  const beta = document.getElementById("simpleCanalBeta");
  const stable = document.getElementById("simpleCanalStable");
  if (beta && beta.checked) return "beta";
  if (stable && stable.checked) return "stable";
  if (simpleCanalChoisi) return simpleCanalChoisi;
  if (simplePlan && simplePlan.ok && simplePlan.canal) return simplePlan.canal;
  return simpleChannels && simpleChannels.active === "beta" ? "beta" : "stable";
}

function simpleSetCanal(canal) {
  const valeur = canal === "beta" ? "beta" : "stable";
  simpleCanalChoisi = valeur;
  const beta = document.getElementById("simpleCanalBeta");
  const stable = document.getElementById("simpleCanalStable");
  if (beta) beta.checked = valeur === "beta";
  if (stable) stable.checked = valeur === "stable";
}

function simpleChoixDomaine() {
  const entree = document.getElementById("simpleDomaine");
  return entree ? String(entree.value || "").trim() : "";
}

function simpleChoixExposition() {
  const trouve = Object.keys(SIMPLE_EXPOSITION_IDS).find(valeur => {
    const el = document.getElementById(SIMPLE_EXPOSITION_IDS[valeur]);
    return el && el.checked;
  });
  return trouve || "local";
}

function simpleChoixConnexion() {
  const local = document.getElementById("simpleAuthLocal");
  if (local && local.checked) return "local";
  const sso = document.getElementById("simpleSsoRadio");
  return sso && sso.checked ? "sso" : "local";
}

function simpleMarquerChoixTouche() {
  simpleChoixTouche = true;
}

function simpleSetChoix(exposition, connexion) {
  Object.keys(SIMPLE_EXPOSITION_IDS).forEach(valeur => {
    const el = document.getElementById(SIMPLE_EXPOSITION_IDS[valeur]);
    if (el) el.checked = valeur === exposition;
  });
  const local = document.getElementById("simpleAuthLocal");
  const sso = document.getElementById("simpleSsoRadio");
  if (local) local.checked = connexion !== "sso";
  if (sso) sso.checked = connexion === "sso";
}

function simpleChoixChanges(plan) {
  if (!plan || !plan.ok) return false;
  const domaineChange =
    simpleChoixExposition() === "domaine" &&
    simpleChoixDomaine() !== String(plan.domaine || "").trim();
  return (
    simpleChoixExposition() !== plan.exposition ||
    simpleChoixConnexion() !== plan.connexion ||
    domaineChange ||
    simpleChoixCanal() !== (plan.canal || "stable")
  );
}

function simpleConnexionPrete(plan) {
  return Boolean(
    plan &&
      plan.ok &&
      plan.keycloak_ready &&
      plan.apps_connected &&
      plan.first_account_ready !== false
  );
}

// Sur un serveur neuf, « Un compte pour tout le monde » est proposé même si
// l'ancien plan ne portait pas encore `connexion_suggeree`.
function simpleConnexionSuggeree(plan) {
  if (!plan || !plan.ok) return "sso";
  if (plan.connexion_suggeree) return plan.connexion_suggeree;
  return plan.installed === false ? "sso" : (plan.connexion || "local");
}

function renderSimpleReadiness() {
  const plan = simplePlan;
  const connecte = Boolean(sshConnected) && Boolean(plan && plan.ok);
  const sso = simpleChoixConnexion() === "sso";
  const lignes = [
    {
      rangee: "readyService",
      ico: "readyServiceIco",
      etat: "readyServiceState",
      pret: connecte && sso && Boolean(plan.keycloak_ready),
      ok: sso
        ? (plan && (plan.keycloak_etat === "pret" || plan.keycloak_ready)
            ? "prêt"
            : "à installer")
        : "non utilisé",
      non: sso ? "à installer" : "compte local",
    },
    {
      rangee: "readyApps",
      ico: "readyAppsIco",
      etat: "readyAppsState",
      pret: connecte && sso && Boolean(plan.apps_connected),
      ok: "branchées",
      non: "à relier",
    },
    {
      rangee: "readyAccount",
      ico: "readyAccountIco",
      etat: "readyAccountState",
      pret: connecte && sso && Boolean(plan.first_account_ready),
      ok: "prêt",
      non: "à créer",
    },
  ];
  lignes.forEach(ligne => {
    const pret = Boolean(ligne.pret);
    const ico = document.getElementById(ligne.ico);
    if (ico) ico.textContent = pret ? "\u2713" : "\u25CB";
    const etat = document.getElementById(ligne.etat);
    if (etat) etat.textContent = pret ? ligne.ok : ligne.non;
    const rangee = document.getElementById(ligne.rangee);
    if (rangee) {
      rangee.classList.toggle("simple-readiness-row--ok", pret);
      rangee.classList.toggle("simple-readiness-row--ko", !pret);
    }
  });
}

function renderSimpleDomaine(estBeta) {
  const bloc = document.getElementById("simpleDomaineBloc");
  if (!bloc) return;
  const visible = simpleChoixExposition() === "domaine";
  bloc.classList.toggle("d-none", !visible);
  const aideBeta = document.getElementById("simpleDomaineAideBeta");
  if (aideBeta) aideBeta.classList.toggle("d-none", !estBeta);
  const entree = document.getElementById("simpleDomaine");
  if (entree) {
    entree.placeholder = estBeta ? "beta.mawheart.fr" : "mawheart.fr";
  }
  const saisie = simpleChoixDomaine();
  const erreur = saisie ? domaineErreur(saisie) : "";
  const zoneErreur = document.getElementById("simpleDomaineErreur");
  if (zoneErreur) {
    zoneErreur.textContent = erreur || "";
    zoneErreur.classList.toggle("d-none", !erreur);
  }
  const apercu = document.getElementById("simpleDomaineApercu");
  if (apercu) {
    apercu.innerHTML = "";
    if (visible && saisie && !erreur) {
      domaineAdresses(domaineNormalise(saisie)).forEach(([nom, url]) => {
        const ligne = document.createElement("div");
        ligne.className = "simple-domain-line";
        ligne.textContent = `${nom} : ${url}`;
        apercu.appendChild(ligne);
      });
    }
  }
}

function renderSimpleSwitch(canal, estBeta, connecte) {
  const bloc = document.getElementById("simpleSwitch");
  if (!bloc) return;
  const plan = simplePlan;
  const actif = plan && plan.ok ? plan.active || "" : "";
  const montre = Boolean(
    connecte && plan && plan.ok && plan.installed && actif && actif !== canal
  );
  bloc.classList.toggle("d-none", !montre);
  if (!montre) return;
  const texte = document.getElementById("simpleSwitchText");
  if (texte) {
    texte.textContent = estBeta
      ? "La bêta est installée mais ce n'est pas elle qui tourne en ce moment. Tu peux basculer sur la bêta : la stable sera arrêtée et conservée."
      : "La bêta tourne en ce moment. Tu peux revenir à la stable : la bêta sera arrêtée et conservée.";
  }
  const bouton = document.getElementById("simpleSwitchButton");
  if (bouton) {
    bouton.textContent = estBeta ? "Basculer sur la bêta" : "Revenir à la stable";
    bouton.dataset.canal = canal;
  }
}

function renderSimpleSetup() {
  const bouton = document.getElementById("simpleInstallUpdate");
  const note = document.getElementById("simpleSetupNote");
  const hint = document.getElementById("simpleRunHint");
  const ssoTexte = document.getElementById("simpleSsoText");
  const plan = simplePlan;
  const canal = simpleChoixCanal();
  const estBeta = canal === "beta";
  const nomCanal = simpleNomCanal(canal);
  const libelleCanal = simpleLibelleCanal(canal);
  const connecte = Boolean(sshConnected) && Boolean(plan && plan.ok);
  const sso = simpleChoixConnexion() === "sso";
  const pret = simpleConnexionPrete(plan);
  renderSimpleCanalCards();
  renderSimpleDomaine(estBeta);
  renderSimpleSwitch(canal, estBeta, connecte);
  // Le certificat HTTPS local est réservé à la stable.
  const httpsLocal = document.getElementById("simpleExpoHttpsLocal");
  if (httpsLocal) {
    httpsLocal.disabled = estBeta;
    if (estBeta && httpsLocal.checked) {
      const domaine = document.getElementById("simpleExpoDomaine");
      if (domaine) domaine.checked = true;
    }
  }

  if (ssoTexte) {
    ssoTexte.textContent =
      "Une seule connexion pour les cinq applications. Le premier compte est créé automatiquement, et le compte admin local reste l'issue de secours.";
  }

  const nomBouton = estBeta ? "la bêta" : "la stable";
  let libelle = `\u2B07 Appliquer à ${nomBouton}`;
  let actif = false;
  let texteHint = "";
  const updateDispo = Boolean(plan && plan.ok && (plan.update_available || plan.remote_error));
  if (simpleRunning) {
    libelle = "Application en cours…";
  } else if (!connecte) {
    libelle = `\u2B07 Appliquer à ${nomBouton}`;
  } else if (!plan.installed) {
    libelle = estBeta ? "\u2B07 Installer la bêta" : "\u2B07 Installer la suite";
    actif = true;
    texteHint = "Les applications de " + nomBouton + " vont redémarrer, comptez une minute.";
  } else if (updateDispo) {
    libelle = estBeta ? "Mettre à jour la bêta" : "Mettre à jour la suite";
    actif = true;
    texteHint = "Les applications de " + nomBouton + " vont redémarrer, comptez une minute.";
  } else if (sso && !pret) {
    libelle = `Appliquer à ${nomBouton}`;
    actif = true;
    texteHint = "Les applications de " + nomBouton + " vont redémarrer, comptez une minute.";
  } else if (simpleChoixChanges(plan)) {
    libelle = `Appliquer à ${nomBouton}`;
    actif = true;
    texteHint = "Les applications de " + nomBouton + " vont redémarrer, comptez une minute.";
  } else if (sso) {
    libelle = "\u2713 Tout est prêt";
    texteHint = "La connexion et le premier compte sont prêts.";
  } else {
    libelle = "Tout est à jour";
  }
  if (plan && plan.ok && plan.bascule_incomplete) {
    texteHint = "Une bascule a été interrompue. Clique sur « Changer de version » pour la réparer.";
  }
  if (bouton) {
    bouton.textContent = libelle;
    bouton.disabled = !actif || simpleRunning;
  }
  if (hint) hint.textContent = texteHint;

  if (note) {
    let texte = "";
    let ko = false;
    if (!sshConnected) {
      texte = "Connecte-toi au serveur pour préparer la suite.";
    } else if (!plan || !plan.ok) {
      texte = "L'état du serveur n'a pas pu être lu. Réessaie dans un instant.";
      ko = true;
    } else if (!plan.installed) {
      texte = estBeta
        ? "La bêta n'est pas encore installée sur ce serveur."
        : "Rien n'est encore installé sur ce serveur.";
    } else if (plan.update_available) {
      texte = "Une version plus récente est disponible.";
    } else if (plan.remote_error) {
      texte = "La version distante n'a pas pu être vérifiée : tu peux quand même mettre à jour.";
      ko = true;
    } else {
      texte = estBeta ? "La bêta est à jour." : "La suite est à jour.";
    }
    if (plan && plan.ok && plan.state_mismatch && plan.state_mismatch_message) {
      texte += " " + plan.state_mismatch_message;
      ko = true;
    }
    if (plan && plan.ok && plan.env_error) {
      texte += " La configuration n'a pas pu être lue : vérifie l'interface avancée.";
      ko = true;
    }
    const avertissementsPlan =
      plan && plan.ok && Array.isArray(plan.avertissements)
        ? plan.avertissements
        : [];
    if (avertissementsPlan.length) {
      texte += " " + avertissementsPlan.join(" ");
    }
    const bloquantsPlan =
      plan && plan.ok && Array.isArray(plan.controles)
        ? plan.controles.filter(c => c.bloquant).map(c => c.message)
        : [];
    if (bloquantsPlan.length) {
      texte += " " + bloquantsPlan.join(" ");
      ko = true;
    }
    note.textContent = texte;
    note.className = "simple-setup-note" + (ko ? " simple-setup-note--ko" : "");
  }
  renderSimpleReadiness();
  renderSimpleHttpsLocal();
}

async function refreshSimpleSetup() {
  if (!sshConnected) {
    simplePlan = null;
    simplePlanLoaded = false;
    renderSimpleSetup();
    return;
  }
  // Sans choix explicite, le backend renvoie la version active : c'est elle
  // qui devient le choix par défaut dans les cartes.
  const canalDemande = simpleCanalChoisi;
  try {
    simplePlan = await eel.simple_plan(canalDemande)();
  } catch (e) {
    simplePlan = { error: String(e) };
  }
  if (simplePlan && simplePlan.ok) {
    if (!simpleCanalChoisi && simplePlan.canal) {
      simpleSetCanal(simplePlan.canal);
    }
    const canal = simplePlan.canal || simpleChoixCanal();
    if (simplePlan.channels) {
      const lire = nom => {
        const info = simplePlan.channels[nom] || {};
        const ancien = simpleChannels && simpleChannels[nom] ? simpleChannels[nom] : {};
        return {
          installed: Boolean(info.installed),
          active: Boolean(info.active),
          commit: info.commit || "",
          date: info.date || "",
          version: info.version || "",
          versions: info.versions || {},
          localSeulement: ancien.localSeulement || 0,
        };
      };
      simpleChannels = {
        active: simplePlan.active || simplePlan.actif || "stable",
        stable: lire("stable"),
        beta: lire("beta"),
      };
      renderSimpleVersions();
    }
    if (!simplePlanLoaded && !simpleChoixTouche) {
      let expo = simplePlan.exposition;
      let conn = simpleConnexionSuggeree(simplePlan);
      if (canal === "beta" && expo === "https-local") expo = "domaine";
      simpleSetChoix(expo, conn);
      const entree = document.getElementById("simpleDomaine");
      if (entree) {
        const enregistre = String(simplePlan.domaine || "").trim();
        entree.value = enregistre || (canal === "beta" ? "beta.mawheart.fr" : "");
      }
      simplePlanLoaded = true;
    }
  }
  renderSimpleSetup();
  renderSimpleAddresses();
  renderSimpleHttpsLocal();
  renderSimpleStatus(analyseSimple(lastHealthReport));
}

// Les cinq adresses, une ligne par application. Le bouton ouvre le vrai
// navigateur du poste via Eel : jamais une fenetre du centre de controle.
function renderSimpleAddresses() {
  const liste = document.getElementById("simpleAddressesList");
  const lead = document.getElementById("simpleAddressesLead");
  const copie = document.getElementById("simpleCopyAddresses");
  if (!liste) return;
  liste.innerHTML = "";
  const plan = simplePlan;
  const adresses = plan && plan.ok && Array.isArray(plan.addresses) ? plan.addresses : [];
  if (!adresses.length) {
    if (lead) {
      lead.textContent = sshConnected
        ? "Les adresses n'ont pas pu être lues. Réessaie dans un instant."
        : "Connecte-toi au serveur pour voir les adresses.";
    }
    if (copie) copie.disabled = true;
    return;
  }
  if (lead) {
    if (plan.exposition === "local-only") {
      lead.textContent =
        "Ces adresses ne répondent que sur le serveur. Les autres postes du réseau ne les joignent plus.";
    } else if (plan.exposition === "https-local") {
      lead.textContent =
        "Une ligne par application. Accepte le certificat une fois par poste.";
    } else {
      lead.textContent = "Une ligne par application. Le bouton ouvre le navigateur du poste.";
    }
  }
  if (copie) copie.disabled = false;
  adresses.forEach(app => {
    const ligne = document.createElement("li");
    ligne.className = "simple-address";
    const nom = document.createElement("span");
    nom.className = "simple-address-name";
    nom.textContent = app.nom;
    const url = document.createElement("span");
    url.className = "simple-address-url";
    url.textContent = app.url;
    const ouvrir = document.createElement("button");
    ouvrir.type = "button";
    ouvrir.className = "simple-address-open";
    ouvrir.textContent = "Ouvrir";
    ouvrir.addEventListener("click", () => ouvrirApplicationDepuisAdresse(app, ouvrir));
    ligne.append(nom, url, ouvrir);
    if (app.note) {
      const note = document.createElement("span");
      note.className = "simple-address-note";
      note.textContent = app.note;
      ligne.appendChild(note);
    }
    liste.appendChild(ligne);
  });
}

// Ouvre une application dans le navigateur du poste avec le même écran de
// chargement que le démarrage : les étapes déjà connues portent ✅, la
// dernière ligne dit « Ouverture de <app>… » aux couleurs de l'application.
function idApplicationDepuisNom(nom) {
  const cle = String(nom || "").trim().toLowerCase();
  const trouve = FABSUITE_APPS.find(
    app => app.id.toLowerCase() === cle || app.label.toLowerCase() === cle
  );
  return trouve ? trouve.id : "suite";
}

function ouvrirApplicationDepuisAdresse(app, bouton) {
  const donnees = app || {};
  const appId = idApplicationDepuisNom(donnees.id || donnees.nom);
  const identite = identiteChargement(appId);
  const nom = String(donnees.nom || identite.nom || "FabLab Suite");
  const sequence = afficherChargementLanceur(appId, {
    nomApp: nom,
    titre: "Ouverture de l'application",
    texte: "Le navigateur du poste va s'ouvrir. Aucune touche à presser.",
  });
  majEtapeChargement("connexion", sshConnected ? "ok" : "attente");
  if (verificationVersionEtat === "ok") {
    majEtapeChargement("version", "ok");
  } else if (verificationVersionEtat === "attention") {
    majEtapeChargement(
      "version",
      "attention",
      "Version non vérifiée. Le lanceur continue."
    );
  }
  majEtapeChargement(
    "suite",
    lastHealthReport && !lastHealthReport.error ? "ok" : "attente"
  );
  majEtapeChargement("ouverture", "en-cours");
  if (bouton) indicateurSurBouton(bouton, true);
  const finir = ok => {
    if (bouton) indicateurSurBouton(bouton, false);
    if (sequence !== sequenceChargement) return ok;
    majEtapeChargement(
      "ouverture",
      ok ? "ok" : "attention",
      ok ? "" : "Le navigateur n'a pas pu s'ouvrir."
    );
    if (typeof setTimeout === "function") {
      setTimeout(() => {
        if (sequence === sequenceChargement) masquerChargementLanceur();
      }, ok ? 500 : 1400);
    }
    return ok;
  };
  // L'appel part tout de suite : le clic reste synchrone pour les tests et
  // le navigateur du poste s'ouvre sans délai ajouté.
  let appel;
  try {
    appel = eel.simple_open_url(donnees.url)();
  } catch (e) {
    appel = Promise.reject(e);
  }
  return Promise.resolve(appel)
    .then(reponse => finir(!(reponse && reponse.ok === false)))
    .catch(() => finir(false));
}

// Etat du certificat local : empreinte, noms couverts et explication honnete
// de l'avertissement du navigateur. Aucune cle privee n'arrive ici.
function renderSimpleHttpsLocal() {
  const bloc = document.getElementById("simpleHttpsPanel");
  if (!bloc) return;
  const plan = simplePlan;
  const tls = (plan && plan.tls) || {};
  const choisi = simpleChoixExposition() === "https-local";
  const enregistre = Boolean(plan && plan.ok && plan.exposition === "https-local");
  if (!choisi && !enregistre) {
    bloc.classList.add("d-none");
    return;
  }
  bloc.classList.remove("d-none");

  const badge = document.getElementById("simpleHttpsBadge");
  const lead = document.getElementById("simpleHttpsLead");
  const empreinte = document.getElementById("simpleHttpsFingerprint");
  const noms = document.getElementById("simpleHttpsNames");
  const fin = document.getElementById("simpleHttpsExpiry");
  const renouvellement = document.getElementById("simpleHttpsRenew");
  const retour = document.getElementById("simpleHttpsToHttp");
  if (retour) retour.classList.toggle("d-none", !enregistre);

  if (!enregistre) {
    if (badge) {
      badge.textContent = "À préparer";
      badge.className = "simple-https-badge simple-https-badge--wait";
    }
    if (lead) {
      lead.textContent =
        "Le certificat sera fabriqué quand vous cliquerez sur Appliquer les choix. " +
        "Il vaudra pour localhost, l'adresse IP et le nom de ce serveur. " +
        "Les adresses ci-dessus restent en HTTP jusqu'à cette application.";
    }
    if (empreinte) empreinte.textContent = "Disponible après l'installation";
    if (noms) noms.textContent = "localhost, adresse IP et nom du serveur";
    if (fin) fin.textContent = "Disponible après l'installation";
    if (renouvellement) {
      renouvellement.textContent =
        "Le renouvellement sera automatique : le serveur vérifiera le certificat chaque jour.";
    }
    return;
  }

  if (tls.configured) {
    if (badge) {
      badge.textContent = tls.renew_now ? "À renouveler" : "Actif";
      badge.className =
        "simple-https-badge " +
        (tls.renew_now ? "simple-https-badge--wait" : "simple-https-badge--ok");
    }
    if (lead) {
      lead.textContent =
        tls.mode === "custom"
          ? "Votre établissement a fourni ce certificat. Il est installé et Caddy l'utilise."
          : "Le certificat est fabriqué par ce serveur. Il n'est pas reconnu d'avance par les navigateurs : l'avertissement est normal.";
    }
    if (empreinte) {
      empreinte.textContent = tls.fingerprint || "Non disponible";
    }
    if (noms) {
      noms.textContent = Array.isArray(tls.names) && tls.names.length
        ? tls.names.join(", ")
        : "localhost, adresse IP et nom du serveur";
    }
    if (fin) {
      fin.textContent = tls.end_date
        ? `${tls.end_date} (${tls.days_left} jour${tls.days_left > 1 ? "s" : ""} restant${tls.days_left > 1 ? "s" : ""})`
        : "Non disponible";
    }
    if (renouvellement) {
      if (tls.mode === "custom") {
        renouvellement.textContent =
          "Le renouvellement de ce certificat reste à la charge de l'établissement.";
      } else if (tls.timer) {
        renouvellement.textContent =
          "Renouvellement automatique activé : le serveur vérifie le certificat chaque jour et le renouvelle avant la fin, sans redémarrer les applications.";
      } else {
        renouvellement.textContent =
          "Le renouvellement automatique n'est pas encore armé. Ajoute le mot de passe administrateur dans les options avancées, puis applique de nouveau le choix HTTPS.";
      }
    }
  } else {
    if (badge) {
      badge.textContent = "Non installé";
      badge.className = "simple-https-badge simple-https-badge--ko";
    }
    if (lead) {
      lead.textContent =
        tls.error ||
        "Le certificat n'est pas encore fabriqué. Cliquez sur Appliquer les choix pour le préparer.";
    }
    if (empreinte) empreinte.textContent = "Non disponible";
    if (fin) fin.textContent = "Non disponible";
  }
}

function revenirHttpLocal() {
  if (simpleRunning) return;
  const radio = document.getElementById("simpleExpoLocal");
  if (radio) radio.checked = true;
  renderSimpleSetup();
  renderSimpleHttpsLocal();
  runSimpleInstallUpdate();
}

function copierAdresses() {
  const plan = simplePlan;
  const adresses = plan && plan.ok && Array.isArray(plan.addresses) ? plan.addresses : [];
  if (!adresses.length) return;
  const texte = adresses.map(app => `${app.nom} : ${app.url}`).join("\n");
  const bouton = document.getElementById("simpleCopyAddresses");
  const confirmer = () => {
    if (!bouton) return;
    bouton.textContent = "Copié";
    setTimeout(() => {
      bouton.textContent = "Copier la liste";
    }, 1600);
  };
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(texte).then(confirmer).catch(() => {});
  }
}

function afficherSimpleProgress(donnees) {
  const bloc = document.getElementById("simpleProgress");
  if (!bloc) return;
  bloc.classList.remove("d-none");
  const pct = Math.max(0, Math.min(100, Number(donnees.pourcentage) || 0));
  const texte = document.getElementById("simpleProgressText");
  if (texte) texte.textContent = donnees.texte || "Préparation…";
  const pourcent = document.getElementById("simpleProgressPercent");
  if (pourcent) pourcent.textContent = `${pct} %`;
  const barre = document.getElementById("simpleProgressBar");
  if (barre) barre.style.width = `${pct}%`;

  const liste = document.getElementById("simpleProgressSteps");
  if (!liste) return;
  const etape = String(donnees.etape || "");
  if (etape && !simpleProgressSeen.includes(etape)) {
    simpleProgressSeen.push(etape);
    Array.from(liste.children || []).forEach(enfant => {
      if (enfant.className === "is-current") enfant.className = "is-done";
    });
    const item = document.createElement("li");
    item.className = "is-current";
    item.textContent = donnees.texte || etape;
    liste.appendChild(item);
  }
  if (pct >= 100) {
    Array.from(liste.children || []).forEach(enfant => {
      enfant.className = "is-done";
    });
  }
}

function afficherSimpleResultat(donnees) {
  const zone = document.getElementById("simpleResult");
  if (!zone) return;
  const resultat = donnees || {};
  const ok = Boolean(resultat.ok);
  zone.className = "simple-result" + (ok ? "" : " simple-result--ko");
  zone.innerHTML = "";
  const titre = document.createElement("strong");
  titre.className = "simple-result-title";
  titre.textContent = resultat.titre || (ok ? "C'est prêt" : "L'action n'a pas abouti");
  zone.appendChild(titre);
  const message = document.createElement("p");
  message.className = "simple-result-text";
  message.textContent = resultat.message || "";
  zone.appendChild(message);
  if (resultat.action) {
    const action = document.createElement("p");
    action.className = "simple-result-action";
    action.textContent = "À faire : " + resultat.action;
    zone.appendChild(action);
  }
  const compte = resultat.compte && typeof resultat.compte === "object" ? resultat.compte : null;
  if (ok && compte && compte.utilisateur) {
    const bloc = document.createElement("div");
    bloc.className = "simple-result-account";
    const ligne = document.createElement("p");
    ligne.className = "simple-result-account-user";
    ligne.textContent = "Identifiant : " + compte.utilisateur;
    bloc.appendChild(ligne);
    if (compte.mot_de_passe) {
      const alerte = document.createElement("p");
      alerte.className = "simple-result-account-warn";
      alerte.textContent = "Mot de passe du premier compte, affiché une seule fois : note-le maintenant.";
      const champ = document.createElement("textarea");
      champ.className = "simple-result-account-value";
      champ.readOnly = true;
      champ.rows = 2;
      champ.spellcheck = false;
      champ.value = String(compte.mot_de_passe);
      champ.textContent = String(compte.mot_de_passe);
      const copier = document.createElement("button");
      copier.type = "button";
      copier.className = "btn btn-outline-secondary btn-sm";
      copier.textContent = "Copier";
      copier.addEventListener("click", () => {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(String(compte.mot_de_passe)).then(() => {
            copier.textContent = "Copié";
            setTimeout(() => {
              copier.textContent = "Copier";
            }, 1600);
          }).catch(() => {});
        }
      });
      bloc.append(alerte, champ, copier);
    } else {
      const deja = document.createElement("p");
      deja.className = "simple-result-account-note";
      deja.textContent = "Le compte existant est conservé : utilise son mot de passe habituel.";
      bloc.appendChild(deja);
    }
    zone.appendChild(bloc);
  }
}

async function runSimpleInstallUpdate() {
  if (simpleRunning) return;
  const exposition = simpleChoixExposition();
  const connexion = simpleChoixConnexion();
  const canal = simpleChoixCanal();
  const estBeta = canal === "beta";
  const nomCanal = simpleNomCanal(canal);
  const domaine = exposition === "domaine" ? simpleChoixDomaine() : "";
  if (exposition === "domaine" && !domaine) {
    const zone = document.getElementById("simpleDomaineErreur");
    const entree = document.getElementById("simpleDomaine");
    if (zone) {
      zone.textContent = "Écris le nom de domaine public, par exemple mawheart.fr ou beta.mawheart.fr.";
      zone.classList.remove("d-none");
    }
    if (entree && entree.focus) entree.focus();
    return;
  }
  if (exposition === "domaine" && domaine && domaineErreur(domaine)) {
    renderSimpleDomaine(estBeta);
    return;
  }
  const plan = simplePlan;
  const vaRedemarrer =
    !plan ||
    !plan.ok ||
    !plan.installed ||
    plan.update_available ||
    simpleChoixChanges(plan) ||
    (connexion === "sso" && !simpleConnexionPrete(plan));
  if (vaRedemarrer) {
    const cible = estBeta ? "la bêta" : "la stable";
    const message = connexion === "sso"
      ? `Les réglages s'appliquent à ${cible} uniquement. Le service de connexion est préparé, puis les applications de ${cible} redémarrent (une minute).\n\nContinuer ?`
      : `Les réglages s'appliquent à ${cible} uniquement. Comptez une minute : personne ne pourra s'en servir pendant ce temps. L'autre version n'est pas modifiée.\n\nContinuer ?`;
    const ok = await confirmDialog("Les applications vont redémarrer", message);
    if (!ok) return;
  }

  simpleRunning = true;
  simpleProgressSeen = [];
  const liste = document.getElementById("simpleProgressSteps");
  if (liste) liste.innerHTML = "";
  const resultat = document.getElementById("simpleResult");
  if (resultat) resultat.classList.add("d-none");
  afficherSimpleProgress({ pourcentage: 0, texte: "Préparation…", etape: "depart" });
  renderSimpleSetup();

  try {
    const reponse = await eel.simple_install_update(exposition, connexion, canal, domaine)();
    if (reponse && reponse.ok === false) {
      simpleRunning = false;
      afficherSimpleResultat(reponse);
      renderSimpleSetup();
    }
  } catch (e) {
    simpleRunning = false;
    afficherSimpleResultat({
      ok: false,
      titre: "L'action n'a pas pu démarrer",
      message: "Le centre de contrôle n'a pas répondu.",
      action: "Ferme et rouvre le centre de contrôle, puis réessaie.",
    });
    renderSimpleSetup();
  }
}

function simpleSwitchApercuTexte(apercu, versBeta) {
  const donnees = apercu || {};
  const lignes = [];
  if (donnees.reparation_requise) {
    lignes.push("Une bascule interrompue sera d'abord annulée proprement, puis les contrôles seront refaits.");
    (donnees.messages || []).forEach(texte => {
      if (texte && !lignes.includes(texte)) lignes.push(texte);
    });
  } else {
    lignes.push("Ce qui change :");
    const versions = donnees.versions || [];
    if (versions.length) {
      versions.forEach(v => lignes.push(`- ${v.app} : ${v.source} → ${v.cible}`));
    } else {
      lignes.push("- versions non lues avant la bascule");
    }
    lignes.push("");
    lignes.push("Bases de données :");
    const bases = donnees.bases || [];
    if (bases.length) {
      bases.forEach(b => lignes.push(`- ${b.app} : ${b.message || b.etat || "état inconnu"}`));
    } else {
      lignes.push("- compatibilité non vérifiée");
    }
    const donneesRemplacees = donnees.donnees || [];
    const fusionProposee = Boolean(donnees.fusion_proposee);
    if (donneesRemplacees.length || fusionProposee) {
      lignes.push("");
      lignes.push("Écarts de données :");
      if (donneesRemplacees.length) {
        donneesRemplacees.forEach(texte => lignes.push(`- ${texte}`));
      }
      if (fusionProposee) {
        lignes.push("");
        lignes.push("Deux choix sont possibles :");
        lignes.push(
          "- Garder les données de la source comme aujourd'hui : la version cible reçoit les données de la source, sans ses lignes en plus."
        );
        lignes.push(
          "- Fusionner les deux données : la base la plus fournie est gardée et les lignes présentes seulement dans l'autre version sont ajoutées. Aucune ligne n'est supprimée ni modifiée."
        );
      }
    }
    const messages = donnees.messages || [];
    if (messages.length) {
      lignes.push("");
      lignes.push("Points à connaître :");
      messages.slice(0, 6).forEach(texte => lignes.push(`- ${texte}`));
    }
    const espaceDisque = String(donnees.espace_disque || "").trim();
    if (espaceDisque) {
      lignes.push("");
      lignes.push(espaceDisque);
    }
    lignes.push("");
    lignes.push(`Sauvegarde : ${donnees.sauvegarde || "les deux versions seront sauvegardées automatiquement avant tout changement."}`);
  }
  lignes.push("");
  lignes.push(
    versBeta
      ? "La stable va être sauvegardée puis arrêtée, ses données copiées vers la bêta, et la bêta démarrera. La stable est conservée : tu pourras revenir."
      : "La bêta va être sauvegardée puis arrêtée, ses données copiées vers la stable, et la stable démarrera. La bêta est conservée : tu pourras revenir."
  );
  lignes.push(versBeta ? "Basculer sur la bêta ?" : "Revenir à la stable ?");
  return lignes.join("\n");
}

async function runSimpleSwitch() {
  if (simpleRunning) return;
  const cible = simpleChoixCanal();
  const versBeta = cible === "beta";
  simpleRunning = true;
  renderSimpleSetup();
  let apercu = {};
  try {
    apercu = (await eel.simple_switch_preview(cible)()) || {};
  } catch (e) {
    simpleRunning = false;
    afficherSimpleResultat({
      ok: false,
      titre: "La bascule n'a pas pu être vérifiée",
      message: "Le centre de contrôle n'a pas répondu.",
      action: "Ferme et rouvre le centre de contrôle, puis réessaie.",
    });
    renderSimpleSetup();
    return;
  }
  if (apercu.ok === false) {
    simpleRunning = false;
    afficherSimpleResultat(apercu);
    renderSimpleSetup();
    return;
  }
  const message = simpleSwitchApercuTexte(apercu, versBeta);
  const titre = versBeta ? "Basculer sur la bêta" : "Revenir à la stable";
  let fusionner = false;
  if (apercu.fusion_proposee) {
    const choix = await choixFusionDialog(
      titre,
      message,
      "Garder les données de la source",
      "Fusionner les deux données"
    );
    if (!choix) {
      simpleRunning = false;
      renderSimpleSetup();
      return;
    }
    fusionner = choix === "fusion";
  } else {
    const ok = await confirmDialog(titre, message);
    if (!ok) {
      simpleRunning = false;
      renderSimpleSetup();
      return;
    }
  }
  simpleProgressSeen = [];
  const liste = document.getElementById("simpleProgressSteps");
  if (liste) liste.innerHTML = "";
  const resultat = document.getElementById("simpleResult");
  if (resultat) resultat.classList.add("d-none");
  afficherSimpleProgress({ pourcentage: 0, texte: "Préparation de la bascule…", etape: "depart" });
  renderSimpleSetup();
  try {
    const reponse = fusionner
      ? await eel.simple_switch(cible, true)()
      : await eel.simple_switch(cible)();
    if (reponse && reponse.ok === false) {
      simpleRunning = false;
      afficherSimpleResultat(reponse);
      renderSimpleSetup();
    }
  } catch (e) {
    simpleRunning = false;
    afficherSimpleResultat({
      ok: false,
      titre: "La bascule n'a pas pu démarrer",
      message: "Le centre de contrôle n'a pas répondu.",
      action: "Ferme et rouvre le centre de contrôle, puis réessaie.",
    });
    renderSimpleSetup();
  }
}

function ouvrirReglagesModeSimple(cible) {
  setInterfaceMode(false, true);
  setTimeout(() => {
    const bloc = document.getElementById(cible || "simpleSetup");
    if (bloc && bloc.scrollIntoView) bloc.scrollIntoView({ block: "start" });
  }, 50);
}

eel.expose(simple_progress);
function simple_progress(donnees) {
  afficherSimpleProgress(donnees || {});
}

eel.expose(simple_done);
function simple_done(donnees) {
  simpleRunning = false;
  afficherSimpleResultat(donnees || {});
  renderSimpleSetup();
  refreshSimpleSetup();
  if (typeof refreshHealthPanel === "function") refreshHealthPanel();
}

/* ─── Premier ecran : serveur existant ou guide pas a pas ─── */

// Une seule couche devant le mode simple. Chaque vue est un bloc du HTML ;
// aucune vue existante n'est reecrite. Le mot de passe ne quitte pas la page.
const FIRST_RUN_VIEWS = [
  "firstRunChoice",
  "firstRunConnect",
  "firstRunTutorial",
  "firstRunSuccess",
  "firstRunServer",
];
let firstRunTimer = null;
// Le premier ecran rouvert depuis l'interface avancee se referme sur
// l'interface avancee, pas sur le mode simple. Rien n'y est efface.
let premierEcranDepuisAvance = false;

function firstRunInfos(state) {
  const donnees = state || {};
  const cible = String(donnees.target || "").trim();
  const hoteCible = cible.includes("@") ? cible.split("@").pop().trim() : cible;
  const utilisateurCible = cible.includes("@") ? cible.split("@")[0].trim() : "";
  return {
    hote: String(donnees.host || "").trim() || hoteCible,
    utilisateur: String(donnees.user || "").trim() || utilisateurCible,
    port: String(donnees.port || "22").trim() || "22",
    auth: donnees.auth === "key" ? "key" : "password",
    cle: String(donnees.key_path || "").trim(),
  };
}

// Serveur deja enregistre : le premier ecran ne s'affiche pas.
function premierEcranNecessaire(state) {
  return !firstRunInfos(state).hote;
}

function afficherVuePremierEcran(id) {
  FIRST_RUN_VIEWS.forEach(nom => {
    const vue = document.getElementById(nom);
    if (vue) vue.classList.toggle("d-none", nom !== id);
  });
}

function choisirMethodePremierEcran(methode) {
  const avecCle = methode === "key";
  const radioCle = document.getElementById("firstRunAuthKey");
  const radioMotDePasse = document.getElementById("firstRunAuthPassword");
  if (radioCle) radioCle.checked = avecCle;
  if (radioMotDePasse) radioMotDePasse.checked = !avecCle;
  const blocCle = document.getElementById("firstRunKeyRow");
  const blocMotDePasse = document.getElementById("firstRunPasswordRow");
  if (blocCle) blocCle.classList.toggle("d-none", !avecCle);
  if (blocMotDePasse) blocMotDePasse.classList.toggle("d-none", avecCle);
}

function masquerErreurPremierEcran() {
  const zone = document.getElementById("firstRunError");
  if (!zone) return;
  zone.classList.add("d-none");
  zone.innerHTML = "";
}

// Une phrase simple + l'action a faire. Aucun message technique brut.
function afficherErreurPremierEcran(resultat) {
  const zone = document.getElementById("firstRunError");
  if (!zone) return;
  const donnees = resultat || {};
  zone.innerHTML = "";
  zone.classList.remove("d-none");
  const titre = document.createElement("strong");
  titre.className = "first-run-error-title";
  titre.textContent = donnees.titre || "Connexion impossible";
  zone.appendChild(titre);
  zone.appendChild(document.createTextNode(" — "));
  zone.appendChild(
    document.createTextNode(donnees.message || "La connexion n'a pas abouti.")
  );
  if (donnees.action) {
    const action = document.createElement("div");
    action.className = "first-run-error-action";
    action.textContent = "À faire : " + donnees.action;
    zone.appendChild(action);
  }
}

function afficherPremierEcran(state) {
  const racine = document.getElementById("firstRun");
  if (!racine) return;
  const infos = firstRunInfos(state);
  const valeurs = {
    firstRunHost: infos.hote,
    firstRunUser: infos.utilisateur,
    firstRunPort: infos.port,
    firstRunKeyPath: infos.cle,
  };
  Object.keys(valeurs).forEach(id => {
    const champ = document.getElementById(id);
    if (champ) champ.value = valeurs[id];
  });
  const motDePasse = document.getElementById("firstRunPassword");
  if (motDePasse) motDePasse.value = "";
  const adresseTutoriel = document.getElementById("tutorialHost");
  if (adresseTutoriel) adresseTutoriel.value = "";
  masquerErreurPremierEcran();
  // Les deux notes ne valent que pour l'oubli qui vient de se faire.
  afficherNotePremierEcran("firstRunForgetNote", "", "");
  afficherNotePremierEcran("firstRunKeyNote", "", "");
  choisirMethodePremierEcran(infos.auth);
  afficherVuePremierEcran("firstRunChoice");
  racine.classList.remove("d-none");
  document.body.classList.add("premier-ecran");
}

function masquerPremierEcran() {
  const racine = document.getElementById("firstRun");
  if (racine) racine.classList.add("d-none");
  document.body.classList.remove("premier-ecran");
  if (firstRunTimer) {
    clearTimeout(firstRunTimer);
    firstRunTimer = null;
  }
}

function terminerPremierEcran() {
  masquerPremierEcran();
  setInterfaceMode(false, false);
  // Le backend connait maintenant le serveur et la cle : la carte du mode
  // simple les reprend, sans afficher l'adresse d'avant la connexion.
  eel.get_state()()
    .then(etat => {
      dernierEtatPoste = etat || {};
      renderSimpleConnection(dernierEtatPoste);
    })
    .catch(() => {});
}

// Une note honnete du premier ecran : vide = masquee.
function afficherNotePremierEcran(id, texte, ton) {
  const note = document.getElementById(id);
  if (!note) return;
  if (!texte) {
    note.textContent = "";
    note.className = "first-run-key d-none";
    return;
  }
  note.textContent = texte;
  note.className = "first-run-key " + (ton || "first-run-key--note");
}

// La cle du poste n'est jamais supprimee : si elle existe, elle est reprise.
function prefillClePoste(chemin) {
  const champ = document.getElementById("firstRunKeyPath");
  const adresse = String(chemin || "").trim();
  if (!adresse || !champ) {
    afficherNotePremierEcran("firstRunKeyNote", "", "");
    return false;
  }
  champ.value = adresse;
  choisirMethodePremierEcran("key");
  afficherNotePremierEcran(
    "firstRunKeyNote",
    "La clé de ce poste est encore là : elle est réutilisée. Aucun fichier de clé ne sera recréé.",
    "first-run-key--ok"
  );
  return true;
}

// Les deux sorties vers l'interface avancee ne servent qu'a ce parcours.
function afficherFermetureAvancee(actif) {
  ["firstRunTutorialClose", "firstRunChoiceClose"].forEach(id => {
    const bouton = document.getElementById(id);
    if (bouton) bouton.classList.toggle("d-none", !actif);
  });
}

function ouvrirGestionPremierEcran() {
  const racine = document.getElementById("firstRun");
  if (!racine) return Promise.resolve(false);
  premierEcranDepuisAvance = true;
  const confirmation = document.getElementById("firstRunForgetConfirm");
  if (confirmation) confirmation.classList.add("d-none");
  const boutonOublier = document.getElementById("firstRunForget");
  if (boutonOublier) boutonOublier.disabled = false;
  afficherFermetureAvancee(false);
  afficherVuePremierEcran("firstRunServer");
  racine.classList.remove("d-none");
  document.body.classList.add("premier-ecran");
  return eel.get_state()()
    .then(state => {
      const infos = firstRunInfos(state || {});
      const adresse = document.getElementById("firstRunServerAddress");
      if (adresse) {
        adresse.textContent = infos.hote
          ? (infos.utilisateur ? infos.utilisateur + "@" : "") +
            infos.hote +
            (infos.port && infos.port !== "22" ? " (port " + infos.port + ")" : "")
          : "adresse inconnue";
      }
      return true;
    })
    .catch(() => true);
}

// Revoir le guide « Je n'en ai pas encore » : aucun effacement.
function revoirGuidePremierEcran() {
  const racine = document.getElementById("firstRun");
  if (!racine) return;
  premierEcranDepuisAvance = true;
  afficherFermetureAvancee(true);
  masquerErreurPremierEcran();
  afficherVuePremierEcran("firstRunTutorial");
  racine.classList.remove("d-none");
  document.body.classList.add("premier-ecran");
}

function fermerPremierEcranAvance() {
  afficherFermetureAvancee(false);
  premierEcranDepuisAvance = false;
  masquerPremierEcran();
  setInterfaceMode(true, false);
}

// Dans le guide rouvert depuis l'interface avancee, « Retour » referme le
// guide au lieu de repasser par le choix du premier lancement.
function retourPremierEcran() {
  if (premierEcranDepuisAvance) {
    fermerPremierEcranAvance();
    return;
  }
  afficherVuePremierEcran("firstRunChoice");
}

// Oubli en deux temps : un premier clic montre ce qui sera perdu et garde.
function demanderOubliServeur() {
  const confirmation = document.getElementById("firstRunForgetConfirm");
  if (confirmation) confirmation.classList.remove("d-none");
  const bouton = document.getElementById("firstRunForget");
  if (bouton) bouton.disabled = true;
}

function annulerOubliServeur() {
  const confirmation = document.getElementById("firstRunForgetConfirm");
  if (confirmation) confirmation.classList.add("d-none");
  const bouton = document.getElementById("firstRunForget");
  if (bouton) bouton.disabled = false;
}

// Efface l'identite du serveur sur ce poste et rend le premier ecran du tout
// premier lancement. Les donnees du serveur et les journaux locaux restent.
function oublierServeurEnregistre() {
  const bouton = document.getElementById("firstRunForgetConfirmOk");
  if (bouton) {
    bouton.disabled = true;
    bouton.textContent = "Effacement…";
  }
  const rendreBouton = () => {
    if (bouton) {
      bouton.disabled = false;
      bouton.textContent = "Oublier ce serveur";
    }
  };
  const echec = () => {
    show_alert(
      "Serveur non oublié",
      "L'adresse n'a pas pu être effacée. Rien n'a changé. Réessaie."
    );
    return false;
  };
  const caseCle = document.getElementById("firstRunForgetKey");
  const retirerCle = Boolean(caseCle && caseCle.checked);
  return eel.oublier_serveur(retirerCle)()
    .then(resultat => {
      if (resultat && resultat.ok === false) return echec();
      const donnees = resultat || {};
      const confirmation = document.getElementById("firstRunForgetConfirm");
      if (confirmation) confirmation.classList.add("d-none");
      afficherFermetureAvancee(false);
      premierEcranDepuisAvance = false;
      // Comme au tout premier lancement : mode simple derriere le premier ecran.
      setInterfaceMode(false, false);
      afficherPremierEcran(donnees.state ? donnees.state : {});
      // La cle du poste reste sur le disque : elle est reprise si elle existe.
      prefillClePoste(donnees.cle_locale);
      // Cote serveur, le retrait peut echouer : l'oubli local reste fait.
      afficherNotePremierEcran(
        "firstRunForgetNote",
        String(donnees.cle_message || ""),
        donnees.cle_retiree ? "first-run-key--ok" : "first-run-key--note"
      );
      return true;
    })
    .catch(echec)
    .finally(rendreBouton);
}

function planifierFinPremierEcran() {
  if (firstRunTimer) return;
  firstRunTimer = setTimeout(terminerPremierEcran, 1400);
}

function afficherMessageCle(resultat) {
  const bloc = document.getElementById("firstRunKeyMessage");
  if (!bloc) return;
  const message = String(resultat.key_message || "");
  const erreur = String(resultat.key_error || "");
  if (message) {
    bloc.textContent = message;
    bloc.className = "first-run-key first-run-key--ok";
  } else if (erreur) {
    bloc.textContent =
      "La clé n'a pas pu être posée. Le mot de passe reste disponible, rien ne bloque.";
    bloc.className = "first-run-key first-run-key--note";
  } else {
    bloc.textContent = "";
    bloc.className = "first-run-key d-none";
  }
}

function afficherConnexionReussie(resultat) {
  const donnees = resultat || {};
  const serveur = document.getElementById("firstRunSuccessServer");
  if (serveur) {
    serveur.textContent = donnees.message || "Serveur enregistré.";
  }
  // La carte du mode simple suit la connexion qui vient d'aboutir : adresse
  // du formulaire et cle posee, pour ne pas montrer « aucun serveur ».
  const hote = String((document.getElementById("firstRunHost") || {}).value || "").trim();
  const utilisateur = String((document.getElementById("firstRunUser") || {}).value || "").trim();
  if (hote && utilisateur) {
    const cle = String((donnees.key || {}).private_path || "").trim();
    dernierEtatPoste = Object.assign({}, dernierEtatPoste, {
      host: hote,
      user: utilisateur,
      target: `${utilisateur}@${hote}`,
      port: String((document.getElementById("firstRunPort") || {}).value || "22").trim(),
      auth: cle ? "key" : "password",
      key_path: cle,
      run_mode: "ssh",
    });
    renderSimpleConnection(dernierEtatPoste);
  }
  afficherMessageCle(donnees);
  afficherVuePremierEcran("firstRunSuccess");
}

function testerConnexionPremierEcran() {
  const champHote = document.getElementById("firstRunHost");
  const champUtilisateur = document.getElementById("firstRunUser");
  const champPort = document.getElementById("firstRunPort");
  const champCle = document.getElementById("firstRunKeyPath");
  const champMotDePasse = document.getElementById("firstRunPassword");
  const radioCle = document.getElementById("firstRunAuthKey");
  const bouton = document.getElementById("firstRunTest");
  const hote = champHote ? champHote.value.trim() : "";
  const utilisateur = champUtilisateur ? champUtilisateur.value.trim() : "";
  const port = champPort && champPort.value.trim() ? champPort.value.trim() : "22";
  const auth = radioCle && radioCle.checked ? "key" : "password";
  const cle = champCle ? champCle.value.trim() : "";
  const motDePasse = champMotDePasse ? champMotDePasse.value : "";

  masquerErreurPremierEcran();
  if (!hote || !utilisateur) {
    afficherErreurPremierEcran({
      titre: "Il manque une information",
      message: "Écris l'adresse du serveur et l'identifiant.",
      action: "Remplis les deux champs, puis réessaie.",
    });
    return Promise.resolve(false);
  }

  if (bouton) {
    bouton.disabled = true;
    bouton.textContent = "Test en cours…";
    indicateurSurBouton(bouton, true);
  }
  const rendreBouton = () => {
    if (bouton) {
      bouton.disabled = false;
      bouton.textContent = "Tester la connexion";
      indicateurSurBouton(bouton, false);
    }
  };
  return eel.test_ssh_connection(hote, utilisateur, port, auth, motDePasse, cle)()
    .then(resultat => {
      if (resultat && resultat.ok) {
        afficherConnexionReussie(resultat);
        // Une phrase sur la cle doit rester lisible : on attend « Continuer ».
        if (!resultat.key_message && !resultat.key_error) {
          planifierFinPremierEcran();
        }
        return true;
      }
      afficherErreurPremierEcran(resultat || {});
      return false;
    })
    .catch(() => {
      afficherErreurPremierEcran({
        titre: "Test impossible",
        message: "Le test de connexion n'a pas pu se lancer.",
        action: "Ferme et rouvre le centre de contrôle, puis réessaie.",
      });
      return false;
    })
    .finally(rendreBouton);
}

// Au demarrage : premier ecran seulement si aucun serveur n'est enregistre.
function demarrerPremierEcran(state) {
  if (premierEcranNecessaire(state)) {
    afficherPremierEcran(state);
    return;
  }
  masquerPremierEcran();
}

/* ─── Preferences du poste : une seule relecture au demarrage ─── */

// Tout ce que le poste garde (serveur, identifiant, cle, mode, canal) est
// relu ici, une seule fois. Un nouveau reglage s'ajoute dans cette fonction :
// il n'a pas besoin de son propre correctif au lancement.
let dernierEtatPoste = {};

function restaurerPreferencesDuPoste(state) {
  const donnees = state || {};
  dernierEtatPoste = donnees;
  appliquerInfosLancement(donnees);
  applyBackendState(donnees);
  renderSimpleConnection(donnees);
  demarrerPremierEcran(donnees);
  return tenterConnexionAuDemarrage(donnees);
}

// Etat de la reprise de connexion : une tentative par lancement, jamais de
// fenetre. L'ecran dit ce qui se passe et propose un seul geste.
let connexionDemarrage = "aucun";
let connexionDemarrageTentee = false;

function adresseServeur(donnees) {
  const infos = firstRunInfos(donnees);
  if (!infos.hote) return "";
  return infos.utilisateur ? `${infos.utilisateur}@${infos.hote}` : infos.hote;
}

/* ─── Indicateur de chargement : un seul dessin, jamais bloquant ─── */

// Une reponse lente ne doit pas rallumer l'indicateur : chaque tentative
// prend un numero, seule la plus recente ecrit la ligne et l'indicateur.
let generationConnexion = 0;
// Lecture de sante lancee par la session : l'etape « Verification de la
// suite… » attend son retour, ou le delai, jamais plus.
let lectureSanteEnCours = null;
const DELAI_LECTURE_SANTE = 8000;

function mouvementReduit() {
  try {
    return Boolean(
      window.matchMedia &&
        window.matchMedia("(prefers-reduced-motion: reduce)").matches
    );
  } catch (e) {
    return false;
  }
}

function indicateurChargement(element, actif) {
  if (!element || !element.classList) return;
  const reduit = Boolean(actif) && mouvementReduit();
  element.classList.toggle("d-none", !actif);
  element.classList.toggle("indicateur--statique", reduit);
  element.textContent = reduit ? "en cours…" : "";
  if (element.setAttribute) {
    element.setAttribute("aria-hidden", actif ? "false" : "true");
  }
}

// Meme dessin sur un bouton, en fin de libelle. Le bouton reste utilisable :
// l'indicateur ne bloque aucun clic utile.
function indicateurSurBouton(bouton, actif) {
  if (!bouton || !bouton.classList) return;
  bouton.classList.toggle("bouton-chargement", Boolean(actif));
  bouton.classList.toggle(
    "bouton-chargement--statique",
    Boolean(actif) && mouvementReduit()
  );
  if (bouton.setAttribute) {
    bouton.setAttribute("aria-busy", actif ? "true" : "false");
  }
}

function indicateurConnexionAuDemarrage(actif) {
  indicateurChargement(document.getElementById("simpleConnIndicator"), actif);
  indicateurChargement(
    document.getElementById("simpleConnectionIndicator"),
    actif
  );
  indicateurSurBouton(document.getElementById("simpleConnRetry"), actif);
}

function attendreLectureSante() {
  let lecture = lectureSanteEnCours;
  lectureSanteEnCours = null;
  if (!lecture) {
    try {
      lecture = refreshHealthPanel();
    } catch (e) {
      lecture = null;
    }
  }
  const attente = Promise.resolve(lecture).catch(() => null);
  const limite = new Promise(resoudre => {
    if (typeof setTimeout === "function") {
      setTimeout(() => resoudre(null), DELAI_LECTURE_SANTE);
    }
  });
  return Promise.race([attente, limite]);
}

function etatConnexionAuDemarrage(texte, etat, action, options) {
  const ligne = document.getElementById("simpleConnState");
  const bouton = document.getElementById("simpleConnRetry");
  if (ligne) {
    ligne.textContent = texte || "";
    ligne.className =
      "simple-status-conn" + (etat ? " simple-status-conn--" + etat : "");
  }
  // La carte de connexion du mode simple suit la meme phrase : une seule
  // verite, quel que soit l'endroit ou la session est rouverte.
  const carte = document.getElementById("simpleConnectionState");
  if (carte) {
    carte.textContent = texte || "";
    carte.className =
      "simple-conn-state" + (etat ? " simple-conn-state--" + etat : "");
  }
  // L'indicateur tourne pendant une etape et s'arrete des qu'une phrase
  // finale est ecrite, d'ou qu'elle vienne.
  indicateurConnexionAuDemarrage(Boolean(options && options.chargement));
  if (bouton) {
    const libelle = action || "Se reconnecter";
    bouton.textContent = libelle;
    bouton.classList.toggle("d-none", !action);
  }
}

// Adresse et cle du poste, visibles en mode simple. Aucune information
// secrete : le chemin de la cle seulement, jamais son contenu.
function renderSimpleConnection(state) {
  const donnees = state || dernierEtatPoste || {};
  if (state) dernierEtatPoste = donnees;
  const infos = firstRunInfos(donnees);
  const cible = document.getElementById("simpleConnectionHost");
  if (cible) {
    cible.textContent = infos.hote
      ? "Serveur : " + (infos.utilisateur ? `${infos.utilisateur}@${infos.hote}` : infos.hote)
      : "Aucun serveur enregistré. Clique sur « Se connecter » pour en ajouter un.";
  }
  const cle = document.getElementById("simpleConnectionKey");
  if (cle) {
    cle.textContent = infos.cle
      ? "Clé du poste : " + infos.cle
      : "Clé du poste : ~/.ssh/" + FABSUITE_CLE_SSH_NOM + ", créée à la première connexion.";
  }
}

function appliquerResultatConnexionDemarrage(resultat, donnees) {
  const adresse = adresseServeur(donnees) || adresseServeur(resultat || {});
  if (resultat && resultat.ok) {
    connexionDemarrage = "connecte";
    etatConnexionAuDemarrage(`✓ Connecté à ${adresse}.`, "ok", "");
    return;
  }
  const raison = String((resultat && resultat.raison) || "injoignable");
  if (raison === "mode-local" || raison === "aucun-serveur") {
    connexionDemarrage = "aucun";
    etatConnexionAuDemarrage("", "", "");
    return;
  }
  if (raison === "mot-de-passe-requis" || raison === "cle-absente") {
    connexionDemarrage = "mot-de-passe";
    etatConnexionAuDemarrage(
      `Serveur enregistré : ${adresse}. Le mot de passe n'est pas gardé : entre-le une fois pour rouvrir la session.`,
      "note",
      "Se connecter"
    );
    return;
  }
  if (raison === "cle-refusee" || raison === "securite") {
    connexionDemarrage = "mot-de-passe";
    etatConnexionAuDemarrage(
      `La clé du poste n'a plus été acceptée par ${adresse}. Entre le mot de passe une fois : la clé sera reposée.`,
      "note",
      "Se connecter"
    );
    return;
  }
  connexionDemarrage = "injoignable";
  etatConnexionAuDemarrage(
    `Serveur injoignable : ${adresse}. Vérifie que la machine est allumée, puis clique sur « Se reconnecter ».`,
    "ko",
    "Se reconnecter"
  );
}

/* ─── Écran de chargement du lanceur : une étape par ligne ───
   Le même écran sert au démarrage et au bouton « Se reconnecter ». Une
   étape passée porte ✅, l'étape en cours un anneau discret (ou le symbole
   fixe ⏳ si le mouvement est réduit), une étape en attente un cercle vide.
   Une vérification lente ou en échec devient un avertissement ⚠️ : elle
   n'arrête jamais le lanceur. */
let etapesChargement = [];
let elementsChargement = {};
let sequenceChargement = 0;
let dernierFocusChargement = null;
const CONTENEURS_CHARGEMENT = ["simpleShell", "appShell", "firstRun"];
const LIBELLES_ETAT_CHARGEMENT = {
  attente: "en attente",
  "en-cours": "en cours",
  ok: "terminé",
  attention: "avertissement",
};

function identiteChargement(appId) {
  const cle = String(appId || "").trim().toLowerCase();
  return (
    CHARGEMENT_IDENTITES[cle] || {
      nom: "FabLab Suite",
      emoji: "\u2692",
    }
  );
}

// Tant que l'écran de chargement est ouvert, le contenu derrière ne doit ni
// recevoir le focus ni être cliqué au clavier.
function rendreConteneursInertes(actif) {
  CONTENEURS_CHARGEMENT.forEach(id => {
    const bloc = document.getElementById(id);
    if (!bloc) return;
    bloc.inert = Boolean(actif);
    if (bloc.setAttribute) {
      bloc.setAttribute("aria-hidden", actif ? "true" : "false");
    }
  });
}

function libellesEtapesChargement(appId, nomApp) {
  const identite = identiteChargement(appId);
  const nom = String(nomApp || identite.nom || "FabLab Suite");
  return [
    { id: "connexion", libelle: "Connexion au serveur…" },
    { id: "version", libelle: "Vérification de la version…" },
    { id: "suite", libelle: "Vérifications de la suite…" },
    { id: "ouverture", libelle: `Ouverture de ${nom}…` },
  ];
}

function symboleEtapeChargement(etat) {
  if (etat === "ok") return "✅";
  if (etat === "attention") return "⚠️";
  if (etat === "en-cours") return mouvementReduit() ? "⏳" : "";
  return "○";
}

function afficherChargementLanceur(appId, options) {
  const opts = options || {};
  const identite = identiteChargement(appId);
  const racine = document.getElementById("chargementLanceur");
  if (!racine) return 0;
  sequenceChargement += 1;
  try {
    dernierFocusChargement = document.activeElement || null;
  } catch (e) {
    dernierFocusChargement = null;
  }
  racine.dataset.app = String(appId || "suite");
  racine.classList.remove("d-none");
  if (racine.setAttribute) racine.setAttribute("aria-busy", "true");
  rendreConteneursInertes(true);
  const carte = document.getElementById("chargementCarte");
  if (carte && typeof carte.focus === "function") {
    try {
      carte.focus();
    } catch (e) {
      // Le focus ne doit jamais empêcher l'écran de s'afficher.
    }
  }
  const marque = document.getElementById("chargementMarque");
  if (marque) marque.textContent = identite.emoji;
  const nom = document.getElementById("chargementApp");
  if (nom) nom.textContent = opts.nomApp || identite.nom;
  const titre = document.getElementById("chargementTitre");
  if (titre) titre.textContent = opts.titre || "Démarrage de la suite";
  const texte = document.getElementById("chargementTexte");
  if (texte) {
    texte.textContent =
      opts.texte || "Le lanceur se prépare. Aucune touche à presser.";
  }
  etapesChargement = libellesEtapesChargement(appId, opts.nomApp).map(etape =>
    Object.assign({ etat: "attente", detail: "" }, etape)
  );
  elementsChargement = {};
  const liste = document.getElementById("chargementEtapes");
  if (liste) {
    liste.innerHTML = "";
    etapesChargement.forEach(etape => {
      const ligne = document.createElement("li");
      ligne.className = "chargement-etape";
      ligne.dataset.etape = etape.id;
      const ico = document.createElement("span");
      ico.className = "chargement-etape-ico";
      ico.setAttribute("aria-hidden", "true");
      const corps = document.createElement("span");
      corps.className = "chargement-etape-corps";
      const libelle = document.createElement("span");
      libelle.className = "chargement-etape-libelle";
      libelle.textContent = etape.libelle;
      // État lu par les lecteurs d'écran : le symbole ✅ est décoratif.
      const etatSr = document.createElement("span");
      etatSr.className = "visually-hidden chargement-etape-etat";
      const detail = document.createElement("span");
      detail.className = "chargement-etape-detail";
      corps.append(libelle, etatSr, detail);
      ligne.append(ico, corps);
      liste.appendChild(ligne);
      elementsChargement[etape.id] = { ligne, ico, libelle, etatSr, detail };
    });
  }
  etapesChargement.forEach(etape => majEtapeChargement(etape.id, etape.etat));
  return sequenceChargement;
}

function majEtapeChargement(id, etat, detail) {
  const etape = etapesChargement.find(item => item.id === id);
  if (!etape) return null;
  const etatConnu = ["attente", "en-cours", "ok", "attention"].includes(etat)
    ? etat
    : "attente";
  etape.etat = etatConnu;
  etape.detail = String(detail || "");
  const elements = elementsChargement[id];
  if (elements) {
    elements.ligne.dataset.etat = etatConnu;
    elements.ligne.className =
      "chargement-etape chargement-etape--" + etatConnu;
    elements.ligne.setAttribute(
      "aria-current",
      etatConnu === "en-cours" ? "step" : "false"
    );
    elements.ico.textContent = symboleEtapeChargement(etatConnu);
    elements.ico.className =
      "chargement-etape-ico" +
      (etatConnu === "en-cours" && !mouvementReduit()
        ? " chargement-attente"
        : "") +
      (etatConnu === "en-cours" && mouvementReduit()
        ? " chargement-attente--statique"
        : "");
    elements.etatSr.textContent = LIBELLES_ETAT_CHARGEMENT[etatConnu] || "";
    elements.detail.textContent = etape.detail;
  }
  return etape;
}

function masquerChargementLanceur() {
  const racine = document.getElementById("chargementLanceur");
  if (racine) {
    racine.classList.add("d-none");
    if (racine.setAttribute) racine.setAttribute("aria-busy", "false");
  }
  rendreConteneursInertes(false);
  if (
    dernierFocusChargement &&
    typeof dernierFocusChargement.focus === "function"
  ) {
    try {
      dernierFocusChargement.focus();
    } catch (e) {
      // Rien à restaurer : l'écran reste fermé.
    }
  }
  dernierFocusChargement = null;
}

// Borne un appel : au-delà du délai, la promesse rend la valeur de repli et
// le lanceur continue. Le minuteur est effacé dès que l'appel répond.
function avecDelai(promesse, delai, repli) {
  return new Promise(resoudre => {
    let fini = false;
    const terminer = valeur => {
      if (fini) return;
      fini = true;
      clearTimeout(minuteur);
      resoudre(valeur);
    };
    const minuteur = setTimeout(() => terminer(repli), delai);
    Promise.resolve(promesse).then(terminer, () => terminer(repli));
  });
}

function messageEchecConnexionEtape(resultat) {
  const raison = String((resultat && resultat.raison) || "injoignable");
  if (raison === "mot-de-passe-requis")
    return "Le mot de passe n'est pas gardé : entre-le une fois.";
  if (raison === "cle-refusee" || raison === "securite")
    return "La clé du poste n'a plus été acceptée.";
  return "Serveur injoignable.";
}

function tenterConnexionAuDemarrage(donnees, options) {
  const etat = donnees || {};
  const opts = options || {};
  if (connexionDemarrageTentee) return Promise.resolve(connexionDemarrage);
  if (String(etat.run_mode || "ssh") === "local") return Promise.resolve("aucun");
  const adresse = adresseServeur(etat);
  if (!adresse) return Promise.resolve("aucun");
  connexionDemarrageTentee = true;
  connexionDemarrage = "attente";
  // Numero de la tentative : une reponse d'une tentative plus ancienne ne
  // doit ni ecrire la ligne ni rallumer l'indicateur.
  const generation = ++generationConnexion;
  verificationVersionEtat = "";
  afficherChargementLanceur("suite", {
    titre: opts.reconnexion ? "Reconnexion au serveur" : "Démarrage de la suite",
    texte: opts.reconnexion
      ? "Le lanceur rouvre la session. Aucune touche à presser."
      : "Le lanceur se prépare. Aucune touche à presser.",
  });
  etatConnexionAuDemarrage("Connexion au serveur…", "", "", {
    chargement: true,
  });
  majEtapeChargement("connexion", "en-cours");
  return eel.connexion_au_demarrage()()
    .then(resultat => {
      if (generation !== generationConnexion) return connexionDemarrage;
      if (!resultat || !resultat.ok) {
        majEtapeChargement(
          "connexion",
          "attention",
          messageEchecConnexionEtape(resultat)
        );
        masquerChargementLanceur();
        appliquerResultatConnexionDemarrage(resultat, etat);
        return connexionDemarrage;
      }
      majEtapeChargement("connexion", "ok");
      etatConnexionAuDemarrage("Vérification de la version…", "", "", {
        chargement: true,
      });
      majEtapeChargement("version", "en-cours");
      // Lecture du canal partagée avec le bandeau de vérification du lanceur,
      // bornée dans le temps : un GitHub lent ne bloque jamais l'ouverture.
      return avecDelai(
        refreshChannelCheck(),
        DELAI_VERIFICATION_VERSION,
        null
      ).then(canal => {
        if (generation !== generationConnexion) return connexionDemarrage;
        if (canal && canal.ok !== false) {
          verificationVersionEtat = "ok";
          majEtapeChargement("version", "ok");
        } else {
          verificationVersionEtat = "attention";
          majEtapeChargement(
            "version",
            "attention",
            "Version non vérifiée. Le lanceur continue."
          );
        }
        // La santé est lue juste après la session : l'étape le dit, la coche
        // arrive quand la lecture a rendu la main (ou après le délai).
        etatConnexionAuDemarrage("Vérification de la suite…", "", "", {
          chargement: true,
        });
        majEtapeChargement("suite", "en-cours");
        return attendreLectureSante().then(rapport => {
          if (generation !== generationConnexion) return connexionDemarrage;
          const lue = Boolean(rapport && !rapport.error);
          majEtapeChargement(
            "suite",
            lue ? "ok" : "attention",
            lue ? "" : "Vérifications non lues. Le lanceur continue."
          );
          majEtapeChargement("ouverture", "en-cours");
          appliquerResultatConnexionDemarrage(resultat, etat);
          return Promise.resolve().then(() => {
            if (generation !== generationConnexion) return connexionDemarrage;
            majEtapeChargement("ouverture", "ok");
            masquerChargementLanceur();
            return connexionDemarrage;
          });
        });
      });
    })
    .catch(() => {
      if (generation !== generationConnexion) return connexionDemarrage;
      majEtapeChargement("connexion", "attention", "Serveur injoignable.");
      masquerChargementLanceur();
      appliquerResultatConnexionDemarrage({ raison: "injoignable" }, etat);
      return connexionDemarrage;
    })
    .finally(() => {
      // Seule la tentative la plus recente eteint l'indicateur.
      if (generation === generationConnexion) {
        indicateurConnexionAuDemarrage(false);
      }
    });
}

// Un seul bouton, deux gestes : « Se reconnecter » refait la tentative avec la
// cle ; « Se connecter » ouvre l'ecran de connexion deja rempli (mot de passe
// jamais garde, ou cle refusee par le serveur).
function boutonConnexionDemarrage() {
  if (connexionDemarrage === "mot-de-passe") {
    // La cle a ete refusee ou manque : c'est bien le mot de passe qu'il
    // faut redemander, pas la cle deja enregistree.
    return ouvrirConnexionSimple("password");
  }
  connexionDemarrageTentee = false;
  const bouton = document.getElementById("simpleConnRetry");
  indicateurSurBouton(bouton, true);
  return eel.get_state()()
    .catch(() => ({}))
    .then(etat => tenterConnexionAuDemarrage(etat || {}, { reconnexion: true }))
    .finally(() => indicateurSurBouton(bouton, false));
}

// Le mode simple propose toujours le meme ecran de connexion, deja rempli :
// adresse enregistree, cle du poste, mot de passe vide. Aucun parcours de
// connexion ne demande de passer par le mode avance.
function ouvrirConnexionSimple(methode) {
  return eel.get_state()()
    .catch(() => ({}))
    .then(etat => {
      const donnees = etat || {};
      dernierEtatPoste = donnees;
      renderSimpleConnection(donnees);
      afficherPremierEcran(donnees);
      const choix = methode || (donnees.auth === "key" ? "key" : "password");
      choisirMethodePremierEcran(choix === "key" ? "key" : "password");
      afficherVuePremierEcran("firstRunConnect");
      masquerErreurPremierEcran();
      return "formulaire";
    });
}

/* ─── Sante de la suite (centre de controle) ─── */

const HEALTH_STATE_LABELS = {
  ok: "OK",
  attention: "Attention",
  blocked: "Bloqué",
  info: "Information",
};

// Une reponse lente ne doit pas ecraser une lecture plus recente.
let healthRequest = 0;
let lastHealthReport = null;
let healthConfigMode = "notify";
// Le domaine n'est enregistre que si sa valeur actuelle a pu etre lue :
// un champ vide par accident ne doit pas effacer un domaine existant.
let domainLoaded = false;
// Valeur lue a l'ouverture : une valeur inchangee ne repart pas au serveur.
let domainOriginal = "";
// Mode d'exposition affiche. La cle FABSUITE_EXPOSITION n'est ecrite que si
// l'operateur clique un mode : une installation existante n'en recoit jamais
// par surprise.
let expositionMode = "local";
let expositionTouched = false;
// Connexion : un seul choix, lu depuis FABSUITE_OIDC_ENABLED (aucun doublon).
let connexionMode = "local";
// Un format choisi a la main n'est jamais remplace par la detection d'URL.
let notifyFormatTouched = false;
// La modale s'ouvre avant la lecture serveur (un aller-retour SSH). Tant que
// la configuration enregistree n'est pas lue, l'ecran ne doit ni afficher un
// format devine ni l'envoyer : un test parti en « generic » vers un webhook
// Discord repond 400 et ferait croire que les parametres enregistres ont saute.
let notifySettingsLoad = null;
let notifySettingsLoaded = false;

const NOTIFY_FORMAT_LABELS = {
  discord: "Discord",
  slack: "Slack",
  generic: "JSON générique",
};

// Ce que le champ du message s'appelle vraiment pour chaque format :
// l'aperçu doit nommer le corps que le webhook recevra.
const NOTIFY_FORMAT_DETAILS = {
  discord: "champ « content »",
  slack: "champ « text »",
  generic: "service, statut, code, hôte, message",
};

// Les trois facons d'exposer les applications, dans l'ordre de la maquette.
const EXPOSITION_CHOICES = [
  ["local-only", "Local (serveur seulement)"],
  ["local", "Réseau local (HTTP)"],
  ["https-local", "HTTPS local (certificat maison)"],
  ["domaine", "Nom de domaine"],
];

// Une seule methode de connexion a la fois.
const CONNEXION_CHOICES = [
  ["local", "Compte local"],
  ["sso", "SSO (OIDC)"],
];

function notifyFormatLabel(valeur) {
  const libelle = NOTIFY_FORMAT_LABELS[valeur] || valeur || "inconnu";
  const detail = NOTIFY_FORMAT_DETAILS[valeur];
  return detail ? `${libelle} (${detail})` : libelle;
}

// La sélection en cours n'a de sens que si la modale est ouverte : le test
// lancé depuis la carte de Santé garde la configuration enregistrée.
function notifyModalVisible() {
  const modale = document.getElementById("healthConfigModal");
  return Boolean(modale && modale.classList.contains("show"));
}

function currentNotifySelection() {
  if (!notifyModalVisible()) return null;
  // Configuration pas encore lue (ou illisible) : aucune selection n'est
  // envoyee, le helper relit alors le fichier du serveur, seule verite.
  if (!notifySettingsLoaded) return null;
  const selectFormat = document.getElementById("healthNotifyFormat");
  const caseMention = document.getElementById("healthNotifyMentionEnabled");
  const selectMention = document.getElementById("healthNotifyMention");
  const prefixe = document.getElementById("healthNotifyPrefix");
  const suffixe = document.getElementById("healthNotifySuffix");
  const url = document.getElementById("healthConfig-FABSUITE_NOTIFY_WEBHOOK_URL");
  return {
    FABSUITE_NOTIFY_FORMAT: selectFormat ? selectFormat.value : "generic",
    FABSUITE_NOTIFY_MENTION:
      caseMention && caseMention.checked && selectMention
        ? selectMention.value
        : "none",
    FABSUITE_NOTIFY_PREFIX: prefixe ? (prefixe.value || "").trim() : "",
    FABSUITE_NOTIFY_SUFFIX: suffixe ? (suffixe.value || "").trim() : "",
    FABSUITE_NOTIFY_WEBHOOK_URL: url ? (url.value || "").trim() : "",
  };
}

// Discord refuse un JSON sans champ `content` : une URL Discord sans format
// explicite est la cause du « Cannot send an empty message » constate.
function notifyFormatFromUrl(url) {
  let adresse;
  try {
    adresse = new URL(String(url || "").trim());
  } catch (e) {
    return "";
  }
  const hote = adresse.hostname.toLowerCase();
  if (
    (hote === "discord.com" || hote === "discordapp.com") &&
    adresse.pathname.startsWith("/api/webhooks")
  ) {
    return "discord";
  }
  if (hote === "hooks.slack.com") return "slack";
  return "";
}

const HEALTH_CONFIG = {
  notify: {
    title: "Canaux d'alerte",
    hint:
      "Renseigne au moins un canal et choisis le format attendu par ton webhook. " +
      "Laisse vide un champ deja correct : il ne sera pas reecrit.",
    extras: true,
    fields: [
      {
        key: "FABSUITE_NOTIFY_WEBHOOK_URL",
        label: "URL du webhook",
        placeholder: "https://exemple.invalid/hook/fabsuite",
        type: "text",
      },
      {
        key: "FABSUITE_NOTIFY_EMAIL",
        label: "Adresse e-mail",
        placeholder: "admin@exemple.invalid",
        type: "email",
      },
    ],
  },
  oidc: {
    title: "Centre de contrôle — configuration",
    hint:
      "Choisis la connexion et l'exposition. Un seul choix par ligne : les champs " +
      "inutiles disparaissent, les valeurs déjà enregistrées restent.",
    modes: true,
    domainField: true,
    fields: [
      { key: "FABSUITE_OIDC_ISSUER", label: "Emetteur OIDC (issuer)", placeholder: exempleIssuer() },
      ...FABSUITE_APPS.flatMap(app => [
        { key: `${app.prefix}_OIDC_CLIENT_ID`, label: `${app.oidcLabel} \u2014 identifiant client`, placeholder: app.id },
        { key: `${app.prefix}_OIDC_CLIENT_SECRET`, label: `${app.oidcLabel} \u2014 secret client`, type: "password" },
        { key: `${app.prefix}_OIDC_REDIRECT_URL`, label: `${app.oidcLabel} \u2014 URL de retour`, placeholder: `http://${FABSUITE_EXEMPLE_HOTE}:${app.port}${FABSUITE_OIDC_CALLBACK_PATH}` },
      ]),
    ],
  },
};

function resetHealthPanel(texte) {
  const liste = document.getElementById("healthChecks");
  const resume = document.getElementById("healthSummary");
  if (liste) {
    liste.innerHTML = "";
    const vide = document.createElement("div");
    vide.className = "health-empty";
    vide.textContent = texte;
    liste.appendChild(vide);
  }
  if (resume) {
    resume.className = "badge health-summary";
    resume.textContent = "Non lu";
  }
  const lu = document.getElementById("healthLastRead");
  if (lu) {
    lu.textContent = texte;
    lu.className = "health-last" + (texte.startsWith("Lecture impossible") ? " health-last--blocked" : "");
  }
  lastHealthReport = null;
  simpleUnknownMessage = texte;
  renderSimpleMode(null);
  renderGlobalState(null);
  resetHealthCards();
}

function renderGlobalState(rapport) {
  const el = document.getElementById("globalState");
  if (!el) return;
  if (!rapport || !rapport.state) {
    el.className = "global-state";
    el.textContent = "Non lu";
    return;
  }
  const counts = rapport.counts || {};
  if (rapport.state === "ok") {
    el.className = "global-state global-state--ok";
    el.textContent = `Tout est sain \u00b7 ${Number(counts.ok) || 0} / ${Number(counts.total) || 0}`;
  } else if (rapport.state === "attention") {
    el.className = "global-state global-state--attention";
    el.textContent = `Attention \u00b7 ${Number(counts.attention) || 0}`;
  } else {
    el.className = "global-state global-state--blocked";
    el.textContent = `Bloqu\u00e9 \u00b7 ${Number(counts.blocked) || 0}`;
  }
}

/* ─── Cartes de synthese de la vue Sante ─── */

function setHealthCard(valueId, detailId, value, detail, state) {
  const valeur = document.getElementById(valueId);
  if (valeur) {
    valeur.textContent = value;
    valeur.className = "stat-value" + (state ? ` stat-value--${state}` : "");
  }
  const explication = document.getElementById(detailId);
  if (explication) explication.textContent = detail;
}

function setActionCard(valueId, detailId, value, detail) {
  const valeur = document.getElementById(valueId);
  if (valeur) valeur.textContent = value;
  const explication = document.getElementById(detailId);
  if (explication) explication.textContent = detail;
}

function resetHealthCards() {
  setHealthCard("healthBackupValue", "healthBackupDetail", "\u2014", "Non lu");
  setHealthCard("healthVerifyValue", "healthVerifyDetail", "\u2014", "Non lu");
  setHealthCard("healthDiskValue", "healthDiskDetail", "\u2014", "Non lu");
  setActionCard("healthAlertsValue", "healthAlertsDetail", "Non lu", "Webhook et e-mail");
  setActionCard("healthBetaValue", "healthBetaDetail", "Non lu", "Stable ou b\u00eata");
  maintenanceSet("healthNextBackup", "inconnue");
  maintenanceSet("healthLastVerify", "inconnue");
}

async function refreshDiskCardFromServer() {
  if (currentMode === "local" || !sshConnected) return;
  let etat;
  try {
    etat = await eel.maintenance_status()();
  } catch (e) {
    refreshDiskCard({ error: String(e) });
    return;
  }
  refreshDiskCard(etat);
}

// La carte Disque reprend la meme lecture que le panneau Espace & maintenance :
// aucun appel supplementaire, aucune valeur inventee.
function refreshDiskCard(maintenance) {
  const disque = (maintenance && maintenance.disk) || {};
  if (!maintenance || maintenance.error || disque.error) {
    setHealthCard(
      "healthDiskValue", "healthDiskDetail", "Indisponible",
      (disque && disque.error) || (maintenance && maintenance.error) || "Lecture impossible.", "danger"
    );
    return;
  }
  const total = Number(disque.total_bytes) || 0;
  const libre = Number(disque.free_bytes) || 0;
  const utilise = Math.max(0, total - libre);
  const pourcentage = total ? Math.round((utilise / total) * 100) : 0;
  setHealthCard(
    "healthDiskValue", "healthDiskDetail",
    `${pourcentage} %`,
    `${formatMaintenanceBytes(libre)} libres sur ${formatMaintenanceBytes(total)}`,
    pourcentage >= 90 ? "danger" : pourcentage >= 75 ? "warning" : "ok"
  );
}

function healthSummaryClass(state) {
  if (state === "blocked") return "badge health-summary health-summary--blocked";
  if (state === "attention") return "badge health-summary health-summary--attention";
  return "badge health-summary health-summary--ok";
}

function renderHealthReport(rapport) {
  const liste = document.getElementById("healthChecks");
  const resume = document.getElementById("healthSummary");
  const lu = document.getElementById("healthLastRead");
  if (!liste || !resume) return;

  liste.innerHTML = "";
  (rapport.checks || []).forEach(controle => {
    const ligne = document.createElement("div");
    ligne.className = `health-row health-row--${controle.state}`;
    ligne.dataset.healthCheck = controle.id;

    const entete = document.createElement("div");
    entete.className = "health-head";
    const badge = document.createElement("span");
    badge.className = `health-state health-state--${controle.state}`;
    badge.textContent = HEALTH_STATE_LABELS[controle.state] || controle.label_state || controle.state;
    const libelle = document.createElement("span");
    libelle.className = "health-label";
    libelle.textContent = controle.label || controle.id;
    entete.append(badge, libelle);

    const corps = document.createElement("div");
    corps.className = "health-body";
    if (controle.cause) {
      const cause = document.createElement("div");
      cause.className = "health-cause";
      cause.textContent = controle.cause;
      corps.appendChild(cause);
    }
    if (controle.detail) {
      const detail = document.createElement("div");
      detail.className = "health-detail";
      detail.textContent = controle.detail;
      corps.appendChild(detail);
    }
    if (controle.action) {
      const action = document.createElement("div");
      action.className = "health-action";
      const prefixe = document.createElement("span");
      prefixe.className = "health-action-label";
      prefixe.textContent = "Action : ";
      action.append(prefixe, document.createTextNode(controle.action));
      corps.appendChild(action);
    }

    const boutons = document.createElement("div");
    boutons.className = "health-buttons";
    const liensVus = new Set();
    (controle.buttons || []).forEach(def => {
      const lien = HEALTH_VIEW_LINKS[def.id];
      if (lien && liensVus.has(lien[0])) return;
      const bouton = document.createElement("button");
      bouton.type = "button";
      bouton.className =
        "btn btn-sm " + (def.danger ? "btn-outline-danger" : "btn-outline-primary") +
        " health-action-btn";
      if (lien) {
        // Santé est une vue de synthèse : l'action vit dans sa vue dédiée.
        liensVus.add(lien[0]);
        bouton.dataset.viewTarget = lien[0];
        bouton.textContent = "\u2192 " + lien[1];
      } else {
        bouton.dataset.healthAction = def.id;
        bouton.dataset.healthArg = def.arg || "";
        bouton.dataset.healthConfirm = def.confirm || "";
        if (def.confirm) bouton.dataset.confirm = def.confirm;
        bouton.textContent = def.label;
      }
      boutons.appendChild(bouton);
    });

    ligne.append(entete, corps, boutons);
    liste.appendChild(ligne);
  });

  if (!(rapport.checks || []).length) {
    const vide = document.createElement("div");
    vide.className = "health-empty";
    vide.textContent = "Aucun controle disponible.";
    liste.appendChild(vide);
  }

  resume.className = healthSummaryClass(rapport.state);
  resume.textContent = HEALTH_STATE_LABELS[rapport.state] || rapport.label_state || rapport.state;
  renderGlobalState(rapport);
  renderBetaApps(rapport);
  // Le mode simple reprend ce rapport tel quel : aucune lecture en plus.
  renderSimpleMode(rapport);
  if (lu) {
    const heure = rapport.generated_at ? rapport.generated_at.slice(11, 19) : "";
    lu.textContent = `${rapport.summary || ""}${heure ? ` (lu a ${heure})` : ""}`;
    lu.className =
      rapport.state === "blocked"
        ? "health-last health-last--blocked"
        : rapport.state === "attention"
          ? "health-last health-last--attention"
          : "health-last";
  }
}

eel.expose(refreshHealthPanel);
async function refreshHealthPanel() {
  const liste = document.getElementById("healthChecks");
  if (!liste) return null;
  if (currentMode === "local") {
    resetHealthPanel("Le centre de controle est disponible uniquement en mode Serveur SSH.");
    return null;
  }
  if (!sshConnected) {
    resetHealthPanel("Non lu : connexion SSH requise.");
    return null;
  }

  const request = ++healthRequest;
  const resume = document.getElementById("healthSummary");
  if (resume) {
    resume.className = "badge health-summary";
    resume.textContent = "Lecture...";
  }
  simpleUnknownMessage = "Lecture de l'état en cours…";
  renderSimpleMode(null);
  const lu = document.getElementById("healthLastRead");
  if (lu) lu.textContent = "Lecture des controles...";

  let rapport;
  try {
    rapport = await eel.health_report()();
  } catch (e) {
    if (request !== healthRequest) return null;
    resetHealthPanel("Lecture impossible : " + e);
    return null;
  }
  if (request !== healthRequest) return null;
  if (!rapport || rapport.error) {
    resetHealthPanel((rapport && rapport.error) || "Lecture impossible.");
    return null;
  }
  lastHealthReport = rapport;
  renderHealthReport(rapport);
  if (typeof refreshEntretien === "function") refreshEntretien();
  if (typeof refreshOutils === "function") refreshOutils();
  if (document.body.classList.contains("mode-simple")) refreshSimpleRepairs();
  return rapport;
}

/* ─── Canal beta : commit deploye et etat des cinq apps ─── */

const BETA_VIEW_IDS = FABSUITE_APP_IDS;
let betaStatusLoaded = false;

function resetBetaCard() {
  betaStatusLoaded = false;
  simpleChannels = null;
  setSimpleChannel("");
  renderSimpleVersions();
  const badge = document.getElementById("betaStateBadge");
  if (badge) {
    badge.className = "badge maintenance-badge";
    badge.textContent = "NON LU";
  }
  maintenanceSet("betaCommit", "Commit d\u00e9ploy\u00e9 : non lu.");
  const tbody = document.getElementById("betaAppsRows");
  if (tbody) {
    tbody.innerHTML =
      '<tr><td colspan="3" class="text-muted">Non lu. Ouvre Sant\u00e9 puis clique sur V\u00e9rifier.</td></tr>';
  }
  setActionCard("healthBetaValue", "healthBetaDetail", "Non lu", "Stable ou b\u00eata");
}

function renderBetaApps(rapport) {
  const tbody = document.getElementById("betaAppsRows");
  if (!tbody) return;
  const lignes = rapport
    ? (rapport.checks || []).filter(c => String(c.id || "").startsWith("container-"))
    : [];
  if (!lignes.length) {
    tbody.innerHTML =
      '<tr><td colspan="3" class="text-muted">Non lu. Ouvre Sant\u00e9 puis clique sur V\u00e9rifier.</td></tr>';
    return;
  }
  tbody.innerHTML = "";
  lignes.forEach(controle => {
    const tr = document.createElement("tr");
    const nom = String(controle.label || controle.id).replace(/^Conteneur /, "");
    tr.innerHTML =
      `<td>${esc(nom)}</td>` +
      `<td><span class="health-state health-state--${esc(controle.state)}">` +
      `${esc(controle.label_state || controle.state)}</span></td>` +
      `<td>${esc(controle.cause || controle.detail || "")}</td>`;
    tbody.appendChild(tr);
  });
}

async function refreshBetaStatus() {
  const badge = document.getElementById("betaStateBadge");
  if (currentMode === "local" || !sshConnected) {
    resetBetaCard();
    setActionCard("healthBetaValue", "healthBetaDetail", "Non lu", "Serveur SSH requis");
    return;
  }
  if (badge) badge.textContent = "LECTURE...";
  let etat;
  try {
    etat = await eel.beta_status()();
  } catch (e) {
    etat = { error: String(e) };
  }
  if (!etat || etat.error) {
    const message = (etat && etat.error) || "Lecture impossible.";
    simpleChannels = null;
    setSimpleChannel("");
    renderSimpleVersions();
    setActionCard("healthBetaValue", "healthBetaDetail", "Indisponible", message);
    maintenanceSet("betaCommit", "Commit d\u00e9ploy\u00e9 : " + message);
    if (badge) {
      badge.className = "badge maintenance-badge";
      badge.textContent = "INCONNU";
    }
    return;
  }
  betaStatusLoaded = true;
  const actif = Number(etat.beta_containers) > 0;
  setSimpleChannelsFromStatus(etat);
  setSimpleChannel(actif ? "bêta" : "stable");
  setActionCard(
    "healthBetaValue", "healthBetaDetail",
    actif ? "B\u00eata active" : "Stable",
    actif ? "La b\u00eata tourne \u00e0 c\u00f4t\u00e9 du stable" : "Aucun conteneur b\u00eata"
  );
  if (badge) {
    badge.className = "badge " + (actif ? "maintenance-warn" : "maintenance-ok");
    badge.textContent = actif ? "B\u00caTA ACTIVE" : "STABLE";
  }
  const betaCommit = etat.beta_commit || "inconnu";
  const branche = etat.beta_branch ? ` (${etat.beta_branch})` : "";
  const stableCommit = etat.stable_commit || "inconnu";
  maintenanceSet(
    "betaCommit",
    `Commit d\u00e9ploy\u00e9 \u2014 b\u00eata : ${betaCommit}${branche} \u00b7 stable : ${stableCommit}.`
  );
  renderBetaApps(lastHealthReport);
}

/* ─── Domaine public : champ, apercu et validation ─── */

// FabHome est le portail d'entree : son adresse porte son nom, pas celui de
// la suite. Les quatre autres applications gardent le leur.
const DOMAINE_APPS = FABSUITE_APPS.map(app => [app.id, app.label]);

// Prefixe deja present dans une valeur enregistree, retire avant la deduction.
// Il ne produit jamais d'adresse affichee : l'ancien nom est mort.
const DOMAINE_PREFIXES_RETIRES = ["fabsuite"];

function domaineNormalise(valeur) {
  let texte = String(valeur || "").trim().toLowerCase();
  if (texte.includes("://")) texte = texte.split("://")[1];
  texte = texte.split(/[/?#]/)[0];
  return texte.replace(/\.$/, "");
}

function domaineErreur(valeur) {
  const texte = String(valeur || "").trim();
  if (!texte) return "";
  if (texte.includes("://")) {
    return "Retire http:// ou https:// : écris seulement le nom de domaine, par exemple mawheart.fr.";
  }
  if (/\s/.test(texte)) return "Retire les espaces : un nom de domaine n'en contient pas.";
  if (texte.includes("/")) {
    return "Retire le / : écris seulement le nom de domaine, sans chemin.";
  }
  if (texte.includes(":")) {
    return "Retire le port : écris seulement le nom de domaine, sans « : ».";
  }
  const normalise = domaineNormalise(texte);
  const libelles = normalise.split(".");
  const valide =
    normalise.length <= 253 &&
    libelles.length >= 2 &&
    !libelles.every(libelle => /^[0-9]+$/.test(libelle)) &&
    libelles.every(libelle => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(libelle));
  if (!valide) {
    return (
      "Nom de domaine invalide. Utilise des lettres, des chiffres et des " +
      "traits d'union, avec au moins un point (par exemple mawheart.fr)."
    );
  }
  return "";
}

function domaineAdresses(valeur) {
  const base = domaineNormalise(valeur);
  return DOMAINE_APPS.map(([sous, nom]) => {
    if (!base) return [nom, "adresse locale (IP et port)"];
    let hote = base;
    // Une valeur deja prefixee par l'ancien nom est ramenee au domaine nu.
    DOMAINE_PREFIXES_RETIRES.forEach(ancien => {
      if (hote === ancien || hote.startsWith(ancien + ".")) {
        hote = hote.slice(ancien.length).replace(/^\./, "");
      }
    });
    if (!hote) return [nom, "adresse locale (IP et port)"];
    hote = hote === sous || hote.startsWith(sous + ".") ? hote : `${sous}.${hote}`;
    return [nom, `https://${hote}`];
  });
}

function updateDomainPreview(valeur) {
  const erreur = document.getElementById("healthConfigDomaineErreur");
  if (erreur) {
    const message = domaineErreur(valeur);
    erreur.textContent = message ? "Erreur : " + message : "";
  }
  const apercu = document.getElementById("healthConfigDomaineApercu");
  if (!apercu) return;
  apercu.innerHTML = "";
  if (!domaineNormalise(valeur)) {
    const note = document.createElement("div");
    note.textContent =
      "Domaine vide : les cinq applications gardent leurs adresses locales " +
      "(IP et port). C'est un cas normal.";
    apercu.appendChild(note);
  }
  domaineAdresses(valeur).forEach(([nom, url]) => {
    const ligne = document.createElement("div");
    ligne.textContent = `${nom} : ${url}`;
    apercu.appendChild(ligne);
  });
}

function appendDomainField(zone) {
  const groupe = document.createElement("div");
  groupe.className = "health-config-field";
  // Bloc identifiable : le mode « Nom de domaine » seul l'affiche.
  groupe.id = "healthConfigDomaineBloc";
  const etiquette = document.createElement("label");
  etiquette.textContent = "Domaine public des applications";
  etiquette.htmlFor = "healthConfig-FABSUITE_DOMAINE";
  const entree = document.createElement("input");
  entree.className = "form-control form-control-sm";
  entree.id = "healthConfig-FABSUITE_DOMAINE";
  entree.type = "text";
  entree.placeholder = "mawheart.fr";
  entree.autocomplete = "off";
  entree.dataset.healthKey = "FABSUITE_DOMAINE";

  // Jamais de valeur inventee : sans lecture, le champ reste vide et desactive.
  domainLoaded = Boolean(lastHealthReport) && !lastHealthReport.env_error;
  if (domainLoaded) entree.value = lastHealthReport.domaine || "";
  else entree.disabled = true;
  domainOriginal = domainLoaded ? entree.value : "";

  const code = document.createElement("div");
  code.className = "health-config-key";
  code.textContent = "FABSUITE_DOMAINE";

  const aide = document.createElement("div");
  aide.className = "health-config-key";
  aide.textContent = domainLoaded
    ? "Écris seulement le nom, sans http:// ni /. Laisse vide pour revenir aux adresses locales."
    : "Le fichier d'environnement n'a pas pu être lu : le domaine actuel n'est pas connu. " +
      "Ferme cette fenêtre et clique sur « Reparer l'environnement ».";

  const erreur = document.createElement("div");
  erreur.className = "small mt-1 text-danger";
  erreur.id = "healthConfigDomaineErreur";
  erreur.setAttribute("role", "alert");

  const titreApercu = document.createElement("div");
  titreApercu.className = "health-config-key mt-2";
  titreApercu.textContent = "Adresses qui seront utilisées :";
  const apercu = document.createElement("div");
  apercu.className = "health-config-key";
  apercu.id = "healthConfigDomaineApercu";

  groupe.append(etiquette, entree, code, aide, erreur, titreApercu, apercu);
  // Dans le document avant le premier rendu : sinon getElementById rend null
  // et l'apercu reste vide a l'ouverture.
  zone.appendChild(groupe);

  if (!domainLoaded) {
    const reparer = document.createElement("button");
    reparer.type = "button";
    reparer.className = "btn btn-outline-secondary btn-sm mt-2";
    reparer.dataset.healthAction = "repair-env";
    reparer.textContent = "Reparer l'environnement";
    groupe.appendChild(reparer);
    updateDomainPreview("");
  } else {
    entree.addEventListener("input", () => updateDomainPreview(entree.value));
    updateDomainPreview(entree.value);
  }
  return groupe;
}

function montrerBloc(element, visible) {
  if (!element) return;
  // On masque, on ne supprime pas : la valeur saisie reste dans le champ et
  // revient intacte si l'operateur rebascule de mode.
  if (visible) element.classList.remove("d-none");
  else element.classList.add("d-none");
  element.dataset.masque = visible ? "0" : "1";
}

function noteModeInstallation() {
  if (expositionMode === "domaine") {
    return (
      "Les cinq adresses suivent le domaine public. Les noms DNS et le " +
      "certificat restent à ta charge."
    );
  }
  if (expositionMode === "https-local") {
    return (
      "HTTPS local : le serveur fabrique et renouvelle le certificat. " +
      "Le certificat de l'établissement ci-dessous est facultatif."
    );
  }
  const entree = document.getElementById("healthConfig-FABSUITE_DOMAINE");
  const domaine = entree ? (entree.value || "").trim() : "";
  if (domaine) {
    return (
      "Adresses locales (IP et port). Un domaine est encore enregistré : " +
      "les applications le gardent tant qu'il n'est pas vidé dans « Nom de domaine »."
    );
  }
  return "Adresses locales (IP et port). Aucun domaine, aucun certificat : c'est le mode par défaut.";
}

/** Applique les deux choix : champs utiles visibles, les autres masqués. */
function appliquerModeInstallation() {
  document.querySelectorAll("[data-exposition-mode]").forEach(bouton => {
    const actif = bouton.dataset.expositionMode === expositionMode;
    if (actif) bouton.classList.add("actif");
    else bouton.classList.remove("actif");
    bouton.setAttribute("aria-pressed", actif ? "true" : "false");
  });
  montrerBloc(document.getElementById("healthConfigDomaineBloc"), expositionMode === "domaine");
  montrerBloc(
    document.getElementById("healthConfigTlsCustom"),
    expositionMode === "https-local"
  );
  montrerBloc(document.getElementById("healthConfigOidcFields"), connexionMode === "sso");
  const note = document.getElementById("healthConfigModeNote");
  if (note) note.textContent = noteModeInstallation();
}

/** Certificat de l'établissement : deux fichiers envoyés au serveur.
 *  La clé part par SFTP et n'est jamais lue, affichée ni journalisée. */
function appendCustomTlsField(zone) {
  const bloc = document.createElement("div");
  bloc.className = "health-config-field health-mode-block";
  bloc.id = "healthConfigTlsCustom";

  const titre = document.createElement("div");
  titre.className = "health-config-key mt-2";
  titre.textContent =
    "Certificat de l'établissement (facultatif) : remplace le certificat fabriqué par le serveur.";
  bloc.appendChild(titre);

  [
    ["cert", "Certificat (PEM)", "healthTlsCertPath"],
    ["key", "Clé privée (PEM)", "healthTlsKeyPath"],
  ].forEach(([genre, libelle, id]) => {
    const groupe = document.createElement("div");
    groupe.className = "health-config-field";
    const etiquette = document.createElement("label");
    etiquette.textContent = libelle;
    etiquette.htmlFor = id;
    const entree = document.createElement("input");
    entree.className = "form-control form-control-sm";
    entree.id = id;
    entree.type = "text";
    entree.autocomplete = "off";
    entree.placeholder = "Chemin sur ce poste";
    const bouton = document.createElement("button");
    bouton.type = "button";
    bouton.className = "btn btn-outline-secondary btn-sm mt-1";
    bouton.textContent = "Choisir le fichier";
    bouton.addEventListener("click", async () => {
      try {
        const reponse = await eel.choose_tls_file(genre)();
        if (reponse && reponse.path) entree.value = reponse.path;
        else if (reponse && reponse.error) {
          show_alert("Fichier non choisi", reponse.error);
        }
      } catch (e) {
        show_alert("Fichier non choisi", "Erreur : " + e);
      }
    });
    groupe.append(etiquette, entree, bouton);
    bloc.appendChild(groupe);
  });

  const aide = document.createElement("div");
  aide.className = "health-config-key";
  aide.textContent =
    "Le certificat et sa clé doivent aller ensemble. Ils sont envoyés au serveur, " +
    "puis Caddy les utilise. La clé n'est jamais affichée ni écrite dans le journal.";
  bloc.appendChild(aide);

  const importer = document.createElement("button");
  importer.type = "button";
  importer.className = "btn btn-outline-primary btn-sm mt-1";
  importer.id = "healthTlsImport";
  importer.textContent = "Installer et activer ce certificat";
  importer.addEventListener("click", async () => {
    const cert = document.getElementById("healthTlsCertPath");
    const key = document.getElementById("healthTlsKeyPath");
    const resultat = document.getElementById("healthTlsImportResult");
    const certPath = cert ? (cert.value || "").trim() : "";
    const keyPath = key ? (key.value || "").trim() : "";
    if (!certPath || !keyPath) {
      show_alert(
        "Fichiers manquants",
        "Choisis le certificat et sa clé privée avant d'installer."
      );
      return;
    }
    importer.disabled = true;
    importer.textContent = "Envoi en cours…";
    if (resultat) {
      resultat.className = "health-config-key mt-1";
      resultat.textContent = "Envoi du certificat au serveur…";
    }
    try {
      const reponse = await eel.import_tls_certificate(certPath, keyPath)();
      if (!reponse || reponse.ok === false) {
        if (resultat) {
          resultat.className = "health-config-key mt-1 text-danger";
          resultat.textContent = (reponse && reponse.error) || "L'import a échoué.";
        }
        return;
      }
      if (resultat) {
        resultat.className = "health-config-key mt-1";
        resultat.textContent =
          (reponse.message || "Le certificat est installé.") +
          (reponse.fingerprint ? " Empreinte : " + reponse.fingerprint : "");
      }
      refreshSimpleSetup();
      if (typeof refreshHealthPanel === "function") refreshHealthPanel();
    } catch (e) {
      if (resultat) {
        resultat.className = "health-config-key mt-1 text-danger";
        resultat.textContent = "Erreur : " + e;
      }
    } finally {
      importer.disabled = false;
      importer.textContent = "Installer et activer ce certificat";
    }
  });
  bloc.appendChild(importer);

  const resultat = document.createElement("div");
  resultat.className = "health-config-key mt-1";
  resultat.id = "healthTlsImportResult";
  bloc.appendChild(resultat);

  zone.appendChild(bloc);
}

/** Ligne « Connexion » et bande « Exposition » de la fenetre de configuration. */
function appendModeChooser(zone) {
  const connexion = document.createElement("div");
  connexion.className = "health-config-field health-mode-block";
  const etiquette = document.createElement("label");
  etiquette.textContent = "Connexion";
  etiquette.htmlFor = "healthConfigConnexion";
  const select = document.createElement("select");
  select.className = "form-select form-select-sm";
  select.id = "healthConfigConnexion";
  CONNEXION_CHOICES.forEach(([valeur, libelle]) => {
    const option = document.createElement("option");
    option.value = valeur;
    option.textContent = libelle;
    select.appendChild(option);
  });
  select.value = connexionMode;
  select.addEventListener("change", () => {
    connexionMode = select.value;
    appliquerModeInstallation();
  });
  const aideConnexion = document.createElement("div");
  aideConnexion.className = "health-config-key";
  aideConnexion.textContent =
    "Une seule méthode à la fois. Le compte local reste la porte de secours.";
  connexion.append(etiquette, select, aideConnexion);
  zone.appendChild(connexion);

  const exposition = document.createElement("div");
  exposition.className = "health-config-field health-mode-block";
  const titre = document.createElement("div");
  titre.className = "health-mode-title";
  titre.textContent = "Exposition";
  const bande = document.createElement("div");
  bande.className = "health-mode-row";
  bande.setAttribute("role", "group");
  bande.setAttribute("aria-label", "Exposition des applications");
  EXPOSITION_CHOICES.forEach(([valeur, libelle]) => {
    const bouton = document.createElement("button");
    bouton.type = "button";
    bouton.className = "health-mode-btn";
    bouton.dataset.expositionMode = valeur;
    bouton.textContent = libelle;
    bouton.addEventListener("click", () => {
      expositionMode = valeur;
      expositionTouched = true;
      appliquerModeInstallation();
    });
    bande.appendChild(bouton);
  });
  const note = document.createElement("div");
  note.className = "health-config-key mt-1";
  note.id = "healthConfigModeNote";
  exposition.append(titre, bande, note);
  zone.appendChild(exposition);
}

/** Amene l'operateur sur le champ du domaine public, dans la fenetre ouverte. */
function focusDomainField() {
  const entree = document.getElementById("healthConfig-FABSUITE_DOMAINE");
  if (!entree) return;
  if (typeof entree.scrollIntoView === "function") {
    entree.scrollIntoView({ block: "center" });
  }
  if (typeof entree.focus === "function") entree.focus();
  entree.classList.add("domaine-mis-en-avant");
  setTimeout(() => entree.classList.remove("domaine-mis-en-avant"), 2000);
}

function openHealthConfig(mode, options) {
  const config = HEALTH_CONFIG[mode];
  if (!config) return;
  const choix = options || {};
  healthConfigMode = mode;
  document.getElementById("healthConfigTitle").textContent = config.title;
  document.getElementById("healthConfigHint").textContent = config.hint;
  const fichier = lastHealthReport && lastHealthReport.env_file;
  document.getElementById("healthConfigFile").textContent = fichier
    ? "Fichier serveur : " + fichier + " (une copie horodatee est gardee avant ecriture)."
    : `Fichier serveur : ${FABSUITE_ENV_FILE} (une copie horodatee est gardee avant ecriture).`;

  const zone = document.getElementById("healthConfigFields");
  zone.innerHTML = "";

  // Etat de depart : ce que le fichier dit, jamais une valeur inventee. Une
  // installation sans FABSUITE_EXPOSITION est lue par deduction : domaine
  // renseigne = mode domaine, sinon local.
  if (lastHealthReport && !lastHealthReport.env_error) {
    connexionMode = lastHealthReport.oidc_enabled ? "sso" : "local";
    expositionMode =
      lastHealthReport.exposition || (lastHealthReport.domaine ? "domaine" : "local");
  } else {
    connexionMode = "local";
    expositionMode = "local";
  }
  if (choix.exposition) expositionMode = choix.exposition;
  expositionTouched = false;

  if (config.modes) {
    // Le choix de la connexion, de l'exposition et du domaine se fait
    // désormais dans le mode simple, par version. Ici : résumé en lecture et
    // lien vers le mode simple ; les réparations restent en mode avancé.
    const resume = document.createElement("div");
    resume.className = "health-config-field";
    resume.id = "healthConfigSimpleSummary";
    const titre = document.createElement("div");
    titre.className = "health-config-key";
    const etat = lastHealthReport && !lastHealthReport.env_error ? lastHealthReport : null;
    const lignes = [];
    lignes.push("Connexion : " + (etat && etat.oidc_enabled ? "Un compte pour tout le monde" : "Compte admin local"));
    lignes.push("Exposition : " + ((etat && etat.exposition) || "non lue"));
    lignes.push("Domaine : " + ((etat && etat.domaine) || "aucun"));
    titre.textContent = lignes.join(" · ");
    const lien = document.createElement("button");
    lien.type = "button";
    lien.className = "btn btn-outline-primary btn-sm mt-2";
    lien.id = "healthConfigGoSimple";
    lien.textContent = "Changer dans le mode simple";
    lien.addEventListener("click", () => {
      const modale = document.getElementById("healthConfigModal");
      if (modale && bootstrap.Modal) {
        const instance = bootstrap.Modal.getInstance(modale);
        if (instance) instance.hide();
      }
      ouvrirReglagesModeSimple("simpleSetup");
    });
    resume.append(titre, lien);
    zone.appendChild(resume);
    getModal("healthConfigModal").show();
    return;
  }

  // Les champs OIDC vivent dans un bloc : « Compte local » le masque sans
  // retirer les valeurs deja saisies.
  let cible = zone;

  config.fields.forEach(champ => {
    const groupe = document.createElement("div");
    groupe.className = "health-config-field";
    const etiquette = document.createElement("label");
    etiquette.textContent = champ.label;
    etiquette.htmlFor = "healthConfig-" + champ.key;
    const entree = document.createElement("input");
    entree.className = "form-control form-control-sm";
    entree.id = "healthConfig-" + champ.key;
    entree.type = champ.type || "text";
    entree.placeholder = champ.placeholder || "";
    entree.autocomplete = "off";
    entree.dataset.healthKey = champ.key;
    const code = document.createElement("div");
    code.className = "health-config-key";
    code.textContent = champ.key;
    groupe.append(etiquette, entree, code);
    cible.appendChild(groupe);
  });

  if (config.domainField) appendDomainField(zone);

  if (config.extras) appendNotifySettings(zone);

  if (config.modes) appliquerModeInstallation();

  getModal("healthConfigModal").show();
  if (choix.focusDomaine) focusDomainField();
}

/* ─── Notifications : format, mention, aperçu et test (P46) ─── */

function appendNotifySettings(zone) {
  notifyFormatTouched = false;
  notifySettingsLoaded = false;
  notifySettingsLoad = null;

  // Format du webhook.
  const groupeFormat = document.createElement("div");
  groupeFormat.className = "health-config-field";
  const etiquetteFormat = document.createElement("label");
  etiquetteFormat.textContent = "Format du webhook";
  etiquetteFormat.htmlFor = "healthNotifyFormat";
  const selectFormat = document.createElement("select");
  selectFormat.className = "form-select form-select-sm";
  selectFormat.id = "healthNotifyFormat";
  [
    ["generic", "JSON générique (rétrocompatible)"],
    ["discord", "Discord (champ content)"],
    ["slack", "Slack (champ text)"],
  ].forEach(([valeur, libelle]) => {
    const option = document.createElement("option");
    option.value = valeur;
    option.textContent = libelle;
    selectFormat.appendChild(option);
  });
  selectFormat.value = "generic";
  selectFormat.addEventListener("change", () => {
    notifyFormatTouched = true;
    updateNotifyFormatHint();
  });
  const aideFormat = document.createElement("div");
  aideFormat.className = "health-config-key";
  aideFormat.id = "healthNotifyFormatHint";
  aideFormat.textContent = "Le format d'origine (JSON générique) reste le défaut.";
  groupeFormat.append(etiquetteFormat, selectFormat, aideFormat);
  zone.appendChild(groupeFormat);

  // Prefixe et suffixe libres autour du message automatique.
  [
    ["healthNotifyPrefix", "FABSUITE_NOTIFY_PREFIX", "Préfixe du message (facultatif)"],
    ["healthNotifySuffix", "FABSUITE_NOTIFY_SUFFIX", "Suffixe du message (facultatif)"],
  ].forEach(([id, cle, libelle]) => {
    const groupeTexte = document.createElement("div");
    groupeTexte.className = "health-config-field";
    const etiquette = document.createElement("label");
    etiquette.textContent = libelle;
    etiquette.htmlFor = id;
    const entree = document.createElement("input");
    entree.className = "form-control form-control-sm";
    entree.id = id;
    entree.type = "text";
    entree.maxLength = 200;
    entree.autocomplete = "off";
    entree.placeholder = "Texte affiché avant ou après le message automatique";
    const code = document.createElement("div");
    code.className = "health-config-key";
    code.textContent = cle;
    groupeTexte.append(etiquette, entree, code);
    zone.appendChild(groupeTexte);
  });

  // Mention optionnelle, jamais active par defaut.
  const groupeMention = document.createElement("div");
  groupeMention.className = "health-config-field";
  const ligneMention = document.createElement("div");
  ligneMention.className = "form-check health-config-toggle";
  const caseMention = document.createElement("input");
  caseMention.className = "form-check-input";
  caseMention.type = "checkbox";
  caseMention.id = "healthNotifyMentionEnabled";
  caseMention.checked = false;
  const etiquetteMention = document.createElement("label");
  etiquetteMention.className = "form-check-label";
  etiquetteMention.htmlFor = "healthNotifyMentionEnabled";
  etiquetteMention.textContent = "Mentionner une équipe à l'heure de la panne";
  ligneMention.append(caseMention, etiquetteMention);

  const selectMention = document.createElement("select");
  selectMention.className = "form-select form-select-sm mt-1";
  selectMention.id = "healthNotifyMention";
  selectMention.disabled = true;
  [
    ["everyone", "@everyone (toute l'équipe)"],
    ["here", "@here (personnes en ligne)"],
  ].forEach(([valeur, libelle]) => {
    const option = document.createElement("option");
    option.value = valeur;
    option.textContent = libelle;
    selectMention.appendChild(option);
  });
  caseMention.addEventListener("change", () => {
    selectMention.disabled = !caseMention.checked;
  });

  const rappelMention = document.createElement("div");
  rappelMention.className = "health-config-key";
  rappelMention.textContent =
    "Une mention réveille tout le monde à l'heure de la panne. " +
    "Le message de test, lui, n'envoie jamais de mention réelle : elle y apparaît en texte brut.";
  groupeMention.append(ligneMention, selectMention, rappelMention);
  zone.appendChild(groupeMention);

  // Aperçu et test : le texte exact, puis un envoi réel.
  const actions = document.createElement("div");
  actions.className = "d-flex flex-wrap gap-2 mt-2";
  const boutonApercu = document.createElement("button");
  boutonApercu.type = "button";
  boutonApercu.className = "btn btn-outline-secondary btn-sm";
  boutonApercu.id = "healthNotifyPreviewBtn";
  boutonApercu.textContent = "Voir l'aperçu";
  // Inactif tant que la configuration enregistree n'est pas lue : un clic trop
  // tot envoyait un format devine (generic) vers le webhook.
  boutonApercu.disabled = true;
  boutonApercu.addEventListener("click", showNotifyPreview);
  const boutonTest = document.createElement("button");
  boutonTest.type = "button";
  boutonTest.className = "btn btn-outline-primary btn-sm";
  boutonTest.id = "healthNotifyTest";
  boutonTest.textContent = "Envoyer une alerte de test";
  boutonTest.disabled = true;
  boutonTest.addEventListener("click", sendNotifyTest);
  actions.append(boutonApercu, boutonTest);

  const apercu = document.createElement("pre");
  apercu.className = "maintenance-log d-none mt-2 mb-0";
  apercu.id = "healthNotifyPreview";
  apercu.style.maxHeight = "200px";

  const resultatTest = document.createElement("div");
  resultatTest.className = "small mt-1";
  resultatTest.id = "healthNotifyTestResult";

  const noteApercu = document.createElement("div");
  noteApercu.className = "text-muted small mt-1";
  noteApercu.textContent =
    "L'aperçu et le test utilisent les valeurs affichées ici, même avant " +
    "l'enregistrement. Enregistre pour que les alertes automatiques les utilisent aussi.";

  // Ce que le serveur a enregistre, en clair et sans l'adresse : la ligne est
  // relue a chaque ouverture de la fenetre et a chaque connexion.
  const etatEnregistre = document.createElement("p");
  etatEnregistre.className = "health-config-saved small mt-2 mb-0";
  etatEnregistre.id = "healthNotifySavedState";
  etatEnregistre.textContent = "Lecture de la configuration enregistrée...";

  zone.append(actions, apercu, resultatTest, etatEnregistre, noteApercu);

  const url = document.getElementById("healthConfig-FABSUITE_NOTIFY_WEBHOOK_URL");
  if (url) url.addEventListener("input", autoDetectNotifyFormat);

  const attenteFormat = document.getElementById("healthNotifyFormatHint");
  if (attenteFormat) attenteFormat.textContent = "Lecture de la configuration enregistrée...";
  notifySettingsLoad = fillNotifySettings();
}

function updateNotifyFormatHint() {
  const select = document.getElementById("healthNotifyFormat");
  const aide = document.getElementById("healthNotifyFormatHint");
  if (!select || !aide) return;
  const valeur = select.value;
  if (valeur === "discord") {
    aide.textContent =
      "Discord : le message part dans le champ « content ». " +
      "L'URL doit être un webhook discord.com/api/webhooks.";
  } else if (valeur === "slack") {
    aide.textContent =
      "Slack : le message part dans le champ « text » (URL hooks.slack.com).";
  } else {
    aide.textContent =
      "JSON générique : service, statut, code, hôte et message, comme avant. " +
      "Si ton webhook est un webhook Discord, choisis Discord : il refuse un message vide (HTTP 400).";
  }
  const entree = document.getElementById("healthConfig-FABSUITE_NOTIFY_WEBHOOK_URL");
  const detecte = notifyFormatFromUrl(entree ? entree.value : "");
  if (detecte && detecte !== valeur) {
    aide.textContent +=
      ` URL ${NOTIFY_FORMAT_LABELS[detecte]} détectée : choisis ${NOTIFY_FORMAT_LABELS[detecte]} pour que le message soit accepté.`;
  }
}

function autoDetectNotifyFormat() {
  const select = document.getElementById("healthNotifyFormat");
  const entree = document.getElementById("healthConfig-FABSUITE_NOTIFY_WEBHOOK_URL");
  if (!select || !entree) return;
  const detecte = notifyFormatFromUrl(entree.value);
  if (detecte && !notifyFormatTouched) select.value = detecte;
  updateNotifyFormatHint();
}

async function fillNotifySettings() {
  let etat = null;
  try {
    etat = await eel.notify_status()();
  } catch (e) {
    etat = null;
  }
  const select = document.getElementById("healthNotifyFormat");
  if (!select) return; // modale fermee entre-temps
  if (!etat || etat.error) {
    // La lecture a echoue : l'ecran ne montre pas l'etat du serveur. Le test
    // repart donc sans selection (le helper relit le fichier) et l'ecran dit
    // pourquoi, au lieu d'afficher « JSON générique » comme si c'etait la
    // configuration enregistree.
    notifySettingsLoaded = false;
    updateNotifyFormatHint();
    renderNotifySavedState(
      "Configuration enregistrée non lue sur le serveur.",
      "text-danger"
    );
    const aide = document.getElementById("healthNotifyFormatHint");
    if (aide) {
      aide.textContent =
        "Configuration enregistrée non lue (" +
        ((etat && etat.error) || "réponse vide") +
        "). L'aperçu et le test utilisent la configuration du serveur, pas cet écran.";
    }
    enableNotifyActions();
    return;
  }
  notifySettingsLoaded = true;
  const format = ["discord", "slack", "generic"].includes(etat.format)
    ? etat.format
    : "generic";
  select.value = format;
  // Un format enregistre est un choix explicite : la detection d'URL ne
  // l'ecrase pas.
  notifyFormatTouched = format !== "generic";

  const prefixe = document.getElementById("healthNotifyPrefix");
  if (prefixe) prefixe.value = etat.prefix || "";
  const suffixe = document.getElementById("healthNotifySuffix");
  if (suffixe) suffixe.value = etat.suffix || "";

  // Les URL et adresses ne sont jamais relues (secrets) : le champ reste vide
  // mais dit qu'une cible est deja enregistree, pour qu'elle ne semble pas
  // avoir disparu.
  const url = document.getElementById("healthConfig-FABSUITE_NOTIFY_WEBHOOK_URL");
  if (url && etat.webhook) {
    url.placeholder = "Webhook déjà enregistré — laisser vide pour le garder";
  }
  const mail = document.getElementById("healthConfig-FABSUITE_NOTIFY_EMAIL");
  if (mail && etat.email) {
    mail.placeholder = "Adresse déjà enregistrée — laisser vide pour la garder";
  }

  const mentionValue = ["everyone", "here"].includes(etat.mention)
    ? etat.mention
    : "none";
  const caseMention = document.getElementById("healthNotifyMentionEnabled");
  const selectMention = document.getElementById("healthNotifyMention");
  if (caseMention) caseMention.checked = mentionValue !== "none";
  if (selectMention) {
    selectMention.value = mentionValue === "here" ? "here" : "everyone";
    selectMention.disabled = mentionValue === "none";
  }
  updateNotifyFormatHint();
  const enregistre = notifySavedState(etat);
  renderNotifySavedState(
    enregistre.text,
    enregistre.ok ? "text-success" : "text-muted"
  );
  enableNotifyActions();
}

function renderNotifySavedState(texte, classe) {
  const el = document.getElementById("healthNotifySavedState");
  if (!el) return;
  el.className =
    "health-config-saved small mt-2 mb-0" + (classe ? " " + classe : "");
  el.textContent = texte;
}

function enableNotifyActions() {
  const boutonTest = document.getElementById("healthNotifyTest");
  if (boutonTest) boutonTest.disabled = false;
  const boutonApercu = document.getElementById("healthNotifyPreviewBtn");
  if (boutonApercu) boutonApercu.disabled = false;
}

// Attend la lecture de la configuration enregistree avant de construire une
// selection : sans cela, un clic juste apres l'ouverture envoyait le format
// affiche par defaut (generic) alors que le fichier disait Discord.
async function waitNotifySettings() {
  if (!notifySettingsLoad) return;
  try {
    await notifySettingsLoad;
  } catch (e) {
    // L'echec est deja explique dans la modale : le test repart sans selection.
  }
}

async function showNotifyPreview() {
  const bloc = document.getElementById("healthNotifyPreview");
  if (!bloc) return;
  bloc.classList.remove("d-none");
  bloc.textContent = "Lecture de la configuration enregistrée...";
  await waitNotifySettings();
  bloc.textContent = "Lecture de l'aperçu...";
  let reponse;
  try {
    reponse = await eel.notify_preview(currentNotifySelection())();
  } catch (e) {
    bloc.textContent = "Aperçu impossible : " + e;
    return;
  }
  if (!reponse || reponse.error) {
    bloc.textContent =
      (reponse && reponse.error) || "Aperçu impossible : aucune configuration enregistrée.";
    return;
  }
  const entete = reponse.unsaved
    ? `Aperçu de la sélection en cours — pas encore enregistrée\nFormat : ${notifyFormatLabel(reponse.format)}`
    : `Format : ${notifyFormatLabel(reponse.format)}`;
  bloc.textContent = `${entete}\n\n${reponse.text || "(message vide)"}`;
}

async function sendNotifyTest() {
  const zone = document.getElementById("healthNotifyTestResult");
  if (!zone) return;
  const rafraichir = () => {
    refreshNotificationState();
    refreshHealthPanel();
  };
  zone.className = "small mt-1 text-muted";
  zone.textContent = "Lecture de la configuration enregistrée...";
  // Un test ne part jamais avec un format devine : on attend la lecture
  // serveur, sinon le format affiche par defaut (generic) remplace celui du
  // fichier et Discord repond 400.
  await waitNotifySettings();
  zone.textContent = "Envoi du message de test...";
  let reponse;
  try {
    reponse = await eel.notify_test(currentNotifySelection())();
  } catch (e) {
    zone.className = "small mt-1 text-danger";
    zone.textContent = "Test impossible : " + e;
    rafraichir();
    return;
  }
  if (reponse && reponse.error) {
    rafraichir();
    const sansCible = /aucune cible/i.test(reponse.error);
    zone.className = "small mt-1 text-danger";
    zone.textContent = sansCible
      ? reponse.error +
        " Renseigne l'URL du webhook ou l'adresse e-mail, enregistre, puis relance le test."
      : reponse.error;
    return;
  }
  if (reponse && reponse.ok) {
    zone.className = "small mt-1 text-success";
    zone.textContent =
      "Test envoyé" +
      (reponse.http_code ? ` (HTTP ${reponse.http_code})` : "") +
      (reponse.format ? ` avec le format ${notifyFormatLabel(reponse.format)}` : "") +
      (reponse.detail ? ` — ${reponse.detail}` : "");
    rafraichir();
    return;
  }
  const detail = (reponse && reponse.detail) || "";
  if (/aucune cible/i.test(detail)) {
    zone.className = "small mt-1 text-warning";
    zone.textContent =
      detail +
      " Clique sur « Configurer les notifications », renseigne un webhook ou un e-mail, enregistre, puis relance le test.";
    rafraichir();
    return;
  }
  zone.className = "small mt-1 text-danger";
  zone.textContent =
    detail ||
    "Le test a échoué sans détail : vérifie l'URL, le format et le journal du terminal.";
  rafraichir();
}

async function saveHealthConfig() {
  const config = HEALTH_CONFIG[healthConfigMode];
  if (!config) return;
  const valeurs = {};
  document.querySelectorAll("#healthConfigFields [data-health-key]").forEach(entree => {
    // Le domaine a sa propre regle : envoye seulement s'il a change.
    if (entree.dataset.healthKey === "FABSUITE_DOMAINE") return;
    const valeur = (entree.value || "").trim();
    if (valeur) valeurs[entree.dataset.healthKey] = valeur;
  });
  if (config.modes) {
    // La connexion est lue depuis FABSUITE_OIDC_ENABLED : aucune cle nouvelle.
    valeurs["FABSUITE_OIDC_ENABLED"] = connexionMode === "sso" ? "1" : "0";
    // Une installation existante n'a pas FABSUITE_EXPOSITION : on ne l'ecrit
    // que si l'operateur a clique un mode.
    if (expositionTouched) valeurs["FABSUITE_EXPOSITION"] = expositionMode;
  }
  if (config.domainField && domainLoaded) {
    const entree = document.getElementById("healthConfig-FABSUITE_DOMAINE");
    if (entree) {
      const texte = (entree.value || "").trim();
      // Valeur inchangee : ne pas la reecrire ni bloquer les autres champs
      // SSO, meme si le fichier contient deja une valeur invalide.
      if (texte !== domainOriginal) {
        const erreur = domaineErreur(texte);
        if (erreur) {
          // Rien ne part au serveur : l'operateur corrige devant le champ.
          updateDomainPreview(texte);
          entree.focus();
          return;
        }
        // Une valeur vide est un choix : elle revient aux adresses locales.
        valeurs["FABSUITE_DOMAINE"] = texte ? domaineNormalise(texte) : "";
      }
    }
  }
  if (config.extras) {
    // Ecrire les valeurs par defaut d'un ecran qui n'a pas pu lire le serveur
    // remplacerait « discord » par « generic » et effacerait le prefixe : on
    // refuse et on dit quoi faire.
    if (!notifySettingsLoaded) {
      show_alert(
        "Configuration non lue",
        "La configuration enregistrée n'a pas pu être lue : enregistrer maintenant " +
          "écraserait le format et le préfixe du serveur par les valeurs par défaut. " +
          "Ferme cette fenêtre, vérifie la connexion SSH, puis rouvre-la."
      );
      return;
    }
    // Le format et la mention sont toujours ecrits : "generic" et "none"
    // restent des choix valides. Prefixe et suffixe vides effacent, c'est la
    // seule facon de retirer un texte deja enregistre.
    const selectFormat = document.getElementById("healthNotifyFormat");
    valeurs["FABSUITE_NOTIFY_FORMAT"] = selectFormat ? selectFormat.value : "generic";
    const caseMention = document.getElementById("healthNotifyMentionEnabled");
    const selectMention = document.getElementById("healthNotifyMention");
    valeurs["FABSUITE_NOTIFY_MENTION"] =
      caseMention && caseMention.checked && selectMention
        ? selectMention.value
        : "none";
    const prefixe = document.getElementById("healthNotifyPrefix");
    const suffixe = document.getElementById("healthNotifySuffix");
    valeurs["FABSUITE_NOTIFY_PREFIX"] = prefixe
      ? (prefixe.value || "").trim().slice(0, 200)
      : "";
    valeurs["FABSUITE_NOTIFY_SUFFIX"] = suffixe
      ? (suffixe.value || "").trim().slice(0, 200)
      : "";
  }
  if (!Object.keys(valeurs).length) {
    show_alert(
      "Aucune valeur",
      "Renseigne au moins un champ. Laisse vide un champ deja correct : il ne sera pas reecrit."
    );
    return;
  }

  let resultat;
  try {
    resultat = await eel.health_save_env(valeurs)();
  } catch (e) {
    show_alert("Configuration non enregistree", "Erreur : " + e);
    return;
  }
  if (!resultat || resultat.error) {
    show_alert(
      "Configuration non enregistree",
      (resultat && resultat.error) || "Erreur inconnue."
    );
    return;
  }

  // Attendre la fermeture complete : sinon le backdrop de la modale de
  // configuration reste au-dessus de l'alerte et bloque les clics.
  const modale = document.getElementById("healthConfigModal");
  let affichee = false;
  const afficher = () => {
    if (affichee) return;
    affichee = true;
    const suite =
      healthConfigMode === "notify"
        ? "Les prochaines alertes liront ce fichier sans redémarrage. " +
          "Envoie une alerte de test pour vérifier le canal tout de suite."
        : healthConfigMode === "oidc" &&
          ((resultat && resultat.changed) || []).some(cle =>
            ["FABSUITE_DOMAINE", "FABSUITE_EXPOSITION"].includes(cle)
          )
        ? "Mode ou domaine enregistré. Clique sur « Relancer la suite » pour appliquer, " +
          "puis sur « Vérifier maintenant »."
        : "Clique sur « Relancer la suite » pour appliquer, puis sur « Vérifier maintenant ».";
    const enregistre = (resultat && resultat.saved) || {};
    const formatEnregistre = enregistre["FABSUITE_NOTIFY_FORMAT"];
    const confirmation =
      healthConfigMode === "notify" && formatEnregistre
        ? `Format enregistré : ${notifyFormatLabel(formatEnregistre)}\n\n`
        : "";
    show_alert(
      "Configuration enregistree",
      `${confirmation}Fichier : ${resultat.file}\n\n${suite}`
    );
  };
  if (modale) {
    modale.addEventListener("hidden.bs.modal", afficher, { once: true });
    getModal("healthConfigModal").hide();
    setTimeout(afficher, 500);
  } else {
    afficher();
  }
  refreshHealthPanel();
  if (healthConfigMode === "notify") refreshNotificationState();
}

// Actions qui existent dans leur vue dédiée : dans Santé, un lien y mène
// au lieu de dupliquer le bouton (matrice de docs/REFONTE_GUI_SSO.md).
const HEALTH_VIEW_LINKS = {
  backup: ["sauvegardes", "Ouvrir Sauvegardes"],
  verify: ["sauvegardes", "Ouvrir Sauvegardes"],
  quarantine: ["sauvegardes", "Ouvrir Sauvegardes"],
  "pull-offsite": ["sauvegardes", "Ouvrir Sauvegardes"],
  "choose-offsite-dir": ["sauvegardes", "Ouvrir Sauvegardes"],
  "disable-offsite-task": ["sauvegardes", "Ouvrir Sauvegardes"],
  "install-backup-timer": ["sauvegardes", "Ouvrir Sauvegardes"],
  "install-verify-timer": ["sauvegardes", "Ouvrir Sauvegardes"],
  "configure-notify": ["alertes", "Ouvrir Alertes"],
  "notify-test": ["alertes", "Ouvrir Alertes"],
  install: ["installation", "Ouvrir Installation"],
  audit: ["installation", "Ouvrir Installation"],
  "repair-env": ["installation", "Ouvrir Installation"],
  "configure-oidc": ["connexion", "Ouvrir Connexion"],
  "configure-domaine": ["installation", "Ouvrir Installation"],
};

function healthActionView(action) {
  return HEALTH_VIEW_LINKS[action] ? HEALTH_VIEW_LINKS[action][0] : "";
}

async function runHealthAction(bouton) {
  const action = bouton.dataset.healthAction;
  const arg = bouton.dataset.healthArg || "";
  const confirmation = bouton.dataset.healthConfirm;
  const vueAction = healthActionView(action);
  if (
    typeof bouton.closest === "function" &&
    bouton.closest("#view-sante") &&
    vueAction
  ) {
    showView(vueAction);
  }
  if (confirmation) {
    const ok = await confirmDialog("Confirmation", confirmation);
    if (!ok) return;
  }

  switch (action) {
    case "backup":
      eel.action_backup();
      break;
    case "verify":
      eel.action_verify_snapshots();
      break;
    case "quarantine":
      await openQuarantineDialog();
      break;
    case "pull-offsite":
      eel.action_pull_backup();
      break;
    case "choose-offsite-dir":
      eel.action_choose_offsite_dir();
      break;
    case "disable-offsite-task":
      eel.action_disable_offsite_task();
      break;
    case "refresh":
      refreshHealthPanel();
      break;
    case "update-no-backup":
      eel.action_update_without_backup();
      break;
    case "restart-container":
      eel.action_health_restart_container(arg);
      break;
    case "install-backup-timer":
      eel.action_install_backup_timer();
      break;
    case "install-verify-timer":
      eel.action_install_verify_timer();
      break;
    case "repair-env":
      eel.action_repair_env();
      break;
    case "register-apps":
      eel.action_register_apps();
      break;
    case "install":
      eel.action_install();
      break;
    case "audit":
      eel.action_audit();
      break;
    case "configure-notify":
      openHealthConfig("notify");
      break;
    case "notify-test":
      // La zone de resultat vit dans la configuration : on l'ouvre pour que
      // le test depuis la carte ait un retour visible. `sendNotifyTest` attend
      // la lecture de la configuration enregistree : aucun delai arbitraire.
      openHealthConfig("notify");
      await sendNotifyTest();
      break;
    case "set-timer-times":
      await openTimerSchedule();
      break;
    case "configure-oidc":
      openHealthConfig("oidc");
      break;
    // Le champ du domaine vit dans la fenetre de configuration. Ce bouton
    // ouvre la meme fenetre et amene le curseur sur le champ, sans chercher.
    case "configure-domaine":
      // Meme fenetre, ouverte directement sur le mode « Nom de domaine » :
      // le champ et l'apercu sont visibles, puis le curseur s'y place.
      openHealthConfig("oidc", { exposition: "domaine", focusDomaine: true });
      break;
    case "open-fabhome":
    case "open-pretgo":
      openHealthUrl(action === "open-fabhome" ? "fabhome" : "pretgo");
      break;
    default:
      show_alert("Action inconnue", "Rafraîchis le journal de santé puis réessaie.");
  }
}

async function openHealthUrl(cible) {
  let resultat;
  try {
    resultat = await eel.health_open_url(cible)();
  } catch (e) {
    show_alert("Ouverture impossible", "Erreur : " + e);
    return;
  }
  if (!resultat || resultat.error) {
    show_alert("Ouverture impossible", (resultat && resultat.error) || "Erreur inconnue.");
  }
}

/* ─── Action dispatch ─── */

const TIMER_INSTALL_LABELS = {
  verifyTimerInstallLabel: "Installer timer vérification",
  backupTimerInstallLabel: "Installer timer sauvegarde",
};

// Un timer installe mais `disabled` ne planifie plus rien : la ligne et le
// bouton doivent le dire explicitement. `enabled` vient de `systemctl
// is-enabled` via le helper ; aucune deduction depuis `active`.
function timerDesactiveAuDemarrage(etat) {
  return etat.installed && etat.enabled === "disabled";
}

function timerActif(etat) {
  return String(etat.active || "").startsWith("active");
}

// Un timer peut etre desactive au demarrage et relance a la main : il est
// actif et garde une prochaine execution, mais ne redemarrera pas au boot.
function timerDescription(etat, desactiveAuDemarrage) {
  if (!desactiveAuDemarrage) return `timer ${etat.active || "inconnu"}`;
  return timerActif(etat)
    ? "timer actif (désactivé au démarrage)"
    : "timer désactivé";
}

// Seul le libelle change : l'icone du bouton reste dans le HTML.
function setTimerInstallLabel(id, desactiveAuDemarrage) {
  const label = document.getElementById(id);
  if (!label) return;
  label.textContent = desactiveAuDemarrage
    ? "Réactiver"
    : TIMER_INSTALL_LABELS[id];
}

function timerStateClass(etat, greenWhenHealthy = false) {
  if (etat.marker) return "text-danger";
  if (timerDesactiveAuDemarrage(etat)) return "text-warning";
  if (
    greenWhenHealthy &&
    (etat.manual_result === "ok" || etat.last_code === "0")
  ) {
    return "text-success";
  }
  if (greenWhenHealthy && etat.last_code) return "text-warning";
  return "text-muted";
}

eel.expose(refreshVerifyTimerState);
async function refreshVerifyTimerState() {
  const el = document.getElementById("verifyTimerState");
  if (!el) return;
  if (!backupStateAvailable(el)) {
    setTimerInstallLabel("verifyTimerInstallLabel", false);
    return;
  }
  el.className = "text-muted";
  el.textContent = "Vérification planifiée : chargement...";

  let etat;
  try {
    etat = await eel.verify_timer_status()();
  } catch (e) {
    setTimerInstallLabel("verifyTimerInstallLabel", false);
    el.className = "text-danger";
    el.textContent = "Vérification planifiée : erreur (" + e + ")";
    setHealthCard("healthVerifyValue", "healthVerifyDetail", "Indisponible", String(e), "danger");
    return;
  }
  if (etat.error) {
    setTimerInstallLabel("verifyTimerInstallLabel", false);
    el.className = "text-danger";
    el.textContent = etat.error;
    setHealthCard("healthVerifyValue", "healthVerifyDetail", "Indisponible", etat.error, "danger");
    return;
  }
  if (!etat.installed) {
    setTimerInstallLabel("verifyTimerInstallLabel", false);
    el.className = "text-warning";
    el.textContent =
      etat.hint ||
      `Timer non installé : lance ./${FABSUITE_HELPER_SCRIPT} install-verify-timer.`;
    setHealthCard(
      "healthVerifyValue", "healthVerifyDetail",
      "Non planifi\u00e9e",
      etat.hint || "Aucun timer de v\u00e9rification install\u00e9.", "warning"
    );
    maintenanceSet("healthLastVerify", "aucune");
    return;
  }

  const desactiveAuDemarrage = timerDesactiveAuDemarrage(etat);
  setTimerInstallLabel("verifyTimerInstallLabel", desactiveAuDemarrage);
  const code = etat.last_code ? ` (code ${etat.last_code})` : "";
  const dernier = etat.last_run
    ? `${etat.last_result || "resultat inconnu"}${code} le ${etat.last_run}`
    : "aucune exécution enregistrée";
  const parties = [timerDescription(etat, desactiveAuDemarrage)];
  if (!desactiveAuDemarrage || timerActif(etat)) {
    parties.push(`prochaine exécution : ${formatNextRun(etat.next)}`);
    const calendrier = timerScheduleSummary(etat);
    if (calendrier) parties.push(calendrier);
  }
  parties.push(`dernière vérification planifiée : ${dernier}`);
  const manuel = etat.manual_at
    ? `${etat.manual_result || "bilan inconnu"}${
        etat.manual_code ? ` (code ${etat.manual_code})` : ""
      } le ${etat.manual_at}${etat.manual_bilan ? ` — ${etat.manual_bilan}` : ""}`
    : "aucune vérification manuelle enregistrée";
  parties.push(`dernière vérification manuelle : ${manuel}`);
  parties.push(
    etat.marker
      ? `MARQUEUR DÉGRADÉ : ${etat.marker} (clique sur « Mettre de côté les snapshots invalides », puis « Vérifier les snapshots »)`
      : "marqueur dégradé : absent",
  );
  el.className = timerStateClass(etat, true);
  el.textContent = "Vérification planifiée — " + parties.join(" — ");
  setHealthCard(
    "healthVerifyValue", "healthVerifyDetail",
    formatNextRun(etat.next),
    etat.last_run
      ? `Derni\u00e8re : ${etat.last_result || "r\u00e9sultat inconnu"} le ${etat.last_run}`
      : "Aucune ex\u00e9cution enregistr\u00e9e.",
    etat.marker ? "danger" : "ok"
  );
  maintenanceSet(
    "healthLastVerify",
    etat.last_run
      ? `${etat.last_result || "r\u00e9sultat inconnu"} le ${etat.last_run}`
      : "aucune"
  );
}

function formatNextRun(valeur) {
  const texte = String(valeur || "").trim();
  if (!texte) return "inconnue";
  const trouve = texte.match(
    /(?:[A-Za-z]{3,9}\s+)?(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::\d{2})?(?:\s+([A-Za-z]{2,5}))?/
  );
  if (!trouve) return texte;
  const [, annee, mois, jour, heure, minute, fuseau] = trouve;
  return `${jour}/${mois}/${annee} à ${heure}:${minute}${fuseau ? ` (${fuseau})` : ""}`;
}

// Calendrier reellement installe, relu dans l'unite : explique un horaire
// different de l'heure memorisee (calendrier personnalise, delai aleatoire).
function timerScheduleSummary(etat) {
  const heure = timeFromCalendar(etat.calendar || "", "");
  if (!heure) return "";
  const delai = etat.randomized ? ` (délai aléatoire jusqu'à ${etat.randomized})` : "";
  return `calendrier installé : tous les jours à ${heure}${delai}`;
}

function timerStateSummary(etat, desactiveAuDemarrage) {
  const code = etat.last_code ? ` (code ${etat.last_code})` : "";
  const dernier = etat.last_run
    ? `${etat.last_result || "resultat inconnu"}${code} le ${etat.last_run}`
    : "aucune exécution enregistrée";
  const description = timerDescription(etat, desactiveAuDemarrage);
  if (desactiveAuDemarrage && !timerActif(etat)) {
    return `${description} — dernière : ${dernier}`;
  }
  const calendrier = timerScheduleSummary(etat);
  return `${description}${calendrier ? ` — ${calendrier}` : ""} — prochaine exécution : ${
    formatNextRun(etat.next)
  } — dernière : ${dernier}`;
}

eel.expose(refreshBackupTimerState);
async function refreshBackupTimerState() {
  const el = document.getElementById("backupTimerState");
  if (!el) return;
  if (!backupStateAvailable(el)) {
    setTimerInstallLabel("backupTimerInstallLabel", false);
    return;
  }
  el.className = "text-muted";
  el.textContent = "Sauvegarde planifiée : chargement...";

  let etat;
  try {
    etat = await eel.backup_timer_status()();
  } catch (e) {
    setTimerInstallLabel("backupTimerInstallLabel", false);
    el.className = "text-danger";
    el.textContent = "Sauvegarde planifiée : erreur (" + e + ")";
    maintenanceSet("healthNextBackup", "inconnue");
    return;
  }
  if (etat.error) {
    setTimerInstallLabel("backupTimerInstallLabel", false);
    el.className = "text-danger";
    el.textContent = etat.error;
    maintenanceSet("healthNextBackup", "inconnue");
    return;
  }
  if (!etat.installed) {
    setTimerInstallLabel("backupTimerInstallLabel", false);
    el.className = "text-warning";
    el.textContent =
      etat.hint ||
      `Timer non installé : lance ./${FABSUITE_HELPER_SCRIPT} install-backup-timer.`;
    maintenanceSet("healthNextBackup", "non planifi\u00e9e");
    return;
  }
  const desactiveAuDemarrage = timerDesactiveAuDemarrage(etat);
  setTimerInstallLabel("backupTimerInstallLabel", desactiveAuDemarrage);
  const marker = etat.marker
    ? ` — MARQUEUR ÉCHEC : ${etat.marker}${
        etat.marker_at ? ` (${formatAlertDate(etat.marker_at)})` : ""
      }`
    : " — marqueur échec : absent";
  el.className = timerStateClass(etat);
  el.textContent =
    "Sauvegarde planifiée — " +
    timerStateSummary(etat, desactiveAuDemarrage) +
    marker;
  maintenanceSet("healthNextBackup", formatNextRun(etat.next));
}

function notificationDestinationSummary(etat) {
  const cibles = [
    etat.webhook ? "webhook configuré" : "webhook absent",
    etat.email ? "mail configuré" : "mail absent",
  ];
  if (etat.webhook) {
    cibles.push(
      "format " + (NOTIFY_FORMAT_LABELS[etat.format] || "JSON générique")
    );
  }
  return cibles.join(", ");
}

function notificationTestSummary(etat) {
  if (!etat.test_at) return "aucun test d'alerte envoyé";
  const date = formatAlertDate(etat.test_at);
  const code = etat.test_code ? ` (HTTP ${etat.test_code})` : "";
  const ok = etat.test_ok === true || etat.test_ok === "true";
  return ok
    ? `dernier test : OK${code} le ${date}`
    : `dernier test : ÉCHEC${code} le ${date}`;
}

function formatAlertDate(valeur) {
  // Horodatage ISO (`date -Is`) ou format `stat -c %y`
  // (`2026-11-20 11:26:10.707155994 +0100`) : on n'affiche que date et heure,
  // comme les dates systemd de la carte, sans fraction ni decalage horaire.
  const texte = String(valeur || "").trim();
  const correspondance = texte.match(/^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})/);
  if (correspondance) return `${correspondance[1]} ${correspondance[2]}`;
  return texte || "date inconnue";
}

function notificationServiceSummary(nom, details) {
  if (details.symlink) {
    return `${nom} : état ignoré (lien symbolique)`;
  }
  if (!details.present) {
    return `${nom} : aucune alerte envoyée en cours`;
  }
  const date = formatAlertDate(details.alert_at);
  return `${nom} : alerte déjà envoyée (${date}), pas de rappel avant un succès`;
}

/* ─── Horaires planifiés : heure de sauvegarde et de vérification (P46) ─── */

const TIMER_DEFAULT_TIME = { backup: "03:30", verify: "04:30" };

// Le helper renvoie le calendrier systemd installe (`*-*-* 03:30:00`). On en
// extrait l'heure pour pre-remplir le champ sans jamais inventer la valeur.
function timeFromCalendar(calendar, defaut) {
  const correspondance = String(calendar || "")
    .trim()
    .match(/(\d{2}):(\d{2})(?::\d{2})?$/);
  if (!correspondance) return defaut;
  return `${correspondance[1]}:${correspondance[2]}`;
}

function validTimerTime(valeur) {
  return /^([01]\d|2[0-3]):[0-5]\d$/.test(String(valeur || "").trim());
}

async function readTimerCalendar(service) {
  try {
    const etat =
      service === "backup"
        ? await eel.backup_timer_status()()
        : await eel.verify_timer_status()();
    if (!etat || etat.error) return "";
    return etat.calendar || "";
  } catch (e) {
    return "";
  }
}

async function openTimerSchedule() {
  const champBackup = document.getElementById("timerBackupTime");
  const champVerify = document.getElementById("timerVerifyTime");
  if (!champBackup || !champVerify) return;
  const resultat = document.getElementById("timerScheduleResult");
  if (resultat) {
    resultat.className = "small mt-1 d-none";
    resultat.textContent = "";
  }
  champBackup.value = TIMER_DEFAULT_TIME.backup;
  champVerify.value = TIMER_DEFAULT_TIME.verify;
  getModal("timerScheduleModal").show();

  const [calendarBackup, calendarVerify] = await Promise.all([
    readTimerCalendar("backup"),
    readTimerCalendar("verify"),
  ]);
  champBackup.value = timeFromCalendar(calendarBackup, TIMER_DEFAULT_TIME.backup);
  champVerify.value = timeFromCalendar(calendarVerify, TIMER_DEFAULT_TIME.verify);
}

async function saveTimerSchedule() {
  const champBackup = document.getElementById("timerBackupTime");
  const champVerify = document.getElementById("timerVerifyTime");
  const resultat = document.getElementById("timerScheduleResult");
  if (!champBackup || !champVerify) return;
  const heureBackup = champBackup.value.trim();
  const heureVerify = champVerify.value.trim();
  const afficher = (classe, texte) => {
    if (!resultat) return;
    resultat.className = "small mt-1 " + classe;
    resultat.textContent = texte;
  };

  if (!validTimerTime(heureBackup)) {
    afficher(
      "text-danger",
      "Heure de sauvegarde invalide : écris HH:MM entre 00:00 et 23:59 (par exemple 03:30). Rien n'a été modifié."
    );
    return;
  }
  if (!validTimerTime(heureVerify)) {
    afficher(
      "text-danger",
      "Heure de vérification invalide : écris HH:MM entre 00:00 et 23:59 (par exemple 04:30). Rien n'a été modifié."
    );
    return;
  }

  const bouton = document.getElementById("timerScheduleSave");
  if (bouton) bouton.disabled = true;
  afficher("text-muted", "Enregistrement et réinstallation des timers...");
  try {
    const backup = await eel.health_set_timer("backup", heureBackup)();
    if (!backup || backup.error) {
      afficher(
        "text-danger",
        (backup && backup.error) ||
          "La sauvegarde planifiée n'a pas pu être réglée. Vérifie la connexion SSH et le mot de passe sudo."
      );
      return;
    }
    const verify = await eel.health_set_timer("verify", heureVerify)();
    if (!verify || verify.error) {
      afficher(
        "text-danger",
        `La sauvegarde est réglée à ${heureBackup} (prochaine exécution : ${
          backup.next || "relue par systemd"
        }), mais la vérification n'a pas pu être réglée : ${
          (verify && verify.error) || "erreur inconnue"
        }`
      );
      return;
    }
    afficher(
      "text-success",
      `Timers réinstallés : sauvegarde tous les jours à ${heureBackup}, vérification à ${heureVerify} ` +
        `(heure du serveur). Prochaine sauvegarde réelle : ${
          backup.next || "relue par systemd"
        }. Prochaine vérification réelle : ${verify.next || "relue par systemd"}.`
    );
    refreshBackupTimerState();
    refreshVerifyTimerState();
    refreshHealthPanel();
  } catch (e) {
    afficher("text-danger", "Réglage impossible : " + e);
  } finally {
    if (bouton) bouton.disabled = false;
  }
}

eel.expose(refreshNotificationState);
async function refreshNotificationState() {
  const el = document.getElementById("notifyState");
  if (!el) return;
  if (!backupStateAvailable(el)) return;
  el.className = "text-muted";
  el.textContent = "Notifications d'échec : chargement...";

  let etat;
  try {
    etat = await eel.notify_status()();
  } catch (e) {
    el.className = "text-danger";
    el.textContent = "Notifications d'échec : erreur (" + e + ")";
    return;
  }
  if (etat.error) {
    el.className = "text-danger";
    el.textContent = etat.error;
    return;
  }

  const parties = [
    notificationDestinationSummary(etat),
    notificationTestSummary(etat),
    notificationServiceSummary("backup", etat.backup || {}),
    notificationServiceSummary("verify", etat.verify || {}),
  ];
  const aucuneCible = !etat.webhook && !etat.email;
  // Un canal jamais testé n'est pas un canal en echec : seul un test
  // reellement enregistre et rate passe la ligne en rouge.
  const testEchoue =
    Boolean(etat.test_at) &&
    (etat.test_ok === false || etat.test_ok === "false");
  let suffixe = "";
  if (aucuneCible) {
    el.className = "text-warning";
    suffixe =
      " — aucune alerte ne sera envoyée : renseigne un webhook ou une adresse e-mail " +
      "dans « Configurer les notifications ».";
  } else if (testEchoue) {
    // Un canal configure dont le dernier test a echoue ne doit jamais
    // apparaitre en vert : l'erreur HTTP est visible ici.
    el.className = "text-danger";
    suffixe =
      ` — le dernier test a échoué${etat.test_code ? ` (HTTP ${etat.test_code})` : ""} : ` +
      "ouvre « Configurer les notifications » et relance le test.";
  } else {
    el.className = "text-muted";
  }
  el.textContent = "Notifications d'échec — " + parties.join(" — ") + suffixe;
  const canaux = [etat.webhook ? "webhook" : "", etat.email ? "e-mail" : ""]
    .filter(Boolean)
    .join(" · ");
  setActionCard(
    "healthAlertsValue",
    "healthAlertsDetail",
    aucuneCible ? "Aucune" : "Configurées",
    aucuneCible ? "Aucun canal : les échecs ne sont pas signalés." : canaux
  );
}

// Deux clics rapides pendant la lecture des snapshots empileraient deux
// dialogues et, au final, deux restaurations : une seule ouverture a la fois.
let restoreDialogOpening = false;

// Ecouteur unique du bouton Restaurer : `onclick` remplace l'ecouteur
// precedent a chaque ouverture, donc aucune accumulation possible (contrairement
// a un `addEventListener` par ouverture).
function restoreDialogSubmit() {
  const snapshot = document.getElementById("restoreSnapshot").value;
  const destination = document.getElementById("restoreDest").value.trim();
  const sources = Array.from(
    document.getElementById("restoreVolumes").selectedOptions
  ).map(o => o.value);
  getModal("restoreModal").hide();
  eel.action_restore(snapshot, destination, sources);
}

async function openRestoreDialog() {
  if (restoreDialogOpening) return;
  restoreDialogOpening = true;
  try {
    await openRestoreDialogRun();
  } finally {
    restoreDialogOpening = false;
  }
}

async function openRestoreDialogRun() {
  let resultat;
  try {
    resultat = await eel.list_snapshots()();
  } catch (e) {
    show_alert("Restauration", "Impossible de lister les snapshots: " + e);
    return;
  }
  if (resultat.error) {
    show_alert("Restauration", resultat.error);
    return;
  }
  const snapshots = resultat.snapshots || [];
  if (!snapshots.length) {
    show_alert(
      "Aucun snapshot",
      "Aucun snapshot valide trouve. Lance d'abord une sauvegarde."
    );
    return;
  }

  const select = document.getElementById("restoreSnapshot");
  select.innerHTML = "";
  snapshots.forEach(s => {
    const option = document.createElement("option");
    option.value = s.path;
    option.textContent = `${s.name} — ${s.created_at}`;
    select.appendChild(option);
  });
  const destInput = document.getElementById("restoreDest");
  destInput.value = "";

  // Volumes du snapshot choisi : la liste vient du helper (`volumes`), qui
  // reutilise les controles du module, pas d'une lecture locale du manifeste.
  const volumeSelect = document.getElementById("restoreVolumes");
  const volumeHint = document.getElementById("restoreVolumesHint");
  const diskHint = document.getElementById("restoreDiskHint");
  let volumeRequest = 0;
  let totalVolumes = 0;
  let dernierEspace = null;
  let dernierMontage = "";
  let diskRequest = 0;
  let diskTimer = null;

  function formatRestoreSize(octets) {
    if (!octets) return "0 o";
    if (octets < 1024) return `${octets} o`;
    if (octets < 1024 * 1024) return `${(octets / 1024).toFixed(1)} Ko`;
    if (octets < 1024 * 1024 * 1024) return `${(octets / (1024 * 1024)).toFixed(1)} Mo`;
    return `${(octets / (1024 * 1024 * 1024)).toFixed(1)} Go`;
  }

  // Espace libre distant : `null` = lecture en cours. Le total decompresse
  // des volumes choisis est compare pour prevenir avant de lancer le helper.
  function renderDiskHint(erreur) {
    if (!diskHint) return;
    if (erreur) {
      diskHint.className = "text-muted small mb-0 mt-2";
      diskHint.textContent = "Espace libre : indisponible (" + erreur + ")";
      return;
    }
    if (dernierEspace === null) {
      diskHint.className = "text-muted small mb-0 mt-2";
      diskHint.textContent = "Espace libre : lecture...";
      return;
    }
    const montage = dernierMontage ? ` (${dernierMontage})` : "";
    let texte = `Espace libre : ${formatRestoreSize(dernierEspace)}${montage}`;
    let insuffisant = false;
    if (totalVolumes > 0) {
      insuffisant = totalVolumes > dernierEspace;
      texte +=
        ` — restauration a venir : ${formatRestoreSize(totalVolumes)} decompresses` +
        (insuffisant ? " (insuffisant)." : ".");
    }
    diskHint.className = insuffisant
      ? "text-danger small mb-0 mt-2"
      : "text-muted small mb-0 mt-2";
    diskHint.textContent = texte;
  }

  async function loadDiskSpace() {
    const request = ++diskRequest;
    dernierEspace = null;
    dernierMontage = "";
    renderDiskHint();
    let resultat;
    try {
      resultat = await eel.remote_disk_space(destInput.value || "")();
    } catch (e) {
      if (request === diskRequest) renderDiskHint(String(e));
      return;
    }
    if (request !== diskRequest) return;
    if (resultat.error) {
      renderDiskHint(resultat.error);
      return;
    }
    dernierEspace = resultat.free_bytes;
    dernierMontage = resultat.mount || "";
    renderDiskHint();
  }

  // La saisie declenche un `df` distant : attendre une pause avant de le lancer.
  destInput.oninput = () => {
    dernierEspace = null;
    renderDiskHint();
    clearTimeout(diskTimer);
    diskTimer = setTimeout(loadDiskSpace, 350);
  };

  async function loadVolumes() {
    const request = ++volumeRequest;
    volumeSelect.innerHTML = "";
    volumeHint.textContent = "Chargement des volumes...";
    let resultat;
    try {
      resultat = await eel.list_volumes(select.value)();
    } catch (e) {
      if (request !== volumeRequest) return;
      volumeHint.textContent = "Impossible de lister les volumes: " + e;
      return;
    }
    if (request !== volumeRequest) return;
    if (resultat.error) {
      volumeHint.textContent = resultat.error;
      return;
    }
    const volumes = resultat.volumes || [];
    volumeSelect.innerHTML = "";
    volumes.forEach(v => {
      const option = document.createElement("option");
      option.value = v.path;
      option.textContent = `${v.path} (${formatRestoreSize(v.bytes)})`;
      volumeSelect.appendChild(option);
    });
    const total = volumes.reduce((somme, v) => somme + (v.bytes || 0), 0);
    totalVolumes = total;
    volumeHint.textContent = volumes.length
      ? `Aperçu : ${volumes.length} volume(s), ${formatRestoreSize(total)} decompresses. ` +
        "Aucune sélection = tous les volumes. Ctrl+clic pour en choisir plusieurs."
      : "Aucun volume restaurable dans ce snapshot.";
    renderDiskHint();
  }

  select.onchange = loadVolumes;
  await Promise.all([loadVolumes(), loadDiskSpace()]);

  // Meme instance Bootstrap que les autres dialogues (getModal) : en creer une
  // nouvelle a chaque ouverture peut laisser un fond bloquant.
  document.getElementById("restoreOk").onclick = restoreDialogSubmit;
  getModal("restoreModal").show();
}

// L'apercu peut mettre a jour le helper distant (copie ancienne) : deux clics
// rapides ne doivent pas lancer deux uploads en parallele.
let quarantinePreviewInFlight = false;

async function openQuarantineDialog() {
  if (quarantinePreviewInFlight) return;
  quarantinePreviewInFlight = true;
  let resultat;
  try {
    resultat = await eel.quarantine_invalid_snapshots_preview()();
  } catch (e) {
    console.error("Aperçu mise de côté impossible:", e);
    show_alert(
      "Mise de côté impossible",
      "La lecture des snapshots invalides a échoué.\n\n" +
        "Réessaie ; si le message revient, clique sur « ↑ Upload fichiers ».\n\n" +
        "Rien n'a été déplacé ni supprimé."
    );
    return;
  } finally {
    quarantinePreviewInFlight = false;
  }
  if (resultat && resultat.error) {
    show_alert("Mise de côté impossible", resultat.error);
    return;
  }
  const snapshots = (resultat && resultat.snapshots) || [];
  if (!snapshots.length) {
    show_alert(
      "Aucun snapshot invalide",
      "Aucun snapshot invalide n'est actif : il n'y a rien à mettre de côté.\n\n" +
        "Relance « Vérifier les snapshots » pour confirmer l'état actuel."
    );
    return;
  }
  const lignes = snapshots.map(s =>
    `- ${s.name} — ${s.created_at || "date inconnue"} — ${s.taille || "taille inconnue"} — ${s.raison || "invalide"}`
  );
  const racine = (resultat && resultat.root) || "<racine des sauvegardes>";
  const message =
    `${snapshots.length} snapshot(s) invalide(s) vont être déplacés dans\n` +
    `${racine}/invalides/<nom> (dossier dédié).\n\n` +
    lignes.join("\n") +
    "\n\nAucun fichier n'est supprimé. Un snapshot valide est toujours refusé.\n\n" +
    "Continuer ?";
  const ok = await confirmDialog("Mettre de côté les snapshots invalides", message);
  if (ok) eel.action_quarantine_invalid_snapshots(snapshots.map(s => s.name));
}

async function dispatchAction(action, btn) {
  // Copie hors-site : dossier local, puis confirmation avant le transfert.
  if (action === "action_choose_offsite_dir") {
    await eel.action_choose_offsite_dir()();
    await refreshOffsiteState();
    return;
  }
  if (action === "action_pull_backup") {
    let etat = null;
    try {
      etat = await eel.offsite_status()();
    } catch (e) {
      etat = null;
    }
    const dest = (etat && etat.dest) || "";
    if (!dest) {
      show_alert(
        "Dossier de destination manquant",
        "Choisis d'abord le dossier qui doit recevoir la copie (disque USB, " +
          "dossier OneDrive/Nextcloud ou NAS monté), avec « Choisir un dossier… »."
      );
      return;
    }
    const ok = await confirmDialog(
      "Copie hors-site",
      `Télécharger le dernier snapshot VALIDE du serveur vers :\n\n${dest}\n\n` +
        "Le serveur est lu seulement (aucun déplacement, aucune suppression). " +
        "Continuer ?"
    );
    if (!ok) return;
    eel.action_pull_backup();
    return;
  }
  if (action === "action_enable_offsite_task") {
    const champ = document.getElementById("offsiteHour");
    const heure = (champ && champ.value) || FABSUITE_OFFSITE_HEURE_DEFAUT;
    if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(heure)) {
      show_alert("Heure invalide", "Choisis une heure au format HH:MM (par exemple 12:30).");
      return;
    }
    const ok = await confirmDialog(
      "Copie automatique",
      `Créer une tâche planifiée Windows qui copie chaque jour à ${heure} ` +
        "le dernier snapshot valide sur ce poste ?\n\n" +
        "Elle rattrape l'heure manquée au prochain démarrage. Le nom du serveur " +
        "et l'utilisateur seront enregistrés sur ce poste, et le mot de passe SSH " +
        "chiffré pour ton compte Windows."
    );
    if (!ok) return;
    eel.action_enable_offsite_task(heure);
    return;
  }
  if (action === "action_disable_offsite_task") {
    const ok = await confirmDialog(
      "Désactiver la copie automatique",
      "Supprimer la tâche planifiée Windows et effacer la connexion " +
        "enregistrée pour la copie automatique ?\n\n" +
        "Les copies déjà présentes sur le disque sont conservées."
    );
    if (!ok) return;
    eel.action_disable_offsite_task();
    return;
  }

  // Restauration: choisir un snapshot valide avant l'appel au helper.
  if (action === "action_restore") {
    await openRestoreDialog();
    return;
  }

  if (action === "action_quarantine_invalid_snapshots") {
    await openQuarantineDialog();
    return;
  }

  // Canal beta : dossier separe, ports +100, copie de la base du stable.
  if (action === "action_install_beta") {
    const ok = await confirmDialog(
      "Installer ou mettre à jour la bêta",
      "Installer ou mettre à jour le code de la branche beta dans " +
        `${FABSUITE_BETA_DIR} ?\n\n` +
        "La bêta a sa propre copie de la base (prise maintenant) et ses " +
        "propres ports (+100). Le stable, ses données et ses services ne " +
        "sont pas touchés.\n\nLes applications beta afficheront un bandeau " +
        "« version bêta »."
    );
    if (!ok) return;
    eel.action_install_beta();
    return;
  }
  if (action === "action_back_to_stable") {
    const ok = await confirmDialog(
      "Revenir au stable",
      "Arrêter la bêta et relancer le stable ?\n\n" +
        "Les données de la bêta sont conservées ; celles du stable ne sont " +
        "pas modifiées."
    );
    if (!ok) return;
    eel.action_back_to_stable();
    return;
  }

  // Etat des timers planifies (lecture seule via le helper).
  if (action === "action_verify_timer_status") {
    await refreshVerifyTimerState();
    return;
  }
  if (action === "action_backup_timer_status") {
    await refreshBackupTimerState();
    return;
  }
  if (action === "action_notify_status") {
    await refreshNotificationState();
    return;
  }

  // Actions requiring a selected dir
  const dirActions = {
    action_inspect_dir: "action_inspect_selected_dir",
    action_fix_permissions: "action_fix_permissions_selected_dir",
    action_archive_dir: "action_archive_selected_dir",
    action_delete_dir: "action_delete_selected_dir",
  };

  // Sync logs_app before calling logs_app action
  if (action === "action_logs_app") {
    const appInput = currentMode === "local"
      ? document.getElementById("localLogsApp")
      : document.getElementById("sshLogsApp");
    if (appInput) eel.set_state("logs_app", appInput.value);
  }

  // Handle confirm dialogs
  const confirmMsg = btn.dataset.confirm;
  if (confirmMsg) {
    if (action in dirActions && !selectedDirPath) {
      show_alert("Aucune selection", "Selectionne d'abord un dossier dans la liste.");
      return;
    }
    const ok = await confirmDialog("Confirmation", confirmMsg);
    if (!ok) return;
    if (action in dirActions) {
      eel[dirActions[action]](selectedDirPath);
      return;
    }
    eel[action]();
    return;
  }

  // Handle delete (double confirmation + prompt)
  if (action === "action_delete_dir") {
    if (!selectedDirPath) {
      show_alert("Aucune selection", "Selectionne d'abord un dossier dans la liste.");
      return;
    }
    const ok = await confirmDialog(
      "Suppression definitive",
      `Supprimer definitivement ce dossier ?\n\n${selectedDirPath}\n\nConseil: fais d'abord Archiver selection.`
    );
    if (!ok) return;
    const token = await promptDialog("Confirmation", "Tape SUPPRIMER pour confirmer la suppression:");
    if (!token || token.trim().toUpperCase() !== "SUPPRIMER") {
      show_alert("Annule", "Suppression annulee.");
      return;
    }
    eel.action_delete_selected_dir(selectedDirPath, token);
    return;
  }

  // Handle inspect (needs selected dir)
  if (action === "action_inspect_dir") {
    if (!selectedDirPath) {
      show_alert("Aucune selection", "Selectionne d'abord un dossier dans la liste.");
      return;
    }
    eel.action_inspect_selected_dir(selectedDirPath);
    return;
  }

  // Default: just call the Python function
  if (typeof eel[action] === "function") {
    eel[action]();
  }
}

/* ─── Réinitialisation admin PretGo ─── */

function syncPretgoResetMode() {
  const typed = document.getElementById("pretgoResetModeTyped").checked;
  const fields = document.getElementById("pretgoResetPasswordFields");
  const password = document.getElementById("pretgoResetPassword");
  const confirmation = document.getElementById("pretgoResetPasswordConfirm");
  fields.classList.toggle("d-none", !typed);
  password.required = typed;
  confirmation.required = typed;
  if (!typed) {
    password.value = "";
    confirmation.value = "";
  }
}

function openPretgoResetDialog() {
  const form = document.getElementById("pretgoResetForm");
  form.reset();
  const validation = document.getElementById("pretgoResetValidation");
  validation.textContent = "";
  validation.classList.add("d-none");
  syncPretgoResetMode();
  getModal("pretgoResetModal").show();
}

function showPretgoResetValidation(message) {
  const validation = document.getElementById("pretgoResetValidation");
  validation.textContent = message;
  validation.classList.remove("d-none");
}

function submitPretgoReset(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const confirmationInput = document.getElementById("pretgoResetConfirmation");
  const confirmation = confirmationInput.value.trim();
  const mode = document.getElementById("pretgoResetModeTyped").checked
    ? "typed"
    : "generated";
  let password = "";
  let passwordConfirm = "";

  if (!form.reportValidity()) {
    showPretgoResetValidation("Complétez les champs obligatoires.");
    return;
  }
  if (confirmation !== PRETGO_LABEL) {
    showPretgoResetValidation(
      `Saisissez exactement ${PRETGO_LABEL} pour confirmer.`
    );
    confirmationInput.focus();
    return;
  }
  if (mode === "typed") {
    password = document.getElementById("pretgoResetPassword").value;
    passwordConfirm = document.getElementById("pretgoResetPasswordConfirm").value;
    if (password.length < 6) {
      showPretgoResetValidation("Le mot de passe doit contenir au moins 6 caractères.");
      return;
    }
    if (password !== passwordConfirm) {
      showPretgoResetValidation("Les deux mots de passe ne correspondent pas.");
      return;
    }
  }

  // Effacer les champs avant l'appel : le secret ne reste ni dans le DOM ni
  // dans un formulaire que le navigateur pourrait proposer de restaurer.
  form.reset();
  syncPretgoResetMode();
  document.getElementById("pretgoResetValidation").classList.add("d-none");
  getModal("pretgoResetModal").hide();
  eel.action_reset_pretgo_password(
    mode,
    password,
    passwordConfirm,
    confirmation
  );
}

async function copyPretgoResetPassword() {
  const input = document.getElementById("pretgoResetResultPassword");
  const button = document.getElementById("pretgoResetCopy");
  if (!input.value) return;
  let copied = false;
  try {
    await navigator.clipboard.writeText(input.value);
    copied = true;
  } catch (e) {
    input.focus();
    input.select();
    try {
      copied = document.execCommand("copy");
    } catch (erreur) {
      copied = false;
    }
  }
  button.textContent = copied ? "Copié" : "Copier manuellement";
  setTimeout(() => { button.textContent = "Copier"; }, 2000);
}

/* ─── Escape HTML ─── */
function esc(s) {
  const d = document.createElement("div");
  d.textContent = s;
  return d.innerHTML;
}

/* ─── Init ─── */

function applyBackendState(state) {
  const fields = {
    target: "target", password: "password", port: "port",
    key_path: "keyPath", remote_dir: "remoteDir",
    sudo_password: "sudoPassword", repo_url: "repoUrl",
    dir_root: "dirRoot", dir_depth: "dirDepth",
  };
  for (const [key, id] of Object.entries(fields)) {
    const el = document.getElementById(id);
    if (el && state[key]) el.value = state[key];
  }

  if (state.logs_app) {
    const logsApp = libelleApplication(state.logs_app);
    document.getElementById("localLogsApp").value = logsApp;
    document.getElementById("sshLogsApp").value = logsApp;
  }

  if (state.auth === "key") {
    document.getElementById("authKey").checked = true;
    document.getElementById("keyPathRow").style.display = "";
  }

  if (state.advanced) {
    document.getElementById("advancedToggle").checked = true;
    new bootstrap.Collapse("#advancedOptions", { toggle: false }).show();
  }

  currentMode = state.run_mode || "local";
  if (currentMode === "ssh") {
    new bootstrap.Tab(document.getElementById("sshTab")).show();
  }
  refreshModeUI();
  // La connexion peut arriver avant cette lecture d'etat : la section des
  // alertes est alors relue ici, sinon elle garde le texte du rendu initial.
  if (sshConnected) refreshSimpleBackupAlerts();
}

/* ─── Compte de secours unique des cinq applications ─── */

// Une seule carte, deux emplacements (mode simple et mode avance). Aucun
// identifiant unique n'est duplique : tout passe par data-suite-admin.
const SUITE_ADMIN_INFO_VIDE = {
  connected: false,
  sso: false,
  channel: "",
  channel_label: "",
  unified: false,
  different: true,
  username: "",
  apps: [],
  accounts_ok: false,
  accounts_error: "",
};
let suiteAdminInfo = { ...SUITE_ADMIN_INFO_VIDE };

function suiteAdminCards() {
  return Array.from(document.querySelectorAll("[data-suite-admin]"));
}

function renderSuiteAdmin() {
  suiteAdminCards().forEach(carte => {
    const note = carte.querySelector("[data-suite-admin-note]");
    const alerte = carte.querySelector("[data-suite-admin-different]");
    const appsZone = carte.querySelector("[data-suite-admin-apps]");
    const champNom = carte.querySelector("[data-suite-admin-username]");
    const bouton = carte.querySelector("[data-suite-admin-reset]");
    const info = suiteAdminInfo;
    if (note) {
      const parties = [];
      if (info.channel_label) {
        parties.push("Version active : " + info.channel_label + ".");
      }
      parties.push(
        info.sso
          ? "La connexion unique est active : cette carte ne change que le compte de secours local. Le compte du lycée n'est pas touché."
          : "Cette carte change le compte partagé des cinq applications. Les données, les prêts et les autres comptes ne changent pas."
      );
      if (info.unified && info.username) {
        parties.push("Compte de secours unifié actuel : " + info.username + ".");
      }
      note.textContent = parties.join(" ");
    }
    if (champNom) {
      if (
        info.username &&
        document.activeElement !== champNom &&
        !champNom.value.trim()
      ) {
        champNom.value = info.username;
      }
    }
    const different = Boolean(
      info.connected && info.accounts_ok && info.different
    );
    if (alerte) {
      if (!info.connected) {
        alerte.textContent = "";
        alerte.className = "suite-admin-alert d-none";
      } else if (info.accounts_error) {
        alerte.textContent =
          "État des comptes de secours indisponible : " + info.accounts_error;
        alerte.className = "suite-admin-alert suite-admin-alert--ko";
      } else if (different) {
        alerte.textContent =
          "Comptes de secours différents selon les apps : un même identifiant et un même mot de passe ne sont pas encore appliqués aux cinq. Saisis-les puis clique sur « Unifier les cinq comptes ».";
        alerte.className = "suite-admin-alert suite-admin-alert--warn";
      } else if (info.unified) {
        alerte.textContent =
          "Les cinq applications ont le même compte de secours.";
        alerte.className = "suite-admin-alert suite-admin-alert--ok";
      } else {
        alerte.textContent = "";
        alerte.className = "suite-admin-alert d-none";
      }
    }
    if (appsZone) {
      if (info.apps && info.apps.length) {
        appsZone.textContent =
          "Par application : " +
          info.apps
            .map(app => {
              const nom = app.exists
                ? app.username || "compte sans identifiant"
                : "compte absent";
              const erreur = app.error ? " (" + app.error + ")" : "";
              return `${suiteAdminAppName(app.app)} : ${nom}${erreur}`;
            })
            .join(" · ");
      } else {
        appsZone.textContent = "";
      }
    }
    if (bouton) {
      bouton.disabled = !sshConnected;
      bouton.textContent = different
        ? "Unifier les cinq comptes"
        : "Appliquer aux cinq applications";
    }
  });
}

async function refreshSuiteAdminState() {
  if (!sshConnected) {
    suiteAdminInfo = { ...SUITE_ADMIN_INFO_VIDE };
    renderSuiteAdmin();
    return;
  }
  try {
    const etat = await eel.suite_admin_state()();
    if (etat && typeof etat === "object") {
      suiteAdminInfo = {
        connected: Boolean(etat.connected),
        sso: Boolean(etat.sso),
        channel: String(etat.channel || ""),
        channel_label: String(etat.channel_label || ""),
        unified: Boolean(etat.unified),
        different: etat.different !== false,
        username: String(etat.username || ""),
        apps: Array.isArray(etat.apps) ? etat.apps : [],
        accounts_ok: Boolean(etat.accounts_ok),
        accounts_error: String(etat.accounts_error || ""),
      };
    }
  } catch (e) {
    suiteAdminInfo = { ...SUITE_ADMIN_INFO_VIDE };
  }
  renderSuiteAdmin();
}

function suiteAdminStatus(carte, texte, etat) {
  const zone = carte.querySelector("[data-suite-admin-status]");
  if (!zone) return;
  zone.textContent = texte || "";
  zone.className =
    "suite-admin-status" + (etat ? " suite-admin-status--" + etat : "");
}

function suiteAdminAppName(app) {
  return FABSUITE_APP_LABELS[app] || app || "application inconnue";
}

// Une ligne par fait : changement, échec, audit non écrit. Aucun secret n'est
// jamais renvoyé par le backend ni affiché ici.
function suiteAdminResultText(reponse) {
  const donnees = reponse || {};
  const reussies = (donnees.apps || []).map(
    app => `${suiteAdminAppName(app.app)} (version ${app.version ?? "?"})`
  );
  const echecs = (donnees.errors || []).map(
    echec => `${suiteAdminAppName(echec.app)} : ${echec.error || "erreur inconnue"}`
  );
  const audits = (donnees.warnings || []).map(
    alerte => `${suiteAdminAppName(alerte.app)} : ${alerte.error || "audit non écrit"}`
  );
  const lignes = [];
  if (!reussies.length && !echecs.length && !audits.length) {
    lignes.push(donnees.error || "La réinitialisation n'a pas pu être faite.");
  }
  if (reussies.length) {
    const canal = donnees.channel_label || suiteAdminInfo.channel_label;
    const nom = donnees.username || suiteAdminInfo.username;
    if (canal || nom) {
      lignes.push(
        "Compte de secours appliqué sur la version " +
          (canal || "active") +
          (nom ? " (identifiant " + nom + ")" : "") +
          "."
      );
    }
    lignes.push("Mot de passe changé pour " + reussies.join(", ") + ".");
  }
  if (echecs.length) {
    lignes.push("Échec pour " + echecs.join(" ; ") + ".");
  }
  if (audits.length) {
    lignes.push(audits.join(" ; ") + ".");
  }
  if (
    !donnees.ok &&
    donnees.error &&
    (reussies.length || echecs.length || audits.length)
  ) {
    lignes.push(donnees.error);
  }
  if (donnees.method) {
    lignes.push(donnees.method);
  }
  if (donnees.ok && reussies.length) {
    lignes.push(
      "Les sessions ouvertes sont fermées : il faut se reconnecter."
    );
  }
  if (!donnees.ok && donnees.helper_version) {
    lignes.push("Helper serveur : " + donnees.helper_version + ".");
  }
  if (donnees.preflight) {
    lignes.push(donnees.preflight);
  }
  return lignes.join("\n");
}

// Sortie brute du serveur, déjà filtrée côté Python (aucun mot de passe).
// Elle s'ouvre dans une zone sélectionnable : aucun presse-papiers JS.
function suiteAdminOutputText(reponse) {
  const donnees = reponse || {};
  const entete = [];
  if (donnees.command) entete.push("Commande : " + donnees.command);
  if (typeof donnees.code === "number") {
    entete.push("Code de sortie : " + donnees.code);
  }
  const corps = donnees.output || "";
  return entete.join("\n") + (entete.length && corps ? "\n\n" : "") + corps;
}

async function resetSuiteAdmin(carte) {
  if (!carte) return;
  const bouton = carte.querySelector("[data-suite-admin-reset]");
  const champNom = carte.querySelector("[data-suite-admin-username]");
  const champMotDePasse = carte.querySelector(
    "[data-suite-admin-password-input]"
  );
  const champConfirmation = carte.querySelector(
    "[data-suite-admin-password-confirm]"
  );
  const zoneSortie = carte.querySelector("[data-suite-admin-output]");
  const sortie = carte.querySelector("[data-suite-admin-output-value]");
  const indiceSortie = carte.querySelector("[data-suite-admin-output-hint]");
  if (zoneSortie) zoneSortie.classList.add("d-none");
  if (sortie) {
    sortie.value = "";
    sortie.classList.add("d-none");
  }
  if (indiceSortie) indiceSortie.classList.add("d-none");
  if (!sshConnected) {
    suiteAdminStatus(
      carte,
      "Connecte-toi au serveur pour changer le compte de secours.",
      "ko"
    );
    return;
  }
  const nom = champNom ? champNom.value.trim() : "";
  const motDePasse = champMotDePasse ? champMotDePasse.value : "";
  const confirmation = champConfirmation ? champConfirmation.value : "";
  if (!nom) {
    suiteAdminStatus(carte, "Saisis un identifiant.", "ko");
    if (champNom) champNom.focus();
    return;
  }
  if (!motDePasse) {
    suiteAdminStatus(carte, "Saisis un mot de passe.", "ko");
    if (champMotDePasse) champMotDePasse.focus();
    return;
  }
  if (motDePasse !== confirmation) {
    suiteAdminStatus(
      carte,
      "Les deux mots de passe ne correspondent pas.",
      "ko"
    );
    if (champConfirmation) champConfirmation.focus();
    return;
  }
  if (motDePasse.length < 6) {
    suiteAdminStatus(
      carte,
      "Le mot de passe doit contenir au moins 6 caractères.",
      "ko"
    );
    return;
  }
  // Les deux montages (simple et santé) se bloquent ensemble.
  const boutons = suiteAdminCards()
    .map(el => el.querySelector("[data-suite-admin-reset]"))
    .filter(Boolean);
  boutons.forEach(el => {
    el.disabled = true;
  });
  suiteAdminStatus(
    carte,
    "Application du compte de secours aux cinq applications…",
    ""
  );
  let reponse;
  try {
    reponse = await eel.suite_admin_reset(nom, motDePasse, confirmation)();
  } catch (e) {
    reponse = {
      ok: false,
      error: "Le centre de contrôle n'a pas répondu : " + e,
    };
  }
  boutons.forEach(el => {
    el.disabled = !sshConnected;
  });
  if (bouton) bouton.disabled = !sshConnected;
  // Jamais de mot de passe affiché : on vide les champs après un succès.
  if (reponse && reponse.ok) {
    if (champMotDePasse) champMotDePasse.value = "";
    if (champConfirmation) champConfirmation.value = "";
  }
  const texteSortie = suiteAdminOutputText(reponse);
  if (zoneSortie && reponse && !reponse.ok && texteSortie.trim()) {
    zoneSortie.classList.remove("d-none");
    if (sortie) sortie.value = texteSortie;
  }
  const etat = reponse && reponse.ok
    ? ((reponse.warnings || []).length ? "warn" : "ok")
    : "ko";
  const prefixe = reponse && reponse.ok ? "✓ " : "! ";
  suiteAdminStatus(carte, prefixe + suiteAdminResultText(reponse), etat);
  if (!reponse || !reponse.ok) return;
  refreshSuiteAdminState();
}

function initSuiteAdmin() {
  suiteAdminCards().forEach(carte => {
    const bouton = carte.querySelector("[data-suite-admin-reset]");
    if (bouton) {
      bouton.addEventListener("click", () => resetSuiteAdmin(carte));
    }
    const boutonSortie = carte.querySelector(
      "[data-suite-admin-output-toggle]"
    );
    if (boutonSortie) {
      boutonSortie.addEventListener("click", () => {
        const zone = carte.querySelector("[data-suite-admin-output-value]");
        const indice = carte.querySelector("[data-suite-admin-output-hint]");
        if (!zone) return;
        zone.classList.remove("d-none");
        if (indice) indice.classList.remove("d-none");
        zone.focus();
        zone.select();
        // La sélection ne doit pas laisser la vue au milieu d'une ligne.
        zone.scrollLeft = 0;
        zone.scrollTop = 0;
      });
    }
  });
  renderSuiteAdmin();
  refreshSuiteAdminState();
}

document.addEventListener("DOMContentLoaded", () => {
  peuplerListesApplications();
  simpleNotifyInit();
  initSuiteAdmin();

  // Chargement de l'etat Python sans bloquer l'initialisation : les boutons
  // restent utilisables meme si le backend repond lentement ou pas du tout.
  eel.get_state()()
    .then((state) => {
      restaurerPreferencesDuPoste(state);
    })
    .catch((e) => {
      console.error("Failed to load state:", e);
      // Etat illisible : mieux vaut demander le serveur que rester muet.
      demarrerPremierEcran(null);
    });

  // Voyant de copie hors-site : lecture locale, sans SSH.
  refreshOffsiteState();

  // Le chemin peut aussi etre saisi : le selecteur natif n'est qu'une aide.
  const offsiteDirInput = document.getElementById("offsiteDir");
  if (offsiteDirInput) {
    const enregistrerDossier = async () => {
      const valeur = offsiteDirInput.value.trim();
      if (!valeur) return;
      const resultat = await eel.set_offsite_dir(valeur)();
      if (resultat && resultat.error) {
        show_alert("Dossier non enregistré", resultat.error);
      } else if (resultat && resultat.warning) {
        show_alert("Dossier enregistré", resultat.warning);
      }
      refreshOffsiteState();
    };
    offsiteDirInput.addEventListener("change", enregistrerDossier);
    offsiteDirInput.addEventListener("blur", enregistrerDossier);
  }

  // Sync form fields to Python
  syncField("target", "target");
  syncField("password", "password");
  syncField("port", "port");
  syncField("keyPath", "key_path");
  syncField("remoteDir", "remote_dir");
  syncField("sudoPassword", "sudo_password");
  syncField("repoUrl", "repo_url");
  syncField("dirRoot", "dir_root");
  syncField("dirDepth", "dir_depth");
  syncField("localLogsApp", "logs_app");
  syncField("sshLogsApp", "logs_app");

  // Tab switching
  document.querySelectorAll('#deployTabs button[data-bs-toggle="tab"]').forEach(tab => {
    tab.addEventListener("shown.bs.tab", e => {
      if (e.target.id === "betaTab") {
        if (sshConnected) {
          refreshBetaStatus();
          refreshHealthPanel();
        }
        return;
      }
      currentMode = e.target.dataset.mode;
      eel.set_state("run_mode", currentMode);
      refreshModeUI();
      // Un passage en Local (ou un onglet SSH sans connexion) ne doit pas
      // laisser les lignes d'etat issues du serveur.
      refreshBackupCardStates();
      refreshHealthPanel();
      if (currentMode !== "local" && sshConnected) {
        refreshDiskCardFromServer();
        refreshBetaStatus();
      }
      eel.refresh_actions_state();
    });
  });

  // Menu lateral : sept vues, une seule visible a la fois.
  document.querySelectorAll("#mainNav [data-view]").forEach(bouton => {
    bouton.addEventListener("click", () => showView(bouton.dataset.view));
  });
  document.addEventListener("click", evenement => {
    const lien = evenement.target.closest("[data-view-target]");
    if (!lien) return;
    evenement.preventDefault();
    showView(lien.dataset.viewTarget);
  });
  const sidebarToggle = document.getElementById("sidebarToggle");
  if (sidebarToggle) {
    sidebarToggle.addEventListener("click", () => {
      if (document.body.classList.contains("sidebar-open")) closeSidebar();
      else openSidebar();
    });
  }
  const sidebarBackdrop = document.getElementById("sidebarBackdrop");
  if (sidebarBackdrop) sidebarBackdrop.addEventListener("click", closeSidebar);
  initKeycloak();
  const posteRefresh = document.getElementById("posteRefresh");
  if (posteRefresh) posteRefresh.addEventListener("click", () => refreshPostes(true));
  const posteAdd = document.getElementById("posteAdd");
  if (posteAdd) posteAdd.addEventListener("click", ajouterPoste);
  const posteRows = document.getElementById("posteRows");
  if (posteRows) {
    posteRows.addEventListener("click", evenement => {
      const lien = evenement.target.closest(".poste-copier");
      if (lien) {
        copierLienPoste(lien.dataset.lien);
        return;
      }
      const bouton = evenement.target.closest(".poste-revoquer");
      if (bouton) revoquerPoste(bouton.dataset.id, bouton.dataset.nom);
    });
  }
  const cleanupScan = document.getElementById("cleanupScan");
  if (cleanupScan) cleanupScan.addEventListener("click", refreshCleanupInventory);
  const cleanupDelete = document.getElementById("cleanupDelete");
  if (cleanupDelete) cleanupDelete.addEventListener("click", deleteCleanupSelection);
  const cleanupRows = document.getElementById("cleanupRows");
  if (cleanupRows) {
    cleanupRows.addEventListener("change", e => {
      if (e.target && e.target.classList.contains("cleanup-check")) updateCleanupDeleteButton();
    });
  }

  // Advanced toggle
  document.getElementById("advancedToggle").addEventListener("change", e => {
    const target = document.getElementById("advancedOptions");
    if (e.target.checked) {
      new bootstrap.Collapse(target, { toggle: false }).show();
    } else {
      bootstrap.Collapse.getInstance(target)?.hide();
    }
    eel.set_state("advanced", e.target.checked);
  });

  // Auth method toggle
  document.querySelectorAll('input[name="authMethod"]').forEach(radio => {
    radio.addEventListener("change", e => {
      const isKey = e.target.value === "key";
      document.getElementById("keyPathRow").style.display = isKey ? "" : "none";
      eel.set_state("auth", e.target.value);
    });
  });

  // Connect / Disconnect
  document.getElementById("btnConnect").addEventListener("click", () => eel.connect_ssh());
  document.getElementById("btnDisconnect").addEventListener("click", () => eel.disconnect_ssh());

  // Action buttons
  document.querySelectorAll(".action-btn").forEach(btn => {
    const action = btn.dataset.action;
    if (!action) return;
    btn.addEventListener("click", () => {
      // Frise Installation : la meme action peut partir de l'etape ou du
      // bouton d'origine ; dans les deux cas l'etape suit son etat.
      const etape = installStepForButton(btn);
      if (etape) beginInstallStep(etape);
      if (boutonActionEnCours && boutonActionEnCours !== btn) {
        indicateurSurBouton(boutonActionEnCours, false);
      }
      boutonActionEnCours = btn;
      // Une exception du front ne doit pas laisser le clic sans effet visible
      // ni l'indicateur allume.
      dispatchAction(action, btn).catch((e) => {
        indicateurSurBouton(btn, false);
        if (boutonActionEnCours === btn) boutonActionEnCours = null;
        show_alert("Erreur", "Action interrompue: " + e);
      });
    });
  });

  // La barre d'aide reprend le detail des infobulles de la frise, sans
  // seconde copie du texte dans le HTML.
  document.querySelectorAll(".install-step-btn[aria-describedby]").forEach(btn => {
    const tip = document.getElementById(btn.getAttribute("aria-describedby"));
    if (tip && !btn.dataset.help) btn.dataset.help = tip.textContent.trim();
  });
  // La confirmation (Nettoyage Docker) reste ecrite une seule fois, sur le
  // bouton d'origine ; l'etape de la frise la reprend.
  document.querySelectorAll("#installFlow .install-step").forEach(etape => {
    const source = document.querySelector(
      `#sshPane .action-btn[data-action="${etape.dataset.action}"]:not(.install-step-btn)`
    );
    const cible = etape.querySelector(".install-step-btn");
    if (source && cible && source.dataset.confirm) {
      cible.dataset.confirm = source.dataset.confirm;
    }
  });
  refreshInstallFlow();

  // Button hover help
  document.querySelectorAll("[data-help]").forEach(btn => {
    btn.addEventListener("mouseenter", () => {
      document.getElementById("helpText").textContent = btn.dataset.help;
    });
    btn.addEventListener("mouseleave", () => {
      document.getElementById("helpText").textContent = DEFAULT_HELP;
    });
  });

  // Clear / Unlock
  document.getElementById("btnClear").addEventListener("click", () => {
    document.getElementById("terminal").innerHTML = "";
    logLines.length = 0;
    renderJournalPreview();
    eel.clear_output();
  });
  document.getElementById("btnUnlock").addEventListener("click", () => eel.manual_unlock_ui());

  // Réinitialisation admin PretGo : confirmation par saisie, secret jamais
  // conservé après la fermeture de la modale de résultat.
  const pretgoResetOpen = document.getElementById("pretgoResetOpen");
  if (pretgoResetOpen) {
    pretgoResetOpen.addEventListener("click", openPretgoResetDialog);
  }
  document.querySelectorAll('input[name="pretgoResetMode"]').forEach(radio => {
    radio.addEventListener("change", syncPretgoResetMode);
  });
  const pretgoResetForm = document.getElementById("pretgoResetForm");
  if (pretgoResetForm) {
    pretgoResetForm.addEventListener("submit", submitPretgoReset);
  }
  const pretgoResetCopy = document.getElementById("pretgoResetCopy");
  if (pretgoResetCopy) {
    pretgoResetCopy.addEventListener("click", copyPretgoResetPassword);
  }
  const pretgoResetResultModal = document.getElementById("pretgoResetResultModal");
  if (pretgoResetResultModal) {
    pretgoResetResultModal.addEventListener("hide.bs.modal", clearPretgoResetResult);
  }

  // Sante de la suite : actions et configuration. Delegation sur le document :
  // les lignes sont reconstruites a chaque lecture, et les cartes Alertes et
  // Canal beta portent aussi des actions de sante.
  document.addEventListener("click", evenement => {
    const bouton = evenement.target.closest("[data-health-action]");
    if (!bouton) return;
    evenement.preventDefault();
    runHealthAction(bouton);
  });
  const healthRefreshBtn = document.getElementById("healthRefresh");
  if (healthRefreshBtn) {
    healthRefreshBtn.addEventListener("click", () => {
      // Lecture longue : l'indicateur tourne sur le bouton, puis s'arrete
      // meme si la lecture echoue.
      indicateurSurBouton(healthRefreshBtn, true);
      Promise.resolve(refreshHealthPanel())
        .catch(() => null)
        .then(() => refreshMaintenance())
        .catch(() => null)
        .finally(() => indicateurSurBouton(healthRefreshBtn, false));
    });
  }
  const healthConfigSaveBtn = document.getElementById("healthConfigSave");
  if (healthConfigSaveBtn) {
    healthConfigSaveBtn.addEventListener("click", saveHealthConfig);
  }
  const timerScheduleOpen = document.getElementById("timerScheduleOpen");
  if (timerScheduleOpen) {
    timerScheduleOpen.addEventListener("click", openTimerSchedule);
  }
  const timerScheduleSave = document.getElementById("timerScheduleSave");
  if (timerScheduleSave) {
    timerScheduleSave.addEventListener("click", saveTimerSchedule);
  }

  // Entretien : analyse, menage et reglages, sans terminal.
  const entretienAnalyseBtn = document.getElementById("entretienAnalyse");
  if (entretienAnalyseBtn) {
    entretienAnalyseBtn.addEventListener("click", () => entretienLancer(true));
  }
  const entretienApplyBtn = document.getElementById("entretienApply");
  if (entretienApplyBtn) {
    entretienApplyBtn.addEventListener("click", () => entretienLancer(false));
  }
  const entretienSaveBtn = document.getElementById("entretienSave");
  if (entretienSaveBtn) {
    entretienSaveBtn.addEventListener("click", () => entretienEnregistrer());
  }
  // Outils de diagnostic : liste et actions lues dans la fiche d'etat.
  const outilsRefreshBtn = document.getElementById("outilsRefresh");
  if (outilsRefreshBtn) {
    outilsRefreshBtn.addEventListener("click", () => refreshOutils());
  }

  // Espace & maintenance : rafraichissement manuel uniquement.
  const maintenanceRefresh = document.getElementById("maintenanceRefresh");
  if (maintenanceRefresh) {
    maintenanceRefresh.addEventListener("click", () => refreshMaintenance());
  }
  document.querySelectorAll("[data-maintenance-tab]").forEach(btn => {
    btn.addEventListener("click", () => loadMaintenanceLogs(btn.dataset.maintenanceTab));
  });
  const maintenanceApp = document.getElementById("maintenanceLogApp");
  if (maintenanceApp) {
    maintenanceApp.addEventListener("change", () => {
      if (maintenanceTab === "apps") loadMaintenanceLogs("apps");
    });
  }
  resetMaintenanceDisplay();
  setMaintenanceTab("apps");

  // Mode simple : choix memorise, bascule sans rechargement. Le mode simple
  // est affiche par defaut tant que l'interface avancee n'a pas ete choisie.
  const simpleBox = document.getElementById("simpleAdvanced");
  if (simpleBox) {
    simpleBox.addEventListener("change", e => setInterfaceMode(e.target.checked, true));
  }
  const sidebarBox = document.getElementById("sidebarAdvanced");
  if (sidebarBox) {
    sidebarBox.addEventListener("change", e => setInterfaceMode(e.target.checked, true));
  }
  const simpleUpdateBtn = document.getElementById("simpleUpdate");
  if (simpleUpdateBtn) simpleUpdateBtn.addEventListener("click", runSimpleUpdate);
  const simpleBackupBtn = document.getElementById("simpleBackup");
  if (simpleBackupBtn) simpleBackupBtn.addEventListener("click", runSimpleBackup);
  const simpleInstallBtn = document.getElementById("simpleInstallUpdate");
  if (simpleInstallBtn) {
    simpleInstallBtn.addEventListener("click", runSimpleInstallUpdate);
  }
  const simpleCopyBtn = document.getElementById("simpleCopyAddresses");
  if (simpleCopyBtn) simpleCopyBtn.addEventListener("click", copierAdresses);
  const simpleHttpsToHttpBtn = document.getElementById("simpleHttpsToHttp");
  if (simpleHttpsToHttpBtn) {
    simpleHttpsToHttpBtn.addEventListener("click", revenirHttpLocal);
  }
  const shortcutCreateBtn = document.getElementById("simpleShortcutCreate");
  if (shortcutCreateBtn) {
    shortcutCreateBtn.addEventListener("click", creerRaccourciBureau);
  }
  const shortcutLaterBtn = document.getElementById("simpleShortcutLater");
  if (shortcutLaterBtn) shortcutLaterBtn.addEventListener("click", plusTardRaccourci);
  [
    ["simpleShortcutRepair", "shortcut"],
    ["simpleHelperRepair", "helper"],
    ["channelCheckRepairShortcut", "shortcut"],
    ["channelCheckRepairHelper", "helper"],
  ].forEach(([id, code]) => {
    const bouton = document.getElementById(id);
    if (bouton) {
      bouton.addEventListener("click", () => reparerCanalLanceur(code));
    }
  });
  refreshChannelCheck();
  const simpleStatusBtn = document.getElementById("simpleStatusAction");
  if (simpleStatusBtn) {
    simpleStatusBtn.addEventListener("click", () => {
      const cible = document.getElementById("simpleInstallUpdate");
      if (cible && cible.scrollIntoView) cible.scrollIntoView({ block: "center" });
      if (cible && cible.focus) cible.focus();
    });
  }
  Object.keys(SIMPLE_EXPOSITION_IDS).forEach(valeur => {
    const el = document.getElementById(SIMPLE_EXPOSITION_IDS[valeur]);
    if (el) {
      el.addEventListener("change", () => {
        simpleMarquerChoixTouche();
        renderSimpleSetup();
      });
    }
  });
  ["simpleAuthLocal", "simpleSsoRadio"].forEach(id => {
    const el = document.getElementById(id);
    if (el) {
      el.addEventListener("change", () => {
        simpleMarquerChoixTouche();
        renderSimpleSetup();
      });
    }
  });
  ["simpleCanalStable", "simpleCanalBeta"].forEach(id => {
    const el = document.getElementById(id);
    if (el) {
      el.addEventListener("change", () => {
        simpleCanalChoisi = el.value === "beta" ? "beta" : "stable";
        simplePlanLoaded = false;
        simpleChoixTouche = false;
        const entree = document.getElementById("simpleDomaine");
        if (entree) entree.value = "";
        refreshSimpleSetup();
      });
    }
  });
  const simpleDomaineInput = document.getElementById("simpleDomaine");
  if (simpleDomaineInput) {
    simpleDomaineInput.addEventListener("input", () => {
      simpleMarquerChoixTouche();
      renderSimpleSetup();
    });
  }
  const simpleSwitchBtn = document.getElementById("simpleSwitchButton");
  if (simpleSwitchBtn) {
    simpleSwitchBtn.addEventListener("click", runSimpleSwitch);
  }
  ["betaGoSimple", "keycloakGoSimple"].forEach(id => {
    const el = document.getElementById(id);
    if (el) {
      el.addEventListener("click", () => {
        const modale = document.getElementById("healthConfigModal");
        if (modale && bootstrap.Modal) {
          const instance = bootstrap.Modal.getInstance(modale);
          if (instance) instance.hide();
        }
        ouvrirReglagesModeSimple(id === "betaGoSimple" ? "simpleVersionTitle" : "simpleSetup");
      });
    }
  });
  renderSimpleSetup();
  renderSimpleAddresses();
  const simpleJournalBtn = document.getElementById("simpleJournalToggle");
  if (simpleJournalBtn) simpleJournalBtn.addEventListener("click", toggleSimpleJournal);

  // Premier ecran : deux choix, connexion testee, guide pas a pas.
  const simpleConnRetry = document.getElementById("simpleConnRetry");
  if (simpleConnRetry) {
    simpleConnRetry.addEventListener("click", () => boutonConnexionDemarrage());
  }
  const simpleConnectionOpen = document.getElementById("simpleConnectionOpen");
  if (simpleConnectionOpen) {
    simpleConnectionOpen.addEventListener("click", () => ouvrirConnexionSimple());
  }
  const firstRunHasServer = document.getElementById("firstRunHasServer");
  if (firstRunHasServer) {
    firstRunHasServer.addEventListener("click", () => {
      masquerErreurPremierEcran();
      afficherVuePremierEcran("firstRunConnect");
    });
  }
  const firstRunNoServer = document.getElementById("firstRunNoServer");
  if (firstRunNoServer) {
    firstRunNoServer.addEventListener("click", () =>
      afficherVuePremierEcran("firstRunTutorial")
    );
  }
  const firstRunConnectBack = document.getElementById("firstRunConnectBack");
  if (firstRunConnectBack) {
    firstRunConnectBack.addEventListener("click", () =>
      afficherVuePremierEcran("firstRunChoice")
    );
  }
  const firstRunTutorialBack = document.getElementById("firstRunTutorialBack");
  if (firstRunTutorialBack) {
    firstRunTutorialBack.addEventListener("click", retourPremierEcran);
  }
  const sidebarPremierEcran = document.getElementById("sidebarPremierEcran");
  if (sidebarPremierEcran) {
    sidebarPremierEcran.addEventListener("click", ouvrirGestionPremierEcran);
  }
  const firstRunGuide = document.getElementById("firstRunGuide");
  if (firstRunGuide) firstRunGuide.addEventListener("click", revoirGuidePremierEcran);
  const firstRunForget = document.getElementById("firstRunForget");
  if (firstRunForget) firstRunForget.addEventListener("click", demanderOubliServeur);
  const firstRunForgetCancel = document.getElementById("firstRunForgetCancel");
  if (firstRunForgetCancel) {
    firstRunForgetCancel.addEventListener("click", annulerOubliServeur);
  }
  const firstRunForgetConfirmOk = document.getElementById("firstRunForgetConfirmOk");
  if (firstRunForgetConfirmOk) {
    firstRunForgetConfirmOk.addEventListener("click", oublierServeurEnregistre);
  }
  const firstRunServerClose = document.getElementById("firstRunServerClose");
  if (firstRunServerClose) {
    firstRunServerClose.addEventListener("click", fermerPremierEcranAvance);
  }
  const firstRunTutorialClose = document.getElementById("firstRunTutorialClose");
  if (firstRunTutorialClose) {
    firstRunTutorialClose.addEventListener("click", fermerPremierEcranAvance);
  }
  const firstRunChoiceClose = document.getElementById("firstRunChoiceClose");
  if (firstRunChoiceClose) {
    firstRunChoiceClose.addEventListener("click", fermerPremierEcranAvance);
  }
  const firstRunTutorialContinue = document.getElementById("firstRunTutorialContinue");
  if (firstRunTutorialContinue) {
    firstRunTutorialContinue.addEventListener("click", () => {
      // L'adresse notee a l'etape 4 evite de la retaper.
      const notee = document.getElementById("tutorialHost");
      const champHote = document.getElementById("firstRunHost");
      if (notee && champHote && notee.value.trim()) {
        champHote.value = notee.value.trim();
      }
      masquerErreurPremierEcran();
      afficherVuePremierEcran("firstRunConnect");
    });
  }
  const firstRunForm = document.getElementById("firstRunForm");
  if (firstRunForm) {
    firstRunForm.addEventListener("submit", evenement => {
      evenement.preventDefault();
      testerConnexionPremierEcran();
    });
  }
  const firstRunAuthKey = document.getElementById("firstRunAuthKey");
  if (firstRunAuthKey) {
    firstRunAuthKey.addEventListener("change", () =>
      choisirMethodePremierEcran("key")
    );
  }
  const firstRunAuthPassword = document.getElementById("firstRunAuthPassword");
  if (firstRunAuthPassword) {
    firstRunAuthPassword.addEventListener("change", () =>
      choisirMethodePremierEcran("password")
    );
  }
  const firstRunContinue = document.getElementById("firstRunContinue");
  if (firstRunContinue) firstRunContinue.addEventListener("click", terminerPremierEcran);
  setInterfaceMode(simpleStorageRead() === "1", false);
  renderSimpleJournal();

  // Initial UI state
  showView("sante");
  renderJournalPreview();
  refreshModeUI();
  eel.refresh_actions_state();
});

/* ─── Entretien hebdomadaire : analyse, menage prudent, reglages ─── */

let entretienBusy = false;
// Vrai quand la zone de statut montre le resultat d'une action (analyse,
// menage, enregistrement). Le rafraichissement d'etat en arriere-plan ne doit
// pas l'ecraser, ni avec le rappel « Enregistrer » tant que le timer n'est
// pas installe, ni avec une erreur de lecture passagere.
let entretienResultatAffiche = false;

function entretienTaille(octets) {
  const n = Number(octets) || 0;
  if (n >= 1024 ** 3) return (n / 1024 ** 3).toFixed(1) + " Go";
  if (n >= 1024 ** 2) return (n / 1024 ** 2).toFixed(1) + " Mo";
  if (n >= 1024) return Math.round(n / 1024) + " Ko";
  return n + " o";
}

function entretienDate(iso) {
  const texte = String(iso || "").trim();
  if (!texte) return "";
  const date = texte.slice(0, 10).split("-");
  if (date.length !== 3) return texte;
  const heure = texte.includes("T") ? texte.split("T")[1].slice(0, 5) : "";
  return `${date[2]}/${date[1]}/${date[0]}` + (heure ? ` à ${heure}` : "");
}

function entretienStatut(texte, ko) {
  const zone = document.getElementById("entretienStatus");
  if (!zone) return;
  zone.textContent = texte || "";
  zone.className = "entretien-status" + (ko ? " entretien-status--ko" : "");
}

async function refreshEntretien() {
  const badge = document.getElementById("entretienState");
  const dernier = document.getElementById("entretienLast");
  const libre = document.getElementById("entretienFreed");
  const prochain = document.getElementById("entretienNext");
  if (!badge || !dernier) return;
  if (currentMode === "local" || !sshConnected) {
    badge.className = "badge maintenance-badge";
    badge.textContent = "SSH REQUIS";
    dernier.textContent = "inconnu";
    if (libre) libre.textContent = "—";
    if (prochain) prochain.textContent = "inconnu";
    entretienResultatAffiche = false;
    return;
  }
  badge.textContent = "LECTURE...";
  let etat;
  try {
    etat = await eel.entretien_status()();
  } catch (e) {
    etat = { error: String(e) };
  }
  if (!etat || etat.error) {
    badge.className = "badge maintenance-badge";
    badge.textContent = "NON LU";
    if (!entretienResultatAffiche) {
      entretienStatut((etat && etat.error) || "Lecture impossible.", true);
    }
    return;
  }
  const age = document.getElementById("entretienAge");
  const journal = document.getElementById("entretienJournal");
  const heure = document.getElementById("entretienHeure");
  if (age && etat.invalid_age_days) age.value = etat.invalid_age_days;
  if (journal && etat.journal_max) journal.value = etat.journal_max;
  if (heure) {
    const calendrier = String(etat.calendar || "");
    const trouve = calendrier.match(/([0-2][0-9]):([0-5][0-9])/);
    if (trouve) heure.value = `${trouve[1]}:${trouve[2]}`;
  }
  const passe = etat.dernier || {};
  const quand = entretienDate(passe.date) || entretienDate(etat.last_run);
  dernier.textContent = quand || "aucun passage enregistr";
  if (libre) {
    libre.textContent = passe.date ? entretienTaille(passe.espace) : "—";
  }
  if (prochain) {
    prochain.textContent = etat.next
      ? etat.next
      : etat.calendar
      ? etat.calendar + (etat.active === "active" ? "" : " (timer inactif)")
      : "non planifi\u00e9";
  }
  if (etat.installed && etat.active === "active") {
    badge.className = "badge maintenance-ok";
    badge.textContent = "PLANIFI\u00c9";
  } else if (etat.installed) {
    badge.className = "badge maintenance-warn";
    badge.textContent = "TIMER ARR\u00caT\u00c9";
  } else {
    badge.className = "badge maintenance-badge";
    badge.textContent = "NON INSTALL\u00c9";
    // Le rappel n'ecrase jamais le resultat d'une action qui vient d'etre
    // affiche (analyse, menage ou enregistrement).
    if (!entretienResultatAffiche) {
      entretienStatut(
        "Le passage automatique n'est pas encore install\u00e9. Clique sur " +
          "\u00ab Enregistrer \u00bb pour le planifier chaque dimanche.",
        true
      );
    }
  }
}

function entretienResume(rapport, dryRun) {
  const snap = (rapport && rapport.snapshots) || {};
  const images = (rapport && rapport.images) || {};
  const journaux = (rapport && rapport.journaux) || {};
  const services = (rapport && rapport.services) || {};
  const morceaux = [];
  morceaux.push(
    `\u{1F5C2}\uFE0F Sauvegardes : ${snap.valides || 0} valide(s), ` +
      `${snap.invalides || 0} invalide(s), ` +
      `${(snap.a_purger || []).length} \u00e0 supprimer`
  );
  if (!dryRun) {
    morceaux.push(`\u2705 ${(snap.purgers || []).length} supprim\u00e9e(s)`);
  }
  morceaux.push(
    `\u{1F5BC}\uFE0F Images : ${images.images_protegees || 0} gard\u00e9e(s)` +
      (images.fait ? `, ${entretienTaille(images.espace)} lib\u00e9r\u00e9(s)` : "")
  );
  morceaux.push(
    journaux.fait
      ? `\u{1F4DD} Journaux : ${entretienTaille(journaux.espace)} lib\u00e9r\u00e9(s)`
      : `\u{1F4DD} Journaux : ${journaux.raison || "rien \u00e0 faire"}`
  );
  morceaux.push(
    services.remis && services.remis.length
      ? `\u2705 Services remis : ${services.remis.length}`
      : `\u2699\uFE0F Services : ${(services.en_echec || []).length} en \u00e9chec`
  );
  morceaux.push(
    `${dryRun ? "\u{1F50D} Aucun octet supprim\u00e9" : "\u{1F9FD} " + entretienTaille(rapport.espace_total)}`
  );
  return morceaux.join(" \u00b7 ") + ".";
}

async function entretienLancer(dryRun) {
  if (entretienBusy) return;
  if (!dryRun) {
    const ok = await confirmDialog(
      "Entretien maintenant",
      "La routine va supprimer les sauvegardes invalides de plus de " +
        "l'\u00e2ge r\u00e9gl\u00e9, les images Docker inutilis\u00e9es et r\u00e9duire les journaux." +
        "\n\nUne sauvegarde valide n'est jamais supprim\u00e9e. Aucun conteneur n'est " +
        "arr\u00eat\u00e9.\n\nContinuer ?"
    );
    if (!ok) return;
  }
  entretienBusy = true;
  entretienStatut(
    dryRun ? "Analyse en cours\u2026" : "Entretien en cours\u2026",
    false
  );
  try {
    const reponse = await eel.entretien_run(dryRun)();
    if (!reponse || !reponse.ok) {
      entretienStatut(
        ((reponse && reponse.message) || "Action impossible.") +
          ((reponse && reponse.action) ? " " + reponse.action : ""),
        true
      );
    } else {
      const texte =
        entretienResume(reponse.rapport || {}, dryRun) +
        (reponse.action ? " " + reponse.action : "");
      entretienStatut(texte, false);
    }
    entretienResultatAffiche = true;
  } catch (e) {
    entretienStatut("Le centre de contr\u00f4le n'a pas r\u00e9pondu : " + e, true);
    entretienResultatAffiche = true;
  } finally {
    entretienBusy = false;
    refreshEntretien();
  }
}

async function entretienEnregistrer() {
  const age = document.getElementById("entretienAge");
  const journal = document.getElementById("entretienJournal");
  const heure = document.getElementById("entretienHeure");
  const valeurs = {
    invalid_age_days: age ? age.value : "",
    journal_max: journal ? journal.value : "",
    heure: heure ? heure.value : "",
  };
  entretienStatut("Enregistrement\u2026", false);
  try {
    const reponse = await eel.entretien_save_settings(valeurs)();
    if (!reponse || !reponse.ok) {
      entretienStatut(
        ((reponse && reponse.message) || "Enregistrement impossible.") +
          ((reponse && reponse.action) ? " " + reponse.action : ""),
        true
      );
      entretienResultatAffiche = true;
      return;
    }
    entretienStatut("\u2705 " + (reponse.message || "R\u00e9glages enregistr\u00e9s."), false);
    entretienResultatAffiche = true;
    refreshEntretien();
  } catch (e) {
    entretienStatut("Le centre de contr\u00f4le n'a pas r\u00e9pondu : " + e, true);
    entretienResultatAffiche = true;
  }
}

/* ─── Carte Outils de l'onglet Entretien ─── */

let outilsBusy = false;

function outilsPastille(state) {
  if (state === "running") return "\u{1F7E2}";
  if (state === "stopped") return "\u{1F534}";
  return "\u{1F7E1}";
}

function outilsLibelleEtat(state) {
  if (state === "running") return "en marche";
  if (state === "stopped") return "arrêté";
  return "état inconnu";
}

function outilsEtatNormalise(state) {
  if (state === "running") return "running";
  if (state === "stopped") return "stopped";
  return "unknown";
}

function outilsMessage(texte, ko) {
  const zone = document.getElementById("outilsStatus");
  if (!zone) return;
  zone.textContent = texte || "";
  zone.className = "entretien-status" + (ko ? " entretien-status--ko" : "");
}

function outilsBouton(texte, classe, action) {
  const bouton = document.createElement("button");
  bouton.type = "button";
  bouton.className = "btn btn-sm " + classe;
  bouton.textContent = texte;
  bouton.addEventListener("click", action);
  return bouton;
}

function outilsRetirerEnfant(parent, enfant) {
  if (!parent || !enfant) return;
  if (typeof parent.removeChild === "function") {
    try {
      parent.removeChild(enfant);
      return;
    } catch (e) {
      // Repli ci-dessous si l'enfant n'est pas dans le DOM.
    }
  }
  if (Array.isArray(parent.children)) {
    parent.children = parent.children.filter((element) => element !== enfant);
  }
}

function outilsTrouverLigne(outilId) {
  const liste = document.getElementById("outilsList");
  if (!liste) return null;
  return (
    Array.from(liste.children || []).find(
      (ligne) => ligne && ligne.dataset && ligne.dataset.outil === String(outilId)
    ) || null
  );
}

function outilsRendreLigne(outil) {
  const etat = outilsEtatNormalise(outil.state);
  const label = String(outil.label || outil.id || "Outil");
  const ligne = document.createElement("div");
  ligne.className = "outils-row outils-row--" + etat;
  ligne.dataset.outil = String(outil.id || "");

  const principal = document.createElement("div");
  principal.className = "outils-main";
  const pastille = document.createElement("span");
  pastille.className = "outils-dot outils-dot--" + etat;
  pastille.textContent = outilsPastille(etat);
  pastille.setAttribute("role", "img");
  pastille.setAttribute("aria-label", outilsLibelleEtat(etat));
  const nom = document.createElement("div");
  nom.className = "outils-name";
  const titre = document.createElement("strong");
  titre.textContent = label;
  const etatTexte = document.createElement("span");
  etatTexte.className = "outils-etat outils-etat--" + etat;
  etatTexte.textContent = outilsLibelleEtat(etat);
  nom.appendChild(titre);
  nom.appendChild(etatTexte);
  const morceauxMeta = [];
  if (outil.version) morceauxMeta.push("v" + String(outil.version));
  if (outil.memory) morceauxMeta.push(String(outil.memory));
  if (morceauxMeta.length) {
    const meta = document.createElement("span");
    meta.className = "outils-meta";
    meta.textContent = morceauxMeta.join(" \u00b7 ");
    nom.appendChild(meta);
  }
  const description = String(outil.description || "").trim();
  if (description) {
    const texteDescription = document.createElement("span");
    texteDescription.className = "outils-description";
    texteDescription.textContent = description;
    nom.appendChild(texteDescription);
  }
  principal.appendChild(pastille);
  principal.appendChild(nom);
  ligne.appendChild(principal);

  if (outil.detail && etat !== "running") {
    const detail = document.createElement("p");
    detail.className = "outils-detail";
    detail.textContent = String(outil.detail);
    ligne.appendChild(detail);
  }

  const actions = document.createElement("div");
  actions.className = "outils-actions";
  if (outil.can_open) {
    actions.appendChild(
      outilsBouton("Ouvrir", "btn-outline-primary ssh-btn", () => outilsOuvrir(outil.id))
    );
  }
  if (outil.has_credentials) {
    actions.appendChild(
      outilsBouton("Identifiants", "btn-outline-secondary ssh-btn", () =>
        outilsAfficherIdentifiants(outil.id, label, ligne)
      )
    );
  }
  if (outil.can_logs) {
    actions.appendChild(
      outilsBouton("Journaux", "btn-outline-secondary ssh-btn", () => outilsJournaux(outil.id, label))
    );
  }
  if (outil.can_restart) {
    actions.appendChild(
      outilsBouton("Redémarrer", "btn-outline-warning ssh-btn", () => outilsRedemarrer(outil.id, label))
    );
  }
  if (outil.can_backup) {
    actions.appendChild(
      outilsBouton("Sauvegarder", "btn-outline-secondary ssh-btn", () => outilsSauvegarder(outil.id, label))
    );
  }
  if (outil.can_reset_password || outil.has_credentials) {
    const libelleReset = "Réinitialiser le mot de passe " + label;
    if (outil.can_reset_password) {
      actions.appendChild(
        outilsBouton(libelleReset, "btn-outline-danger ssh-btn", () =>
          outilsReinitialiserMotDePasse(outil.id, label)
        )
      );
    } else {
      const raison = String(
        outil.reset_password_reason ||
          "Changement du mot de passe indisponible : aucune méthode n'est configurée pour cet outil."
      );
      const bouton = outilsBouton(libelleReset, "btn-outline-danger ssh-btn", () => {});
      bouton.disabled = true;
      bouton.title = raison;
      bouton.setAttribute("aria-label", libelleReset + " (indisponible : " + raison + ")");
      actions.appendChild(bouton);
      const noteRaison = document.createElement("span");
      noteRaison.className = "outils-reset-raison";
      noteRaison.textContent = raison;
      actions.appendChild(noteRaison);
    }
  }
  if (actions.children.length) ligne.appendChild(actions);
  return ligne;
}

async function refreshOutils() {
  const liste = document.getElementById("outilsList");
  const badge = document.getElementById("outilsBadge");
  if (!liste || !badge) return;
  if (currentMode === "local" || !sshConnected) {
    badge.className = "badge maintenance-badge";
    badge.textContent = "SSH REQUIS";
    liste.innerHTML = "";
    const message = document.createElement("p");
    message.className = "outils-empty";
    message.textContent = "Connecte-toi au serveur pour voir les outils de diagnostic.";
    liste.appendChild(message);
    return;
  }
  badge.className = "badge maintenance-badge";
  badge.textContent = "LECTURE...";
  let reponse;
  try {
    reponse = await eel.outils_status()();
  } catch (e) {
    reponse = { ok: false, unknown: true, tools: [], error: "État inconnu : " + e };
  }
  if (!reponse || reponse.error || reponse.ok === false) {
    badge.className = "badge maintenance-warn";
    badge.textContent = "ÉTAT INCONNU";
    liste.innerHTML = "";
    const bloc = document.createElement("div");
    bloc.className = "outils-unknown";
    const pastille = document.createElement("span");
    pastille.className = "outils-dot outils-dot--unknown";
    pastille.textContent = outilsPastille("unknown");
    pastille.setAttribute("role", "img");
    pastille.setAttribute("aria-label", "état inconnu");
    const corps = document.createElement("div");
    const titre = document.createElement("strong");
    titre.textContent = "État inconnu";
    const detail = document.createElement("p");
    detail.className = "outils-detail";
    detail.textContent = (reponse && reponse.error) || "Lecture des outils impossible.";
    const action = document.createElement("p");
    action.className = "outils-action-note";
    action.textContent =
      (reponse && reponse.action) ||
      "Clique sur « Rafraîchir » pour régénérer la fiche d'état.";
    corps.appendChild(titre);
    corps.appendChild(detail);
    corps.appendChild(action);
    bloc.appendChild(pastille);
    bloc.appendChild(corps);
    liste.appendChild(bloc);
    if (reponse && reponse.fiche_note) outilsMessage(reponse.fiche_note, false);
    return;
  }
  const outils = Array.isArray(reponse.tools) ? reponse.tools : [];
  liste.innerHTML = "";
  if (!outils.length) {
    badge.className = "badge maintenance-badge";
    badge.textContent = "AUCUN OUTIL";
    const vide = document.createElement("p");
    vide.className = "outils-empty";
    vide.textContent = "Aucun outil n'est déclaré dans la fiche d'état.";
    liste.appendChild(vide);
    if (reponse.fiche_note) outilsMessage(reponse.fiche_note, false);
    return;
  }
  const etats = outils.map(outil => outilsEtatNormalise(outil && outil.state));
  if (etats.includes("stopped")) {
    badge.className = "badge maintenance-warn";
    badge.textContent = "ATTENTION";
  } else if (etats.includes("unknown")) {
    badge.className = "badge maintenance-warn";
    badge.textContent = "ÉTAT INCONNU";
  } else {
    badge.className = "badge maintenance-ok";
    badge.textContent = "EN MARCHE";
  }
  outils.forEach(outil => {
    if (outil && typeof outil === "object") liste.appendChild(outilsRendreLigne(outil));
  });
  if (reponse.fiche_note) outilsMessage(reponse.fiche_note, false);
}

function outilsCopierTexte(texte) {
  return new Promise((resolve) => {
    const valeur = String(texte || "");
    if (!valeur || !navigator.clipboard || !navigator.clipboard.writeText) {
      resolve(false);
      return;
    }
    try {
      navigator.clipboard.writeText(valeur).then(
        () => resolve(true),
        () => resolve(false)
      );
    } catch (e) {
      resolve(false);
    }
  });
}

function outilsDateCourte(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return String(iso);
  try {
    return date.toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
  } catch (e) {
    return date.toLocaleString("fr-FR");
  }
}

async function outilsAfficherIdentifiants(outilId, label, ligne) {
  if (ligne.__outilsCred) {
    const bloc = ligne.__outilsCred.bloc;
    if (typeof ligne.removeChild === "function") {
      ligne.removeChild(bloc);
    } else if (Array.isArray(ligne.children)) {
      ligne.children = ligne.children.filter((enfant) => enfant !== bloc);
    }
    ligne.__outilsCred = null;
    return;
  }
  const bloc = document.createElement("div");
  bloc.className = "outils-credentials";
  const attente = document.createElement("p");
  attente.className = "outils-cred-message";
  attente.textContent = "Lecture des identifiants de " + label + "…";
  bloc.appendChild(attente);
  ligne.appendChild(bloc);
  ligne.__outilsCred = { bloc: bloc };
  let reponse;
  try {
    reponse = await eel.outils_credentials(outilId)();
  } catch (e) {
    reponse = {
      ok: false,
      message: "Le centre de contrôle n'a pas répondu : " + e,
    };
  }
  if (!reponse || reponse.ok === false) {
    attente.textContent =
      (reponse && reponse.message) || "Identifiants indisponibles pour " + label + ".";
    return;
  }
  bloc.innerHTML = "";
  const titre = document.createElement("p");
  titre.className = "outils-cred-title";
  titre.textContent = "Identifiants de " + (reponse.label || label);
  bloc.appendChild(titre);
  const url = String(reponse.url || "");
  if (url) {
    const ligneUrl = document.createElement("p");
    ligneUrl.className = "outils-cred-line";
    const etiquetteUrl = document.createElement("span");
    etiquetteUrl.className = "outils-cred-label";
    etiquetteUrl.textContent = "Adresse : ";
    const valeurUrl = document.createElement("code");
    valeurUrl.className = "outils-cred-value";
    valeurUrl.textContent = url;
    ligneUrl.appendChild(etiquetteUrl);
    ligneUrl.appendChild(valeurUrl);
    bloc.appendChild(ligneUrl);
  }
  const login = String(reponse.identifiant || "");
  if (login) {
    const ligneLogin = document.createElement("p");
    ligneLogin.className = "outils-cred-line";
    const etiquetteLogin = document.createElement("span");
    etiquetteLogin.className = "outils-cred-label";
    etiquetteLogin.textContent = "Identifiant : ";
    const valeurLogin = document.createElement("code");
    valeurLogin.className = "outils-cred-value outils-cred-login";
    valeurLogin.textContent = login;
    ligneLogin.appendChild(etiquetteLogin);
    ligneLogin.appendChild(valeurLogin);
    bloc.appendChild(ligneLogin);
    const actionsLogin = document.createElement("div");
    actionsLogin.className = "outils-cred-actions";
    actionsLogin.appendChild(
      outilsBouton("Copier l'identifiant", "btn-outline-secondary ssh-btn", async () => {
        const ok = await outilsCopierTexte(login);
        outilsMessage(
          ok
            ? "Identifiant de " + label + " copié."
            : "Copie impossible : sélectionne l'identifiant, puis fais Ctrl+C.",
          !ok
        );
      })
    );
    bloc.appendChild(actionsLogin);
  }
  const motDePasse = String(reponse.mot_de_passe || "");
  if (motDePasse) {
    const zoneMdp = document.createElement("div");
    zoneMdp.className = "outils-cred-password-zone";
    const ligneMdp = document.createElement("p");
    ligneMdp.className = "outils-cred-line";
    ligneMdp.textContent = "Mot de passe : masqué";
    zoneMdp.appendChild(ligneMdp);
    const champ = document.createElement("textarea");
    champ.className = "outils-cred-password d-none";
    champ.readOnly = true;
    champ.rows = 1;
    champ.spellcheck = false;
    zoneMdp.appendChild(champ);
    const actionsMdp = document.createElement("div");
    actionsMdp.className = "outils-cred-actions";
    const boutonAfficher = outilsBouton(
      "Afficher le mot de passe",
      "btn-outline-primary ssh-btn",
      () => {
        if (champ.classList.contains("d-none")) {
          champ.value = motDePasse;
          champ.classList.remove("d-none");
          ligneMdp.textContent = "Mot de passe : visible";
          boutonAfficher.textContent = "Masquer le mot de passe";
        } else {
          champ.value = "";
          champ.classList.add("d-none");
          ligneMdp.textContent = "Mot de passe : masqué";
          boutonAfficher.textContent = "Afficher le mot de passe";
        }
      }
    );
    const boutonCopier = outilsBouton(
      "Copier le mot de passe",
      "btn-outline-secondary ssh-btn",
      async () => {
        const ok = await outilsCopierTexte(motDePasse);
        outilsMessage(
          ok
            ? "Mot de passe de " + label + " copié."
            : "Copie impossible : affiche le mot de passe, puis fais Ctrl+C.",
          !ok
        );
      }
    );
    actionsMdp.appendChild(boutonAfficher);
    actionsMdp.appendChild(boutonCopier);
    zoneMdp.appendChild(actionsMdp);
    bloc.appendChild(zoneMdp);
  }
  const date = outilsDateCourte(reponse.cree_le);
  if (date) {
    const ligneDate = document.createElement("p");
    ligneDate.className = "outils-cred-date";
    ligneDate.textContent = "Compte créé le " + date + ".";
    bloc.appendChild(ligneDate);
  }
  const note = String(reponse.note || "").trim();
  if (note) {
    const ligneNote = document.createElement("p");
    ligneNote.className = "outils-cred-note";
    ligneNote.textContent = note;
    bloc.appendChild(ligneNote);
  }
}

async function outilsOuvrir(outilId) {
  try {
    const reponse = await eel.outils_open_url(outilId)();
    if (!reponse || reponse.ok === false || reponse.error) {
      outilsMessage((reponse && reponse.error) || "Ouverture impossible.", true);
      return;
    }
    outilsMessage("Page ouverte dans le navigateur.", false);
  } catch (e) {
    outilsMessage("Le centre de contrôle n'a pas répondu : " + e, true);
  }
}

async function outilsJournaux(outilId, label) {
  try {
    const reponse = await eel.outils_open_logs(outilId)();
    if (!reponse || reponse.ok === false || reponse.error) {
      outilsMessage((reponse && reponse.error) || "Ouverture des journaux impossible.", true);
      return;
    }
    outilsMessage("Journaux de " + label + " ouverts dans le navigateur.", false);
  } catch (e) {
    outilsMessage("Le centre de contrôle n'a pas répondu : " + e, true);
  }
}

async function outilsRedemarrer(outilId, label) {
  if (outilsBusy) return;
  const ok = await confirmDialog(
    "Redémarrer " + label,
    "Les conteneurs de cet outil seront redémarrés. Les autres applications, " +
      "les données et les comptes ne sont pas touchés.\n\nContinuer ?"
  );
  if (!ok) return;
  outilsBusy = true;
  outilsMessage("Redémarrage de " + label + " en cours…", false);
  try {
    const reponse = await eel.outils_restart(outilId)();
    if (!reponse || reponse.ok === false) {
      outilsMessage(
        ((reponse && reponse.message) || "Redémarrage impossible.") +
          ((reponse && reponse.action) ? " " + reponse.action : ""),
        true
      );
    } else {
      outilsMessage("✅ " + (reponse.message || label + " redémarré."), false);
    }
  } catch (e) {
    outilsMessage("Le centre de contrôle n'a pas répondu : " + e, true);
  } finally {
    outilsBusy = false;
    await refreshOutils();
  }
}

async function outilsSauvegarder(outilId, label) {
  if (outilsBusy) return;
  outilsBusy = true;
  outilsMessage("Sauvegarde de " + label + " en cours…", false);
  try {
    const reponse = await eel.outils_backup(outilId)();
    if (!reponse || reponse.ok === false) {
      outilsMessage(
        ((reponse && reponse.message) || "Sauvegarde impossible.") +
          ((reponse && reponse.action) ? " " + reponse.action : ""),
        true
      );
    } else {
      outilsMessage("✅ " + (reponse.message || "Sauvegarde terminée."), false);
    }
  } catch (e) {
    outilsMessage("Le centre de contrôle n'a pas répondu : " + e, true);
  } finally {
    outilsBusy = false;
    await refreshOutils();
  }
}

async function outilsAfficherNouveauMotDePasse(outilId, label) {
  let reponse;
  try {
    reponse = await eel.outils_credentials(outilId)();
  } catch (e) {
    reponse = { ok: false, message: String(e) };
  }
  const ligne =
    outilsTrouverLigne(outilId) || document.getElementById("outilsList");
  if (!ligne) return;
  Array.from(ligne.children || [])
    .filter((enfant) => String(enfant.className || "").includes("outils-reset-secret"))
    .forEach((enfant) => outilsRetirerEnfant(ligne, enfant));
  const bloc = document.createElement("div");
  bloc.className = "outils-credentials outils-reset-secret";
  const titre = document.createElement("p");
  titre.className = "outils-cred-title";
  titre.textContent = "Nouveau mot de passe de " + label;
  bloc.appendChild(titre);
  let champ = null;
  const fermer = () => {
    if (champ) champ.value = "";
    outilsRetirerEnfant(ligne, bloc);
  };
  const actions = document.createElement("div");
  actions.className = "outils-cred-actions";
  if (!reponse || reponse.ok === false || !reponse.mot_de_passe) {
    const message = document.createElement("p");
    message.className = "outils-cred-message";
    message.textContent =
      "Le mot de passe a été changé, mais son affichage est impossible. " +
      "Utilise le bouton « Identifiants » pour le retrouver.";
    bloc.appendChild(message);
    actions.appendChild(
      outilsBouton("Fermer", "btn-outline-secondary ssh-btn", fermer)
    );
    bloc.appendChild(actions);
    ligne.appendChild(bloc);
    return;
  }
  const motDePasse = String(reponse.mot_de_passe);
  const login = String(reponse.identifiant || "");
  if (login) {
    const ligneLogin = document.createElement("p");
    ligneLogin.className = "outils-cred-line";
    const etiquetteLogin = document.createElement("span");
    etiquetteLogin.className = "outils-cred-label";
    etiquetteLogin.textContent = "Identifiant : ";
    const valeurLogin = document.createElement("code");
    valeurLogin.className = "outils-cred-value";
    valeurLogin.textContent = login;
    ligneLogin.appendChild(etiquetteLogin);
    ligneLogin.appendChild(valeurLogin);
    bloc.appendChild(ligneLogin);
  }
  const etiquetteMdp = document.createElement("p");
  etiquetteMdp.className = "outils-cred-line";
  etiquetteMdp.textContent = "Mot de passe :";
  bloc.appendChild(etiquetteMdp);
  champ = document.createElement("textarea");
  champ.className = "outils-cred-password outils-reset-password";
  champ.readOnly = true;
  champ.rows = 1;
  champ.spellcheck = false;
  champ.value = motDePasse;
  bloc.appendChild(champ);
  const note = document.createElement("p");
  note.className = "outils-cred-note";
  note.textContent =
    "Affiché une fois après le changement. Tu peux aussi le retrouver " +
    "avec le bouton « Identifiants ».";
  bloc.appendChild(note);
  actions.appendChild(
    outilsBouton("Copier le mot de passe", "btn-outline-primary ssh-btn", async () => {
      const ok = await outilsCopierTexte(motDePasse);
      outilsMessage(
        ok
          ? "Nouveau mot de passe de " + label + " copié."
          : "Copie impossible : sélectionne le mot de passe, puis fais Ctrl+C.",
        !ok
      );
    })
  );
  actions.appendChild(
    outilsBouton("Fermer", "btn-outline-secondary ssh-btn", fermer)
  );
  bloc.appendChild(actions);
  ligne.appendChild(bloc);
}

async function outilsReinitialiserMotDePasse(outilId, label) {
  if (outilsBusy) return;
  const ok = await confirmDialog(
    "Réinitialiser le mot de passe " + label,
    "Un nouveau mot de passe sera créé pour le compte administrateur de " +
      label +
      ".\n\nIl sera appliqué dans l'outil et enregistré sur le serveur " +
      "(droits 600) et dans les identifiants des outils. Il s'affiche une " +
      "seule fois après l'opération ; tu peux aussi le retrouver avec le " +
      "bouton « Identifiants ». Il n'est jamais écrit dans le journal." +
      " Le conteneur de l'outil n'est redémarré que si c'est nécessaire." +
      "\n\nContinuer ?"
  );
  if (!ok) return;
  outilsBusy = true;
  outilsMessage("Changement du mot de passe de " + label + " en cours…", false);
  let succes = false;
  try {
    const reponse = await eel.outils_reset_password(outilId)();
    if (!reponse || reponse.ok === false) {
      outilsMessage(
        ((reponse && reponse.message) || "Changement du mot de passe impossible.") +
          ((reponse && reponse.action) ? " " + reponse.action : ""),
        true
      );
    } else {
      const fichier = reponse.file ? " dans " + reponse.file : "";
      const base =
        reponse.message ||
        "Nouveau mot de passe de " +
          label +
          " enregistré" +
          fichier +
          " (droits 600).";
      const registreKo = reponse.comptes_updated === false;
      const detailFichier =
        reponse.file && !base.includes(reponse.file)
          ? " Fichier : " + reponse.file + "."
          : "";
      outilsMessage(
        (registreKo ? "⚠️ " : "✅ ") +
          base +
          detailFichier +
          (registreKo
            ? " Le fichier des identifiants des outils n'a pas pu être mis à jour : signale-le avant de te fier au bouton Identifiants."
            : ""),
        registreKo
      );
      succes = true;
    }
  } catch (e) {
    outilsMessage("Le centre de contrôle n'a pas répondu : " + e, true);
  } finally {
    outilsBusy = false;
    await refreshOutils();
  }
  if (succes) await outilsAfficherNouveauMotDePasse(outilId, label);
}
