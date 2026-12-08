/* Retour discret au lanceur FabHome depuis une application de la suite. */
(function () {
    'use strict';

    var HOME_WINDOW = 'fabsuite-fabhome';
    var COOKIE_NAME = 'fabsuite_home';

    function cookieHome() {
        var parts = document.cookie ? document.cookie.split(';') : [];
        for (var index = 0; index < parts.length; index += 1) {
            var part = parts[index].replace(/^\s+/, '');
            if (part.indexOf(COOKIE_NAME + '=') !== 0) continue;
            try {
                var origin = new URL(decodeURIComponent(
                    part.slice(COOKIE_NAME.length + 1)));
                if ((origin.protocol === 'http:' || origin.protocol === 'https:')
                        && origin.hostname === window.location.hostname) {
                    return origin.origin + '/';
                }
            } catch (error) { /* cookie illisible : on utilise le port connu */ }
        }
        return '';
    }

    function homeUrl(link) {
        var fromCookie = cookieHome();
        if (fromCookie) return fromCookie;
        var port = link.getAttribute('data-fabsuite-home-port') || '3000';
        var host = window.location.hostname;
        if (host.indexOf(':') !== -1 && host.charAt(0) !== '[') {
            host = '[' + host + ']';
        }
        return window.location.protocol + '//' + host
            + (port ? ':' + port : '') + '/';
    }

    function openedFromHome(url) {
        if (!window.opener || window.opener.closed) return false;
        try {
            return Boolean(document.referrer)
                && new URL(document.referrer).origin === new URL(url).origin;
        } catch (error) {
            return false;
        }
    }

    function openHome(link) {
        if (openedFromHome(link.href)) {
            try {
                window.opener.location.href = link.href;
                window.opener.focus();
                return;
            } catch (error) { /* repli sur la fenêtre nommée */ }
        }
        var home = window.open(link.href, HOME_WINDOW,
            'popup=yes,width=1280,height=900');
        if (home) {
            try { home.focus(); } catch (error) { /* deja au premier plan */ }
        }
    }

    var link = document.getElementById('fabsuiteHomeLink');
    if (!link) return;

    link.href = homeUrl(link);
    link.addEventListener('click', function (event) {
        if (event.defaultPrevented || event.button !== 0
                || event.metaKey || event.ctrlKey
                || event.shiftKey || event.altKey) {
            return;
        }
        event.preventDefault();
        openHome(link);
    });
})();
