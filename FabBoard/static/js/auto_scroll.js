/**
 * Défilement automatique des listes longues sur les écrans TV FabBoard.
 *
 * Une TV ne se fait pas défiler à la main : quand une liste dépasse sa tuile,
 * la vue avance seule d'une page toutes les 9 secondes (alignée sur le haut
 * d'un élément quand c'est possible), puis revient en haut. Le défilement est
 * mis en pause quand la slide n'est pas en rotation automatique (slide fixe,
 * écran de pause ou onglet masqué).
 */
(function (global) {
    'use strict';

    var INTERVALLE_DEFAUT_MS = 9000;

    function estRotationAuto() {
        if (global.FabBoardRotationAuto === false) return false;
        var doc = global.document;
        if (doc && doc.hidden) return false;
        return true;
    }

    // Positions de défilement (px) qui montrent tout le contenu : 0 puis, tant
    // que la fin n'est pas atteinte, le dernier élément dont le haut tient dans
    // la page. `bornes` = hauts des éléments en px depuis le début du contenu.
    function pagesDeDefilement(hauteurContenu, hauteurVisible, bornes) {
        var maximum = Math.max(0, Math.round((hauteurContenu || 0) - (hauteurVisible || 0)));
        if (!(hauteurVisible > 0) || maximum < 2) return [0];
        var departs = (bornes || [])
            .map(Number)
            .filter(function (valeur) {
                return Number.isFinite(valeur) && valeur > 0 && valeur <= maximum;
            })
            .sort(function (a, b) { return a - b; });
        // Une page doit avancer d'au moins 20 % de la hauteur visible : sinon un
        // élément collé au début créerait une page presque identique à la
        // précédente. En dessous, on avance d'une page pleine.
        var progression = Math.max(24, Math.round(hauteurVisible * 0.2));
        var pages = [0];
        var courant = 0;
        while (courant < maximum - 1 && pages.length < 100) {
            var limite = courant + hauteurVisible;
            var suivant = 0;
            departs.forEach(function (valeur) {
                if (valeur > courant + 1 && valeur <= limite) suivant = valeur;
            });
            courant = suivant > courant + progression
                ? suivant
                : Math.min(maximum, Math.round(limite));
            pages.push(courant);
        }
        return pages;
    }

    function attacher(container, options) {
        if (!container) return null;
        options = options || {};
        var selection = options.elements || '*';
        var intervalle = Math.max(1000, Number(options.intervalleMs) || INTERVALLE_DEFAUT_MS);
        var horizontal = options.axe === 'x';
        var minuteur = null;
        var index = 0;
        var pages = [0];
        var detruit = false;
        var echeance = 0;

        // Délai avant le premier passage : l'appelant peut fournir le temps
        // restant mémorisé (rafraîchissement ou remontée du widget) pour que
        // le tour se termine même si le widget est reconstruit avant 9 s.
        var delaiInitial = Number(options.delaiInitialMs);
        if (!Number.isFinite(delaiInitial) || delaiInitial < 0) delaiInitial = intervalle;

        function signaler() {
            if (typeof options.onChangement !== 'function') return;
            try { options.onChangement(index, echeance); } catch (e) { /* rappel optionnel */ }
        }

        function estConnecte() {
            return !detruit && Boolean(container.isConnected);
        }

        function majAttributs() {
            if (!container.dataset) return;
            container.dataset.autoscrollPages = String(pages.length);
            container.dataset.autoscrollPage = String(index);
            container.dataset.autoscrollAxe = horizontal ? 'x' : 'y';
        }

        function bornesDePages() {
            if (typeof container.querySelectorAll !== 'function'
                || typeof container.getBoundingClientRect !== 'function') {
                return [];
            }
            var rectContainer = container.getBoundingClientRect();
            var defilement = horizontal ? (container.scrollLeft || 0) : (container.scrollTop || 0);
            var elements = container.querySelectorAll(selection);
            var bornes = [];
            Array.prototype.forEach.call(elements, function (element) {
                if (!element || typeof element.getBoundingClientRect !== 'function') return;
                var rect = element.getBoundingClientRect();
                if (rect.width === 0 && rect.height === 0) return;
                var position = horizontal ? rect.left : rect.top;
                var origine = horizontal ? rectContainer.left : rectContainer.top;
                bornes.push(Math.round(position - origine + defilement));
            });
            return bornes;
        }

        function calculerPages() {
            if (horizontal) {
                return pagesDeDefilement(container.scrollWidth || 0, container.clientWidth || 0, bornesDePages());
            }
            return pagesDeDefilement(container.scrollHeight || 0, container.clientHeight || 0, bornesDePages());
        }

        function appliquer(position, doux) {
            if (!container.isConnected) return;
            if (doux && typeof container.scrollTo === 'function') {
                if (horizontal) {
                    container.scrollTo({ left: position, behavior: 'smooth' });
                } else {
                    container.scrollTo({ top: position, behavior: 'smooth' });
                }
            } else if (horizontal) {
                container.scrollLeft = position;
            } else {
                container.scrollTop = position;
            }
            majAttributs();
        }

        function arreter() {
            if (minuteur !== null) {
                clearTimeout(minuteur);
                minuteur = null;
            }
        }

        function programmer(delai) {
            arreter();
            if (!estConnecte() || !estRotationAuto() || pages.length < 2) return;
            var attente = Math.max(0, Number(delai) || 0);
            echeance = Date.now() + attente;
            minuteur = setTimeout(passer, attente);
        }

        function passer() {
            minuteur = null;
            if (!estConnecte()) {
                arreter();
                retirerEcouteur();
                return;
            }
            if (!estRotationAuto()) return;
            pages = calculerPages();
            if (pages.length < 2) {
                arreter();
                index = 0;
                appliquer(0, false);
                return;
            }
            index = (index + 1) % pages.length;
            appliquer(pages[index], true);
            programmer(intervalle);
            signaler();
        }

        function rafraichir() {
            if (!estConnecte()) {
                arreter();
                retirerEcouteur();
                return;
            }
            pages = calculerPages();
            if (pages.length < 2) {
                arreter();
                index = 0;
                appliquer(0, false);
                majAttributs();
                return;
            }
            // Liste raccourcie : on reste sur la dernière page au lieu de
            // revenir à la première avant la fin du tour.
            if (index >= pages.length) index = pages.length - 1;
            if (index < 0) index = 0;
            majAttributs();
            if (minuteur === null && estRotationAuto()) programmer(delaiInitial);
            signaler();
        }

        function reinitialiser() {
            arreter();
            index = 0;
            if (container.isConnected) appliquer(0, false);
            pages = calculerPages();
            majAttributs();
            programmer(intervalle);
            signaler();
        }

        function surRotation() {
            if (!estConnecte()) {
                arreter();
                retirerEcouteur();
                return;
            }
            if (!estRotationAuto()) {
                arreter();
                return;
            }
            pages = calculerPages();
            if (pages.length < 2) {
                arreter();
                index = 0;
                appliquer(0, false);
                return;
            }
            if (index >= pages.length) index = pages.length - 1;
            programmer(intervalle);
            signaler();
        }

        function retirerEcouteur() {
            if (global.document && typeof global.document.removeEventListener === 'function') {
                global.document.removeEventListener('fabboard:rotation', surRotation);
            }
        }

        if (global.document && typeof global.document.addEventListener === 'function') {
            global.document.addEventListener('fabboard:rotation', surRotation);
        }

        var api = {
            rafraichir: rafraichir,
            reinitialiser: reinitialiser,
            arreter: arreter,
            detruire: function () {
                detruit = true;
                arreter();
                retirerEcouteur();
            },
            pages: function () { return pages.slice(); },
        };

        pages = calculerPages();
        if (pages.length >= 2) {
            // Reprise à la page mémorisée par l'appelant (rafraîchissement ou
            // remontée du widget) : la position est réappliquée aussitôt.
            index = Math.max(0, Math.min(parseInt(options.indexInitial, 10) || 0, pages.length - 1));
            if (index > 0) appliquer(pages[index], false);
        } else {
            index = 0;
        }
        majAttributs();
        if (pages.length >= 2 && estRotationAuto()) programmer(delaiInitial);
        signaler();
        return api;
    }

    global.FabBoardAutoScroll = {
        INTERVALLE_DEFAUT_MS: INTERVALLE_DEFAUT_MS,
        estRotationAuto: estRotationAuto,
        pagesDeDefilement: pagesDeDefilement,
        attacher: attacher,
    };
})(typeof window !== 'undefined' ? window : globalThis);
