/* FabHome — lanceur : pastille de mise à jour et état de vérification.
 *
 * Réutilise l'endpoint existant /api/suite/updates (même cache serveur que le
 * launchpad du tableau de bord). Aucun téléchargement, aucune installation :
 * on ne fait qu'afficher ce que le vérificateur de la suite répond déjà.
 * En cas d'échec, aucune pastille et un texte honnête : la page reste intacte.
 */
(function () {
    'use strict';

    var badge = document.querySelector('[data-lz-update]');
    var badgeLabel = document.querySelector('[data-lz-update-label]');
    var prefix = document.querySelector('[data-lz-state-prefix]');
    var whenEl = document.querySelector('[data-lz-check-when]');
    var timeEl = document.querySelector('[data-lz-check-time]');
    var suffixEl = document.querySelector('[data-lz-check-suffix]');

    if (!whenEl) return;

    function versionKey(value) {
        return String(value || '').split('.').map(function (part) {
            var number = parseInt(part, 10);
            return isNaN(number) ? 0 : number;
        });
    }

    function compareVersions(left, right) {
        var a = versionKey(left);
        var b = versionKey(right);
        var length = Math.max(a.length, b.length);
        for (var i = 0; i < length; i += 1) {
            var diff = (a[i] || 0) - (b[i] || 0);
            if (diff !== 0) return diff;
        }
        return 0;
    }

    function pad(number) {
        return number < 10 ? '0' + number : String(number);
    }

    /** « ce matin à 07:00 » ou « le 05/12 à 18:20 », heure du navigateur. */
    function momentLabel(iso) {
        if (!iso) return '';
        var date = new Date(iso);
        if (isNaN(date.getTime())) return '';
        var hour = date.getHours();
        var dayPart = hour < 12 ? 'ce matin'
            : (hour < 18 ? 'cet après-midi' : 'ce soir');
        var time = pad(hour) + ':' + pad(date.getMinutes());
        var today = new Date();
        if (date.toDateString() === today.toDateString()) {
            return dayPart + ' à ' + time;
        }
        return 'le ' + pad(date.getDate()) + '/' + pad(date.getMonth() + 1)
            + ' à ' + time;
    }

    function showBadge(updates) {
        if (!badge || !badgeLabel || !updates.length) return;
        var latest = updates.reduce(function (best, app) {
            return compareVersions(app.latest, best) > 0 ? app.latest : best;
        }, updates[0].latest);
        badgeLabel.textContent = latest;
        var release = updates.filter(function (app) {
            return app.release_url;
        })[0];
        if (release) {
            badge.href = release.release_url;
            badge.target = '_blank';
            badge.rel = 'noopener noreferrer';
        } else {
            badge.removeAttribute('href');
        }
        badge.hidden = false;
    }

    /** Heure seule (« 07:00 »), pour la ligne compacte du téléphone. */
    function shortTime(iso) {
        if (!iso) return '';
        var date = new Date(iso);
        if (isNaN(date.getTime())) return '';
        return pad(date.getHours()) + ':' + pad(date.getMinutes());
    }

    function renderState(data, updates) {
        var when = momentLabel(data && data.checked_at);
        if (data && data.error) {
            prefix.hidden = true;
            prefix.classList.add('d-none');
            whenEl.textContent = 'Vérification des mises à jour indisponible';
            timeEl.textContent = 'indisponible';
            suffixEl.textContent = '';
            return;
        }
        prefix.hidden = false;
        prefix.classList.remove('d-none');
        whenEl.textContent = when || "à l'instant";
        timeEl.textContent = shortTime(data && data.checked_at) || "à l'instant";
        if (updates.length) {
            suffixEl.textContent = ' · ' + updates.length
                + (updates.length > 1 ? ' mises à jour à faire' : ' mise à jour à faire');
        } else {
            suffixEl.textContent = ' · à jour';
        }
    }

    fetch('/api/suite/updates', {
        headers: { 'Accept': 'application/json' },
        credentials: 'same-origin'
    }).then(function (response) {
        if (!response.ok) throw new Error('HTTP ' + response.status);
        return response.json();
    }).then(function (data) {
        var updates = (data.apps || []).filter(function (app) {
            return app.status === 'update_available';
        });
        renderState(data, updates);
        showBadge(updates);
    }).catch(function () {
        prefix.hidden = true;
        prefix.classList.add('d-none');
        whenEl.textContent = 'Vérification des mises à jour indisponible';
        timeEl.textContent = 'indisponible';
        suffixEl.textContent = '';
    });
})();
