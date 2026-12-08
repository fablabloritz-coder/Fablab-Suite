/* Retour discret au lanceur FabHome depuis une application de la suite. */
(function () {
    'use strict';

    var HOME_WINDOW = 'fabsuite-fabhome';
    var OPENED_KEY = 'fabsuite_home_opened';

    /* Adresse fournie par le serveur : jamais relue depuis le DOM. */
    function homeUrl() {
        var target = window.FABSUITE_HOME_URL;
        if (typeof target !== 'string') return '';
        try {
            var url = new URL(target);
            if (url.protocol !== 'http:' && url.protocol !== 'https:') return '';
            return url.href;
        } catch (error) {
            return '';
        }
    }

    function rememberHomeOpening() {
        try {
            if (window.opener && !window.opener.closed) {
                window.sessionStorage.setItem(OPENED_KEY, '1');
            }
        } catch (error) { /* stockage indisponible : on garde le repli */ }
    }

    function openedFromHome() {
        try {
            return window.sessionStorage.getItem(OPENED_KEY) === '1'
                && Boolean(window.opener) && !window.opener.closed;
        } catch (error) {
            return Boolean(window.opener) && !window.opener.closed;
        }
    }

    function openHome() {
        var target = homeUrl();
        if (!target) return;
        if (openedFromHome()) {
            try {
                window.opener.focus();
                window.opener.location.href = target;
                window.opener.focus();
                return;
            } catch (error) { /* repli sur la fenêtre nommée */ }
        }
        var home = window.open(target, HOME_WINDOW,
            'popup=yes,width=1280,height=900');
        if (home) {
            try { home.focus(); } catch (error) { /* deja au premier plan */ }
        }
    }

    var link = document.getElementById('fabsuiteHomeLink');
    if (!link) return;

    rememberHomeOpening();
    link.addEventListener('click', function (event) {
        if (event.defaultPrevented || event.button !== 0
                || event.metaKey || event.ctrlKey
                || event.shiftKey || event.altKey) {
            return;
        }
        event.preventDefault();
        openHome();
    });
})();
