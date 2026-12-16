/* Sélecteur de profil FabLab Suite — ouverture du menu, sans dépendance.
   Le menu reste caché sans JavaScript ; ce script ne fait que l'ouvrir et
   le refermer (clic extérieur, Échap, perte de focus).
   Il porte aussi la confirmation « Quitter le poste » commune aux cinq apps :
   la déconnexion se fait en arrière-plan, la page reste affichée avec un
   bandeau et le menu repasse en non connecté. */
(function () {
    'use strict';

    var PREFIX_BROUILLON = 'fabsuite:brouillon:';
    var MESSAGE_DECONNEXION = 'Le poste est verrouillé. La session est fermée.';
    var SILHOUETTE =
        '<svg class="fs-profil-silhouette" viewBox="0 0 24 24" aria-hidden="true" focusable="false">' +
        '<path d="M12 11.5a4.25 4.25 0 1 0 0-8.5 4.25 4.25 0 0 0 0 8.5Zm0 2c-4.14 0-7.5 2.24-7.5 5v1.5h15v-1.5c0-2.76-3.36-5-7.5-5Z"/>' +
        '</svg>';
    var dialogue = null;
    var lienEnAttente = null;
    var deconnexionEnCours = false;

    function fermer(racine, bouton, menu) {
        menu.hidden = true;
        bouton.setAttribute('aria-expanded', 'false');
        racine.classList.remove('fs-profil--ouvert');
    }

    function ouvrir(bouton, menu) {
        menu.hidden = false;
        bouton.setAttribute('aria-expanded', 'true');
        var premier = menu.querySelector('a, button');
        if (premier) premier.focus({ preventScroll: true });
    }

    function initialiser(racine) {
        var bouton = racine.querySelector('[data-fs-profil-bouton]');
        var menu = racine.querySelector('[data-fs-profil-menu]');
        if (!bouton || !menu) return;

        bouton.addEventListener('click', function (event) {
            event.stopPropagation();
            if (menu.hidden) {
                ouvrir(bouton, menu);
                racine.classList.add('fs-profil--ouvert');
            } else {
                fermer(racine, bouton, menu);
            }
        });

        menu.addEventListener('click', function (event) {
            event.stopPropagation();
        });

        document.addEventListener('click', function () {
            if (!menu.hidden) fermer(racine, bouton, menu);
        });

        document.addEventListener('keydown', function (event) {
            if (event.key === 'Escape' && !menu.hidden) {
                fermer(racine, bouton, menu);
                bouton.focus({ preventScroll: true });
            }
        });
    }

    function filtrer(racine) {
        var champ = racine.querySelector('[data-fs-profil-filtre]');
        if (!champ) return;
        var noms = racine.querySelectorAll('[data-fs-profil-nom]');
        champ.addEventListener('input', function () {
            var recherche = champ.value.trim().toLowerCase();
            for (var i = 0; i < noms.length; i += 1) {
                var nom = (noms[i].getAttribute('data-fs-profil-nom') || '').toLowerCase();
                noms[i].hidden = recherche !== '' && nom.indexOf(recherche) === -1;
            }
        });
    }

    function viderBrouillons() {
        // Le poste suivant ne doit retrouver aucune saisie de la personne
        // précédente. Le serveur pose aussi deconnexion=1 en secours.
        if (window.FabSuiteBrouillon &&
                typeof window.FabSuiteBrouillon.clearAll === 'function') {
            window.FabSuiteBrouillon.clearAll();
            return;
        }
        [window.sessionStorage, window.localStorage].forEach(function (mem) {
            if (!mem) return;
            try {
                Object.keys(mem).forEach(function (key) {
                    if (key.indexOf(PREFIX_BROUILLON) === 0) mem.removeItem(key);
                });
            } catch (e) {}
        });
    }

    function creerLien(url, texte, classes, role) {
        var lien = document.createElement('a');
        lien.href = url || '/admin/login';
        lien.textContent = texte;
        if (classes) lien.className = classes;
        if (role) lien.setAttribute('role', role);
        return lien;
    }

    function creerEntete(nom, source) {
        var entete = document.createElement('div');
        entete.className = 'fs-profil-entete';
        entete.setAttribute('role', 'none');
        var spanNom = document.createElement('span');
        spanNom.className = 'fs-profil-entete-nom';
        spanNom.textContent = nom;
        var spanSource = document.createElement('span');
        spanSource.className = 'fs-profil-entete-source';
        spanSource.textContent = source;
        entete.appendChild(spanNom);
        entete.appendChild(spanSource);
        return entete;
    }

    function creerBoutonConnexion(url) {
        var lien = document.createElement('a');
        lien.className = 'lz-connexion';
        lien.href = url || '/admin/login';
        var icone = document.createElement('i');
        icone.className = 'bi bi-box-arrow-in-right';
        icone.setAttribute('aria-hidden', 'true');
        var libelle = document.createElement('span');
        libelle.textContent = 'Connexion';
        lien.appendChild(icone);
        lien.appendChild(libelle);
        return lien;
    }

    function majSelecteur(racine, donnees) {
        var menu = racine.querySelector('[data-fs-profil-menu]');
        var bouton = racine.querySelector('[data-fs-profil-bouton]');
        if (!menu) return;
        var loginUrl = (donnees && donnees.login_url) || '/admin/login';
        var ssoUrl = donnees && donnees.sso_url;
        var formulairePoste = menu.querySelector('form.fs-profil-declaration');

        if (racine.classList.contains('lz-compte') && !formulairePoste) {
            // Lanceur FabHome : même bouton « Connexion » que sans session.
            if (racine.parentNode) {
                racine.parentNode.replaceChild(creerBoutonConnexion(loginUrl), racine);
            }
            return;
        }

        if (formulairePoste) {
            // Poste de comptoir : la déclaration de personne reste ouverte et
            // la sortie admin devient le lien de connexion administrateur.
            var sortie = menu.querySelector('[data-fs-quitter-poste]');
            var lienAdmin = creerLien(
                loginUrl,
                'Connexion administrateur',
                'fs-profil-lien fs-profil-lien--discret',
                'menuitem'
            );
            if (sortie && sortie.parentNode) {
                sortie.parentNode.replaceChild(lienAdmin, sortie);
            } else {
                menu.appendChild(lienAdmin);
            }
        } else {
            while (menu.firstChild) menu.removeChild(menu.firstChild);
            menu.appendChild(creerEntete(
                'Non connecté',
                'Lecture libre, écriture sur compte'
            ));
            menu.appendChild(creerLien(
                loginUrl,
                'Se connecter',
                'fs-profil-lien fs-profil-lien--principal',
                'menuitem'
            ));
            if (ssoUrl) {
                menu.appendChild(creerLien(
                    ssoUrl,
                    'Se connecter avec FabDesk',
                    'fs-profil-lien',
                    'menuitem'
                ));
            }
            var nom = racine.querySelector('.fs-profil-nom');
            if (nom) nom.textContent = 'Se connecter';
            if (bouton) bouton.setAttribute('title', 'Se connecter');
            var pastille = racine.querySelector('.fs-profil-pastille');
            if (pastille) pastille.innerHTML = SILHOUETTE;
        }
        menu.hidden = true;
        if (bouton) bouton.setAttribute('aria-expanded', 'false');
        racine.classList.remove('fs-profil--ouvert');
    }

    function majCompte(donnees) {
        document.documentElement.setAttribute('data-fs-deconnecte', '1');
        var racines = document.querySelectorAll('[data-fs-profil]');
        for (var i = 0; i < racines.length; i += 1) {
            majSelecteur(racines[i], donnees);
        }
        var sorties = document.querySelectorAll('[data-fs-quitter-poste]');
        for (var j = 0; j < sorties.length; j += 1) {
            sorties[j].hidden = true;
        }
        var connecte = document.querySelectorAll('[data-fs-compte-connecte]');
        for (var k = 0; k < connecte.length; k += 1) {
            connecte[k].hidden = true;
        }
        var connexions = document.querySelectorAll('[data-fs-connexion]');
        for (var l = 0; l < connexions.length; l += 1) {
            if (donnees && donnees.login_url) connexions[l].href = donnees.login_url;
            connexions[l].hidden = false;
        }
    }

    function afficherBanniere(donnees) {
        var ancienne = document.querySelector('[data-fs-sortie]');
        if (ancienne && ancienne.parentNode) {
            ancienne.parentNode.removeChild(ancienne);
        }
        var bandeau = document.createElement('div');
        bandeau.className = 'fs-sortie';
        bandeau.setAttribute('data-fs-sortie', '');
        bandeau.setAttribute('role', 'status');
        bandeau.setAttribute('aria-live', 'polite');
        var texte = document.createElement('span');
        texte.className = 'fs-sortie-texte';
        texte.textContent = (donnees && donnees.message) || MESSAGE_DECONNEXION;
        bandeau.appendChild(texte);
        if (donnees && donnees.login_url) {
            bandeau.appendChild(creerLien(
                donnees.login_url, 'Connexion', 'fs-sortie-lien', null
            ));
        }
        var boutonFermer = document.createElement('button');
        boutonFermer.type = 'button';
        boutonFermer.className = 'fs-sortie-fermer';
        boutonFermer.textContent = 'Fermer';
        boutonFermer.addEventListener('click', function () {
            if (bandeau.parentNode) bandeau.parentNode.removeChild(bandeau);
        });
        bandeau.appendChild(boutonFermer);
        document.body.appendChild(bandeau);
    }

    function quitterLePoste(lien) {
        if (!lien || deconnexionEnCours) return;
        deconnexionEnCours = true;
        viderBrouillons();
        var cible = lien.href;
        var url = cible;
        try {
            var adresse = new URL(cible, window.location.href);
            adresse.searchParams.set(
                'next', window.location.pathname + window.location.search
            );
            url = adresse.toString();
        } catch (e) {}
        if (typeof window.fetch !== 'function') {
            window.location.href = cible;
            return;
        }
        fetch(url, {
            method: 'GET',
            credentials: 'same-origin',
            headers: {
                'Accept': 'application/json',
                'X-Requested-With': 'XMLHttpRequest'
            }
        }).then(function (reponse) {
            if (!reponse.ok) throw new Error('deconnexion');
            return reponse.json();
        }).then(function (donnees) {
            if (!donnees || !donnees.ok) throw new Error('deconnexion');
            if (donnees.sso_logout_url) {
                // Session FabDesk encore ouverte : fin de session fournisseur.
                window.location.href = donnees.sso_logout_url;
                return;
            }
            majCompte(donnees);
            afficherBanniere(donnees);
        }).catch(function () {
            // Repli : sortie classique, le serveur ferme déjà la session.
            deconnexionEnCours = false;
            window.location.href = cible;
        });
    }

    function preparerDialogue() {
        if (dialogue) return dialogue;
        dialogue = document.createElement('dialog');
        dialogue.className = 'fs-verrou';
        dialogue.setAttribute('aria-modal', 'true');
        dialogue.setAttribute('aria-labelledby', 'fs-verrou-titre');
        dialogue.innerHTML =
            '<div class="fs-verrou-boite">' +
                '<p class="fs-verrou-titre" id="fs-verrou-titre">Le poste sera verrouillé.</p>' +
                '<div class="fs-verrou-actions">' +
                    '<button type="button" class="fs-verrou-annuler" data-fs-verrou-annuler>Annuler</button>' +
                    '<button type="button" class="fs-verrou-confirmer" data-fs-verrou-confirmer>Quitter le poste</button>' +
                '</div>' +
            '</div>';
        document.body.appendChild(dialogue);
        dialogue.querySelector('[data-fs-verrou-annuler]').addEventListener('click', function () {
            lienEnAttente = null;
            if (dialogue.open) dialogue.close();
        });
        dialogue.querySelector('[data-fs-verrou-confirmer]').addEventListener('click', function () {
            var lien = lienEnAttente;
            if (dialogue.open) dialogue.close();
            quitterLePoste(lien);
        });
        dialogue.addEventListener('close', function () {
            lienEnAttente = null;
        });
        return dialogue;
    }

    function confirmerQuitterPiste(event) {
        if (event.defaultPrevented || event.button !== 0 || event.metaKey ||
                event.ctrlKey || event.shiftKey || event.altKey) return;
        if (document.documentElement.hasAttribute('data-fs-deconnecte')) return;
        if (deconnexionEnCours) {
            event.preventDefault();
            return;
        }
        var cible = event.target && event.target.closest
            ? event.target.closest('[data-fs-quitter-poste]') : null;
        if (!cible) return;
        event.preventDefault();
        lienEnAttente = cible;
        var modale = preparerDialogue();
        if (typeof modale.showModal === 'function') {
            modale.showModal();
        } else if (window.confirm('Le poste sera verrouillé.')) {
            quitterLePoste(cible);
        }
    }

    // Capture avant le menu, dont le clic sur un lien ne remonte pas au document.
    document.addEventListener('click', confirmerQuitterPiste, true);

    function demarrer() {
        var racines = document.querySelectorAll('[data-fs-profil]');
        for (var i = 0; i < racines.length; i += 1) {
            initialiser(racines[i]);
            filtrer(racines[i]);
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', demarrer);
    } else {
        demarrer();
    }
})();
