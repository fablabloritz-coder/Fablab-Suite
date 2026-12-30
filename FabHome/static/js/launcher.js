/* FabHome — lanceur : pastille de mise à jour et bibliothèque d'icônes des
 * raccourcis. Aucun téléchargement d'application : seul l'état publié par
 * /api/suite/updates est affiché.
 */
(function () {
    'use strict';

    // Délai maximal d'une requête du rafraîchissement automatique : une
    // requête figée ne doit jamais bloquer le tour ni le suivant.
    var DELAI_REQUETE_MS = 8000;

    function fetchBorne(url, options) {
        var opts = Object.assign({}, options || {});
        var controller = (typeof window !== 'undefined' && window.AbortController)
            ? new window.AbortController() : null;
        if (controller) opts.signal = controller.signal;
        var minuteur = null;
        var expire = new Promise(function (_resolve, reject) {
            minuteur = setTimeout(function () {
                if (controller) {
                    try { controller.abort(); } catch (e) {}
                }
                reject(new Error('Délai dépassé'));
            }, DELAI_REQUETE_MS);
        });
        return Promise.race([fetch(url, opts), expire]).then(
            function (response) {
                clearTimeout(minuteur);
                return response;
            },
            function (error) {
                clearTimeout(minuteur);
                throw error;
            }
        );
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

    function shortTime(iso) {
        if (!iso) return '';
        var date = new Date(iso);
        if (isNaN(date.getTime())) return '';
        return pad(date.getHours()) + ':' + pad(date.getMinutes());
    }

    /* Lien fixe : le bandeau est un résumé multi-apps, un tag de release
       unique n'aurait pas de sens. Jamais lu depuis le DOM (CodeQL). */
    var SUITE_RELEASES_URL = 'https://github.com/fablabloritz-coder/'
        + 'Fablab-Suite/releases';
    var badge = document.querySelector('[data-lz-update]');
    var badgeLabel = document.querySelector('[data-lz-update-label]');
    var prefix = document.querySelector('[data-lz-state-prefix]');
    var whenEl = document.querySelector('[data-lz-check-when]');
    var timeEl = document.querySelector('[data-lz-check-time]');
    var suffixEl = document.querySelector('[data-lz-check-suffix]');

    /* Le bandeau résume la suite : nombre d'apps concernées et lien vers la
       page des releases. Un tag unique serait faux dès que deux apps sont
       en mise à jour ; le détail par app reste sur chaque carte. */
    function showBadge(updates) {
        if (!badge || !badgeLabel) return;
        var shortLabel = document.querySelector(
            '[data-lz-update-label-short]');
        badge.hidden = false;
        badge.href = SUITE_RELEASES_URL;
        badge.target = '_blank';
        badge.rel = 'noopener noreferrer';
        if (!updates.length) {
            badge.classList.remove('is-update_available');
            badge.classList.add('is-up_to_date');
            badgeLabel.textContent = 'À jour';
            if (shortLabel) shortLabel.textContent = 'À jour';
            badge.title = 'Toutes les applications sont à jour';
            return;
        }
        badge.classList.remove('is-up_to_date');
        badge.classList.add('is-update_available');
        badgeLabel.textContent = 'Mise à jour disponible';
        if (shortLabel) shortLabel.textContent = 'Mise à jour';
        badge.title = updates.length === 1
            ? '1 application à mettre à jour'
            : updates.length + ' applications à mettre à jour';
    }

    function renderToolBadges(apps) {
        var byApp = {};
        (apps || []).forEach(function (app) {
            byApp[app.app_id] = app;
        });
        document.querySelectorAll('[data-tool-uptodate]').forEach(function (badge) {
            var card = badge.closest('[data-tool-card]');
            var app = byApp[badge.getAttribute('data-tool-app')];
            var status = app && app.status;
            var visible = Boolean(card
                && card.getAttribute('data-tool-online') === '1'
                && (status === 'up_to_date'
                    || status === 'update_available'));
            if (badge.hidden !== !visible) badge.hidden = !visible;
            badge.className = 'launchpad-app-update';
            if (!visible) {
                if (badge.textContent !== '') badge.textContent = '';
                if (badge.title !== '') badge.title = '';
                badge.removeAttribute('aria-label');
            } else if (status === 'update_available') {
                var version = app.latest ? ' · v' + app.latest : '';
                badge.classList.add('is-update_available');
                if (badge.textContent !== 'Mise à jour disponible') {
                    badge.textContent = 'Mise à jour disponible';
                }
                var titre = 'Mise à jour disponible' + version;
                if (badge.title !== titre) badge.title = titre;
                if (badge.getAttribute('aria-label') !== titre) {
                    badge.setAttribute('aria-label', titre);
                }
            } else {
                badge.classList.add('is-up_to_date');
                if (badge.textContent !== 'À jour') {
                    badge.textContent = 'À jour';
                }
                if (badge.title !== 'Application à jour') {
                    badge.title = 'Application à jour';
                }
                if (badge.getAttribute('aria-label') !== 'Application à jour') {
                    badge.setAttribute('aria-label', 'Application à jour');
                }
            }
            if (card) {
                card.classList.toggle(
                    'has-update-available',
                    visible && status === 'update_available');
            }
        });
    }

    /** Pastille neutre quand la vérification échoue : jamais « À jour » à tort. */
    function showBadgeUnavailable() {
        if (!badge || !badgeLabel) return;
        var shortLabel = document.querySelector(
            '[data-lz-update-label-short]');
        badge.classList.remove('is-update_available', 'is-up_to_date');
        badgeLabel.textContent = 'Indisponible';
        if (shortLabel) shortLabel.textContent = 'Indisponible';
        badge.title = 'Vérification des mises à jour indisponible';
    }

    /** État d'erreur, partagé par la réponse ``error`` et le ``catch`` réseau. */
    function renderUnavailable() {
        showBadgeUnavailable();
        prefix.hidden = true;
        prefix.classList.add('d-none');
        whenEl.textContent = 'Vérification des mises à jour indisponible';
        timeEl.textContent = 'indisponible';
        suffixEl.textContent = '';
    }

    function renderState(data, updates) {
        var when = momentLabel(data && data.checked_at);
        if (data && data.error) {
            renderUnavailable();
            return;
        }
        if (prefix.hidden) prefix.hidden = false;
        prefix.classList.remove('d-none');
        whenEl.textContent = when || "à l'instant";
        timeEl.textContent = shortTime(data && data.checked_at) || "à l'instant";
        if (updates.length) {
            suffixEl.textContent = ' · ' + updates.length
                + (updates.length > 1 ? ' apps à mettre à jour'
                    : ' app à mettre à jour');
        } else {
            suffixEl.textContent = ' · à jour';
        }
    }

    var updatesRequest = 0;
    var dernieresAppsMisesAJour = null;

    function applyUpdates(data) {
        var updates = (data.apps || []).filter(function (app) {
            return app.status === 'update_available';
        });
        dernieresAppsMisesAJour = data.apps || [];
        renderState(data, updates);
        showBadge(updates);
        renderToolBadges(dernieresAppsMisesAJour);
        return updates;
    }

    function fetchUpdates(force) {
        var url = '/api/suite/updates' + (force ? '?refresh=1' : '');
        return fetchBorne(url, {
            headers: { 'Accept': 'application/json' },
            credentials: 'same-origin',
            cache: 'no-store'
        }).then(function (response) {
            if (!response.ok) throw new Error('HTTP ' + response.status);
            return response.json();
        });
    }

    function loadUpdates(force, options) {
        var auto = Boolean(options && options.auto);
        updatesRequest += 1;
        var request = updatesRequest;
        return fetchUpdates(force).then(function (data) {
            if (request !== updatesRequest) return { ok: true, stale: true };
            // Tour automatique : une erreur serveur garde les dernières
            // valeurs affichées (l'avertissement discret les signale).
            if (auto && data && data.error) return { ok: false };
            applyUpdates(data);
            return { ok: !(data && data.error) };
        }, function () {
            if (request === updatesRequest && !auto) renderUnavailable();
            return { ok: false };
        });
    }

    /* Vérification manuelle : relit d'abord les manifestes des apps — sinon
       la version installée reste celle de la dernière annonce — puis force
       la comparaison GitHub (?refresh=1), sans attendre le cache de 300 s. */
    function csrfToken() {
        var meta = document.querySelector('meta[name="csrf-token"]');
        return meta ? meta.getAttribute('content') : '';
    }

    function checkNow(fetchImpl) {
        var doFetch = fetchImpl || fetch;
        var headers = { 'Accept': 'application/json' };
        var token = csrfToken();
        if (token) headers['X-CSRF-Token'] = token;
        return Promise.resolve().then(function () {
            return doFetch('/api/suite/apps/refresh', {
                method: 'POST',
                headers: headers,
                credentials: 'same-origin'
            });
        }).catch(function () {
            // Un manifeste lent ou hors ligne ne doit pas bloquer GitHub.
            return null;
        }).then(function () {
            return doFetch('/api/suite/updates?refresh=1', {
                headers: { 'Accept': 'application/json' },
                credentials: 'same-origin'
            });
        }).then(function (response) {
            if (!response.ok) throw new Error('HTTP ' + response.status);
            return response.json();
        });
    }

    if (whenEl) {
        // Une vérification manuelle lancée plus tard doit gagner sur cette
        // lecture automatique, même si elle répond moins vite.
        loadUpdates(false).catch(function () {});
    }

    var checkButton = document.querySelector('[data-lz-check-updates]');
    var checkButtonLabel = document.querySelector('[data-lz-check-label]');
    var checking = false;

    function setCheckBusy(busy) {
        checking = busy;
        if (!checkButton) return;
        checkButton.disabled = busy;
        checkButton.classList.toggle('is-busy', busy);
        if (checkButtonLabel) {
            checkButtonLabel.textContent = busy ? 'Vérification…' : 'Vérifier';
        }
    }

    if (checkButton && whenEl) {
        checkButton.addEventListener('click', function () {
            if (checking) return;
            updatesRequest += 1;
            var request = updatesRequest;
            var settled = false;
            setCheckBusy(true);
            prefix.hidden = false;
            prefix.classList.remove('d-none');
            whenEl.textContent = 'Vérification des mises à jour…';
            timeEl.textContent = '';
            suffixEl.textContent = '';
            var watchdog = setTimeout(function () {
                if (settled || request !== updatesRequest) return;
                settled = true;
                renderUnavailable();
                setCheckBusy(false);
            }, 15000);
            checkNow().then(function (data) {
                clearTimeout(watchdog);
                if (settled || request !== updatesRequest) return;
                settled = true;
                applyUpdates(data);
            }).catch(function () {
                clearTimeout(watchdog);
                if (settled || request !== updatesRequest) return;
                settled = true;
                renderUnavailable();
            }).then(function () {
                if (settled && request === updatesRequest) setCheckBusy(false);
            });
        });
    }

    /* ── Thème clair / sombre ───────────────────────────── */

    var themeButton = document.querySelector('[data-lz-theme-toggle]');
    var themeIcon = document.querySelector('[data-lz-theme-icon]');
    var themeMedia = window.matchMedia
        ? window.matchMedia('(prefers-color-scheme: dark)') : null;

    function themeIsDark() {
        return document.documentElement.getAttribute('data-lz-theme') === 'dark';
    }

    function applyTheme(theme, button) {
        var dark = theme === 'dark';
        document.documentElement.setAttribute(
            'data-bs-theme', dark ? 'dark' : 'light');
        document.documentElement.setAttribute(
            'data-lz-theme', dark ? 'dark' : 'light');
        if (document.body) {
            document.body.classList.toggle('lz-theme-dark', dark);
            document.body.classList.toggle('lz-theme-light', !dark);
        }
        if (!button) return;
        button.setAttribute('aria-pressed', dark ? 'true' : 'false');
        button.setAttribute('aria-label', dark
            ? 'Passer en thème clair' : 'Passer en thème sombre');
        button.setAttribute('title', dark
            ? 'Passer en thème clair' : 'Passer en thème sombre');
        if (themeIcon) {
            themeIcon.classList.toggle('bi-sun', dark);
            themeIcon.classList.toggle('bi-moon-stars', !dark);
        }
    }

    function followSystemTheme() {
        if (document.documentElement.getAttribute('data-lz-theme-pref')
                !== 'auto') return;
        applyTheme(themeMedia && themeMedia.matches ? 'dark' : 'light',
            themeButton);
    }

    function saveTheme(theme) {
        var headers = {
            'Content-Type': 'application/json',
            'Accept': 'application/json'
        };
        var token = csrfToken();
        if (token) headers['X-CSRF-Token'] = token;
        var controller = window.AbortController
            ? new AbortController() : null;
        var timer = controller ? setTimeout(function () {
            controller.abort();
        }, 8000) : null;
        return fetch('/api/theme', {
            method: 'PUT',
            headers: headers,
            credentials: 'same-origin',
            body: JSON.stringify({ theme: theme }),
            signal: controller ? controller.signal : undefined
        }).then(function (response) {
            if (!response.ok) throw new Error('HTTP ' + response.status);
            return response.json();
        }).finally(function () {
            if (timer) clearTimeout(timer);
        });
    }

    if (themeButton) {
        // Le rendu serveur peut précéder la résolution système : on synchronise
        // l'icône et aria-pressed dès que le script est chargé.
        applyTheme(themeIsDark() ? 'dark' : 'light', themeButton);
        followSystemTheme();
        themeButton.addEventListener('click', function () {
            if (themeButton.disabled) return;
            var previous = themeIsDark() ? 'dark' : 'light';
            var previousPref = document.documentElement.getAttribute(
                'data-lz-theme-pref');
            var next = previous === 'dark' ? 'light' : 'dark';
            // Optimiste : le choix explicite prend le pas immédiatement sur le
            // système, même si l'enregistrement répond après un changement.
            document.documentElement.setAttribute('data-lz-theme-pref', next);
            applyTheme(next, themeButton);
            themeButton.disabled = true;
            saveTheme(next).then(function () {
                themeButton.disabled = false;
            }).catch(function () {
                // Échec d'enregistrement : on ne laisse pas croire au choix.
                document.documentElement.setAttribute(
                    'data-lz-theme-pref', previousPref);
                applyTheme(previous, themeButton);
                themeButton.disabled = false;
            });
        });
        if (themeMedia) {
            if (themeMedia.addEventListener) {
                themeMedia.addEventListener('change', followSystemTheme);
            } else if (themeMedia.addListener) {
                themeMedia.addListener(followSystemTheme);
            }
        }
    }

    /* ── Clochette : notifications FabSuite ─────────────── */

    var bell = document.querySelector('[data-lz-bell]');
    var bellPanel = document.querySelector('[data-lz-bell-panel]');
    var bellCount = document.querySelector('[data-lz-bell-count]');
    var bellList = document.querySelector('[data-lz-bell-list]');
    var bellEmpty = document.querySelector('[data-lz-bell-empty]');
    var bellLoading = document.querySelector('[data-lz-bell-loading]');
    var bellError = document.querySelector('[data-lz-bell-error]');
    var notificationsLoaded = false;
    var notificationsLoading = false;
    var notificationsAt = 0;
    var notificationsSignature = null;

    function setBellCount(items) {
        if (bell) {
            bell.setAttribute('aria-label', items.length
                ? 'Notifications (' + items.length + ')' : 'Notifications');
        }
        if (!bellCount) return;
        if (!items.length) {
            bellCount.hidden = true;
            bellCount.textContent = '';
            bellCount.removeAttribute('aria-label');
            return;
        }
        bellCount.textContent = items.length > 9 ? '9+' : String(items.length);
        bellCount.setAttribute('aria-label', items.length
            + (items.length > 1 ? ' notifications' : ' notification'));
        bellCount.hidden = false;
    }

    function notificationItem(item) {
        var li = document.createElement('li');
        var type = item.type === 'warning' || item.type === 'error'
            ? item.type : 'info';
        li.className = 'lz-bell-item lz-bell-item--' + type;
        var dot = document.createElement('span');
        dot.className = 'lz-bell-dot';
        dot.setAttribute('aria-hidden', 'true');
        li.appendChild(dot);
        var body = document.createElement('div');
        var title = document.createElement('p');
        title.className = 'lz-bell-item-title';
        title.textContent = item.title || 'Notification';
        body.appendChild(title);
        if (item.message && item.message !== item.title) {
            var message = document.createElement('p');
            message.className = 'lz-bell-item-message';
            message.textContent = item.message;
            body.appendChild(message);
        }
        if (item.source_name) {
            var meta = document.createElement('p');
            meta.className = 'lz-bell-item-meta';
            meta.textContent = item.source_name;
            body.appendChild(meta);
        }
        li.appendChild(body);
        return li;
    }

    function renderNotifications(items) {
        if (!bellList || !bellEmpty) return;
        // Rien à réécrire si la liste n'a pas changé : pas de clignotement,
        // pas de perte de focus si le panneau est ouvert.
        var signature = JSON.stringify(items);
        if (signature === notificationsSignature) {
            if (bellLoading) bellLoading.hidden = true;
            if (bellError) bellError.hidden = true;
            return;
        }
        notificationsSignature = signature;
        setBellCount(items);
        bellList.replaceChildren();
        if (items.length) {
            items.forEach(function (item) {
                bellList.appendChild(notificationItem(item));
            });
            bellList.hidden = false;
            bellEmpty.hidden = true;
        } else {
            bellList.hidden = true;
            bellEmpty.hidden = false;
        }
        if (bellLoading) bellLoading.hidden = true;
        if (bellError) bellError.hidden = true;
    }

    function renderNotificationsError() {
        notificationsSignature = null;
        setBellCount([]);
        if (bellList) {
            bellList.replaceChildren();
            bellList.hidden = true;
        }
        if (bellEmpty) bellEmpty.hidden = true;
        if (bellLoading) bellLoading.hidden = true;
        if (bellError) bellError.hidden = false;
    }

    function loadNotifications(force, keepOnError) {
        if (!bell || notificationsLoading) {
            return Promise.resolve({ ok: true, skipped: true });
        }
        if (!force && notificationsLoaded
                && Date.now() - notificationsAt < 60000) {
            return Promise.resolve({ ok: true, skipped: true });
        }
        notificationsLoading = true;
        if (!notificationsLoaded && bellLoading) bellLoading.hidden = false;
        if (bellError) bellError.hidden = true;
        return fetchBorne('/api/suite/notifications', {
            headers: { 'Accept': 'application/json' },
            credentials: 'same-origin',
            cache: 'no-store'
        }).then(function (response) {
            if (!response.ok) throw new Error('HTTP ' + response.status);
            return response.json();
        }).then(function (data) {
            notificationsLoaded = true;
            notificationsAt = Date.now();
            renderNotifications(data.notifications || []);
            return { ok: true };
        }).catch(function () {
            // Tour automatique : garder la dernière liste et le compteur.
            var garder = Boolean(keepOnError && notificationsLoaded);
            notificationsLoaded = false;
            if (!garder) renderNotificationsError();
            return { ok: false };
        }).then(function (result) {
            notificationsLoading = false;
            return result;
        });
    }

    function setBellOpen(open) {
        if (!bell || !bellPanel) return;
        bellPanel.hidden = !open;
        bell.setAttribute('aria-expanded', open ? 'true' : 'false');
        bell.classList.toggle('is-open', open);
        if (open) {
            bellPanel.focus();
        } else if (bellPanel.contains(document.activeElement)) {
            bell.focus();
        }
    }

    if (bell && bellPanel) {
        bell.addEventListener('click', function (event) {
            event.stopPropagation();
            var open = bellPanel.hidden;
            setBellOpen(open);
            if (open) loadNotifications(true);
        });
        document.addEventListener('click', function (event) {
            if (bellPanel.hidden) return;
            if (bellPanel.contains(event.target)
                    || bell.contains(event.target)) return;
            setBellOpen(false);
        });
        document.addEventListener('keydown', function (event) {
            if (event.key === 'Escape' && !bellPanel.hidden) {
                setBellOpen(false);
                bell.focus();
            }
        });
        // Le compteur doit être juste sans ouvrir le panneau.
        loadNotifications(false);
    }

    /* ── Menu du bouton Connexion : console Keycloak ─────── */

    var connexionToggle = document.querySelector('[data-lz-connexion-toggle]');
    var connexionMenu = document.querySelector('[data-lz-connexion-menu]');

    function setConnexionMenuOpen(open) {
        if (!connexionToggle || !connexionMenu) return;
        connexionMenu.hidden = !open;
        connexionToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
        if (open) {
            var premier = connexionMenu.querySelector('a');
            if (premier) premier.focus();
        } else if (connexionMenu.contains(document.activeElement)) {
            connexionToggle.focus();
        }
    }

    if (connexionToggle && connexionMenu) {
        connexionToggle.addEventListener('click', function (event) {
            event.stopPropagation();
            setConnexionMenuOpen(connexionMenu.hidden);
        });
        document.addEventListener('click', function (event) {
            if (connexionMenu.hidden) return;
            if (connexionMenu.contains(event.target)
                    || connexionToggle.contains(event.target)) return;
            setConnexionMenuOpen(false);
        });
        document.addEventListener('keydown', function (event) {
            if (event.key === 'Escape' && !connexionMenu.hidden) {
                setConnexionMenuOpen(false);
                connexionToggle.focus();
            }
        });
    }

    document.querySelectorAll('[data-tool-favicon]').forEach(function (image) {
        var icon = image.closest('.launchpad-app-icon');
        function show() {
            image.hidden = false;
            if (icon) icon.classList.add('has-favicon');
        }
        function hide() {
            image.hidden = true;
            if (icon) icon.classList.remove('has-favicon');
        }
        image.addEventListener('load', show);
        image.addEventListener('error', hide);
        if (image.complete && image.naturalWidth) show();
    });

    var iconInput = document.querySelector('[data-shortcut-icon]');
    var iconPreview = document.querySelector('[data-shortcut-preview]');
    var libraryGrid = document.querySelector('[data-shortcut-library]');
    var libraryUpload = document.querySelector('[data-shortcut-upload]');
    var faviconButton = document.querySelector('[data-shortcut-favicon]');
    var tilePreview = document.querySelector('[data-shortcut-tile]');
    var tileIcons = document.querySelectorAll('[data-shortcut-tile-icon]');
    var tileName = document.querySelector('[data-shortcut-tile-name]');
    var nameInput = document.querySelector('#shortcut-name');
    var colorInputs = document.querySelectorAll('[data-shortcut-color]');

    function escHtml(value) {
        return String(value)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function iconHtml(value) {
        value = (value || '').trim();
        if (!value) {
            return '<i class="bi bi-link-45deg"></i>';
        }
        if (value.indexOf('bi-') === 0) {
            return '<i class="bi ' + escHtml(value) + '"></i>';
        }
        if (value.indexOf('/') === 0 || value.indexOf('http') === 0) {
            return '<img alt="" src="' + escHtml(value) + '">';
        }
        return escHtml(value);
    }

    function renderPreview(value) {
        var markup = iconHtml(value);
        if (iconPreview) iconPreview.innerHTML = markup;
        tileIcons.forEach(function (target) {
            target.innerHTML = markup;
        });
    }

    function applyTileColor(value) {
        if (!tilePreview) return;
        tilePreview.className = 'lz-shortcut lz-shortcut-preview' +
            (value ? ' lz-sc-' + value : '');
        if (value) {
            tilePreview.setAttribute('data-color', value);
            tilePreview.style.removeProperty('--sc-tint');
            tilePreview.style.removeProperty('--sc-tint-dark');
            tilePreview.style.removeProperty('--sc-icon-dark');
            colorInputs.forEach(function (input) {
                if (input.value !== value) return;
                tilePreview.style.setProperty(
                    '--sc-tint', input.getAttribute('data-tint') || '');
                tilePreview.style.setProperty(
                    '--sc-tint-dark', input.getAttribute('data-tint-dark') || '');
                tilePreview.style.setProperty(
                    '--sc-icon-dark', input.getAttribute('data-icon-dark') || '');
            });
        } else {
            tilePreview.removeAttribute('data-color');
            tilePreview.style.removeProperty('--sc-tint');
            tilePreview.style.removeProperty('--sc-tint-dark');
            tilePreview.style.removeProperty('--sc-icon-dark');
        }
    }

    function selectIcon(value) {
        if (iconInput) iconInput.value = value;
        renderPreview(value);
    }

    function loadLibrary() {
        if (!libraryGrid) return;
        fetch('/api/icons', { credentials: 'same-origin' })
            .then(function (response) { return response.json(); })
            .then(function (data) {
                var icons = data.icons || [];
                libraryGrid.replaceChildren();
                if (!icons.length) {
                    var empty = document.createElement('p');
                    empty.className = 'lz-hint mb-0';
                    empty.textContent = 'Aucune image importée.';
                    libraryGrid.appendChild(empty);
                    return;
                }
                icons.forEach(function (item) {
                    var tile = document.createElement('span');
                    tile.className = 'lz-lib-icon';
                    var image = document.createElement('img');
                    image.src = item.url;
                    image.alt = item.name;
                    image.title = item.name;
                    tile.appendChild(image);
                    tile.addEventListener('click', function () {
                        selectIcon(item.url);
                    });
                    var remove = document.createElement('button');
                    remove.type = 'button';
                    remove.className = 'lz-lib-remove';
                    remove.setAttribute('aria-label', 'Supprimer ' + item.name);
                    remove.textContent = '×';
                    remove.addEventListener('click', function (event) {
                        event.stopPropagation();
                        if (!confirm('Supprimer cette icône ?')) return;
                        fetch('/api/icons/' + encodeURIComponent(item.name), {
                            method: 'DELETE',
                            credentials: 'same-origin'
                        }).then(function (response) {
                            return response.json();
                        }).then(function (result) {
                            if (result.error) {
                                alert(result.error);
                                return;
                            }
                            loadLibrary();
                        });
                    });
                    tile.appendChild(remove);
                    libraryGrid.appendChild(tile);
                });
            })
            .catch(function () {});
    }

    if (iconInput) {
        iconInput.addEventListener('input', function () {
            renderPreview(this.value);
        });
        renderPreview(iconInput.value);
    }

    if (colorInputs.length) {
        colorInputs.forEach(function (input) {
            input.addEventListener('change', function () {
                if (this.checked) applyTileColor(this.value);
            });
        });
        var checkedColor = document.querySelector(
            '[data-shortcut-color]:checked');
        applyTileColor(checkedColor ? checkedColor.value : '');
    }

    if (nameInput && tileName) {
        nameInput.addEventListener('input', function () {
            tileName.textContent = this.value.trim() || 'Aperçu';
        });
    }

    if (libraryUpload) {
        libraryUpload.addEventListener('change', function () {
            var file = libraryUpload.files[0];
            if (!file) return;
            var body = new FormData();
            body.append('file', file);
            fetch('/api/upload/icon', {
                method: 'POST',
                body: body,
                credentials: 'same-origin'
            }).then(function (response) {
                return response.json();
            }).then(function (data) {
                if (data.error) {
                    alert(data.error);
                    return;
                }
                selectIcon(data.url);
                loadLibrary();
            }).catch(function () {});
            libraryUpload.value = '';
        });
    }

    if (faviconButton) {
        faviconButton.addEventListener('click', function () {
            var urlInput = document.querySelector('[data-shortcut-url]');
            var url = urlInput ? urlInput.value.trim() : '';
            if (!url) {
                alert("Renseignez d'abord l'adresse du raccourci.");
                return;
            }
            fetch('/api/favicon?url=' + encodeURIComponent(url),
                  { credentials: 'same-origin' })
                .then(function (response) { return response.json(); })
                .then(function (data) {
                    if (data.error) {
                        alert(data.error);
                        return;
                    }
                    selectIcon(data.icon);
                })
                .catch(function () {});
        });
    }

    if (libraryGrid) loadLibrary();

    /* ── Rafraîchissement automatique des cartes du lanceur ──
       Un tour = lecture des routes existantes, sans nouvelle route et sans
       relire GitHub plus vite que son cache serveur (300 s) :
       - /api/suite/apps          : état et version des apps ;
       - /api/suite/updates       : pastilles « À jour / Mise à jour » ;
       - /api/suite/notifications : compteur et liste de la clochette.
       Chaque réponse n'écrit que les valeurs qui changent. En cas d'échec,
       les dernières valeurs restent affichées avec un ⚠️ discret, et le tour
       suivant réessaie. Onglet masqué : le minuteur est suspendu, un seul
       tour part au retour. */
    var HOME_REFRESH_MS = 60000;
    var TOOL_STATUS = {
        running: { label: 'En ligne', tone: 'success' },
        degraded: { label: 'Attention', tone: 'warning' },
        maintenance: { label: 'Maintenance', tone: 'info' },
        unreachable: { label: 'Hors ligne', tone: 'offline' }
    };
    var TOOL_UNKNOWN = { label: 'Inconnu', tone: 'neutral' };
    var TOOL_TONES = ['success', 'warning', 'info', 'offline', 'neutral'];
    var homeRefreshTimer = null;
    var homeRefreshBusy = false;
    var homeWarn = document.querySelector('[data-lz-refresh-warn]');

    function setHomeRefreshWarning(failed) {
        if (!homeWarn) return;
        if (failed) {
            var texte = '\u26A0\uFE0F Actualisation indisponible';
            if (homeWarn.textContent !== texte) homeWarn.textContent = texte;
            homeWarn.title = 'Dernières valeurs affichées. Nouvel essai au prochain tour.';
            if (homeWarn.hidden) homeWarn.hidden = false;
        } else {
            if (homeWarn.textContent !== '') homeWarn.textContent = '';
            homeWarn.removeAttribute('title');
            if (!homeWarn.hidden) homeWarn.hidden = true;
        }
    }

    function fetchToolApps() {
        return fetchBorne('/api/suite/apps', {
            headers: { 'Accept': 'application/json' },
            credentials: 'same-origin',
            cache: 'no-store'
        }).then(function (response) {
            if (!response.ok) throw new Error('HTTP ' + response.status);
            return response.json();
        });
    }

    /* Relit les manifestes des apps (route existante du bouton « Vérifier »)
       pour que l'état et la version stockés en base suivent la réalité. */
    function rafraichirManifestesApps() {
        var headers = { 'Accept': 'application/json' };
        var token = csrfToken();
        if (token) headers['X-CSRF-Token'] = token;
        return fetchBorne('/api/suite/apps/refresh', {
            method: 'POST',
            headers: headers,
            credentials: 'same-origin'
        }).then(function (response) {
            return response.ok;
        }, function () {
            return false;
        });
    }

    function setTextIfChanged(node, value) {
        if (node && node.textContent !== value) node.textContent = value;
    }

    function applyToolCards(apps) {
        if (!Array.isArray(apps)) return false;
        var byApp = {};
        apps.forEach(function (app) {
            var key = String((app && app.app_id) || '').trim().toLowerCase();
            if (key) byApp[key] = app;
        });
        document.querySelectorAll('[data-tool-card]').forEach(function (card) {
            var key = String(card.getAttribute('data-tool-app') || '')
                .trim().toLowerCase();
            var app = byApp[key];
            if (!app) return;
            var status = String(app.status || '').trim().toLowerCase();
            var meta = TOOL_STATUS[status] || TOOL_UNKNOWN;
            var label = card.querySelector('.launchpad-app-status-label');
            setTextIfChanged(label, meta.label);
            TOOL_TONES.forEach(function (tone) {
                var name = 'launchpad-status-' + tone;
                var want = meta.tone === tone;
                if (card.classList.contains(name) !== want) {
                    card.classList.toggle(name, want);
                }
            });
            var online = status === 'running' ? '1' : '0';
            if (card.getAttribute('data-tool-online') !== online) {
                card.setAttribute('data-tool-online', online);
            }
            var version = String(app.version || '').trim();
            var versionEl = card.querySelector('.launchpad-app-version');
            setTextIfChanged(versionEl, version ? 'v' + version : '\u2014');
        });
        // Une carte passée hors ligne masque sa pastille de version. Sans
        // lecture des mises à jour, on ne touche pas aux pastilles existantes.
        if (dernieresAppsMisesAJour) {
            renderToolBadges(dernieresAppsMisesAJour);
        }
        return true;
    }

    function rafraichirCartes() {
        if (homeRefreshBusy) return Promise.resolve(false);
        if (document.visibilityState === 'hidden') return Promise.resolve(false);
        homeRefreshBusy = true;
        // D'abord relire les manifestes : les versions et statuts stockés sont
        // à jour quand partent les trois lectures suivantes (pas de course).
        return rafraichirManifestesApps().then(function (manifestesOk) {
            var updatesTask = checking
                ? Promise.resolve({ ok: true, skipped: true })
                : loadUpdates(false, { auto: true });
            var appsTask = fetchToolApps().then(function (apps) {
                return { ok: applyToolCards(apps) };
            }, function () {
                return { ok: false };
            });
            var notifTask = loadNotifications(true, true);
            return Promise.all(
                [appsTask, updatesTask, notifTask]
            ).then(function (results) {
                var failed = !manifestesOk || results.some(function (result) {
                    return !result || result.ok === false;
                });
                setHomeRefreshWarning(failed);
                return !failed;
            });
        }).catch(function () {
            setHomeRefreshWarning(true);
            return false;
        }).then(function (ok) {
            homeRefreshBusy = false;
            if (document.visibilityState !== 'hidden') {
                planifierRafraichissement(HOME_REFRESH_MS);
            }
            return ok;
        });
    }

    function planifierRafraichissement(delai) {
        if (homeRefreshTimer) clearTimeout(homeRefreshTimer);
        homeRefreshTimer = setTimeout(function () {
            homeRefreshTimer = null;
            if (document.visibilityState !== 'hidden') rafraichirCartes();
        }, typeof delai === 'number' ? delai : HOME_REFRESH_MS);
    }

    function suspendreRafraichissement() {
        if (homeRefreshTimer) {
            clearTimeout(homeRefreshTimer);
            homeRefreshTimer = null;
        }
    }

    if (whenEl) {
        planifierRafraichissement(HOME_REFRESH_MS);
        document.addEventListener('visibilitychange', function () {
            if (document.visibilityState === 'hidden') {
                suspendreRafraichissement();
            } else {
                rafraichirCartes();
            }
        });
    }
})();

/* Icône de raccourci cassée : une image (/uploads/icons/… ou URL distante)
 * qui ne charge pas laisse le pictogramme « image cassée » du navigateur.
 * On la remplace par l'icône générique, comme le fait déjà le serveur pour
 * un fichier local absent.
 */
(function () {
    'use strict';
    function replaceWithIcon(image) {
        var icon = document.createElement('i');
        icon.className = 'bi bi-link-45deg' +
            (image.classList.contains('lz-shortcut-icon')
                ? ' lz-shortcut-icon' : '');
        icon.setAttribute('aria-hidden', 'true');
        image.replaceWith(icon);
    }
    document.querySelectorAll('img.lz-shortcut-image, .lz-shortcut img')
        .forEach(function (image) {
            image.addEventListener('error', function () {
                replaceWithIcon(image);
            });
            if (image.complete && image.naturalWidth === 0) {
                replaceWithIcon(image);
            }
        });
})();

/* Recherche web de l'en-tête commun : même fournisseur que le tableau de bord. */
(function () {
    'use strict';
    var form = document.querySelector('[data-lz-search]');
    if (!form) return;
    var providers = {
        google: 'https://www.google.com/search?q=',
        bing: 'https://www.bing.com/search?q=',
        startpage: 'https://www.startpage.com/sp/search?query='
    };
    form.addEventListener('submit', function (event) {
        event.preventDefault();
        var input = form.querySelector('input[name="q"]');
        var query = input ? input.value.trim() : '';
        if (!query) return;
        var base = providers[form.dataset.provider] || providers.google;
        window.open(base + encodeURIComponent(query), '_blank', 'noopener');
        input.value = '';
    });
})();
