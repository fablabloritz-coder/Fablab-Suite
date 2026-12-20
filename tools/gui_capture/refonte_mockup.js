/* Maquette de la refonte du parcours graphique FabHome.
 *
 * Ce script n'est pas charge par l'application : capture_refonte_gui.py
 * l'injecte dans la page beta reelle (commit e4720663) pour fabriquer la
 * capture « apres » a partir des cartes et boutons existants. Aucun bouton
 * n'est recree : les noeuds sont deplaces, renommes ou regroupes, et les
 * identifiants existants sont conserves.
 */
(function () {
  "use strict";

  const q = (sel, root) => (root || document).querySelector(sel);
  const qa = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  const node = (tag, cls, html) => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (html !== undefined) el.innerHTML = html;
    return el;
  };
  const moveInto = (el, parent, title) => {
    if (!el || !parent) return;
    if (title) parent.appendChild(node("p", "refonte-block-title", title));
    parent.appendChild(el);
  };

  function setLegend(fieldset, number, text, tag) {
    if (!fieldset) return;
    const legend = q(".simple-choice-legend", fieldset);
    if (!legend) return;
    legend.innerHTML =
      '<span class="refonte-step-num" aria-hidden="true">' + number + "</span>" +
      "<span>" + text + "</span>" +
      (tag ? '<span class="refonte-step-tag">' + tag + "</span>" : "");
    legend.classList.add("refonte-step-legend");
  }

  /* ─────────────────────────── MODE SIMPLE ─────────────────────────── */
  window.applyMockupSimple = function (plan) {
    plan = plan || {};
    const ready = Boolean(plan.keycloak_ready && plan.apps_connected);
    const hasAccount = Boolean(plan.first_account_ready);

    const shell = q(".simple-shell");
    const setup = q("#simpleSetup");
    if (!shell || !setup) return;
    setup.classList.add("refonte-simple-setup");

    // Ordre cible : connexion, état, mise en route, adresses/certificat,
    // alertes, compte de secours, journal. Les blocs masqués restent en place.
    const conn = q("#simpleConnection");
    const status = q("#simpleStatus");
    const addresses = q("#simpleAddresses");
    const https = q("#simpleHttpsPanel");
    const alerts = q("#simpleBackupAlerts");
    const admin = q(".suite-admin-card[data-suite-admin]", shell);
    if (conn && status) {
      conn.after(status);
      status.after(setup);
    }
    if (alerts) {
      if (https) https.after(alerts);
      else if (addresses) addresses.after(alerts);
    }
    if (alerts && admin) alerts.after(admin);
    if (admin) {
      const adminNote = q("[data-suite-admin-note]", admin);
      if (adminNote) {
        adminNote.textContent = ready
          ? "La connexion pour tout le monde est active : cette carte ne change que le compte de secours local. Le compte du lycée n'est pas touché."
          : "Cette carte crée le compte de secours local, utilisé si le service de connexion tombe.";
      }
    }

    // Textes de tête : mots simples, aucun jargon.
    const title = q("#simpleSetupTitle");
    if (title) title.innerHTML = '<span aria-hidden="true">🚀</span> Mise en route';
    const lead = q(".simple-setup-lead", setup);
    if (lead) {
      lead.textContent =
        "Trois étapes simples, puis un seul bouton. Le centre de contrôle installe la suite, prépare la connexion et branche les applications pour toi.";
    }

    const fieldsets = qa("fieldset.simple-choice-group", setup);
    const expo = fieldsets[0];
    const login = fieldsets[1];
    if (expo) {
      expo.classList.add("refonte-choice-grid");
      setLegend(expo, "1", "Comment la suite sera-t-elle jointe ?", "accès au serveur");
    }
    if (login) {
      setLegend(login, "2", "Comment veux-tu te connecter ?", "un seul choix");
      const choices = qa(".simple-choice", login);
      if (choices[0]) {
        const titleEl = q(".simple-choice-title", choices[0]);
        const textEl = q(".simple-choice-text", choices[0]);
        if (titleEl) titleEl.textContent = "Compte admin local";
        if (textEl) {
          textEl.textContent =
            "Un compte créé sur le serveur. C'est toujours l'issue de secours si le service de connexion tombe.";
        }
      }
      if (choices[1]) {
        choices[1].classList.add("refonte-sso-choice");
        const titleEl = q(".simple-choice-title", choices[1]);
        const textEl = q("#simpleSsoText");
        if (titleEl) {
          titleEl.innerHTML =
            'Un compte pour tout le monde <span class="simple-choice-recommended">recommandé</span>';
        }
        if (textEl) {
          textEl.textContent =
            "Chaque personne se connecte une fois et retrouve les cinq applications. Le centre de contrôle installe le service de connexion (Keycloak) et branche les applications : rien à régler à la main.";
        }
        const radio = q('input[type="radio"]', choices[1]);
        if (radio) {
          radio.disabled = false;
          radio.checked = true;
        }
      }
      const localRadio = q('#simpleAuthLocal');
      if (localRadio) localRadio.checked = false;
    }

    // Récapitulatif d'état : prêt / à préparer, avec un symbole par ligne.
    const checklist = node("div", "refonte-readiness");
    checklist.id = "refonteReadiness";
    const pill = (kind, label) =>
      '<span class="refonte-pill refonte-pill--' + kind + '">' +
      (kind === "ok" ? "✓" : "•") + " " + label + "</span>";
    const lines = ready
      ? [
          [pill("ok", "Prêt"), "Service de connexion", "Keycloak est installé et répond."],
          [pill("ok", "Prêt"), "Applications branchées", "Les 5 applications partagent le même compte."],
          [
            hasAccount ? pill("ok", "Prêt") : pill("wait", "À créer"),
            "Premier compte",
            hasAccount
              ? "Le compte administrateur « admin » existe déjà : tu peux te connecter."
              : "Ton compte administrateur sera créé à la fin.",
          ],
        ]
      : [
          [pill("wait", "À installer"), "Service de connexion", "Keycloak et sa base, sans rien régler à la main."],
          [pill("wait", "À brancher"), "Applications", "Les 5 applications reliées automatiquement."],
          [pill("wait", "À créer"), "Premier compte", "Ton compte administrateur pour te connecter dès la fin."],
        ];
    checklist.innerHTML =
      '<p class="refonte-readiness-title">' +
      (ready ? "✨ Préparé automatiquement" : "✨ Le centre de contrôle va tout préparer") +
      '</p><ul class="refonte-readiness-list">' +
      lines
        .map(
          ([tag, name, detail]) =>
            "<li>" + tag + "<strong>" + name + "</strong><span>" + detail + "</span></li>"
        )
        .join("") +
      "</ul>" +
      '<p class="refonte-readiness-foot">' +
      (ready
        ? "Tu peux te connecter tout de suite. Le compte admin local reste l'issue de secours."
        : "Un seul clic installe, branche et crée le premier compte. Rien d'autre à préparer.") +
      "</p>";
    if (login) login.after(checklist);

    // Étape 3 : un seul geste, un libellé qui dit ce qui va se passer.
    const note = q("#simpleSetupNote");
    if (note) {
      note.textContent = ready
        ? "La suite est à jour et la connexion est prête."
        : "Rien n'est encore installé sur ce serveur.";
    }
    const run = q(".simple-run", setup);
    if (run) {
      const label = node("div", "refonte-run-label");
      label.innerHTML =
        '<span class="refonte-step-num" aria-hidden="true">3</span> Un seul geste';
      run.before(label);
    }
    const button = q("#simpleInstallUpdate");
    if (button) {
      button.textContent = ready
        ? "✓ Tout est prêt"
        : "⬇ Installer et préparer la connexion";
      button.disabled = ready;
    }
    const hint = q("#simpleRunHint");
    if (hint) hint.textContent = "";
  };

  /* ─────────────────────────── MODE AVANCÉ ─────────────────────────── */
  window.applyMockupAvance = function () {
    const nav = q("#mainNav");
    if (!nav) return;

    // Titres de vues connus de showView (objet global de app.js).
    if (typeof VIEW_TITLES !== "undefined" && VIEW_TITLES) {
      VIEW_TITLES.connexion = "Connexion";
      VIEW_TITLES.nettoyage = "Entretien";
    }

    // 1. Menu : 7 entrées, Canal bêta devient un onglet d'Installation.
    const labels = {
      sante: "🩺 Santé",
      installation: "📦 Installation",
      sauvegardes: "💾 Sauvegardes",
      alertes: "🔔 Alertes",
      nettoyage: "🧰 Entretien",
      journal: "📜 Journal",
    };
    Object.keys(labels).forEach((view) => {
      const btn = q('[data-view="' + view + '"]', nav);
      if (!btn) return;
      btn.innerHTML =
        '<span class="sidebar-ico" aria-hidden="true">' +
        labels[view].split(" ")[0] +
        "</span>" +
        labels[view].split(" ").slice(1).join(" ");
    });
    const betaNav = q('[data-view="beta"]', nav);
    if (betaNav) betaNav.remove();
    const connBtn = node(
      "button",
      "sidebar-link",
      '<span class="sidebar-ico" aria-hidden="true">🔐</span>Connexion'
    );
    connBtn.type = "button";
    connBtn.dataset.view = "connexion";
    connBtn.addEventListener("click", () => {
      if (typeof showView === "function") showView("connexion");
    });
    const sauvegardesNav = q('[data-view="sauvegardes"]', nav);
    if (sauvegardesNav) sauvegardesNav.before(connBtn);

    // 2. Vue Connexion : Keycloak + comptes + postes + admin PretGo.
    const connexion = node("section", "view refonte-connexion-view");
    connexion.id = "view-connexion";
    connexion.setAttribute("role", "region");
    connexion.setAttribute("aria-labelledby", "viewTitle");
    connexion.innerHTML =
      '<div class="refonte-view-head"><h2>🔐 Connexion et comptes</h2>' +
      "<p>Un seul endroit pour le service de connexion, les comptes et les postes de comptoir. " +
      "En cas de panne du service de connexion, le compte admin local reste l'issue de secours.</p></div>";
    const viewSauvegardes = q("#view-sauvegardes");
    if (viewSauvegardes) viewSauvegardes.before(connexion);

    const keycloakCard = q("#keycloakCard");
    const suiteAdmin = q("#view-sante .suite-admin-card[data-suite-admin]");
    const posteCard = q("#posteCard");
    const pretgoCard = q("#pretgoAdminCard");
    moveInto(keycloakCard, connexion, "Service de connexion");
    moveInto(suiteAdmin, connexion, "Comptes de secours");
    if (pretgoCard) {
      const header = q(".card-header small", pretgoCard);
      if (header) header.innerHTML = "🔑 Compte admin PretGo (secours)";
      connexion.appendChild(pretgoCard);
    }
    moveInto(posteCard, connexion, "Postes partagés");

    // 2b. Sauvegarde Keycloak : quitte la carte Connexion pour Sauvegardes.
    const kcBackup = q("#keycloakBackup");
    const kcRestore = q("#keycloakRestore");
    if (kcBackup && kcRestore && viewSauvegardes) {
      const block = node("div", "card card-dark mb-3 refonte-kc-backup");
      block.id = "refonteKeycloakBackup";
      block.innerHTML =
        '<div class="card-header py-1 px-2"><small>🔐 Sauvegarde de la connexion</small></div>' +
        '<div class="card-body py-2 px-2"><p class="maintenance-note">Sauvegarde ou restaure les comptes et les réglages de la connexion (Keycloak), sans toucher aux données des applications.</p>' +
        '<div class="refonte-row"></div></div>';
      const row = q(".refonte-row", block);
      kcBackup.innerHTML = "💾 Sauvegarder les comptes";
      kcRestore.innerHTML = "↺ Restaurer les comptes";
      row.appendChild(kcBackup);
      row.appendChild(kcRestore);
      const firstBackupCard = q(".card.card-dark", viewSauvegardes);
      if (firstBackupCard) firstBackupCard.after(block);
      else viewSauvegardes.prepend(block);
    }

    // 3. Santé : vue de synthèse. Les doublons partent vers leur vue.
    const sante = q("#view-sante");
    if (sante) {
      const actionGrid = q(".action-grid", sante);
      if (actionGrid) actionGrid.remove();
      // Boutons dynamiques des contrôles détaillés -> renvoi vers la vue.
      const targetByAction = {
        refresh: "sante",
        backup: "sauvegardes",
        verify: "sauvegardes",
        quarantine: "sauvegardes",
        "pull-offsite": "sauvegardes",
        "choose-offsite-dir": "sauvegardes",
        "disable-offsite-task": "sauvegardes",
        "install-backup-timer": "sauvegardes",
        "install-verify-timer": "sauvegardes",
        "configure-notify": "alertes",
        "notify-test": "alertes",
        install: "installation",
        audit: "installation",
        "repair-env": "installation",
        "configure-oidc": "connexion",
        "configure-domaine": "installation",
      };
      const targetLabels = {
        sante: "Relire dans Santé",
        sauvegardes: "Ouvrir Sauvegardes",
        alertes: "Ouvrir Alertes",
        installation: "Ouvrir Installation",
        connexion: "Ouvrir Connexion",
      };
      qa("#healthChecks [data-health-action]").forEach((btn) => {
        const action = btn.dataset.healthAction;
        const target = targetByAction[action];
        if (!target) return;
        const row = btn.closest(".health-row") || btn.parentElement;
        if (row && q('.refonte-link[data-view-target="' + target + '"]', row)) {
          btn.remove();
          return;
        }
        const link = node(
          "a",
          "refonte-link",
          "→ " + (targetLabels[target] || "Ouvrir la vue")
        );
        link.href = "#";
        link.dataset.viewTarget = target;
        btn.replaceWith(link);
      });
      // Le journal récent replié de Santé doublait le terminal de la vue
      // Journal : on le retire, le terminal reste la seule source.
      const journalCard = q("#healthJournalCard");
      if (journalCard) journalCard.remove();
      // Ajout d'un bandeau d'en-tête lisible en tête de Santé.
      const banner = q("#healthBanner", sante);
      const note = q("#healthCard .maintenance-note");
      if (note) {
        note.textContent =
          "Chaque ligne dit la cause et l'action exacte. Les actions s'ouvrent dans leur vue dédiée ; aucune ligne de commande n'est nécessaire.";
      }
      if (banner) {
        const intro = node(
          "div",
          "refonte-view-head",
          "<h2>🩺 Santé de la suite</h2><p>Vue de synthèse : état général, sauvegarde, vérification, disque et contrôles détaillés. Chaque action s'ouvre dans sa vue dédiée.</p>"
        );
        sante.prepend(intro);
      }
    }

    // 4. Installation : Local, Serveur SSH, Bêta. Zéro doublon d'action.
    const installation = q("#view-installation");
    const sshPane = q("#sshPane");
    if (sshPane) {
      // Phase 1 et Phase 2 dupliquaient la frise : on les retire.
      qa(":scope > .card.card-dark", sshPane).forEach((card) => {
        const header = q(".card-header small", card);
        const txt = header ? header.textContent : "";
        if (txt.includes("Préparation") || txt.includes("Déploiement")) card.remove();
      });
      // La carte Monitoring garde les actions uniques (relance, statut, logs).
      const phase3 = qa(":scope > .card.card-dark", sshPane).find((card) => {
        const header = q(".card-header small", card);
        return header && header.textContent.includes("Monitoring");
      });
      if (phase3) {
        const header = q(".card-header small", phase3);
        if (header) header.innerHTML = "📊 Suivi et relance";
        const body = q(".card-body", phase3);
        if (body) body.prepend(node("p", "maintenance-note", "Actions uniques côté serveur : relancer la suite, lire l'état des applications ou leurs journaux."));
      }
      // Maintenance dossiers -> Entretien.
      const dirsCard = qa(":scope > .card.card-dark", sshPane).find((card) => {
        const header = q(".card-header small", card);
        return header && header.textContent.includes("Maintenance dossiers");
      });
      if (dirsCard) dirsCard.id = "dirsCard";
      // Note de la frise : pointer vers le nouvel onglet Bêta.
      qa(".install-flow-sub, .install-flow-group-sub, .install-tip", sshPane).forEach((el) => {
        el.textContent = el.textContent
          .replace(/vue\s*«\s*Canal b[^»]+»/gi, "onglet « Bêta » de cette vue")
          .replace(/vue\s+&laquo;\s*Canal b[^&]+&raquo;/gi, "onglet « Bêta » de cette vue");
      });
      // Carte Domaine public : déplacée du bandeau Santé vers Installation.
      const domaineBtn = q('#healthBanner [data-health-action="configure-domaine"]');
      if (domaineBtn && installation) {
        domaineBtn.innerHTML = "🌐 Domaine public";
        const domainCard = node("div", "card card-dark mb-3 refonte-domain-card");
        domainCard.id = "refonteDomaineCard";
        domainCard.innerHTML =
          '<div class="card-header py-1 px-2"><small>🌐 Adresses et domaine public</small></div>' +
          '<div class="card-body py-2 px-2"><p>Règle le nom de domaine public des cinq applications. Les adresses <code>https://</code> suivent automatiquement.</p></div>';
        q(".card-body", domainCard).appendChild(domaineBtn);
        const tabs = q("#deployTabs", installation);
        if (tabs) tabs.before(domainCard);
        else installation.prepend(domainCard);
      }
    }

    // Onglet Bêta dans Installation.
    const deployTabs = q("#deployTabs");
    const tabContent = q("#tabContent");
    const viewBeta = q("#view-beta");
    if (deployTabs && tabContent && viewBeta) {
      const li = node("li", "nav-item");
      li.setAttribute("role", "presentation");
      li.innerHTML =
        '<button class="nav-link" id="betaTab" data-bs-toggle="tab" data-bs-target="#betaPane" type="button" role="tab">🧪 Bêta</button>';
      deployTabs.appendChild(li);
      const betaPane = node("div", "tab-pane fade");
      betaPane.id = "betaPane";
      betaPane.setAttribute("role", "tabpanel");
      const betaCard = q(".card", viewBeta);
      if (betaCard) {
        const header = q(".card-header small", betaCard);
        if (header) header.textContent = "🧪 Canal bêta — installer ou mettre à jour";
        const intro = q(".card-body > p.small", betaCard);
        if (intro) {
          intro.innerHTML =
            "La bêta vit dans <span class=\"maintenance-mono\">$HOME/fablab-suite-beta</span>, sur les ports du stable + 100, avec sa propre copie des bases. Le stable, ses données et ses services ne sont pas modifiés. Un seul bouton installe la bêta ou la met à jour.";
        }
        const installBtn = q('[data-action="action_install_beta"]', betaCard);
        if (installBtn) {
          installBtn.innerHTML = "⬇ Installer ou mettre à jour la bêta";
          installBtn.dataset.help =
            "Installe ou met à jour la bêta (branche beta) dans $HOME/fablab-suite-beta, sur les ports du stable + 100, avec une copie de la base. Le stable n'est pas modifié.";
        }
        betaPane.appendChild(betaCard);
      }
      tabContent.appendChild(betaPane);
      viewBeta.remove();
    }

    // 5. Entretien : ex-Nettoyage + Entretien + Espace & maintenance + Dossiers.
    const entretien = q("#view-nettoyage");
    if (entretien) {
      entretien.classList.add("refonte-entretien-view");
      const cleanupCard = q("#cleanupCard");
      const entretienCard = q("#entretienCard");
      const maintenanceCard = q("#maintenanceCard");
      const dirsCard = q("#dirsCard");
      if (cleanupCard) cleanupCard.remove();
      entretien.innerHTML =
        '<div class="refonte-view-head"><h2>🧰 Entretien et espace</h2>' +
        "<p>Tout ce qui libère de la place et garde le serveur propre, au même endroit : entretien hebdomadaire, espace disque, restes d'installation et dossiers du serveur. Rien n'est supprimé sans ton accord.</p></div>";
      moveInto(entretienCard, entretien, "Entretien automatique");
      moveInto(maintenanceCard, entretien, "Espace et lecture seule");
      if (cleanupCard) {
        const header = q(".card-header small", cleanupCard);
        if (header) header.innerHTML = "🧹 Restes d'installation";
        moveInto(cleanupCard, entretien, "Nettoyage prudent");
      }
      if (dirsCard) {
        const header = q(".card-header small", dirsCard);
        if (header) header.innerHTML = "📁 Dossiers du serveur";
        moveInto(dirsCard, entretien, "Dossiers et permissions");
      }
    }

    // 6. Alertes : « Acquitter les alertes » quitte Sauvegardes.
    const alertes = q("#view-alertes");
    const clearBtn = q('[data-action="action_clear_markers"]');
    if (alertes && clearBtn) {
      const header = q(".card-header small", alertes);
      if (header) header.innerHTML = "🔔 Alertes de sauvegarde et de vérification";
      const badge = q(".card-header .badge", alertes);
      if (badge) badge.textContent = "⚠ " + badge.textContent;
      clearBtn.innerHTML = "🚩 Acquitter les alertes";
      const row = q(".card-body > .d-flex.align-items-center.gap-2", alertes);
      if (row) row.appendChild(clearBtn);
      else q(".card-body", alertes).appendChild(clearBtn);
    }

    // 7. Sauvegardes : libellés harmonisés (les actions restent uniques).
    if (viewSauvegardes) {
      const intro = node(
        "div",
        "refonte-view-head",
        "<h2>💾 Sauvegardes</h2><p>Snapshots, vérification, restauration et copie hors-site. Les alertes de sauvegarde s'acquittent dans la vue Alertes.</p>"
      );
      viewSauvegardes.prepend(intro);
    }

    // 8. Journal : journal récent + terminal, libellé « Effacer ».
    const journal = q("#view-journal");
    if (journal) {
      journal.classList.add("refonte-journal-view");
      journal.prepend(
        node(
          "div",
          "refonte-view-head",
          "<h2>📜 Journal</h2><p>Le terminal complet des actions de la suite. Le journal Keycloak reste dans la carte Connexion.</p>"
        )
      );
      const clear = q("#btnClear");
      if (clear) clear.innerHTML = "🧹 Effacer";
    }
  };
})();
