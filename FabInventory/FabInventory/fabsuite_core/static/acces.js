/* Politique d'accès commune : réglages par cases et confirmation ponctuelle.
 *
 * Le script est chargé dans le socle de l'application (pour la fenêtre de
 * confirmation) et sur la page de réglages /acces-admin. Il intercepte les
 * réponses 403 « access_password_required » des requêtes fetch, demande le
 * mot de passe administrateur dans une fenêtre, puis rejoue la requête avec
 * un jeton court lié à l'action. La session du poste n'est jamais modifiée.
 */
(function () {
  "use strict";

  var HEADER = "X-FabSuite-Access-Token";

  function jetonCsrf() {
    var meta = document.querySelector('meta[name="csrf-token"]');
    if (meta && meta.content) return meta.content;
    if (window.FABSUITE_CSRF_TOKEN) return window.FABSUITE_CSRF_TOKEN;
    return "";
  }

  function enTeteJson(extra) {
    var headers = { "Content-Type": "application/json", "Accept": "application/json" };
    var csrf = jetonCsrf();
    if (csrf) headers["X-CSRF-Token"] = csrf;
    if (extra) {
      Object.keys(extra).forEach(function (key) { headers[key] = extra[key]; });
    }
    return headers;
  }

  function creerFenetre() {
    var dialog = document.createElement("dialog");
    dialog.className = "fs-acces-demande";
    dialog.setAttribute("aria-labelledby", "fs-acces-demande-titre");
    dialog.innerHTML =
      '<div class="fs-acces-demande-boite">' +
        '<div class="fs-acces-demande-icone" aria-hidden="true">🔒</div>' +
        '<h2 class="fs-acces-demande-titre" id="fs-acces-demande-titre">' +
          "Mot de passe administrateur demandé" +
        "</h2>" +
        '<p class="fs-acces-demande-sous-titre">' +
          "Déverrouillage administrateur demandé avant cette action." +
        "</p>" +
        '<div class="fs-acces-demande-action">' +
          "<small>Action demandée</small>" +
          '<strong data-fs-acces-libelle></strong>' +
          '<span class="fs-acces-demande-niveau" data-fs-acces-niveau></span>' +
        "</div>" +
        '<p class="fs-acces-demande-aide">' +
          "Après confirmation, l'accès administrateur reste ouvert selon la " +
          "durée configurée (30 minutes par défaut). " +
          "La session du poste reste ouverte." +
        "</p>" +
        '<div class="fs-acces-demande-champ">' +
          '<label for="fs-acces-demande-mdp">Mot de passe administrateur</label>' +
          '<input id="fs-acces-demande-mdp" type="password" ' +
            'autocomplete="current-password" inputmode="text" ' +
            'name="fabsuite-access-password">' +
        "</div>" +
        '<p class="fs-acces-demande-erreur" role="alert" hidden></p>' +
        '<div class="fs-acces-demande-boutons">' +
          '<button type="button" class="fs-acces-btn" data-fs-acces-annuler>' +
            "Annuler" +
          "</button>" +
          '<button type="button" class="fs-acces-btn fs-acces-btn--primary" ' +
            'data-fs-acces-confirmer>Confirmer</button>' +
        "</div>" +
      "</div>";
    document.body.appendChild(dialog);

    var input = dialog.querySelector("#fs-acces-demande-mdp");
    var libelle = dialog.querySelector("[data-fs-acces-libelle]");
    var niveau = dialog.querySelector("[data-fs-acces-niveau]");
    var erreur = dialog.querySelector(".fs-acces-demande-erreur");
    var btnAnnuler = dialog.querySelector("[data-fs-acces-annuler]");
    var btnConfirmer = dialog.querySelector("[data-fs-acces-confirmer]");

    var etat = {
      resolve: null,
      payload: null,
      occupe: false,
    };
    var file = [];

    function afficherErreur(message) {
      erreur.textContent = message || "";
      erreur.hidden = !message;
    }

    function presenterSuivant() {
      if (etat.resolve || !file.length) return;
      var item = file.shift();
      var payload = item.payload;
      etat.resolve = item.resolve;
      etat.payload = payload;
      etat.occupe = false;
      libelle.textContent = payload.action_label || payload.action_id || "Action";
      if (payload.level === "locked") {
        niveau.textContent = "Toujours protégé — non décochable, même règle de déverrouillage";
      } else {
        niveau.textContent = "Protégé — déverrouillage administrateur demandé avant l'action";
      }
      afficherErreur("");
      input.value = "";
      btnAnnuler.disabled = false;
      btnConfirmer.disabled = false;
      if (!dialog.open) dialog.showModal();
      window.setTimeout(function () { input.focus(); }, 20);
    }

    function terminer(valeur, deverrouille) {
      var resolve = etat.resolve;
      etat.resolve = null;
      etat.payload = null;
      etat.occupe = false;
      if (dialog.open) dialog.close();
      if (resolve) resolve(valeur);
      if (deverrouille) {
        // Les requêtes déjà refusées pendant la saisie sont rejouées sans
        // nouvelle demande : le déverrouillage admin vient d'être posé.
        var restants = file.splice(0);
        restants.forEach(function (item) { item.resolve(DEVERROUILLE); });
      }
      // Deux requêtes protégées simultanées sont présentées l'une après
      // l'autre : aucune promesse ne reste suspendue.
      window.setTimeout(presenterSuivant, 0);
    }

    function annuler() {
      if (etat.occupe) return;
      terminer(null);
    }

    async function confirmer() {
      if (etat.occupe || !etat.payload) return;
      var password = input.value;
      if (!password) {
        afficherErreur("Saisissez le mot de passe administrateur.");
        input.focus();
        return;
      }
      afficherErreur("");
      etat.occupe = true;
      btnAnnuler.disabled = true;
      btnConfirmer.disabled = true;
      var payload = etat.payload;
      var url = payload.confirm_url || "/acces-admin/api/confirmer";
      try {
        var reponse = await window.__fabsuiteFetchOrigine(url, {
          method: "POST",
          credentials: "same-origin",
          headers: enTeteJson(),
          body: JSON.stringify({
            action_id: payload.action_id,
            password: password,
          }),
        });
        var data = null;
        try { data = await reponse.json(); } catch (e) { data = null; }
        if (reponse.ok && data && data.token) {
          input.value = "";
          etat.occupe = false;
          btnAnnuler.disabled = false;
          btnConfirmer.disabled = false;
          dernierDeverrouillage = Date.now();
          terminer(data.token, true);
          return;
        }
        afficherErreur(
          (data && (data.error || data.message)) ||
          "Mot de passe administrateur refusé."
        );
        input.select();
      } catch (e) {
        afficherErreur("Impossible de vérifier le mot de passe. Réessayez.");
      }
      etat.occupe = false;
      btnAnnuler.disabled = false;
      btnConfirmer.disabled = false;
      input.focus();
    }

    btnAnnuler.addEventListener("click", annuler);
    btnConfirmer.addEventListener("click", confirmer);
    input.addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        event.preventDefault();
        confirmer();
      }
    });
    dialog.addEventListener("cancel", function (event) {
      event.preventDefault();
      annuler();
    });
    dialog.addEventListener("close", function () {
      if (etat.resolve) terminer(null);
    });

    return {
      ouvrir: function (payload) {
        return new Promise(function (resolve) {
          file.push({ payload: payload, resolve: resolve });
          presenterSuivant();
        });
      },
      element: dialog,
    };
  }

  /* Valeur rendue par la fenêtre quand une autre requête a déjà obtenu le
   * déverrouillage admin : la requête en attente est rejouée sans mot de
   * passe et sans nouveau jeton. */
  var DEVERROUILLE = { deverrouille: true };
  var RETRY_DEVERROUILLE_MS = 5000;
  var fenetre = null;
  var dernierDeverrouillage = 0;

  function demanderMotDePasse(payload) {
    if (!fenetre) fenetre = creerFenetre();
    return fenetre.ouvrir(payload);
  }

  function installerFetch() {
    if (window.__fabsuiteAccesFetch) return;
    window.__fabsuiteAccesFetch = true;
    var origine = window.fetch.bind(window);
    window.__fabsuiteFetchOrigine = origine;

    async function fetchAvecConfirmation(input, init) {
      var modele = input instanceof Request ? input.clone() : input;
      var baseInit = init ? Object.assign({}, init) : {};
      var baseHeaders = new Headers(
        baseInit.headers ||
        (modele instanceof Request ? modele.headers : undefined)
      );
      var token = null;
      var reponse = null;
      var rejoue = false;

      for (var essai = 0; essai < 4; essai++) {
        var headers = new Headers(baseHeaders);
        if (token) headers.set(HEADER, token);
        var options = Object.assign({}, baseInit, { headers: headers });
        var requete = modele instanceof Request ? modele.clone() : modele;
        reponse = await origine(requete, options);
        if (reponse.status !== 403) return reponse;

        var data = null;
        try {
          data = await reponse.clone().json();
        } catch (e) {
          return reponse;
        }
        if (!data || data.code !== "access_password_required") {
          return reponse;
        }
        // Une confirmation vient d'être acceptée (souvent pour une requête
        // voisine du même écran) : on rejoue une fois sans redemander.
        if (!token && !rejoue &&
            Date.now() - dernierDeverrouillage < RETRY_DEVERROUILLE_MS) {
          rejoue = true;
          continue;
        }
        token = await demanderMotDePasse(data);
        if (token === DEVERROUILLE) {
          // Le déverrouillage admin vient d'être posé : le serveur acceptera
          // la requête rejouée sans jeton.
          token = null;
          rejoue = true;
          continue;
        }
        if (!token) return reponse;
      }
      return reponse;
    }

    window.fetch = fetchAvecConfirmation;
  }

  /* ── Formulaires HTML natifs (POST) ─────────────────────────────────────
   * Les pages existantes gardent leurs <form method="post">. Un préflight
   * serveur dit si l'action demande un mot de passe : une action libre ou
   * exemptée garde l'envoi natif du navigateur. Si elle est protégée, la
   * fenêtre de confirmation s'ouvre sans quitter la page ni perdre la saisie,
   * puis le jeton court est joint au formulaire et l'envoi redevient natif
   * (redirection, message flash et scripts de la page sont préservés).
   */
  function installerFormulaires() {
    if (window.__fabsuiteAccesFormulaires) return;
    window.__fabsuiteAccesFormulaires = true;
    document.addEventListener("submit", function (event) {
      if (event.defaultPrevented) return;
      var form = event.target;
      if (!(form instanceof HTMLFormElement)) return;
      var method = (form.getAttribute("method") || "get").toLowerCase();
      if (method !== "post") return;
      if (form.hasAttribute("data-no-access-intercept")) return;
      if (form.target && form.target !== "_self") return;
      // Les formulaires de changement de mot de passe sont des gestes
      // d'authentification : ils gardent leur envoi natif.
      if (form.querySelector('input[name="old_password"], input[name="new_password"]')) {
        return;
      }
      if (form.dataset.fsAccesEnvoi === "1") {
        delete form.dataset.fsAccesEnvoi;
        return;
      }
      event.preventDefault();
      verifierEtEnvoyer(form, event.submitter || null);
    });
  }

  async function actionProtegee(form) {
    var action = form.getAttribute("action") || window.location.href;
    var url;
    try {
      url = new URL(action, window.location.href);
    } catch (e) {
      return null;
    }
    if (url.origin !== window.location.origin) return null;
    try {
      var origine = window.__fabsuiteFetchOrigine || window.fetch.bind(window);
      var reponse = await origine(
        "/acces-admin/api/verifier?path=" + encodeURIComponent(url.pathname) +
          "&method=" + encodeURIComponent("POST"),
        { credentials: "same-origin", headers: { "Accept": "application/json" } }
      );
      if (!reponse.ok) return null;
      var data = await reponse.json();
      return data && data.requires_password ? data : null;
    } catch (e) {
      return null;
    }
  }

  async function verifierEtEnvoyer(form, submitter) {
    var payload = await actionProtegee(form);
    if (!payload) {
      // Action libre ou exemptée : envoi natif, la page reste inchangée.
      form.dataset.fsAccesEnvoi = "1";
      try {
        if (typeof form.requestSubmit === "function") {
          form.requestSubmit(submitter || undefined);
        } else {
          HTMLFormElement.prototype.submit.call(form);
        }
      } finally {
        delete form.dataset.fsAccesEnvoi;
      }
      return;
    }
    var token = await demanderMotDePasse(payload);
    if (!token) return; // Fenêtre annulée : la saisie reste sur la page.
    soumettreAvecJeton(
      form, submitter, token === DEVERROUILLE ? null : token
    );
  }

  function soumettreAvecJeton(form, submitter, token) {
    form.querySelectorAll('input[data-fs-acces-jeton="1"]').forEach(function (el) {
      el.remove();
    });
    function ajouter(nom, valeur) {
      var champ = document.createElement("input");
      champ.type = "hidden";
      champ.name = nom;
      champ.value = valeur;
      champ.dataset.fsAccesJeton = "1";
      form.appendChild(champ);
    }
    if (token) ajouter("_fabsuite_access_token", token);
    if (submitter && submitter.name) {
      ajouter(submitter.name, submitter.value || "");
    }
    if (submitter && submitter.hasAttribute("formaction")) {
      form.setAttribute("action", submitter.getAttribute("formaction"));
    }
    HTMLFormElement.prototype.submit.call(form);
  }

  /* ── Exports CSV/PDF (GET) ─────────────────────────────────────────────
   * Un clic sur un lien d'export, ou un appel à FabSuiteAcces.telecharger(),
   * récupère le fichier en fetch. Si la politique d'accès répond 403
   * « access_password_required », la fenêtre de confirmation demande le mot
   * de passe admin, puis le fetch est rejoué avec le jeton court lié à
   * l'action dans X-FabSuite-Access-Token. Le fichier est ensuite enregistré
   * par le navigateur sans quitter la page ni perdre son état. En niveau
   * libre, le serveur renvoie directement le fichier.
   */
  function estUrlExport(url) {
    var p = url.pathname;
    if (/\/master\/\d+\/export$/.test(p)) return true;
    if (/\/master\/\d+\/export\/importants(\.csv|\/pdf|\/checklist\.csv)?$/.test(p)) return true;
    if (/\/master\/\d+\/historique\.(csv|pdf)$/.test(p)) return true;
    if (/\/(export-prets(-en-cours)?|export-alertes|export-personnes|export-inventaire|export-reservations)$/.test(p)) return true;
    if (/\/statistiques\/export$/.test(p)) return true;
    if (/\/api\/admin\/rappels-export$/.test(p)) return true;
    if (/\/api\/export(\/|$)/.test(p)) return true;
    if (/\/api\/history\/export$/.test(p)) return true;
    if (/\/admin\/journal\/export\.csv$/.test(p)) return true;
    if (/\/rapports\/export\/.+\.(csv|pdf)$/.test(p)) return true;
    if (/\/rapports\/export\/importants\/pdf$/.test(p)) return true;
    if (/^\/search$/.test(p) && /(?:^|[?&])export=csv(?:&|$)/.test(url.search)) return true;
    return false;
  }

  function nomFichierDepuisReponse(reponse, url) {
    var dispo = reponse.headers.get("Content-Disposition") || "";
    var match = /filename\*=UTF-8''([^;]+)/i.exec(dispo) || /filename="?([^";]+)"?/i.exec(dispo);
    if (match && match[1]) {
      var nom = match[1].trim();
      try {
        return decodeURIComponent(nom);
      } catch (e) {
        return nom;
      }
    }
    try {
      var morceau = new URL(url, window.location.href).pathname.split("/").pop();
      if (morceau) return decodeURIComponent(morceau);
    } catch (e) { /* nom de repli */ }
    return "export";
  }

  function enregistrerFichier(blob, nom) {
    var href = URL.createObjectURL(blob);
    var lien = document.createElement("a");
    lien.href = href;
    lien.download = nom || "export";
    lien.style.display = "none";
    document.body.appendChild(lien);
    lien.click();
    lien.remove();
    window.setTimeout(function () { URL.revokeObjectURL(href); }, 1000);
  }

  function signalerErreurExport(message) {
    if (message) window.alert(message);
  }

  async function telecharger(url) {
    var cible;
    try {
      cible = new URL(url, window.location.href);
    } catch (e) {
      return false;
    }
    if (cible.origin !== window.location.origin) {
      window.location.href = cible.href;
      return true;
    }
    var origine = window.__fabsuiteFetchOrigine || window.fetch.bind(window);
    var jeton = null;
    var reponse = null;
    for (var essai = 0; essai < 3; essai++) {
      var entetes = { "Accept": "application/json" };
      if (jeton) entetes[HEADER] = jeton;
      reponse = await origine(cible.href, {
        method: "GET",
        credentials: "same-origin",
        headers: entetes,
      });
      if (reponse.status !== 403) break;
      var data = null;
      try { data = await reponse.clone().json(); } catch (e) { data = null; }
      if (!data || data.code !== "access_password_required") break;
      var resultat = await demanderMotDePasse(data);
      if (!resultat) return false; // Fenêtre annulée : aucun téléchargement.
      // Déverrouillage déjà posé par une requête voisine : le fichier est
      // rejoué sans jeton ; sinon le jeton court de l'action est joint.
      jeton = resultat === DEVERROUILLE ? null : resultat;
    }
    if (reponse.redirected && /(?:\/admin)?\/login(?:\?|$)/.test(reponse.url || "")) {
      signalerErreurExport("Authentification administrateur requise pour cet export.");
      return false;
    }
    if (!reponse.ok) {
      var erreur = null;
      try { erreur = await reponse.json(); } catch (e) { erreur = null; }
      signalerErreurExport(
        (erreur && (erreur.error || erreur.message)) ||
        "Téléchargement refusé."
      );
      return false;
    }
    var typeContenu = (reponse.headers.get("Content-Type") || "").toLowerCase();
    if (!reponse.headers.get("Content-Disposition") && typeContenu.indexOf("text/html") !== -1) {
      signalerErreurExport("Authentification administrateur requise pour cet export.");
      return false;
    }
    var blob = await reponse.blob();
    enregistrerFichier(blob, nomFichierDepuisReponse(reponse, cible.href));
    return true;
  }

  async function autoriserExport(actionId) {
    actionId = actionId || "suite.screen_export";
    try {
      var origine = window.__fabsuiteFetchOrigine || window.fetch.bind(window);
      var reponse = await origine(
        "/acces-admin/api/verifier?action_id=" + encodeURIComponent(actionId),
        { credentials: "same-origin", headers: { "Accept": "application/json" } }
      );
      if (!reponse.ok) return false;
      var data = await reponse.json();
      if (!data || !data.requires_password) return true;
      var jeton = await demanderMotDePasse(data);
      return !!jeton;
    } catch (e) {
      signalerErreurExport("Impossible de vérifier la politique d'accès. Réessayez.");
      return false;
    }
  }

  function installerExports() {
    if (window.__fabsuiteAccesExports) return;
    window.__fabsuiteAccesExports = true;
    document.addEventListener("click", function (event) {
      if (event.defaultPrevented || event.button !== 0 ||
          event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
        return;
      }
      var noeud = event.target;
      if (!noeud || noeud.nodeType !== 1 || !noeud.closest) return;
      var lien = noeud.closest("a[href]");
      if (!lien) return;
      if (lien.hasAttribute("data-fs-acces-natif")) return;
      if (lien.classList && lien.classList.contains("disabled")) return;
      var href = lien.getAttribute("href") || "";
      if (!href || href.charAt(0) === "#" || /^javascript:/i.test(href)) return;
      var url;
      try {
        url = new URL(lien.href, window.location.href);
      } catch (e) {
        return;
      }
      if (url.origin !== window.location.origin) return;
      if (!lien.hasAttribute("data-fs-export") && !estUrlExport(url)) return;
      event.preventDefault();
      telecharger(url.href).catch(function () {
        signalerErreurExport("Téléchargement impossible. Réessayez.");
      });
    });
  }

  /* ── Page de réglages ─────────────────────────────────────────────────── */

  function initialiserPage(page) {
    var apiPolicy = page.getAttribute("data-api-policy") || "/acces-admin/api/policy";
    var onglets = Array.prototype.slice.call(
      page.querySelectorAll("[data-fs-acces-onglet]")
    );
    var panneaux = Array.prototype.slice.call(
      page.querySelectorAll("[data-fs-acces-panneau]")
    );
    var statut = page.querySelector("[data-fs-acces-statut]");

    function activerOnglet(appId, majHash) {
      onglets.forEach(function (onglet) {
        var actif = onglet.getAttribute("data-fs-acces-onglet") === appId;
        onglet.setAttribute("aria-selected", actif ? "true" : "false");
        onglet.setAttribute("tabindex", actif ? "0" : "-1");
      });
      panneaux.forEach(function (panneau) {
        panneau.hidden =
          panneau.getAttribute("data-fs-acces-panneau") !== appId;
      });
      if (majHash && window.history && window.history.replaceState) {
        window.history.replaceState(null, "", "#" + appId);
      }
    }

    onglets.forEach(function (onglet, index) {
      onglet.addEventListener("click", function () {
        activerOnglet(onglet.getAttribute("data-fs-acces-onglet"), true);
      });
      onglet.addEventListener("keydown", function (event) {
        if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
        event.preventDefault();
        var delta = event.key === "ArrowRight" ? 1 : -1;
        var suivant = (index + delta + onglets.length) % onglets.length;
        onglets[suivant].focus();
        activerOnglet(
          onglets[suivant].getAttribute("data-fs-acces-onglet"), true
        );
      });
    });

    var hash = (window.location.hash || "").replace(/^#/, "");
    if (hash && onglets.some(function (o) {
      return o.getAttribute("data-fs-acces-onglet") === hash;
    })) {
      activerOnglet(hash, false);
    } else if (onglets.length) {
      activerOnglet(onglets[0].getAttribute("data-fs-acces-onglet"), false);
    }

    function majVides(liste) {
      var vide = liste.parentElement.querySelector(".fs-acces-vide");
      if (!vide) return;
      var actions = liste.querySelectorAll(".fs-acces-action");
      vide.hidden = actions.length > 0;
    }

    function annoncer(message, erreur) {
      var panneauActif = page.querySelector(
        ".fs-acces-panneau:not([hidden])"
      );
      var cible = panneauActif
        ? panneauActif.querySelector("[data-fs-acces-statut]")
        : statut;
      if (!cible) return;
      cible.textContent = message || "";
      cible.classList.toggle("fs-acces-statut--erreur", !!erreur);
    }

    function niveauCase(checkbox) {
      return checkbox.checked ? "checked" : "free";
    }

    page.querySelectorAll("[data-fs-acces-case]").forEach(function (checkbox) {
      checkbox.addEventListener("change", async function () {
        var ligne = checkbox.closest(".fs-acces-action");
        if (!ligne) return;
        if (ligne.getAttribute("data-verrouille") === "1") {
          checkbox.checked = true;
          return;
        }
        var actionId = checkbox.getAttribute("data-action-id") ||
          ligne.getAttribute("data-fs-acces-action");
        var cible = niveauCase(checkbox);
        var precedent = checkbox.checked ? "free" : "checked";
        checkbox.disabled = true;
        annoncer("Enregistrement…", false);
        try {
          var reponse = await window.fetch(apiPolicy, {
            method: "PUT",
            credentials: "same-origin",
            headers: enTeteJson(),
            body: JSON.stringify({ action_id: actionId, level: cible }),
          });
          var data = null;
          try { data = await reponse.json(); } catch (e) { data = null; }
          if (!reponse.ok || !data || !data.ok) {
            checkbox.checked = precedent === "checked";
            checkbox.disabled = false;
            annoncer(
              (data && data.error) || "Enregistrement impossible.",
              true
            );
            return;
          }
          var listeCible = page.querySelector(
            '[data-fs-acces-liste="' + cible + '"]'
          );
          var listeOrigine = ligne.parentElement;
          if (listeCible && listeOrigine !== listeCible) {
            listeCible.appendChild(ligne);
            majVides(listeOrigine);
            majVides(listeCible);
          }
          ligne.setAttribute("data-niveau", cible);
          checkbox.checked = cible === "checked";
          checkbox.setAttribute("data-niveau", cible);
          checkbox.disabled = false;
          annoncer("Réglage enregistré.", false);
        } catch (e) {
          checkbox.checked = precedent === "checked";
          checkbox.disabled = false;
          annoncer("Enregistrement impossible : réseau indisponible.", true);
        }
      });
    });

    page.querySelectorAll(".fs-acces-liste").forEach(majVides);
  }

  installerFetch();
  installerFormulaires();
  installerExports();
  window.FabSuiteAcces = {
    demanderMotDePasse: demanderMotDePasse,
    telecharger: telecharger,
    autoriserExport: autoriserExport,
  };

  function demarrer() {
    var page = document.querySelector("[data-fs-acces-page]");
    if (page) initialiserPage(page);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", demarrer);
  } else {
    demarrer();
  }
})();
