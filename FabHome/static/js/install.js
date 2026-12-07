/* Mode application : installation directe quand le navigateur la propose.
   Sur http:// (IP du réseau), beforeinstallprompt ne vient pas : le lien de
   la page /installer reste un lien normal vers les instructions de repli. */
(function () {
    'use strict';

    var deferred = null;
    var buttons = Array.prototype.slice.call(
        document.querySelectorAll('[data-lz-install]'));
    var statuses = Array.prototype.slice.call(
        document.querySelectorAll('[data-lz-install-status]'));

    function setStatus(text) {
        statuses.forEach(function (element) {
            element.textContent = text;
        });
    }

    window.addEventListener('beforeinstallprompt', function (event) {
        event.preventDefault();
        deferred = event;
        buttons.forEach(function (button) {
            if (button.tagName === 'BUTTON') {
                button.hidden = false;
            }
        });
        setStatus('Ce navigateur peut installer FabHome comme application.');
    });

    window.addEventListener('appinstalled', function () {
        deferred = null;
        buttons.forEach(function (button) {
            if (button.tagName === 'BUTTON') {
                button.hidden = true;
            }
        });
        setStatus('FabHome est installé. Il s’ouvre dans sa propre fenêtre.');
    });

    buttons.forEach(function (button) {
        button.addEventListener('click', function (event) {
            if (!deferred) {
                // Sans invitation du navigateur, le lien mène à /installer.
                // Sur /installer, le bouton direct reste masqué : on renvoie
                // vers les instructions de repli.
                if (button.tagName !== 'BUTTON') {
                    return;
                }
                event.preventDefault();
                var fallback = document.getElementById('repli');
                if (fallback) {
                    fallback.scrollIntoView({ behavior: 'smooth', block: 'start' });
                }
                return;
            }
            event.preventDefault();
            var prompt = deferred;
            deferred = null;
            prompt.prompt();
            prompt.userChoice.then(function (choice) {
                if (choice && choice.outcome === 'accepted') {
                    setStatus('Installation acceptée. La fenêtre peut rester ouverte.');
                } else {
                    setStatus('Installation annulée. Le bouton reste disponible.');
                }
            });
        });
    });
})();
