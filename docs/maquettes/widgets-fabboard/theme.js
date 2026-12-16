/* Sélecteur de thème clair / sombre des maquettes FabBoard.
   Change tous les widgets et pages d'un coup. Le choix est gardé dans le
   navigateur ; le paramètre ?theme=clair|sombre sert aux captures PNG. */
(function () {
    'use strict';

    var CLE = 'fs-maquette-theme';

    function themeInitial() {
        try {
            var params = new URLSearchParams(window.location.search);
            var demande = params.get('theme');
            if (demande === 'clair' || demande === 'sombre') return demande;
        } catch (e) { /* navigateur ancien : on continue */ }
        try {
            var garde = window.localStorage.getItem(CLE);
            if (garde === 'clair' || garde === 'sombre') return garde;
        } catch (e) { /* stockage indisponible (file://) : défaut de la page */ }
        return document.documentElement.dataset.theme === 'sombre' ? 'sombre' : 'clair';
    }

    function imagesDeTheme(theme) {
        var images = document.querySelectorAll('img[data-shot-clair]');
        for (var i = 0; i < images.length; i++) {
            var img = images[i];
            var src = theme === 'sombre' ? img.dataset.shotSombre : img.dataset.shotClair;
            if (src && img.getAttribute('src') !== src) img.setAttribute('src', src);
        }
    }

    function boutons(theme) {
        var switchEl = document.querySelector('.theme-switch');
        if (!switchEl) return;
        var clair = switchEl.querySelector('[data-theme-choix="clair"]');
        var sombre = switchEl.querySelector('[data-theme-choix="sombre"]');
        if (clair) clair.setAttribute('aria-pressed', theme === 'clair' ? 'true' : 'false');
        if (sombre) sombre.setAttribute('aria-pressed', theme === 'sombre' ? 'true' : 'false');
    }

    function appliquer(theme) {
        document.documentElement.dataset.theme = theme;
        try { window.localStorage.setItem(CLE, theme); } catch (e) { /* ignoré */ }
        boutons(theme);
        imagesDeTheme(theme);
    }

    function installer() {
        var switchEl = document.createElement('div');
        switchEl.className = 'theme-switch';
        switchEl.setAttribute('role', 'group');
        switchEl.setAttribute('aria-label', 'Thème des maquettes');
        switchEl.innerHTML =
            '<button type="button" data-theme-choix="clair" aria-pressed="false">' +
            '<i class="bi bi-sun"></i> Clair</button>' +
            '<button type="button" data-theme-choix="sombre" aria-pressed="false">' +
            '<i class="bi bi-moon-stars"></i> Sombre</button>';
        document.body.appendChild(switchEl);
        switchEl.addEventListener('click', function (ev) {
            var cible = ev.target.closest ? ev.target.closest('[data-theme-choix]') : null;
            if (!cible) return;
            appliquer(cible.getAttribute('data-theme-choix'));
        });
        appliquer(document.documentElement.dataset.theme === 'sombre' ? 'sombre' : 'clair');
    }

    // Thème initial avant l'affichage, puis installation du sélecteur.
    var depart = themeInitial();
    document.documentElement.dataset.theme = depart;
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', function () {
            installer();
            appliquer(depart);
        });
    } else {
        installer();
        appliquer(depart);
    }
})();
