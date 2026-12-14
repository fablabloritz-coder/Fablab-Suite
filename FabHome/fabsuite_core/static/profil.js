/* Sélecteur de profil FabLab Suite — ouverture du menu, sans dépendance.
   Le menu reste caché sans JavaScript ; ce script ne fait que l'ouvrir et
   le refermer (clic extérieur, Échap, perte de focus). */
(function () {
    'use strict';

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
