/* Sélecteur de profil FabLab Suite — ouverture du menu, sans dépendance.
   Le menu reste caché sans JavaScript ; ce script ne fait que l'ouvrir et
   le refermer (clic extérieur, Échap, perte de focus).
   Il porte aussi la confirmation « Quitter le poste » commune aux cinq apps. */
(function () {
    'use strict';

    var PREFIX_BROUILLON = 'fabsuite:brouillon:';
    var dialogue = null;
    var lienEnAttente = null;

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

    function quitterLePoste() {
        var lien = lienEnAttente;
        if (!lien) return;
        viderBrouillons();
        window.location.href = lien.href;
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
            if (dialogue.open) dialogue.close();
            quitterLePoste();
        });
        dialogue.addEventListener('close', function () {
            lienEnAttente = null;
        });
        return dialogue;
    }

    function confirmerQuitterPiste(event) {
        if (event.defaultPrevented || event.button !== 0 || event.metaKey ||
                event.ctrlKey || event.shiftKey || event.altKey) return;
        var cible = event.target && event.target.closest
            ? event.target.closest('[data-fs-quitter-poste]') : null;
        if (!cible) return;
        event.preventDefault();
        lienEnAttente = cible;
        var modale = preparerDialogue();
        if (typeof modale.showModal === 'function') {
            modale.showModal();
        } else if (window.confirm('Le poste sera verrouillé.')) {
            quitterLePoste();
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
