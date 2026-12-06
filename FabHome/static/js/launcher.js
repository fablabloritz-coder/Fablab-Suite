/* FabHome — lanceur : pastille de mise à jour et bibliothèque d'icônes des
 * raccourcis. Aucun téléchargement d'application : seul l'état publié par
 * /api/suite/updates est affiché.
 */
(function () {
    'use strict';

    function pad(number) {
        return number < 10 ? '0' + number : String(number);
    }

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

    var badge = document.querySelector('[data-lz-update]');
    var badgeLabel = document.querySelector('[data-lz-update-label]');
    var prefix = document.querySelector('[data-lz-state-prefix]');
    var whenEl = document.querySelector('[data-lz-check-when]');
    var timeEl = document.querySelector('[data-lz-check-time]');
    var suffixEl = document.querySelector('[data-lz-check-suffix]');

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
            badge.hidden = !visible;
            badge.className = 'launchpad-app-update';
            badge.textContent = '';
            badge.title = '';
            badge.removeAttribute('aria-label');
            if (card) {
                card.classList.toggle(
                    'has-update-available',
                    visible && status === 'update_available');
            }
            if (!visible) return;
            if (status === 'update_available') {
                var version = app.latest ? ' · v' + app.latest : '';
                badge.classList.add('is-update_available');
                badge.textContent = 'Mise à jour';
                badge.title = 'Mise à jour disponible' + version;
                badge.setAttribute(
                    'aria-label', 'Mise à jour disponible' + version);
            } else {
                badge.classList.add('is-up_to_date');
                badge.textContent = 'À jour';
                badge.title = 'Application à jour';
                badge.setAttribute('aria-label', 'Application à jour');
            }
        });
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

    if (whenEl) {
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
            renderToolBadges(data.apps);
        }).catch(function () {
            prefix.hidden = true;
            prefix.classList.add('d-none');
            whenEl.textContent = 'Vérification des mises à jour indisponible';
            timeEl.textContent = 'indisponible';
            suffixEl.textContent = '';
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
})();
