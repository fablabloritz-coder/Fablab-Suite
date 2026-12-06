/* ═══ FabSuite Installer — Frontend Logic ═══ */

const DEFAULT_HELP = "Survole un bouton pour voir precisement ce qu'il fait.";
let selectedDirPath = "";
let currentMode = "local";

/* ─── Eel-exposed functions (called from Python) ─── */

eel.expose(log_append);
function log_append(text, tag) {
  const terminal = document.getElementById("terminal");
  const line = document.createElement("div");
  line.className = "log-line " + (tag || "log-normal").replace(/_/g, "-");
  line.textContent = text;
  terminal.appendChild(line);
  terminal.scrollTop = terminal.scrollHeight;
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
  renderActionState();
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
  refreshModeUI();
  // Etats de la carte Sauvegarde : lecture des la connexion ; a la
  // deconnexion on repasse a inconnu, sans appel au backend (plus de cible).
  refreshBackupCardStates();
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
    ? "Le mot de passe du compte admin PretGo a été réinitialisé."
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
    btn.disabled = isLocal || !actionsEnabled;
  });
  if (isLocal || !sshConnected) resetMaintenanceDisplay();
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
        `<div class="maintenance-snapshot-meta">${esc(backup.valid || 0)} valide(s) · ${esc(backup.invalid || 0)} invalide(s)${backup.stale ? " · " + esc(backup.stale) + " périmé(s)" : ""}</div>`;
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
    return;
  }
  if (etat.error) {
    el.className = "text-danger";
    el.textContent = etat.error;
    return;
  }
  if (!etat.snapshots) {
    el.className = "text-warning";
    el.textContent =
      "Dernier snapshot valide — aucun. Lance une sauvegarde des maintenant.";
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

function timerStateClass(etat) {
  if (etat.marker) return "text-danger";
  return timerDesactiveAuDemarrage(etat) ? "text-warning" : "text-muted";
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
    return;
  }
  if (etat.error) {
    setTimerInstallLabel("verifyTimerInstallLabel", false);
    el.className = "text-danger";
    el.textContent = etat.error;
    return;
  }
  if (!etat.installed) {
    setTimerInstallLabel("verifyTimerInstallLabel", false);
    el.className = "text-warning";
    el.textContent =
      etat.hint ||
      "Timer non installé : lance ./fabsuite-ubuntu.sh install-verify-timer.";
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
    parties.push(`prochaine exécution : ${etat.next || "inconnue"}`);
  }
  parties.push(`dernière vérification : ${dernier}`);
  parties.push(
    etat.marker ? `MARQUEUR DÉGRADÉ : ${etat.marker}` : "marqueur dégradé : absent",
  );
  el.className = timerStateClass(etat);
  el.textContent = "Vérification planifiée — " + parties.join(" — ");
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
  return `${description} — prochaine exécution : ${
    etat.next || "inconnue"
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
    return;
  }
  if (etat.error) {
    setTimerInstallLabel("backupTimerInstallLabel", false);
    el.className = "text-danger";
    el.textContent = etat.error;
    return;
  }
  if (!etat.installed) {
    setTimerInstallLabel("backupTimerInstallLabel", false);
    el.className = "text-warning";
    el.textContent =
      etat.hint ||
      "Timer non installé : lance ./fabsuite-ubuntu.sh install-backup-timer.";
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
}

function notificationDestinationSummary(etat) {
  const cibles = [
    etat.webhook ? "webhook configuré" : "webhook absent",
    etat.email ? "mail configuré" : "mail absent",
  ];
  return cibles.join(", ");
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
    notificationServiceSummary("backup", etat.backup || {}),
    notificationServiceSummary("verify", etat.verify || {}),
  ];
  const aucuneCible = !etat.webhook && !etat.email;
  el.className = aucuneCible ? "text-warning" : "text-muted";
  el.textContent =
    "Notifications d'échec — " +
    parties.join(" — ") +
    (aucuneCible
      ? " — aucune alerte ne sera envoyée : configure FABSUITE_NOTIFY_WEBHOOK_URL ou FABSUITE_NOTIFY_EMAIL."
      : "");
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

async function dispatchAction(action, btn) {
  // Restauration: choisir un snapshot valide avant l'appel au helper.
  if (action === "action_restore") {
    await openRestoreDialog();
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
  if (confirmation !== "PretGo") {
    showPretgoResetValidation("Saisissez exactement PretGo pour confirmer.");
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
    document.getElementById("localLogsApp").value = state.logs_app;
    document.getElementById("sshLogsApp").value = state.logs_app;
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
}

document.addEventListener("DOMContentLoaded", () => {

  // Chargement de l'etat Python sans bloquer l'initialisation : les boutons
  // restent utilisables meme si le backend repond lentement ou pas du tout.
  eel.get_state()()
    .then(applyBackendState)
    .catch((e) => console.error("Failed to load state:", e));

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
      currentMode = e.target.dataset.mode;
      eel.set_state("run_mode", currentMode);
      refreshModeUI();
      // Un passage en Local (ou un onglet SSH sans connexion) ne doit pas
      // laisser les lignes d'etat issues du serveur.
      refreshBackupCardStates();
      eel.refresh_actions_state();
    });
  });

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
      // Une exception du front ne doit pas laisser le clic sans effet visible.
      dispatchAction(action, btn).catch((e) =>
        show_alert("Erreur", "Action interrompue: " + e)
      );
    });
  });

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

  // Initial UI state
  refreshModeUI();
  eel.refresh_actions_state();
});
