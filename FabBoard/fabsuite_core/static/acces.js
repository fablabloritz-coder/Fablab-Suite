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
          "Confirmation ponctuelle avant cette action." +
        "</p>" +
        '<div class="fs-acces-demande-action">' +
          "<small>Action demandée</small>" +
          '<strong data-fs-acces-libelle></strong>' +
          '<span class="fs-acces-demande-niveau" data-fs-acces-niveau></span>' +
        "</div>" +
        '<p class="fs-acces-demande-aide">' +
          "Cette confirmation protège uniquement cette action. " +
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
        niveau.textContent = "Toujours protégé — mot de passe toujours demandé";
      } else {
        niveau.textContent = "Protégé — confirmation demandée avant l'action";
      }
      afficherErreur("");
      input.value = "";
      btnAnnuler.disabled = false;
      btnConfirmer.disabled = false;
      if (!dialog.open) dialog.showModal();
      window.setTimeout(function () { input.focus(); }, 20);
    }

    function terminer(valeur) {
      var resolve = etat.resolve;
      etat.resolve = null;
      etat.payload = null;
      etat.occupe = false;
      if (dialog.open) dialog.close();
      if (resolve) resolve(valeur);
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
          terminer(data.token);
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

  var fenetre = null;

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

      for (var essai = 0; essai < 3; essai++) {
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
        token = await demanderMotDePasse(data);
        if (!token) return reponse;
      }
      return reponse;
    }

    window.fetch = fetchAvecConfirmation;
  }

  /* ── Formulaires HTML natifs (POST) ─────────────────────────────────────
   * Les pages existantes gardent leurs <form method="post"> : on les envoie
   * par fetch pour que la fenêtre de confirmation puisse s'ouvrir avant
   * l'action, sans quitter la page ni perdre la saisie. Si le formulaire est
   * déjà géré par un script de la page (preventDefault), on ne touche à rien.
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
      event.preventDefault();
      envoyerFormulaire(form, event.submitter || null);
    });
  }

  function afficherDocument(html, url) {
    // Reproduit la page HTML renvoyée par le serveur (erreur de validation,
    // formulaire d'authentification, etc.) comme le ferait le navigateur pour
    // un envoi natif, au lieu de recharger et de perdre le message.
    if (url && url !== window.location.href) {
      try { window.history.replaceState(null, "", url); } catch (e) {}
    }
    document.open();
    document.write(html);
    document.close();
  }

  async function envoyerFormulaire(form, submitter) {
    var action = form.getAttribute("action") || window.location.href;
    var body = new FormData(form);
    if (submitter && submitter.name) {
      body.append(submitter.name, submitter.value || "");
    }
    try {
      var reponse = await window.fetch(action, {
        method: "POST",
        credentials: "same-origin",
        body: body,
        headers: {
          "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
          "X-Requested-With": "XMLHttpRequest"
        },
      });
      var type = reponse.headers.get("content-type") || "";
      if (reponse.ok) {
        if (reponse.redirected) {
          window.location.assign(reponse.url);
          return;
        }
        if (type.indexOf("application/json") !== -1) {
          var data = await reponse.json();
          if (data && data.success === false) {
            window.alert(data.error || "Enregistrement impossible.");
            return;
          }
        }
        if (type.indexOf("text/html") !== -1) {
          afficherDocument(await reponse.text(), reponse.url);
          return;
        }
        window.location.reload();
        return;
      }
      var erreur = null;
      if (type.indexOf("application/json") !== -1) {
        try { erreur = await reponse.json(); } catch (e) { erreur = null; }
      }
      if (erreur && erreur.code === "access_password_required") {
        // Fenêtre annulée par l'utilisateur : la saisie reste sur la page.
        return;
      }
      if (reponse.status === 401) {
        window.location.href = "/admin/login?next=" + encodeURIComponent(
          window.location.pathname + window.location.search
        );
        return;
      }
      if (type.indexOf("text/html") !== -1) {
        afficherDocument(await reponse.text(), reponse.url);
        return;
      }
      window.alert((erreur && erreur.error) || "Enregistrement impossible.");
    } catch (e) {
      window.alert("Le formulaire n'a pas pu être envoyé. Réessayez.");
    }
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
  window.FabSuiteAcces = {
    demanderMotDePasse: demanderMotDePasse,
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
