/* Onglets d'en-tete FabLab Suite : le fond de l'onglet actif glisse.
 *
 * Le conteneur porte `.fs-onglets` et contient un enfant `.fs-onglets-fond`.
 * Le fond est place sur l'onglet `.active`. Quand on change d'onglet, il glisse
 * horizontalement vers le nouveau en 140 ms (regle 7.1 de STYLE-FABSUITE).
 *
 * Sur ces pages le changement d'onglet recharge la page : la position de
 * l'onglet quitte est gardee dans sessionStorage, et le fond glisse depuis
 * cette position vers le nouvel onglet a l'arrivee. Sans ce JS, l'onglet actif
 * garde son propre fond et rien ne change.
 */
(function () {
    'use strict';

    var CLE = 'fs-onglets:';

    function mesurer(bloc, fond, lien, anime) {
        var cadre = bloc.getBoundingClientRect();
        var cible = lien.getBoundingClientRect();
        if (!cible.width || !cible.height) {
            return false;
        }
        if (!anime) {
            fond.style.transition = 'none';
        }
        fond.style.setProperty('--fs-onglet-x', Math.round(cible.left - cadre.left) + 'px');
        fond.style.setProperty('--fs-onglet-y', Math.round(cible.top - cadre.top) + 'px');
        fond.style.setProperty('--fs-onglet-l', Math.round(cible.width) + 'px');
        fond.style.setProperty('--fs-onglet-h', Math.round(cible.height) + 'px');
        fond.style.setProperty('--fs-onglet-visible', '1');
        if (!anime) {
            void fond.offsetWidth;
            fond.style.transition = '';
        }
        /* Sans la feuille (cache ancien), le fond reste vide : l'onglet actif
           garde son propre fond plutot que de disparaitre. */
        return fond.getBoundingClientRect().width > 0;
    }

    function memoriser(cle, lien) {
        try {
            window.sessionStorage.setItem(cle, lien.href);
        } catch (erreur) {
            /* Navigation privee : le fond saute, aucune erreur visible. */
        }
    }

    function premier(bloc, selection) {
        var elements = bloc.querySelectorAll(selection);
        return elements.length ? elements[0] : null;
    }

    function lire_memo(cle) {
        try {
            return window.sessionStorage.getItem(cle) || '';
        } catch (erreur) {
            return '';
        }
    }

    function lien_memorise(bloc, memo) {
        if (!memo) {
            return null;
        }
        var liens = bloc.querySelectorAll('a');
        for (var index = 0; index < liens.length; index += 1) {
            if (liens[index].href === memo) {
                return liens[index];
            }
        }
        return null;
    }

    function init(bloc) {
        if (bloc.getAttribute('data-fs-onglets-init')) {
            return;
        }
        var fond = premier(bloc, '.fs-onglets-fond');
        var actif = premier(bloc, '.active');
        if (!fond || !actif) {
            return;
        }
        bloc.setAttribute('data-fs-onglets-init', '1');
        var cle = CLE + (bloc.getAttribute('data-fs-onglets') || window.location.pathname);
        var depart = lien_memorise(bloc, lire_memo(cle));
        if (depart && depart !== actif && mesurer(bloc, fond, depart, false)) {
            bloc.setAttribute('data-fs-onglets-pret', '1');
            window.requestAnimationFrame(function () {
                window.requestAnimationFrame(function () {
                    mesurer(bloc, fond, actif, true);
                });
            });
        } else if (mesurer(bloc, fond, actif, false)) {
            bloc.setAttribute('data-fs-onglets-pret', '1');
        } else {
            return;
        }
        memoriser(cle, actif);
        bloc.addEventListener('click', function (evenement) {
            var lien = evenement.target.closest ? evenement.target.closest('a') : null;
            var href = lien ? (lien.getAttribute('href') || '') : '';
            if (!lien || !bloc.contains(lien) || href === '#') {
                return;
            }
            var anciens = bloc.querySelectorAll('.active');
            for (var index = 0; index < anciens.length; index += 1) {
                anciens[index].classList.remove('active');
            }
            lien.classList.add('active');
            mesurer(bloc, fond, lien, true);
            memoriser(cle, lien);
        });
    }

    function demarrer() {
        var blocs = document.querySelectorAll('.fs-onglets');
        for (var index = 0; index < blocs.length; index += 1) {
            init(blocs[index]);
        }
    }

    function replacer() {
        var blocs = document.querySelectorAll('.fs-onglets[data-fs-onglets-init="1"]');
        for (var index = 0; index < blocs.length; index += 1) {
            var bloc = blocs[index];
            var fond = premier(bloc, '.fs-onglets-fond');
            var actif = premier(bloc, '.active');
            if (!fond || !actif) {
                continue;
            }
            if (mesurer(bloc, fond, actif, false)) {
                bloc.setAttribute('data-fs-onglets-pret', '1');
            } else {
                /* Barre repliee (menu mobile ferme) : l'onglet actif garde
                   son propre fond, le fond mobile disparait. */
                bloc.removeAttribute('data-fs-onglets-pret');
                fond.style.setProperty('--fs-onglet-visible', '0');
            }
        }
    }

    /* L'onglet actif est souvent pose par un autre script a DOMContentLoaded :
       on attend la fin de cet evenement (une image apres), et on retente au
       chargement complet sans doubler les ecouteurs. */
    function planifier() {
        window.requestAnimationFrame(demarrer);
        window.addEventListener('load', function () {
            if (document.querySelector('.fs-onglets:not([data-fs-onglets-pret])')) {
                demarrer();
            }
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', planifier);
    } else {
        planifier();
    }
    window.addEventListener('resize', replacer);
    /* Menu mobile : le repli s'ouvre et se ferme, on remesure a chaque fois. */
    document.addEventListener('shown.bs.collapse', replacer);
    document.addEventListener('hidden.bs.collapse', replacer);
})();
