/* FabHome — Logique : grille configurable, DnD avec snap, CRUD, widgets, pages, services */
(function () {
    'use strict';
    /* ══════════════════════════════════════
       HELPERS
       ══════════════════════════════════════ */
    function escHtml(str) {
        var d = document.createElement('div');
        d.textContent = str;
        return d.innerHTML;
    }
    function api(method, url, body) {
        var opts = { method: method, headers: { 'Content-Type': 'application/json' } };
        if (body) opts.body = JSON.stringify(body);
        return fetch(url, opts).then(function (r) {
            if (!r.ok) return r.json().catch(function () { return {}; })
                .then(function (e) { throw new Error(e.error || 'Erreur'); });
            return r.json();
        });
    }
    function showToast(message, type) {
        var container = document.getElementById('toastContainer');
        if (!container) { window.alert(message); return; }
        var icon = type === 'success' ? 'bi-check-circle-fill' : 'bi-exclamation-triangle-fill';
        var bg = type === 'success' ? 'text-bg-success' : 'text-bg-danger';
        var el = document.createElement('div');
        el.className = 'toast align-items-center ' + bg + ' border-0';
        el.setAttribute('role', 'alert');
        el.innerHTML = '<div class="d-flex"><div class="toast-body"><i class="bi ' + icon + ' me-2"></i>' + escHtml(message) + '</div>'
            + '<button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button></div>';
        container.appendChild(el);
        var toast = new bootstrap.Toast(el, { delay: 5000 });
        el.addEventListener('hidden.bs.toast', function () { el.remove(); });
        toast.show();
    }
    function qs(sel, ctx) { return (ctx || document).querySelector(sel); }
    function qsa(sel, ctx) { return Array.from((ctx || document).querySelectorAll(sel)); }
    function findGroup(id) {
        return PAGE_DATA.groups.find(function (g) { return g.id === id; });
    }
    function findLink(id) {
        for (var i = 0; i < PAGE_DATA.groups.length; i++) {
            var links = PAGE_DATA.groups[i].links;
            for (var j = 0; j < links.length; j++) {
                if (links[j].id === id) return links[j];
            }
        }
        return null;
    }
    function editUrl() {
        var pg = PAGE_DATA.currentPage;
        return pg && pg !== 1 ? '/?page=' + pg + '&edit=1' : '/?edit=1';
    }
    function normalizeHttpUrl(rawUrl, fallbackUrl) {
        var url = (rawUrl || '').trim();
        if (!url) return fallbackUrl || '';
        if (url.indexOf('is://') === 0) {
            url = 'https://' + url.slice(5);
        }
        if (!/^https?:\/\//i.test(url)) {
            url = 'http://' + url;
        }
        return url.replace(/\/+$/, '');
    }
    function browserSafeUrl(url) {
        return String(url || '').replace(/host\.docker\.internal/gi, 'localhost');
    }
    function joinBaseUrl(baseUrl, suffix) {
        return String(baseUrl || '').replace(/\/+$/, '') + suffix;
    }
    function normalizeHexColor(rawColor, fallback) {
        var color = String(rawColor || '').trim();
        if (!color) return fallback || '';
        if (/^#[0-9a-fA-F]{3}$/.test(color)) {
            color = '#' + color[1] + color[1] + color[2] + color[2] + color[3] + color[3];
        }
        if (/^#[0-9a-fA-F]{6}$/.test(color)) {
            return color.toLowerCase();
        }
        return fallback || '';
    }
    function syncBackgroundColorControl(form) {
        if (!form || !form.elements) return;
        var toggle = form.elements.use_custom_background;
        var picker = form.elements.background_color;
        if (!toggle || !picker) return;
        picker.disabled = !toggle.checked;
    }
    function setupBackgroundColorControl(form) {
        if (!form || !form.elements) return;
        var toggle = form.elements.use_custom_background;
        if (!toggle) return;
        if (toggle.dataset.bgBound !== '1') {
            toggle.dataset.bgBound = '1';
            toggle.addEventListener('change', function () {
                syncBackgroundColorControl(form);
            });
        }
        syncBackgroundColorControl(form);
    }
    function findFirstFreeSlot(colSpan, rowSpan) {
        buildOccupiedMap();
        for (var row = 0; row < gridRows; row++) {
            for (var col = 0; col < gridCols; col++) {
                if (canPlace(row, col, colSpan, rowSpan)) {
                    return { row: row, col: col };
                }
            }
        }
        return null;
    }
    /* ══════════════════════════════════════
       ETAT DE LA GRILLE
       ══════════════════════════════════════ */
    var gridBoard = qs('#gridBoard');
    var highlight = qs('#gridHighlight');
    var gridCols = parseInt(PAGE_DATA.settings.grid_cols) || 16;
    var gridRows = parseInt(PAGE_DATA.settings.grid_rows) || 9;
    /* Une unité stockée en base (1..4) vaut 3 colonnes visuelles Bento sur 12.
       Les calculs de placement restent sur gridCols, seul l'affichage est multiplié.
       La valeur vient du template (bento_unit) pour ne pas diverger. */
    var gridVisualUnits = parseInt(PAGE_DATA.bentoUnit, 10) || 3;
    var occupiedMap = {};
    /**
     * Masque les items de liste qui déborderaient de leur conteneur.
     * Appelée après un redimensionnement de la grille.
     */
    function clampListWidget(listEl, itemSel) {
        if (!listEl) return;
        var items = Array.prototype.slice.call(listEl.querySelectorAll(itemSel));
        if (!items.length) return;
        /* Rétablir tout avant de mesurer */
        items.forEach(function(it) { it.style.display = ''; });
        var avail  = listEl.clientHeight;
        var styles = getComputedStyle(listEl);
        var gap    = parseFloat(styles.gap || styles.rowGap) || 4;
        var maxShow = 0;
        var used    = 0;
        for (var i = 0; i < items.length; i++) {
            var h = items[i].offsetHeight;
            if (h <= 0) continue; /* item invisible (masqué par CSS) */
            var needed = (maxShow === 0) ? h : used + gap + h;
            if (needed <= avail) {
                maxShow++;
                used = needed;
            } else {
                break;
            }
        }
        maxShow = Math.max(1, maxShow); /* montrer au moins 1 item */
        var hasOverflow = false;
        items.forEach(function(it, i) {
            if (i < maxShow) {
                it.style.display = '';
            } else {
                it.style.display = 'none';
                hasOverflow = true;
            }
        });
        listEl.classList.toggle('has-overflow', hasOverflow);
    }
    function clampAllListWidgets() {
        qsa('.gw-fabsuite-apps').forEach(function(el) {
            clampListWidget(el, '.suite-app-card');
        });
        qsa('.gw-calendar .calendar-events').forEach(function(el) {
            clampListWidget(el, '.calendar-event');
        });
    }
    /* Les widgets à liste ajustent leurs items à leur hauteur réelle. */
    function refreshWidgetClamps() {
        requestAnimationFrame(clampAllListWidgets);
    }
    if (gridBoard) {
        if (typeof ResizeObserver !== 'undefined') {
            new ResizeObserver(refreshWidgetClamps).observe(gridBoard);
        } else {
            window.addEventListener('resize', refreshWidgetClamps);
        }
        refreshWidgetClamps();
    }
    function buildOccupiedMap() {
        occupiedMap = {};
        PAGE_DATA.groups.forEach(function (g) {
            if (g.grid_row < 0) return;
            for (var r = g.grid_row; r < g.grid_row + (g.row_span || 1); r++) {
                for (var c = g.grid_col; c < g.grid_col + (g.col_span || 1); c++) {
                    occupiedMap[r + ',' + c] = 'g_' + g.id;
                }
            }
        });
        (PAGE_DATA.grid_widgets || []).forEach(function (w) {
            if (w.grid_row < 0) return;
            /* Un widget non rendu (ancien widget FabSuite masqué par le
               launchpad) ne doit pas garder ses cases : elles resteraient
               sans case vide, donc inutilisables au glisser-déposer. */
            if (!qs('#gridBoard .grid-widget-card[data-grid-widget-id="' + w.id + '"]')) return;
            for (var r = w.grid_row; r < w.grid_row + (w.row_span || 1); r++) {
                for (var c = w.grid_col; c < w.grid_col + (w.col_span || 1); c++) {
                    occupiedMap[r + ',' + c] = 'w_' + w.id;
                }
            }
        });
    }
    function canPlace(row, col, colSpan, rowSpan, excludeId) {
        if (col < 0 || row < 0 || col + colSpan > gridCols || row + rowSpan > gridRows) return false;
        for (var r = row; r < row + rowSpan; r++) {
            for (var c = col; c < col + colSpan; c++) {
                var key = r + ',' + c;
                if (occupiedMap[key] && occupiedMap[key] !== excludeId) return false;
            }
        }
        return true;
    }
    function getCellFromPoint(x, y) {
        if (!gridBoard) return null;
        var rect = gridBoard.getBoundingClientRect();
        if (x < rect.left || x > rect.right || y < rect.top || y > rect.bottom) return null;
        var cellW = rect.width / gridCols;
        var col = Math.floor((x - rect.left) / cellW);
        /* Les lignes Bento prennent la hauteur de leur contenu : on lit les
           hauteurs réelles au lieu de diviser la grille en parts égales. */
        var style = getComputedStyle(gridBoard);
        var rowGap = parseFloat(style.rowGap) || 0;
        var rowSizes = style.gridTemplateRows.split(' ').map(parseFloat)
            .filter(function (v) { return !isNaN(v); });
        var row = 0;
        if (rowSizes.length) {
            var top = rect.top;
            row = rowSizes.length - 1;
            for (var i = 0; i < rowSizes.length; i++) {
                if (y < top + rowSizes[i]) { row = i; break; }
                top += rowSizes[i] + rowGap;
            }
        }
        return {
            row: Math.max(0, Math.min(gridRows - 1, row)),
            col: Math.max(0, Math.min(gridCols - 1, col))
        };
    }
    /* ══════════════════════════════════════
       CELLULES VIDES (mode edition)
       ══════════════════════════════════════ */
    var pendingPosition = null;
    function renderEmptyCells() {
        qsa('.grid-cell-empty', gridBoard).forEach(function (e) { e.remove(); });
        if (!editMode || !gridBoard) return;
        buildOccupiedMap();
        for (var r = 0; r < gridRows; r++) {
            for (var c = 0; c < gridCols; c++) {
                if (!occupiedMap[r + ',' + c]) {
                    var cell = document.createElement('div');
                    cell.className = 'grid-cell-empty';
                    cell.style.gridColumn = (c * gridVisualUnits + 1) + ' / span ' + gridVisualUnits;
                    cell.style.gridRow = (r + 1) + ' / span 1';
                    cell.dataset.row = r;
                    cell.dataset.col = c;
                    cell.innerHTML = '<i class="bi bi-plus"></i>';
                    cell.addEventListener('click', onEmptyCellClick);
                    gridBoard.appendChild(cell);
                }
            }
        }
    }
    function onEmptyCellClick(e) {
        pendingPosition = {
            row: parseInt(this.dataset.row),
            col: parseInt(this.dataset.col)
        };
        // Remove any existing context menu
        var old = qs('#cellContextMenu');
        if (old) old.remove();
        // Build dropdown at click position
        var menu = document.createElement('div');
        menu.id = 'cellContextMenu';
        menu.className = 'dropdown-menu show shadow';
        menu.style.cssText = 'position:fixed;z-index:9999;';
        menu.style.left = e.clientX + 'px';
        menu.style.top = e.clientY + 'px';
        menu.innerHTML =
            '<button class="dropdown-item" data-choice="group"><i class="bi bi-collection me-2"></i>Nouveau groupe</button>' +
            '<button class="dropdown-item" data-choice="widget"><i class="bi bi-grid-1x2 me-2"></i>Nouveau widget</button>';
        document.body.appendChild(menu);
        menu.addEventListener('click', function (ev) {
            var btn = ev.target.closest('[data-choice]');
            if (!btn) return;
            menu.remove();
            if (btn.dataset.choice === 'group') openGroupModal(null);
            else openGridWidgetModal(null);
        });
        // Close on click outside
        setTimeout(function () {
            document.addEventListener('click', function handler(ev) {
                if (!menu.contains(ev.target)) {
                    menu.remove();
                    pendingPosition = null;
                    document.removeEventListener('click', handler);
                }
            });
        }, 0);
    }
    function updateUnplacedSection() {
        var section = qs('#unplacedSection');
        var list = qs('#unplacedList');
        if (!section || !list) return;
        var unplaced = PAGE_DATA.groups.filter(function (g) { return g.grid_row < 0; });
        section.style.display = unplaced.length > 0 ? '' : 'none';
    }
    /* ══════════════════════════════════════
       WIDGETS (horloge, accueil, meteo, recherche)
       ══════════════════════════════════════ */
    function updateClock() {
        var t = qs('#header-time'), d = qs('#header-date');
        if (!t) return;
        var now = new Date();
        t.textContent = now.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
        if (d) d.textContent = now.toLocaleDateString('fr-FR', {
            weekday: 'long', day: 'numeric', month: 'long', year: 'numeric'
        });
    }
    function loadWeather() {
        var el = qs('#weather-widget');
        if (!el) return;
        fetch('/api/weather').then(function (r) { return r.json(); }).then(function (d) {
            if (d.error) return;
            var t = qs('#weather-temp');
            if (t) t.textContent = Math.round(d.temperature);
            var ic = el.querySelector('i');
            if (ic) ic.className = 'bi ' + weatherIcon(d.weather_code);
        }).catch(function () {});
    }
    function weatherIcon(c) {
        if (c === 0) return 'bi-sun';
        if (c <= 3)  return 'bi-cloud-sun';
        if (c <= 49) return 'bi-cloud';
        if (c <= 59) return 'bi-cloud-drizzle';
        if (c <= 69) return 'bi-cloud-rain';
        if (c <= 79) return 'bi-snow';
        if (c <= 82) return 'bi-cloud-rain-heavy';
        if (c <= 99) return 'bi-cloud-lightning-rain';
        return 'bi-cloud';
    }
    var searchForm = qs('#search-form');
    function autoFocusSearchInput() {
        var input = qs('#search-input');
        if (!input) return;
        if (input.disabled || input.readOnly) return;
        if (input.offsetParent === null) return;
        if (document.activeElement && document.activeElement !== document.body) return;

        window.setTimeout(function () {
            if (qs('.modal.show')) return;
            if (document.activeElement && document.activeElement !== document.body) return;
            try {
                input.focus({ preventScroll: true });
            } catch (e) {
                input.focus();
            }
            input.select();
        }, 60);
    }
    if (searchForm) {
        searchForm.addEventListener('submit', function (e) {
            e.preventDefault();
            var q = qs('#search-input').value.trim();
            if (!q) return;
            var providers = {
                google: 'https://www.google.com/search?q=',
                duckduckgo: 'https://duckduckgo.com/?q=',
                bing: 'https://www.bing.com/search?q=',
                startpage: 'https://www.startpage.com/sp/search?query='
            };
            var sp = PAGE_DATA.settings.search_provider || 'google';
            window.open((providers[sp] || providers.google) + encodeURIComponent(q), '_blank');
        });
        autoFocusSearchInput();
    }
    function checkStatuses() {
        var dots = qsa('[data-status-id]');
        if (!dots.length) return;
        fetch('/api/status').then(function (r) { return r.json(); }).then(function (data) {
            for (var id in data) {
                qsa('[data-status-id="' + id + '"]').forEach(function (d) {
                    d.className = 'status-dot ' + data[id];
                });
            }
        }).catch(function () {});
    }
    function loadHealth() {
        var w = qs('#health-widget-header');
        if (!w) return;
        fetch('/api/health').then(function (r) { return r.json(); }).then(function (d) {
            if (d.error) return;
            var metrics = ['cpu', 'ram', 'disk'];
            metrics.forEach(function (m) {
                var pct = qs('#health-' + m + '-pct-header');
                if (pct) pct.textContent = Math.round(d[m]) + '%';
            });
        }).catch(function () {});
    }

    function formatRelativeTime(dateValue) {
        if (!dateValue) return '';
        var dt = new Date(dateValue);
        if (isNaN(dt.getTime())) return '';
        var diffSec = Math.floor((Date.now() - dt.getTime()) / 1000);
        if (diffSec < 60) return 'à l\'instant';
        var diffMin = Math.floor(diffSec / 60);
        if (diffMin < 60) return 'il y a ' + diffMin + ' min';
        var diffHours = Math.floor(diffMin / 60);
        if (diffHours < 24) return 'il y a ' + diffHours + ' h';
        var diffDays = Math.floor(diffHours / 24);
        return 'il y a ' + diffDays + ' j';
    }

    function renderSuiteNotifications(notifications) {
        var badge = qs('#suiteNotifBadge');
        var list = qs('#suiteNotifList');
        if (!badge || !list) return;

        var rows = Array.isArray(notifications) ? notifications : [];
        var severityRank = { error: 0, warning: 1, info: 2 };
        var sortedRows = rows.slice().sort(function (a, b) {
            var typeA = String((a && a.type) || 'warning').toLowerCase();
            var typeB = String((b && b.type) || 'warning').toLowerCase();
            if (typeof severityRank[typeA] === 'undefined') typeA = 'warning';
            if (typeof severityRank[typeB] === 'undefined') typeB = 'warning';
            var rankDiff = severityRank[typeA] - severityRank[typeB];
            if (rankDiff !== 0) return rankDiff;
            var timeA = Date.parse(a && a.created_at ? a.created_at : '') || 0;
            var timeB = Date.parse(b && b.created_at ? b.created_at : '') || 0;
            return timeB - timeA;
        });
        var total = rows.length;
        if (total > 0) {
            badge.textContent = total > 99 ? '99+' : String(total);
            badge.classList.remove('hidden');
        } else {
            badge.classList.add('hidden');
        }

        if (!total) {
            list.innerHTML = '<div class="header-notif-empty">Aucune alerte active</div>';
            return;
        }

        list.innerHTML = sortedRows.slice(0, 100).map(function (n) {
            var typ = String(n.type || 'warning').toLowerCase();
            if (['error', 'warning', 'info'].indexOf(typ) === -1) typ = 'warning';
            var message = escHtml(String(n.message || 'Notification sans message'));
            var source = escHtml(String(n.source_name || n.source_app || 'App'));
            var createdAt = formatRelativeTime(n.created_at);
            var timeHtml = createdAt ? '<span class="header-notif-time">' + escHtml(createdAt) + '</span>' : '';
            return '<div class="header-notif-item type-' + typ + '">'
                + '<div class="header-notif-row">'
                + '<span class="header-notif-app">' + source + '</span>'
                + timeHtml
                + '</div>'
                + '<div class="header-notif-message">' + message + '</div>'
                + '</div>';
        }).join('');
    }

    function loadSuiteNotifications() {
        var list = qs('#suiteNotifList');
        if (!list) return;
        api('GET', '/api/suite/notifications')
            .then(function (payload) {
                renderSuiteNotifications(payload && payload.notifications ? payload.notifications : []);
            })
            .catch(function () {
                list.innerHTML = '<div class="header-notif-empty">Notifications indisponibles</div>';
            });
    }

    function initSuiteNotificationPanel() {
        var root = qs('#suiteNotifications');
        var btn = qs('#suiteNotifBtn');
        var panel = qs('#suiteNotifPanel');
        if (!root || !btn || !panel) return;

        btn.addEventListener('click', function (e) {
            e.stopPropagation();
            panel.classList.toggle('hidden');
        });

        panel.addEventListener('click', function (e) {
            e.stopPropagation();
        });

        document.addEventListener('click', function () {
            panel.classList.add('hidden');
        });

        loadSuiteNotifications();
        setInterval(loadSuiteNotifications, 60000);
    }
    /* ══════════════════════════════════════
       MODE EDITION
       ══════════════════════════════════════ */
    var editMode = false;
    var editBtn = qs('#editToggle');
    var editIcon = qs('#editToggleIcon');
    function setEditMode(on) {
        editMode = on;
        document.body.classList.toggle('edit-mode', on);
        if (editBtn) editBtn.classList.toggle('active', on);
        if (editIcon) editIcon.className = on ? 'bi bi-check-lg' : 'bi bi-pencil';
        qsa('.group-card').forEach(function (c) { c.draggable = false; });
        qsa('.palette-block').forEach(function (b) { b.draggable = on; });
        qsa('.link-wrap').forEach(function (w) { w.draggable = on; });
        renderEmptyCells();
        updateUnplacedSection();
        try { sessionStorage.setItem('fh_edit', on ? '1' : '0'); } catch (e) {}
        var pageParam = PAGE_DATA.currentPage && PAGE_DATA.currentPage !== 1 ? 'page=' + PAGE_DATA.currentPage : '';
        if (on) {
            history.replaceState(null, '', pageParam ? '/?' + pageParam + '&edit=1' : '/?edit=1');
        } else {
            history.replaceState(null, '', pageParam ? '/?' + pageParam : '/');
        }
    }
    if (editBtn) {
        editBtn.addEventListener('click', function () { setEditMode(!editMode); });
    }
    document.addEventListener('mousedown', function (e) {
        if (!editMode) return;
        var handle = e.target.closest('.drag-handle');
        if (!handle) return;
        var card = handle.closest('.group-card') || handle.closest('.grid-widget-card');
        if (card) card.draggable = true;
    });
    document.addEventListener('mouseup', function () {
        qsa('.group-card, .grid-widget-card').forEach(function (c) { c.draggable = false; });
    });
    /* ══════════════════════════════════════
       MODALES
       ══════════════════════════════════════ */
    var groupModal = null;
    var linkModal = null;
    var settingsModal = null;
    function initModals() {
        var gm = qs('#groupModal');
        var lm = qs('#linkModal');
        var sm = qs('#settingsModal');
        if (gm && typeof bootstrap !== 'undefined') groupModal = new bootstrap.Modal(gm);
        if (lm && typeof bootstrap !== 'undefined') linkModal = new bootstrap.Modal(lm);
        if (sm && typeof bootstrap !== 'undefined') settingsModal = new bootstrap.Modal(sm);
    }
    /* -- Groupe -- */
    function openGroupModal(groupId) {
        if (!groupModal) { initModals(); }
        if (!groupModal) return;
        var form = qs('#groupForm');
        var title = qs('#groupModalTitle');
        if (groupId) {
            var g = findGroup(groupId);
            title.textContent = 'Modifier le groupe';
            form.dataset.editId = groupId;
            form.elements.name.value = g ? g.name : '';
            form.elements.icon.value = g ? g.icon : 'bi-folder';
            form.elements.col_span.value = g ? g.col_span : 1;
            form.elements.row_span.value = g ? (g.row_span || 1) : 1;
            form.elements.icon_size.value = g ? (g.icon_size || 'medium') : 'medium';
            form.elements.text_size.value = g ? (g.text_size || 'medium') : 'medium';
            var groupColor = normalizeHexColor(g ? (g.background_color || '') : '', '');
            if (form.elements.use_custom_background) {
                form.elements.use_custom_background.checked = !!groupColor;
            }
            if (form.elements.background_color) {
                form.elements.background_color.value = groupColor || '#1f2937';
            }
        } else {
            title.textContent = 'Nouveau groupe';
            delete form.dataset.editId;
            form.reset();
            form.elements.icon.value = 'bi-folder';
            form.elements.col_span.value = '1';
            form.elements.row_span.value = '1';
            form.elements.icon_size.value = 'medium';
            form.elements.text_size.value = 'medium';
            if (form.elements.use_custom_background) {
                form.elements.use_custom_background.checked = false;
            }
            if (form.elements.background_color) {
                form.elements.background_color.value = '#1f2937';
            }
        }
        setupBackgroundColorControl(form);
        groupModal.show();
    }
    var groupForm = qs('#groupForm');
    if (groupForm) {
        setupBackgroundColorControl(groupForm);
        groupForm.addEventListener('submit', function (e) {
            e.preventDefault();
            var f = e.target;
            var body = {
                name: f.elements.name.value,
                icon: f.elements.icon.value,
                col_span: parseInt(f.elements.col_span.value) || 1,
                row_span: parseInt(f.elements.row_span.value) || 1,
                icon_size: f.elements.icon_size.value,
                text_size: f.elements.text_size.value,
                background_color: (f.elements.use_custom_background && f.elements.use_custom_background.checked)
                    ? normalizeHexColor(f.elements.background_color.value, '#1f2937')
                    : '',
                page_id: PAGE_DATA.currentPage || 1
            };
            var eid = f.dataset.editId;
            if (!eid && pendingPosition) {
                body.grid_row = pendingPosition.row;
                body.grid_col = pendingPosition.col;
                pendingPosition = null;
            }
            var p = eid ? api('PUT', '/api/groups/' + eid, body)
                        : api('POST', '/api/groups', body);
            p.then(function () { location.href = editUrl(); })
             .catch(function (err) { showToast(err.message, 'error'); });
        });
    }
    var groupModalEl = qs('#groupModal');
    if (groupModalEl) {
        groupModalEl.addEventListener('hidden.bs.modal', function () {
            pendingPosition = null;
        });
    }
    /* -- Lien -- */
    function openLinkModal(linkId, groupId) {
        if (!linkModal) { initModals(); }
        if (!linkModal) return;
        var form = qs('#linkForm');
        var title = qs('#linkModalTitle');
        if (linkId) {
            var lnk = findLink(linkId);
            title.textContent = 'Modifier le lien';
            form.dataset.editId = linkId;
            form.elements.group_id.value = lnk ? lnk.group_id : groupId;
            form.elements.name.value = lnk ? lnk.name : '';
            form.elements.url.value = lnk ? lnk.url : '';
            form.elements.icon.value = lnk ? lnk.icon : 'bi-link-45deg';
            form.elements.description.value = lnk ? lnk.description : '';
            form.elements.check_status.checked = lnk ? !!lnk.check_status : false;
        } else {
            title.textContent = 'Ajouter un lien';
            delete form.dataset.editId;
            form.reset();
            form.elements.group_id.value = groupId || '';
            form.elements.icon.value = 'bi-link-45deg';
        }
        linkModal.show();
    }
    var linkForm = qs('#linkForm');
    if (linkForm) {
        linkForm.addEventListener('submit', function (e) {
            e.preventDefault();
            var f = e.target;
            var body = {
                group_id: parseInt(f.elements.group_id.value),
                name: f.elements.name.value,
                url: f.elements.url.value,
                icon: f.elements.icon.value,
                description: f.elements.description.value,
                check_status: f.elements.check_status.checked
            };
            var eid = f.dataset.editId;
            var p = eid ? api('PUT', '/api/links/' + eid, body)
                        : api('POST', '/api/links', body);
            p.then(function () { location.href = editUrl(); })
             .catch(function (err) { showToast(err.message, 'error'); });
        });
    }
    /* -- Grid Widget (standalone on board) -- */
    var gridWidgetModal = null;
    
    function openGridWidgetModal(widgetId) {
        if (!gridWidgetModal) {
            var gwm = qs('#gridWidgetModal');
            if (gwm && typeof bootstrap !== 'undefined') {
                gridWidgetModal = new bootstrap.Modal(gwm);
                gwm.addEventListener('hide.bs.modal', function () {
                    var legacy = qs('#gridWidgetType option[value="fabsuite"]');
                    if (legacy) legacy.remove();
                });
            }
        }
        if (!gridWidgetModal) return;
        
        var form = qs('#gridWidgetForm');
        var title = qs('#gridWidgetModalTitle');
        var typeSelect = qs('#gridWidgetType');
        
        if (widgetId) {
            title.textContent = 'Modifier le widget';
            form.dataset.editId = widgetId;
            // Load existing data
            var existing = (PAGE_DATA.grid_widgets || []).find(function(w) { return w.id === widgetId; });
            if (existing) {
                if (existing.type === 'fabsuite' && !typeSelect.querySelector('option[value="fabsuite"]')) {
                    var legacyOption = document.createElement('option');
                    legacyOption.value = 'fabsuite';
                    legacyOption.textContent = '🔗 FabLab Suite (existant)';
                    typeSelect.appendChild(legacyOption);
                }
                typeSelect.value = existing.type;
                typeSelect.dispatchEvent(new Event('change'));
                if (existing.type === 'note' && form.elements.note_text) form.elements.note_text.value = (existing.config || {}).text || '';
                if (existing.type === 'weather') {
                    if (form.elements.weather_city) form.elements.weather_city.value = (existing.config || {}).city || '';
                    if (form.elements.weather_lat) form.elements.weather_lat.value = (existing.config || {}).latitude || '';
                    if (form.elements.weather_lon) form.elements.weather_lon.value = (existing.config || {}).longitude || '';
                }
                if (existing.type === 'service' && form.elements.service_id) {
                    form.elements.service_id.value = (existing.config || {}).service_id || '';
                }
                if (existing.type === 'camera' && form.elements.camera_url) {
                    form.elements.camera_url.value = (existing.config || {}).camera_url || '';
                }
                if (existing.type === 'shortcut') {
                    if (form.elements.shortcut_name) form.elements.shortcut_name.value = (existing.config || {}).name || '';
                    if (form.elements.shortcut_url) form.elements.shortcut_url.value = (existing.config || {}).url || '';
                    var scIcon = (existing.config || {}).icon || 'bi-box-arrow-up-right';
                    if (form.elements.shortcut_icon) form.elements.shortcut_icon.value = scIcon;
                    updateShortcutPreview(scIcon);
                    loadShortcutIconLibrary();
                }
                form.elements.icon_size.value = existing.icon_size || 'medium';
                form.elements.text_size.value = existing.text_size || 'medium';
                qs('#gridWidgetColSpan').value = existing.col_span || 1;
                qs('#gridWidgetRowSpan').value = existing.row_span || 1;
                qs('#gridWidgetCol').value = existing.grid_col || 0;
                qs('#gridWidgetRow').value = existing.grid_row || 0;
                var widgetColor = normalizeHexColor(existing.background_color || '', '');
                if (form.elements.use_custom_background) {
                    form.elements.use_custom_background.checked = !!widgetColor;
                }
                if (form.elements.background_color) {
                    form.elements.background_color.value = widgetColor || '#1f2937';
                }
            }
        } else {
            title.textContent = 'Ajouter un widget';
            delete form.dataset.editId;
            form.reset();
            if (form.elements.shortcut_icon) {
                form.elements.shortcut_icon.value = 'bi-box-arrow-up-right';
                updateShortcutPreview('bi-box-arrow-up-right');
            }
            if (form.elements.use_custom_background) {
                form.elements.use_custom_background.checked = false;
            }
            if (form.elements.background_color) {
                form.elements.background_color.value = '#1f2937';
            }
            if (pendingPosition) {
                qs('#gridWidgetCol').value = pendingPosition.col;
                qs('#gridWidgetRow').value = pendingPosition.row;
            } else {
                qs('#gridWidgetCol').value = 0;
                qs('#gridWidgetRow').value = 0;
            }
        }
        setupBackgroundColorControl(form);
        gridWidgetModal.show();
    }
    
    // Gérer l'affichage des configs selon le type
    var typeSelect = qs('#gridWidgetType');
    if (typeSelect) {
        typeSelect.addEventListener('change', function() {
            var type = this.value;
            qs('#widgetConfigNote').style.display = type === 'note' ? '' : 'none';
            qs('#widgetConfigWeather').style.display = type === 'weather' ? '' : 'none';
            var camCfg = qs('#widgetConfigCamera');
            if (camCfg) camCfg.style.display = type === 'camera' ? '' : 'none';
            var svcCfg = qs('#widgetConfigService');
            if (svcCfg) svcCfg.style.display = type === 'service' ? '' : 'none';
            var shortcutCfg = qs('#widgetConfigShortcut');
            if (shortcutCfg) shortcutCfg.style.display = type === 'shortcut' ? '' : 'none';
        });
    }
    
    var gridWidgetForm = qs('#gridWidgetForm');
    if (gridWidgetForm) {
        setupBackgroundColorControl(gridWidgetForm);
        gridWidgetForm.addEventListener('submit', function (e) {
            e.preventDefault();
            var f = e.target;
            var config = {};
            var type = f.elements.type.value;
            
            if (type === 'note') {
                config.text = f.elements.note_text.value;
            } else if (type === 'weather') {
                config.city = f.elements.weather_city.value;
                config.latitude = parseFloat(f.elements.weather_lat.value) || 48.69;
                config.longitude = parseFloat(f.elements.weather_lon.value) || 6.18;
            } else if (type === 'service') {
                config.service_id = parseInt(f.elements.service_id.value) || 0;
            } else if (type === 'camera') {
                config.camera_url = f.elements.camera_url ? f.elements.camera_url.value.trim() : '';
            } else if (type === 'shortcut') {
                config.name = f.elements.shortcut_name ? f.elements.shortcut_name.value.trim() : '';
                config.url = f.elements.shortcut_url ? f.elements.shortcut_url.value.trim() : '';
                config.icon = f.elements.shortcut_icon ? f.elements.shortcut_icon.value.trim() : 'bi-box-arrow-up-right';
            }
            
            var body = {
                page_id: PAGE_DATA.currentPage || 1,
                type: type,
                config: config,
                icon_size: f.elements.icon_size.value,
                text_size: f.elements.text_size.value,
                background_color: (f.elements.use_custom_background && f.elements.use_custom_background.checked)
                    ? normalizeHexColor(f.elements.background_color.value, '#1f2937')
                    : '',
                col_span: parseInt(qs('#gridWidgetColSpan').value) || 1,
                row_span: parseInt(qs('#gridWidgetRowSpan').value) || 1,
                grid_col: parseInt(qs('#gridWidgetCol').value) || 0,
                grid_row: parseInt(qs('#gridWidgetRow').value) || 0
            };
            
            var eid = f.dataset.editId;
            var p = eid ? api('PUT', '/api/grid-widgets/' + eid, body)
                        : api('POST', '/api/grid-widgets', body);
            p.then(function () { location.href = editUrl(); })
             .catch(function (err) { showToast(err.message, 'error'); });
        });
    }
    var gridWidgetModalEl = qs('#gridWidgetModal');
    if (gridWidgetModalEl) {
        gridWidgetModalEl.addEventListener('hidden.bs.modal', function () {
            pendingPosition = null;
        });
    }
    /* -- Reglages -- */
    var settingsForm = qs('#settingsForm');
    if (settingsForm) {
        // Toggle custom theme options visibility
        var themeSelect = settingsForm.elements.theme;
        if (themeSelect) {
            themeSelect.addEventListener('change', function () {
                var box = qs('#customThemeOptions');
                if (box) box.style.display = themeSelect.value === 'custom' ? 'block' : 'none';
            });
        }
        settingsForm.addEventListener('submit', function (e) {
            e.preventDefault();
            var f = e.target;
            var settingsBody = {
                title: f.elements.title.value,
                home_mode: f.elements.home_mode ? f.elements.home_mode.value : 'grid',
                theme: f.elements.theme.value,
                background_url: f.elements.background_url.value,
                search_provider: f.elements.search_provider.value,
                refresh_interval: f.elements.refresh_interval ? f.elements.refresh_interval.value : '30',
                caldav_url: f.elements.caldav_url ? f.elements.caldav_url.value : '',
                caldav_username: f.elements.caldav_username ? f.elements.caldav_username.value : '',
                caldav_password: f.elements.caldav_password ? f.elements.caldav_password.value : '',
                fabboard_url: browserSafeUrl(normalizeHttpUrl(
                    f.elements.fabboard_url ? f.elements.fabboard_url.value : '',
                    'http://localhost:5580'
                )),
                fabboard_default_widget: f.elements.fabboard_default_widget ? f.elements.fabboard_default_widget.value : 'missions'
            };
            if (f.elements.theme.value === 'custom') {
                settingsBody.custom_accent = f.elements.custom_accent ? f.elements.custom_accent.value : '#ff6b35';
                settingsBody.custom_bg = f.elements.custom_bg ? f.elements.custom_bg.value : '#0f0f1a';
                settingsBody.custom_card_bg = f.elements.custom_card_bg ? f.elements.custom_card_bg.value : '#1a1a2e';
                settingsBody.custom_text = f.elements.custom_text ? f.elements.custom_text.value : '#e0e0e0';
            }
            var widgetsBody = {
                clock: { enabled: f.elements.clock_enabled.checked, config: {} },
                search: { enabled: f.elements.search_enabled.checked, config: {} },
                weather: {
                    enabled: f.elements.weather_enabled.checked,
                    config: {
                        city: f.elements.weather_city.value,
                        latitude: parseFloat(f.elements.weather_lat.value) || 48.69,
                        longitude: parseFloat(f.elements.weather_lon.value) || 6.18
                    }
                },
                health: { enabled: f.elements.health_enabled.checked, config: {} },
                calendar: { enabled: true, config: {} }
            };
            Promise.all([
                api('PUT', '/api/settings', settingsBody),
                api('PUT', '/api/widgets', widgetsBody)
            ]).then(function () { location.href = editUrl(); })
              .catch(function (err) { showToast(err.message, 'error'); });
        });
    }
    /* -- Icon picker -- */
    document.addEventListener('click', function (e) {
        var ig = e.target.closest('.ig');
        if (!ig) return;
        var modal = ig.closest('.modal');
        if (modal) {
            var input = modal.querySelector('input[name="icon"]');
            if (input) input.value = ig.dataset.v;
        }
    });
    /* -- Upload icone -- */
    document.addEventListener('change', function (e) {
        if (!e.target.classList.contains('icon-upload-input')) return;
        var file = e.target.files[0];
        if (!file) return;
        var formData = new FormData();
        formData.append('file', file);
        fetch('/api/upload/icon', { method: 'POST', body: formData })
            .then(function (r) { return r.json(); })
            .then(function (d) {
                if (d.error) { showToast(d.error, 'error'); return; }
                var targetForm = e.target.dataset.target;
                var form = qs('#' + targetForm);
                if (form) form.elements.icon.value = d.url;
            })
            .catch(function (err) { showToast('Erreur upload : ' + err.message, 'error'); });
        e.target.value = '';
    });
    /* -- Fetch favicon shortcut widget -- */
    var fetchShortcutFavBtn = qs('#fetchShortcutFavicon');
    if (fetchShortcutFavBtn) {
        fetchShortcutFavBtn.addEventListener('click', function () {
            var urlInput = qs('#gridWidgetModal input[name="shortcut_url"]');
            var iconInput = qs('#shortcutIconInput');
            if (!urlInput || !urlInput.value.trim()) {
                showToast("Renseignez d'abord le Lien du raccourci", 'error');
                return;
            }
            fetchShortcutFavBtn.disabled = true;
            fetch('/api/favicon?url=' + encodeURIComponent(urlInput.value.trim()))
                .then(function (r) { return r.json(); })
                .then(function (d) {
                    if (d.error) { showToast(d.error, 'error'); return; }
                    if (iconInput) { iconInput.value = d.icon; updateShortcutPreview(d.icon); }
                })
                .catch(function (err) { showToast('Erreur : ' + err.message, 'error'); })
                .finally(function () { fetchShortcutFavBtn.disabled = false; });
        });
    }
    /* -- Upload icône shortcut -- */
    var shortcutUpload = qs('#shortcutIconUpload');
    if (shortcutUpload) {
        shortcutUpload.addEventListener('change', function () {
            var file = shortcutUpload.files[0];
            if (!file) return;
            var formData = new FormData();
            formData.append('file', file);
            fetch('/api/upload/icon', { method: 'POST', body: formData })
                .then(function (r) { return r.json(); })
                .then(function (d) {
                    if (d.error) { showToast(d.error, 'error'); return; }
                    var iconInput = qs('#shortcutIconInput');
                    if (iconInput) { iconInput.value = d.url; updateShortcutPreview(d.url); }
                    loadShortcutIconLibrary();
                })
                .catch(function (err) { showToast('Erreur upload : ' + err.message, 'error'); });
            shortcutUpload.value = '';
        });
    }
    /* -- Prévisualisation icône shortcut -- */
    function updateShortcutPreview(val) {
        var prev = qs('#shortcutIconPreview');
        if (!prev) return;
        val = (val || '').trim();
        if (val.startsWith('http') || val.startsWith('/')) {
            prev.innerHTML = '<img src="' + escHtml(val) + '" style="width:40px;height:40px;object-fit:contain;border-radius:6px">';
        } else if (val.length <= 2) {
            prev.innerHTML = '<span style="font-size:32px">' + escHtml(val) + '</span>';
        } else if (val.startsWith('bi-')) {
            prev.innerHTML = '<i class="bi ' + escHtml(val) + '" style="font-size:28px"></i>';
        } else {
            prev.innerHTML = '<i class="bi bi-box-arrow-up-right" style="font-size:28px"></i>';
        }
    }
    var shortcutIconInput = qs('#shortcutIconInput');
    if (shortcutIconInput) {
        shortcutIconInput.addEventListener('input', function () { updateShortcutPreview(this.value); });
    }
    /* -- Bibliothèque icônes dans la modale shortcut -- */
    function loadShortcutIconLibrary() {
        fetch('/api/icons')
            .then(function (r) { return r.json(); })
            .then(function (d) {
                var lib = qs('#shortcutIconLibrary');
                var grid = qs('#shortcutIconLibraryGrid');
                if (!grid) return;
                if (!d.icons || d.icons.length === 0) {
                    if (lib) lib.style.display = 'none';
                    return;
                }
                if (lib) lib.style.display = 'block';
                grid.innerHTML = d.icons.map(function (ic) {
                    return '<span class="ig" data-v="' + escHtml(ic.url) + '" title="' + escHtml(ic.name) + '">' +
                           '<img src="' + escHtml(ic.url) + '" style="width:28px;height:28px;object-fit:contain"></span>';
                }).join('');
            })
            .catch(function () {});
    }
    /* Ouvrir la modale shortcut → charger la bibliothèque + preview */
    var gwModal = qs('#gridWidgetModal');
    if (gwModal) {
        gwModal.addEventListener('shown.bs.modal', function () {
            var typeEl = qs('#gridWidgetModal select[name="type"]');
            if (typeEl && typeEl.value === 'shortcut') {
                loadShortcutIconLibrary();
                var iconInput = qs('#shortcutIconInput');
                if (iconInput) updateShortcutPreview(iconInput.value);
            }
        });
    }
    /* -- Bibliothèque icônes dans les Réglages (onglet Icônes) -- */
    function renderIconLibrarySettings(icons) {
        var grid = qs('#iconLibraryGrid');
        if (!grid) return;
        if (!icons || icons.length === 0) {
            grid.innerHTML = '<div class="col-12 text-muted small text-center py-3">Aucune icône uploadée.</div>';
            return;
        }
        grid.innerHTML = icons.map(function (ic) {
            return '<div class="col-3 col-md-2" style="text-align:center">' +
                   '<div style="position:relative;display:inline-block">' +
                   '<img src="' + escHtml(ic.url) + '" style="width:48px;height:48px;object-fit:contain;border-radius:8px;background:var(--fh-card-bg,#1e2533)">' +
                   '<button type="button" class="btn btn-danger btn-sm icon-lib-delete" ' +
                   'data-name="' + escHtml(ic.name) + '" ' +
                   'style="position:absolute;top:-6px;right:-6px;width:18px;height:18px;padding:0;font-size:10px;line-height:1;border-radius:50%">' +
                   '\u00d7</button>' +
                   '</div>' +
                   '<div class="text-muted" style="font-size:.6rem;word-break:break-all;margin-top:2px">' + escHtml(ic.name) + '</div>' +
                   '</div>';
        }).join('');
    }
    var stIconsTab = qs('[data-bs-target="#stIcons"]');
    if (stIconsTab) {
        stIconsTab.addEventListener('shown.bs.tab', function () {
            fetch('/api/icons')
                .then(function (r) { return r.json(); })
                .then(function (d) { renderIconLibrarySettings(d.icons); })
                .catch(function () {});
        });
    }
    /* Upload depuis l'onglet Icônes des Réglages */
    var libUpload = qs('#libraryIconUpload');
    if (libUpload) {
        libUpload.addEventListener('change', function () {
            var file = libUpload.files[0];
            if (!file) return;
            var formData = new FormData();
            formData.append('file', file);
            fetch('/api/upload/icon', { method: 'POST', body: formData })
                .then(function (r) { return r.json(); })
                .then(function (d) {
                    if (d.error) { showToast(d.error, 'error'); return; }
                    showToast('Icône ajoutée', 'success');
                    fetch('/api/icons').then(function (r) { return r.json(); }).then(function (d2) { renderIconLibrarySettings(d2.icons); });
                })
                .catch(function (err) { showToast('Erreur : ' + err.message, 'error'); });
            libUpload.value = '';
        });
    }
    /* Suppression depuis l'onglet Icônes */
    document.addEventListener('click', function (e) {
        var btn = e.target.closest('.icon-lib-delete');
        if (!btn) return;
        var name = btn.dataset.name;
        if (!name || !confirm('Supprimer cette icône ?')) return;
        fetch('/api/icons/' + encodeURIComponent(name), { method: 'DELETE' })
            .then(function (r) { return r.json(); })
            .then(function (d) {
                if (d.error) { showToast(d.error, 'error'); return; }
                showToast('Icône supprimée', 'success');
                fetch('/api/icons').then(function (r) { return r.json(); }).then(function (d2) { renderIconLibrarySettings(d2.icons); });
            })
            .catch(function (err) { showToast('Erreur : ' + err.message, 'error'); });
    });
    /* -- Fetch favicon -- */
    var fetchFavBtn = qs('#fetchFavicon');
    if (fetchFavBtn) {
        fetchFavBtn.addEventListener('click', function () {
            var urlInput = qs('#linkForm input[name="url"]');
            var iconInput = qs('#linkForm input[name="icon"]');
            if (!urlInput || !iconInput || !urlInput.value.trim()) {
                showToast("Renseignez d'abord l'URL du lien", 'error');
                return;
            }
            fetch('/api/favicon?url=' + encodeURIComponent(urlInput.value.trim()))
                .then(function (r) { return r.json(); })
                .then(function (d) {
                    if (d.error) { showToast(d.error, 'error'); return; }
                    iconInput.value = d.icon;
                })
                .catch(function (err) { showToast('Erreur : ' + err.message, 'error'); });
        });
    }
    /* -- Upload fond d'ecran -- */
    var bgUpload = qs('#bgUploadInput');
    if (bgUpload) {
        bgUpload.addEventListener('change', function () {
            var file = bgUpload.files[0];
            if (!file) return;
            var formData = new FormData();
            formData.append('file', file);
            fetch('/api/upload/background', { method: 'POST', body: formData })
                .then(function (r) { return r.json(); })
                .then(function (d) {
                    if (d.error) { showToast(d.error, 'error'); return; }
                    var urlInput = qs('#settingsForm input[name="background_url"]');
                    if (urlInput) urlInput.value = d.url;
                })
                .catch(function (err) { showToast('Erreur upload : ' + err.message, 'error'); });
            bgUpload.value = '';
        });
    }
    /* -- Export / Import config -- */
    var exportBtn = qs('#exportConfigBtn');
    if (exportBtn) {
        exportBtn.addEventListener('click', function (e) {
            e.preventDefault();
            fetch('/api/config/export')
                .then(function (r) { return r.json(); })
                .then(function (data) {
                    var blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
                    var a = document.createElement('a');
                    a.href = URL.createObjectURL(blob);
                    a.download = 'fabhome-config.json';
                    a.click();
                    URL.revokeObjectURL(a.href);
                })
                .catch(function (err) { showToast('Erreur export : ' + err.message, 'error'); });
        });
    }
    var importInput = qs('#importConfigInput');
    if (importInput) {
        importInput.addEventListener('change', function () {
            var file = importInput.files[0];
            if (!file) return;
            if (!confirm('Importer ce fichier va REMPLACER toutes les donnees actuelles. Continuer ?')) {
                importInput.value = '';
                return;
            }
            var reader = new FileReader();
            reader.onload = function (ev) {
                try {
                    var data = JSON.parse(ev.target.result);
                    api('POST', '/api/config/import', data)
                        .then(function () { location.href = '/'; })
                        .catch(function (err) { showToast('Erreur import : ' + err.message, 'error'); });
                } catch (ex) {
                    showToast('Fichier JSON invalide', 'error');
                }
            };
            reader.readAsText(file);
            importInput.value = '';
        });
    }
    /* -- Pages (CRUD) -- */
    var pageModal = null;
    var serviceModal = null;
    function initExtraModals() {
        var pm = qs('#pageModal');
        var sm = qs('#serviceModal');
        if (pm && typeof bootstrap !== 'undefined' && !pageModal) pageModal = new bootstrap.Modal(pm);
        if (sm && typeof bootstrap !== 'undefined' && !serviceModal) serviceModal = new bootstrap.Modal(sm);
    }
    function openPageModal(pageId) {
        initExtraModals();
        if (!pageModal) return;
        var form = qs('#pageForm');
        var title = qs('#pageModalTitle');
        if (pageId) {
            var pg = PAGE_DATA.pages.find(function (p) { return p.id === pageId; });
            title.textContent = 'Modifier la page';
            form.dataset.editId = pageId;
            form.elements.name.value = pg ? pg.name : '';
            form.elements.icon.value = pg ? pg.icon : 'bi-file-earmark';
        } else {
            title.textContent = 'Nouvelle page';
            delete form.dataset.editId;
            form.reset();
            form.elements.icon.value = 'bi-file-earmark';
        }
        pageModal.show();
    }
    var pageForm = qs('#pageForm');
    if (pageForm) {
        pageForm.addEventListener('submit', function (e) {
            e.preventDefault();
            var f = e.target;
            var body = { name: f.elements.name.value, icon: f.elements.icon.value };
            var eid = f.dataset.editId;
            var p = eid ? api('PUT', '/api/pages/' + eid, body)
                        : api('POST', '/api/pages', body);
            p.then(function () { location.href = editUrl(); })
             .catch(function (err) { showToast(err.message, 'error'); });
        });
    }
    /* -- Services (CRUD) -- */
    function openServiceModal(svcId) {
        initExtraModals();
        if (!serviceModal) return;
        var form = qs('#serviceForm');
        var title = qs('#serviceModalTitle');
        if (svcId) {
            var svc = PAGE_DATA.services.find(function (s) { return s.id === svcId; });
            title.textContent = 'Modifier le service';
            form.dataset.editId = svcId;
            form.elements.name.value = svc ? svc.name : '';
            form.elements.type.value = svc ? svc.type : 'generic';
            form.elements.url.value = svc ? svc.url : '';
            form.elements.api_key.value = svc ? svc.api_key : '';
        } else {
            title.textContent = 'Ajouter un service';
            delete form.dataset.editId;
            form.reset();
        }
        serviceModal.show();
    }
    var serviceForm = qs('#serviceForm');
    if (serviceForm) {
        serviceForm.addEventListener('submit', function (e) {
            e.preventDefault();
            var f = e.target;
            var body = {
                name: f.elements.name.value,
                type: f.elements.type.value,
                url: f.elements.url.value,
                api_key: f.elements.api_key.value
            };
            var eid = f.dataset.editId;
            var p = eid ? api('PUT', '/api/services/' + eid, body)
                        : api('POST', '/api/services', body);
            p.then(function () { location.href = editUrl(); })
             .catch(function (err) { showToast(err.message, 'error'); });
        });
    }
    /* -- Chargement des donnees service -- */
    function renderServiceData(el, stype, data) {
        var html = '';
        if (data.error) {
            html = '<span class="text-warning" style="font-size:0.78rem"><i class="bi bi-exclamation-triangle"></i> ' + escHtml(data.error) + '</span>';
            el.innerHTML = html;
            return;
        }
        if (stype === 'repetier') {
            html = '<div class="svc-app-block">';
            html += '<div class="svc-stat"><i class="bi bi-printer"></i> <strong>' + (data.total || 0) + '</strong> imprimante(s)';
            if (data.online !== undefined) html += ' — <span class="text-success">' + data.online + ' en ligne</span>';
            html += '</div>';
            if (data.printing) html += '<div class="svc-stat text-info"><i class="bi bi-play-circle"></i> <strong>' + data.printing + '</strong> en cours d\'impression</div>';
            if (data.printers && data.printers.length) {
                html += '<div class="svc-machines">';
                data.printers.forEach(function(p) {
                    var cls = p.active ? 'svc-ok' : (p.online ? 'svc-warn' : 'svc-err');
                    var tip = p.active ? (escHtml(p.job) + ' — ' + p.progress + '%') : (p.online ? 'En ligne / idle' : 'Hors ligne');
                    if (p.temp_ext !== null && p.temp_ext !== undefined) tip += ' | ' + p.temp_ext + '°C';
                    html += '<span class="svc-machine ' + cls + '" title="' + tip + '">' + escHtml(p.name) + (p.active ? ' <small>' + p.progress + '%</small>' : '') + '</span> ';
                });
                html += '</div>';
            }
            html += '</div>';
        } else if (stype === 'pihole') {
            html = '<div class="svc-app-block">';
            var pct = data.ads_percentage ? ' (' + data.ads_percentage + '%)' : '';
            var statusCls = data.status === 'enabled' ? 'text-success' : 'text-warning';
            html += '<div class="svc-stat ' + statusCls + '"><i class="bi bi-shield-check"></i> Pi-hole ' + (data.status || '—') + '</div>';
            html += '<div class="svc-stat"><i class="bi bi-question-circle"></i> <strong>' + (data.dns_queries_today || 0).toLocaleString() + '</strong> requêtes aujourd\'hui</div>';
            html += '<div class="svc-stat"><i class="bi bi-slash-circle"></i> <strong>' + (data.ads_blocked_today || 0).toLocaleString() + '</strong> bloquées' + pct + '</div>';
            html += '</div>';
        } else if (stype === 'adguard') {
            html = '<div class="svc-app-block">';
            var protCls = data.protection_enabled ? 'text-success' : 'text-warning';
            html += '<div class="svc-stat ' + protCls + '"><i class="bi bi-shield-check"></i> Protection ' + (data.protection_enabled ? 'active' : 'désactivée') + '</div>';
            html += '<div class="svc-stat"><i class="bi bi-question-circle"></i> <strong>' + (data.num_dns_queries || 0).toLocaleString() + '</strong> requêtes aujourd\'hui</div>';
            html += '<div class="svc-stat"><i class="bi bi-slash-circle"></i> <strong>' + (data.num_blocked_filtering || 0).toLocaleString() + '</strong> bloquées</div>';
            html += '</div>';
        } else if (stype === 'uptimekuma') {
            html = '<div class="svc-app-block">';
            if (data.total !== undefined) {
                var downCls = data.down > 0 ? 'text-danger' : 'text-success';
                html += '<div class="svc-stat"><i class="bi bi-activity"></i> <strong class="text-success">' + (data.up || 0) + '</strong> up';
                if (data.down) html += ', <strong class="text-danger">' + data.down + '</strong> down';
                html += ' / ' + (data.total || 0) + ' moniteurs</div>';
            } else {
                html += '<div class="svc-stat"><i class="bi bi-activity"></i> Connecté</div>';
            }
            html += '</div>';
        } else if (stype === 'docker') {
            html = '<div class="svc-app-block">';
            html += '<div class="svc-stat"><i class="bi bi-box"></i> <strong>' + (data.total || 0) + '</strong> containers';
            html += ' (<span class="text-success">' + (data.running || 0) + ' up</span>';
            if (data.stopped) html += ', <span class="text-warning">' + data.stopped + ' off</span>';
            html += ')</div>';
            if (data.containers && data.containers.length) {
                html += '<div class="svc-machines">';
                data.containers.forEach(function(c) {
                    var cls = c.state === 'running' ? 'svc-ok' : 'svc-err';
                    html += '<span class="svc-machine ' + cls + '" title="' + escHtml(c.status) + '">' + escHtml(c.name) + '</span> ';
                });
                html += '</div>';
            }
            html += '</div>';
        } else if (stype === 'portainer') {
            html = '<div class="svc-app-block">';
            html += '<div class="svc-stat"><i class="bi bi-hdd-stack"></i> <strong>' + (data.endpoints || 0) + '</strong> endpoints</div>';
            html += '<div class="svc-stat"><i class="bi bi-box"></i> <strong>' + (data.containers_running || 0) + '</strong> running / ' + (data.containers_total || 0) + ' total</div>';
            html += '</div>';
        } else if (stype === 'proxmox') {
            html = '<div class="svc-app-block">';
            html += '<div class="svc-stat"><i class="bi bi-server"></i> <strong>' + (data.nodes || 0) + '</strong> nœuds</div>';
            if (data.node_list && data.node_list.length) {
                html += '<div class="svc-machines">';
                data.node_list.forEach(function(n) {
                    var cls = n.status === 'online' ? 'svc-ok' : 'svc-err';
                    html += '<span class="svc-machine ' + cls + '" title="CPU: ' + n.cpu + '%">' + escHtml(n.name) + '</span> ';
                });
                html += '</div>';
            }
            html += '</div>';
        } else if (stype === 'plex') {
            html = '<div class="svc-app-block">';
            html += '<div class="svc-stat"><i class="bi bi-film"></i> <strong>' + (data.libraries || 0) + '</strong> bibliothèques</div>';
            html += '<div class="svc-stat"><i class="bi bi-play-circle"></i> <strong>' + (data.active_streams || 0) + '</strong> flux actifs</div>';
            if (data.library_list && data.library_list.length) {
                html += '<div class="svc-etats">';
                data.library_list.forEach(function(l) { html += '<span class="svc-badge">' + escHtml(l.title) + '</span> '; });
                html += '</div>';
            }
            html += '</div>';
        } else if (stype === 'radarr') {
            html = '<div class="svc-app-block">';
            html += '<div class="svc-stat"><i class="bi bi-camera-reels"></i> <strong>' + (data.total || 0) + '</strong> films</div>';
            html += '<div class="svc-stat"><i class="bi bi-eye"></i> ' + (data.monitored || 0) + ' surveillés, <strong>' + (data.has_file || 0) + '</strong> dispo</div>';
            if (data.missing) html += '<div class="svc-stat text-warning"><i class="bi bi-exclamation-circle"></i> ' + data.missing + ' manquants</div>';
            html += '</div>';
        } else if (stype === 'sonarr') {
            html = '<div class="svc-app-block">';
            html += '<div class="svc-stat"><i class="bi bi-tv"></i> <strong>' + (data.total || 0) + '</strong> séries</div>';
            html += '<div class="svc-stat"><i class="bi bi-collection-play"></i> ' + (data.episodes_have || 0) + ' / ' + (data.episodes_total || 0) + ' épisodes</div>';
            html += '</div>';
        } else if (stype === 'truenas') {
            html = '<div class="svc-app-block">';
            html += '<div class="svc-stat"><i class="bi bi-device-hdd"></i> <strong>' + (data.pools || 0) + '</strong> pools</div>';
            if (data.pool_list && data.pool_list.length) {
                html += '<div class="svc-machines">';
                data.pool_list.forEach(function(p) {
                    var cls = p.healthy ? 'svc-ok' : 'svc-err';
                    html += '<span class="svc-machine ' + cls + '" title="' + escHtml(p.status) + '">' + escHtml(p.name) + '</span> ';
                });
                html += '</div>';
            }
            if (data.alerts) html += '<div class="svc-stat text-warning"><i class="bi bi-bell"></i> ' + data.alerts + ' alertes</div>';
            html += '</div>';
        } else {
            var keys = Object.keys(data).slice(0, 3);
            keys.forEach(function (k) {
                html += '<span class="svc-kv"><strong>' + escHtml(k) + '</strong>: ' + escHtml(String(data[k]).substring(0, 50)) + '</span> ';
            });
        }
        el.innerHTML = html;
    }
    /* ══════════════════════════════════════
       DRAG & DROP — GROUPES (grille + palette)
       ══════════════════════════════════════ */
    var draggingGroupId = null;
    var draggingGridWidgetId = null;
    var draggingColSpan = 1;
    var draggingRowSpan = 1;
    var dragSource = null;
    var draggedLink = null;
    if (gridBoard) {
        gridBoard.addEventListener('dragstart', function (e) {
            if (e.target.closest('.link-wrap')) return;
            var card = e.target.closest('.group-card');
            var wcard = e.target.closest('.grid-widget-card');
            if (card && editMode) {
                draggingGroupId = parseInt(card.dataset.groupId);
                var g = findGroup(draggingGroupId);
                draggingColSpan = g ? (g.col_span || 1) : 1;
                draggingRowSpan = g ? (g.row_span || 1) : 1;
                dragSource = 'grid';
                card.classList.add('dragging');
                e.dataTransfer.effectAllowed = 'move';
                e.dataTransfer.setData('text/plain', 'group');
            } else if (wcard && editMode) {
                draggingGridWidgetId = parseInt(wcard.dataset.gridWidgetId);
                var gw = (PAGE_DATA.grid_widgets || []).find(function(w) { return w.id === draggingGridWidgetId; });
                draggingColSpan = gw ? (gw.col_span || 1) : 1;
                draggingRowSpan = gw ? (gw.row_span || 1) : 1;
                dragSource = 'grid';
                wcard.classList.add('dragging');
                e.dataTransfer.effectAllowed = 'move';
                e.dataTransfer.setData('text/plain', 'gridwidget');
            }
        });
        gridBoard.addEventListener('dragover', function (e) {
            if (!draggingGroupId && !draggingGridWidgetId) return;
            e.preventDefault();
            e.dataTransfer.dropEffect = 'move';
            var cell = getCellFromPoint(e.clientX, e.clientY);
            if (!cell || !highlight) return;
            var excludeId = draggingGroupId ? ('g_' + draggingGroupId) : ('w_' + draggingGridWidgetId);
            var ok = canPlace(cell.row, cell.col, draggingColSpan, draggingRowSpan, excludeId);
            highlight.style.gridColumn = (cell.col * gridVisualUnits + 1)
                + ' / span ' + (draggingColSpan * gridVisualUnits);
            highlight.style.gridRow = (cell.row + 1) + ' / span ' + draggingRowSpan;
            highlight.classList.add('visible');
            highlight.classList.toggle('invalid', !ok);
        });
        gridBoard.addEventListener('dragleave', function (e) {
            if (!e.relatedTarget || !gridBoard.contains(e.relatedTarget)) {
                if (highlight) highlight.classList.remove('visible');
            }
        });
        gridBoard.addEventListener('drop', function (e) {
            e.preventDefault();
            var cell = getCellFromPoint(e.clientX, e.clientY);
            if (!cell) return;
            if (draggingGroupId) {
                var excludeId = 'g_' + draggingGroupId;
                if (!canPlace(cell.row, cell.col, draggingColSpan, draggingRowSpan, excludeId)) return;
                api('POST', '/api/groups/' + draggingGroupId + '/move', {
                    grid_row: cell.row,
                    grid_col: cell.col
                }).then(function () {
                    location.href = editUrl();
                }).catch(function (err) { showToast(err.message, 'error'); });
            } else if (draggingGridWidgetId) {
                var excludeId2 = 'w_' + draggingGridWidgetId;
                if (!canPlace(cell.row, cell.col, draggingColSpan, draggingRowSpan, excludeId2)) return;
                api('POST', '/api/grid-widgets/' + draggingGridWidgetId + '/move', {
                    grid_row: cell.row,
                    grid_col: cell.col
                }).then(function () {
                    location.href = editUrl();
                }).catch(function (err) { showToast(err.message, 'error'); });
            }
        });
    }
    document.addEventListener('dragstart', function (e) {
        var wrap = e.target.closest('.link-wrap');
        if (wrap && editMode) {
            draggedLink = wrap;
            wrap.classList.add('dragging');
            e.dataTransfer.effectAllowed = 'move';
            e.dataTransfer.setData('text/plain', 'link');
            return;
        }
        var block = e.target.closest('.palette-block');
        if (block && editMode) {
            draggingGroupId = parseInt(block.dataset.groupId);
            var g = findGroup(draggingGroupId);
            draggingColSpan = g ? (g.col_span || 1) : 1;
            draggingRowSpan = g ? (g.row_span || 1) : 1;
            dragSource = 'palette';
            block.classList.add('dragging');
            e.dataTransfer.effectAllowed = 'move';
            e.dataTransfer.setData('text/plain', 'group');
        }
    });
    document.addEventListener('dragover', function (e) {
        if (!draggedLink) return;
        var linksList = e.target.closest('.group-links');
        if (!linksList) return;
        e.preventDefault();
        e.dataTransfer.dropEffect = 'move';
        var wraps = qsa('.link-wrap:not(.dragging)', linksList);
        wraps.forEach(function (w) { w.classList.remove('drag-over-link'); });
        var closest = null;
        wraps.forEach(function (w) {
            var rect = w.getBoundingClientRect();
            var mid = rect.top + rect.height / 2;
            if (e.clientY < mid && !closest) closest = w;
        });
        if (closest) {
            closest.classList.add('drag-over-link');
            linksList.insertBefore(draggedLink, closest);
        } else {
            linksList.appendChild(draggedLink);
        }
    });
    document.addEventListener('dragend', function () {
        if (draggingGroupId || draggingGridWidgetId) {
            qsa('.group-card.dragging, .palette-block.dragging, .grid-widget-card.dragging').forEach(function (el) {
                el.classList.remove('dragging');
            });
            if (highlight) highlight.classList.remove('visible');
            draggingGroupId = null;
            draggingGridWidgetId = null;
            dragSource = null;
        }
        if (draggedLink) {
            draggedLink.classList.remove('dragging');
            qsa('.link-wrap.drag-over-link').forEach(function (w) { w.classList.remove('drag-over-link'); });
            var linksList = draggedLink.closest('.group-links');
            if (linksList) {
                var groupId = parseInt(linksList.dataset.groupId);
                var order = qsa('.link-wrap', linksList).map(function (w) {
                    return parseInt(w.dataset.linkId);
                }).filter(function (id) { return !isNaN(id); });
                api('POST', '/api/links/reorder', { group_id: groupId, order: order })
                    .catch(function (err) { console.error('Erreur reorder liens:', err); });
            }
            draggedLink = null;
        }
    });
    /* ═════════════════════════════════════
       DISPOSITION BENTO (ordre et largeurs par défaut)
       ══════════════════════════════════════ */
    /**
     * Replanifie les cartes placées en disposition Bento : les groupes
     * existants gardent leur ordre visuel et reprennent 6/3/3 puis 6/6
     * (unités stockées 2/1/1 puis 2/2) ; les widgets autonomes suivent
     * par paires de 6/6. Les hauteurs (row_span) sont conservées.
     */
    function bentoResetPlan() {
        function byPosition(a, b) {
            return (a.grid_row - b.grid_row) || (a.grid_col - b.grid_col) || (a.id - b.id);
        }
        var groups = (PAGE_DATA.groups || [])
            .filter(function (g) { return g.grid_row >= 0; }).sort(byPosition);
        var widgets = (PAGE_DATA.grid_widgets || [])
            .filter(function (w) { return w.grid_row >= 0; }).sort(byPosition);
        var plan = [];
        var row = 0, col = 0, rowHeight = 1;

        function place(kind, item, colSpan, rowSpan) {
            if (col + colSpan > gridCols) {
                row += rowHeight;
                col = 0;
                rowHeight = 1;
            }
            plan.push({
                kind: kind,
                item: item,
                col_span: colSpan,
                row_span: rowSpan,
                grid_row: row,
                grid_col: col
            });
            col += colSpan;
            rowHeight = Math.max(rowHeight, rowSpan);
            if (col >= gridCols) {
                row += rowHeight;
                col = 0;
                rowHeight = 1;
            }
        }

        var groupWidths = [2, 1, 1];
        groups.forEach(function (g, index) {
            place('group', g, groupWidths[index] || 2, g.row_span || 1);
        });
        if (col !== 0) {
            row += rowHeight;
            col = 0;
            rowHeight = 1;
        }
        widgets.forEach(function (w) {
            place('widget', w, 2, w.row_span || 1);
        });
        return plan;
    }

    function bentoResetUrl(entry) {
        return (entry.kind === 'group' ? '/api/groups/' : '/api/grid-widgets/') + entry.item.id;
    }

    /**
     * Le PUT d'un groupe exige name et icon : on ne renvoie que ces deux
     * champs et la géométrie, pour ne pas écraser icône, couleur de fond ou
     * tailles de texte choisies par l'utilisateur.
     */
    function bentoResetBody(entry) {
        var body = {
            col_span: entry.col_span,
            row_span: entry.row_span,
            grid_row: entry.grid_row,
            grid_col: entry.grid_col
        };
        if (entry.kind === 'group') {
            body.name = entry.item.name;
            body.icon = entry.item.icon || 'bi-folder';
        }
        return body;
    }

    function resetBentoLayout() {
        var plan = bentoResetPlan();
        if (!plan.length) {
            showToast('Aucune carte placée à réinitialiser', 'error');
            return;
        }
        if (plan.some(function (entry) { return entry.grid_row + entry.row_span > gridRows; })) {
            showToast('Grille trop courte pour la disposition Bento : augmentez le nombre de lignes', 'error');
            return;
        }
        if (!confirm('Réinitialiser la disposition Bento (6/3/3 puis 6/6) ?')) return;
        /* On libère d'abord toutes les cartes pour éviter les collisions
           pendant la replanification, puis on les replace une à une. */
        var chain = Promise.resolve();
        plan.forEach(function (entry) {
            chain = chain.then(function () {
                return api('POST', bentoResetUrl(entry) + '/move', { grid_row: -1, grid_col: 0 });
            });
        });
        plan.forEach(function (entry) {
            chain = chain.then(function () {
                return api('PUT', bentoResetUrl(entry), bentoResetBody(entry));
            });
        });
        chain.then(function () {
            showToast('Disposition Bento réinitialisée', 'success');
            window.setTimeout(function () { location.href = editUrl(); }, 400);
        }).catch(function (err) {
            showToast('Réinitialisation impossible : ' + err.message, 'error');
        });
    }
    /* ══════════════════════════════════════
       DELEGATION D'EVENEMENTS (data-action)
       ══════════════════════════════════════ */
    document.addEventListener('click', function (e) {
        var btn = e.target.closest('[data-action]');
        if (!btn) return;
        var action = btn.dataset.action;
        var id = btn.dataset.id ? parseInt(btn.dataset.id) : null;
        switch (action) {
            case 'new-group':
                pendingPosition = null;
                openGroupModal(null);
                break;
            case 'reset-bento-layout':
                resetBentoLayout();
                break;
            case 'edit-group':
                openGroupModal(id);
                break;
            case 'delete-group':
                if (confirm('Supprimer le groupe \u00AB ' + (btn.dataset.name || '') + ' \u00BB et tous ses liens ?')) {
                    api('DELETE', '/api/groups/' + id)
                        .then(function () { location.href = editUrl(); })
                        .catch(function (err) { showToast(err.message, 'error'); });
                }
                break;
            case 'unplace-group':
                api('POST', '/api/groups/' + id + '/move', { grid_row: -1, grid_col: 0 })
                    .then(function () { location.href = editUrl(); })
                    .catch(function (err) { showToast(err.message, 'error'); });
                break;
            case 'new-link':
                openLinkModal(null, parseInt(btn.dataset.groupId));
                break;
            case 'edit-link':
                openLinkModal(id, null);
                break;
            case 'delete-link':
                if (confirm('Supprimer le lien \u00AB ' + (btn.dataset.name || '') + ' \u00BB ?')) {
                    api('DELETE', '/api/links/' + id)
                        .then(function () { location.href = editUrl(); })
                        .catch(function (err) { showToast(err.message, 'error'); });
                }
                break;
            case 'new-grid-widget':
                openGridWidgetModal(null);
                break;
            case 'edit-grid-widget':
                openGridWidgetModal(id);
                break;
            case 'delete-grid-widget':
                if (confirm('Supprimer ce widget ?')) {
                    api('DELETE', '/api/grid-widgets/' + id)
                        .then(function () { location.href = editUrl(); })
                        .catch(function (err) { showToast(err.message, 'error'); });
                }
                break;
            case 'open-settings':
                if (!settingsModal) initModals();
                if (settingsModal) settingsModal.show();
                break;
            case 'new-page':
                openPageModal(null);
                break;
            case 'edit-current-page':
                openPageModal(PAGE_DATA.currentPage);
                break;
            case 'delete-page':
                if (confirm('Supprimer cette page et tous ses groupes ?')) {
                    api('DELETE', '/api/pages/' + id)
                        .then(function () { location.href = editUrl(); })
                        .catch(function (err) { showToast(err.message, 'error'); });
                }
                break;
            case 'new-service':
                if (settingsModal) settingsModal.hide();
                setTimeout(function() { openServiceModal(null); }, 350);
                break;
            case 'edit-service':
                if (settingsModal) settingsModal.hide();
                setTimeout(function() { openServiceModal(id); }, 350);
                break;
            case 'delete-service':
                if (confirm('Supprimer ce service ?')) {
                    api('DELETE', '/api/services/' + id)
                        .then(function () { location.href = editUrl(); })
                        .catch(function (err) { showToast(err.message, 'error'); });
                }
                break;
        }
    });
    
    /* -- Actions spécifiques FabBoard -- */
    var testFabBoardBtn = qs('#testFabBoardBtn');
    if (testFabBoardBtn) {
        testFabBoardBtn.addEventListener('click', function() {
            var urlInput = qs('input[name="fabboard_url"]');
            var rawUrl = urlInput ? urlInput.value.trim() : '';
            var url = normalizeHttpUrl(rawUrl, 'http://localhost:5580');
            if (!url) {
                showToast('Veuillez saisir une URL FabBoard', 'error');
                return;
            }
            if (urlInput) urlInput.value = url;
            testFabBoardBtn.disabled = true;
            testFabBoardBtn.innerHTML = '<i class="bi bi-hourglass-split"></i> Test...';

            api('POST', '/api/suite/test-url', { url: url })
                .then(function(data) {
                    var safeUrl = data && data.browser_url ? data.browser_url : browserSafeUrl(url);
                    if (urlInput && safeUrl) {
                        urlInput.value = safeUrl;
                    }
                    showToast('FabBoard accessible', 'success');
                    testFabBoardBtn.innerHTML = '<i class="bi bi-check-circle-fill text-success"></i> OK';
                })
                .catch(function(err) {
                    showToast('FabBoard non accessible - ' + err.message, 'error');
                    testFabBoardBtn.innerHTML = '<i class="bi bi-x-circle text-danger"></i> Erreur';
                })
                .finally(function() {
                    setTimeout(function() {
                        testFabBoardBtn.disabled = false;
                        testFabBoardBtn.innerHTML = '<i class="bi bi-check-circle"></i> Tester';
                    }, 2000);
                });
        });
    }
    
    var addFabBoardShortcut = qs('#addFabBoardShortcut');
    if (addFabBoardShortcut) {
        addFabBoardShortcut.addEventListener('click', function() {
            var urlInput = qs('input[name="fabboard_url"]');
            var widgetSelect = qs('select[name="fabboard_default_widget"]');
            var baseUrl = normalizeHttpUrl(urlInput ? urlInput.value : '', 'http://localhost:5580');
            var browserUrl = browserSafeUrl(baseUrl);
            var widget = widgetSelect ? widgetSelect.value : 'missions';

            if (urlInput) {
                urlInput.value = browserUrl;
            }

            var targetPos = findFirstFreeSlot(2, 1);
            if (!targetPos) {
                showToast('Aucune place libre pour un bloc FabBoard (2x1)', 'error');
                return;
            }

            var body = {
                name: 'FabBoard TV',
                icon: 'bi-tv',
                col_span: 2,
                row_span: 1,
                page_id: PAGE_DATA.currentPage || 1,
                grid_row: targetPos.row,
                grid_col: targetPos.col
            };

            api('POST', '/api/groups', body)
                .then(function(response) {
                    var groupId = response.id;
                    var dashboardUrl = joinBaseUrl(browserUrl, '/?widget=' + encodeURIComponent(widget));
                    var settingsUrl = joinBaseUrl(browserUrl, '/parametres');

                    return Promise.all([
                        api('POST', '/api/links', {
                        group_id: groupId,
                        name: 'Dashboard TV',
                        url: dashboardUrl,
                        icon: 'bi-display',
                        description: 'Tableau de bord TV - ' + widget
                        }),
                        api('POST', '/api/links', {
                            group_id: groupId,
                            name: 'Paramètres FabBoard',
                            url: settingsUrl,
                            icon: 'bi-gear',
                            description: 'Accès direct aux paramètres FabBoard'
                        })
                    ]);
                })
                .then(function() {
                    showToast('Raccourci FabBoard ajouté', 'success');
                    if (settingsModal) settingsModal.hide();
                    setTimeout(function() { location.href = editUrl(); }, 500);
                })
                .catch(function(err) {
                    if (String(err.message || '').toLowerCase().indexOf('collision') !== -1) {
                        showToast('Impossible de placer le raccourci: zone occupée', 'error');
                        return;
                    }
                    if (String(err.message || '').toLowerCase().indexOf('hors limites') !== -1) {
                        showToast('Impossible de placer le raccourci: pas de place disponible', 'error');
                        return;
                    }
                    showToast('Erreur création raccourci: ' + err.message, 'error');
                });
        });
    }
    
    var openFabBoardFullscreen = qs('#openFabBoardFullscreen');
    if (openFabBoardFullscreen) {
        openFabBoardFullscreen.addEventListener('click', function() {
            var urlInput = qs('input[name="fabboard_url"]');
            var widgetSelect = qs('select[name="fabboard_default_widget"]');
            var url = browserSafeUrl(normalizeHttpUrl(urlInput ? urlInput.value : '', 'http://localhost:5580'));
            var widget = widgetSelect ? widgetSelect.value : 'missions';

            var fullUrl = joinBaseUrl(url, '/?widget=' + encodeURIComponent(widget) + '&fullscreen=1');
            window.open(fullUrl, '_blank', 'width=1920,height=1080,fullscreen=yes');
            showToast('FabBoard ouvert en plein écran 🖥️', 'info');
        });
    }
    /* ══════════════════════════════════════
       INITIALISATION
       ══════════════════════════════════════ */
    buildOccupiedMap();
    initModals();
    initExtraModals();
    updateClock();
    setInterval(updateClock, 1000);
    checkStatuses();
    setInterval(checkStatuses, 60000);
    loadWeather();
    setInterval(loadWeather, 1800000);
    loadHealth();
    setInterval(loadHealth, 30000);
    // ── Grid Widget live updates ──
    function loadGridWidgetCalendars() {
        qsa('.grid-widget-card[data-widget-type="calendar"]').forEach(function(card) {
            var eventsDiv = card.querySelector('.gw-calendar-events');
            if (!eventsDiv) return;
            api('GET', '/api/calendar/events')
                .then(function (data) {
                    if (!data.events || data.events.length === 0) {
                        eventsDiv.innerHTML = '<div class="calendar-empty">Aucun événement à venir</div>';
                        return;
                    }
                    eventsDiv.innerHTML = data.events.slice(0, 8).map(function (ev) {
                        var html = '<div class="calendar-event">';
                        html += '<div class="calendar-event-title">' + escHtml(ev.title || 'Sans titre') + '</div>';
                        if (ev.start) html += '<div class="calendar-event-time"><i class="bi bi-clock"></i> ' + escHtml(ev.start) + '</div>';
                        if (ev.location) html += '<div class="calendar-event-location"><i class="bi bi-geo-alt"></i> ' + escHtml(ev.location) + '</div>';
                        html += '</div>';
                        return html;
                    }).join('');
                })
                .catch(function () {
                    eventsDiv.innerHTML = '<div class="calendar-empty">Erreur de chargement</div>';
                });
        });
    }
    loadGridWidgetCalendars();
    setInterval(loadGridWidgetCalendars, 300000);
    // ── Grid Widget service live updates ──
    function loadGridWidgetServices() {
        qsa('.gw-service').forEach(function(el) {
            var sid = parseInt(el.dataset.serviceId);
            if (!sid) return;
            var statusEl = el.querySelector('.gw-service-status');
            var dataEl = el.querySelector('.gw-service-data');
            fetch('/api/services/' + sid + '/proxy')
                .then(function(r) { return r.json(); })
                .then(function(data) {
                    if (data.error) {
                        if (statusEl) statusEl.textContent = '\u26A0\uFE0F';
                        if (dataEl) dataEl.textContent = escHtml(data.error);
                        return;
                    }
                    if (statusEl) statusEl.textContent = '\u2705';
                    if (dataEl) {
                        var card = el.closest('.grid-widget-card');
                        var stype = '';
                        if (card) {
                            var gw = (PAGE_DATA.grid_widgets || []).find(function(w) { return w.id === parseInt(card.dataset.gridWidgetId); });
                            if (gw) {
                                var svc = (PAGE_DATA.services || []).find(function(s) { return s.id === sid; });
                                stype = svc ? svc.type : '';
                            }
                        }
                        renderServiceData(dataEl, stype, data);
                    }
                })
                .catch(function() {
                    if (statusEl) statusEl.textContent = '\u274C';
                });
        });
    }
    loadGridWidgetServices();
    // ── Grid Widget camera refresh ──
    function refreshGridWidgetCameras() {
        qsa('.gw-camera-img').forEach(function(img) {
            var base = img.dataset.baseSrc || img.getAttribute('src');
            if (!img.dataset.baseSrc) img.dataset.baseSrc = base.split('?')[0];
            img.src = img.dataset.baseSrc + '?t=' + Date.now();
        });
    }
    // ── Dynamic refresh interval ──
    var refreshMs = parseInt(PAGE_DATA.settings.refresh_interval || '30') * 1000;
    if (refreshMs > 0) {
        setInterval(loadGridWidgetServices, refreshMs);
        setInterval(refreshGridWidgetCameras, refreshMs);
    }
    /* ══════════════════════════════════════
       GESTION DES PROFILS
       ══════════════════════════════════════ */
    function initProfiles() {
        var profileSelector = qs('.header-profile');
        if (!profileSelector) return;
        var profileBtn = qs('.header-profile-btn', profileSelector);
        var profileDropdown = qs('.profile-dropdown', profileSelector);
        // Toggle dropdown
        profileBtn.addEventListener('click', function (e) {
            e.stopPropagation();
            profileDropdown.classList.toggle('hidden');
        });
        // Close dropdown when clicking outside
        document.addEventListener('click', function () {
            profileDropdown.classList.add('hidden');
        });
        // Profile switching
        qsa('.profile-item[data-profile-id]', profileDropdown).forEach(function (item) {
            item.addEventListener('click', function () {
                var profileId = this.getAttribute('data-profile-id');
                api('POST', '/api/profiles/switch', { profile_id: parseInt(profileId) })
                    .then(function () {
                        window.location.href = '/';
                    })
                    .catch(function (e) {
                        showToast('Erreur changement profil: ' + e.message, 'error');
                    });
            });
        });
        // Add profile button
        var addBtn = qs('.profile-add', profileDropdown);
        if (addBtn) {
            addBtn.addEventListener('click', function () {
                var name = prompt('Nom du profil:');
                if (!name) return;
                var icon = prompt('Icône (emoji):', '👤');
                if (!icon) return;
                api('POST', '/api/profiles', { name: name, icon: icon })
                    .then(function () {
                        window.location.reload();
                    })
                    .catch(function (e) {
                        showToast('Erreur création profil: ' + e.message, 'error');
                    });
            });
        }
        // Manage profiles button
        var manageBtn = qs('.profile-manage', profileDropdown);
        if (manageBtn) {
            manageBtn.addEventListener('click', function () {
                profileDropdown.classList.add('hidden');
                openProfileManager();
            });
        }
    }
    function openProfileManager() {
        var profiles = PAGE_DATA.profiles || [];
        var html = '<div style="max-height:60vh;overflow:auto">';
        profiles.forEach(function (p) {
            var isDefault = p.id === 1;
            html += '<div style="display:flex;align-items:center;gap:10px;padding:8px 0;border-bottom:1px solid rgba(255,255,255,0.1)">';
            html += '<span style="font-size:1.3rem">' + escHtml(p.icon) + '</span>';
            html += '<span style="flex:1;font-weight:600">' + escHtml(p.name) + '</span>';
            if (!isDefault) {
                html += '<button class="btn btn-sm btn-outline-light pm-rename" data-id="' + p.id + '" data-name="' + escHtml(p.name) + '" data-icon="' + escHtml(p.icon) + '"><i class="bi bi-pencil"></i></button>';
                html += '<button class="btn btn-sm btn-outline-danger pm-delete" data-id="' + p.id + '" data-name="' + escHtml(p.name) + '"><i class="bi bi-trash"></i></button>';
            } else {
                html += '<span class="badge bg-secondary">Principal</span>';
            }
            html += '</div>';
        });
        html += '</div>';
        var modalId = 'profileManagerModal';
        var existing = qs('#' + modalId);
        if (existing) existing.remove();
        var wrapper = document.createElement('div');
        wrapper.innerHTML = '<div class="modal fade" id="' + modalId + '" tabindex="-1">' +
            '<div class="modal-dialog"><div class="modal-content">' +
            '<div class="modal-header"><h5 class="modal-title">Gérer les profils</h5>' +
            '<button type="button" class="btn-close" data-bs-dismiss="modal"></button></div>' +
            '<div class="modal-body">' + html + '</div>' +
            '</div></div></div>';
        document.body.appendChild(wrapper.firstChild);
        var modalEl = qs('#' + modalId);
        var bsModal = new bootstrap.Modal(modalEl);
        qsa('.pm-rename', modalEl).forEach(function (btn) {
            btn.addEventListener('click', function () {
                var pid = parseInt(this.dataset.id);
                var newName = prompt('Nouveau nom:', this.dataset.name);
                if (!newName) return;
                var newIcon = prompt('Nouvelle icône (emoji):', this.dataset.icon);
                if (!newIcon) return;
                api('PUT', '/api/profiles/' + pid, { name: newName, icon: newIcon })
                    .then(function () { window.location.reload(); })
                    .catch(function (e) { showToast('Erreur: ' + e.message, 'error'); });
            });
        });
        qsa('.pm-delete', modalEl).forEach(function (btn) {
            btn.addEventListener('click', function () {
                var pid = parseInt(this.dataset.id);
                var pname = this.dataset.name;
                if (!confirm('Supprimer le profil "' + pname + '" et toutes ses données ?')) return;
                api('DELETE', '/api/profiles/' + pid)
                    .then(function () { window.location.reload(); })
                    .catch(function (e) { showToast('Erreur: ' + e.message, 'error'); });
            });
        });
        bsModal.show();
    }
    /* ══════════════════════════════════════
       FABLAB SUITE
       ══════════════════════════════════════ */

    // Add suite app from settings tab
    function suiteAddApp(urlInput) {
        const url = (urlInput.value || '').trim();
        if (!url) return;
        urlInput.disabled = true;
        api('POST', '/api/suite/apps', { url })
            .then(r => {
                if (r.error) { showToast(r.error, 'danger'); urlInput.disabled = false; return; }
                showToast(`${r.app.name} ajouté !`, 'success');
                setTimeout(() => location.reload(), 500);
            })
            .catch(() => { showToast('Erreur de connexion', 'danger'); urlInput.disabled = false; });
    }

    const suiteAddBtn = qs('#suiteAddBtn');
    if (suiteAddBtn) suiteAddBtn.onclick = () => suiteAddApp(qs('#suiteUrlInput'));

    const suiteAppAddBtn = qs('#suiteAppAdd');
    if (suiteAppAddBtn) suiteAppAddBtn.onclick = () => suiteAddApp(qs('#suiteAppUrl'));

    // Delete suite app
    document.addEventListener('click', e => {
        const del = e.target.closest('[data-action="delete-suite-app"]');
        if (del) {
            const id = del.dataset.id;
            if (!confirm('Retirer cette application de la suite ?')) return;
            api('DELETE', `/api/suite/apps/${id}`).then(() => location.reload());
        }
    });

    // Refresh all
    const suiteRefreshBtn = qs('#suiteRefreshBtn');
    if (suiteRefreshBtn) suiteRefreshBtn.onclick = () => {
        suiteRefreshBtn.disabled = true;
        suiteRefreshBtn.innerHTML = '<i class="bi bi-hourglass-split"></i> Rafraîchissement...';
        api('POST', '/api/suite/apps/refresh').then(() => {
            return api('GET', '/api/suite/apps');
        }).then(apps => {
            apps.forEach(a => {
                const row = qs(`[data-suite-id="${a.id}"]`);
                if (row) {
                    const dot = row.querySelector('.suite-app-status');
                    if (dot) dot.className = 'suite-app-status suite-status-' + a.status;
                }
            });
            showToast('Applications rafraîchies', 'success');
            suiteRefreshBtn.disabled = false;
            suiteRefreshBtn.innerHTML = '<i class="bi bi-arrow-clockwise"></i> Rafraîchir toutes les apps';
        }).catch(() => {
            showToast('Erreur lors du rafraîchissement', 'danger');
            suiteRefreshBtn.disabled = false;
            suiteRefreshBtn.innerHTML = '<i class="bi bi-arrow-clockwise"></i> Rafraîchir toutes les apps';
        });
    };

    // Suite widget: load dashboard data
    function loadSuiteDashboard() {
        qsa('.gw-fabsuite').forEach(el => {
            api('GET', '/api/suite/dashboard').then(apps => {
                const container = el.querySelector('.gw-fabsuite-apps');
                const widgetArea = el.querySelector('.gw-fabsuite-widgets');
                if (!apps.length) return;

                // Update status dots
                apps.forEach(a => {
                    const card = container.querySelector(`[data-suite-app-id="${a.id}"]`);
                    if (card) {
                        const dot = card.querySelector('.suite-app-status');
                        if (dot) {
                            dot.className = 'suite-app-status suite-status-' + a.status;
                            dot.title = a.status;
                        }
                    }
                });

                // Render widget badges
                if (widgetArea) {
                    let html = '';
                    apps.forEach(a => {
                        a.widgets.forEach(w => {
                            if (w.error) return;
                            const meta = w._meta || {};
                            if (meta.type === 'counter' && w.value !== undefined) {
                                html += `<span class="suite-widget-badge" style="border-left:3px solid ${a.color}">
                                    ${escHtml(meta.label)} <span class="suite-wb-value">${w.value}</span>
                                </span>`;
                            } else if (meta.type === 'text') {
                                const textValue = String(w.content || w.text || '').trim();
                                if (!textValue) return;
                                html += `<span class="suite-widget-badge suite-widget-badge-text" style="border-left:3px solid ${a.color}">
                                    ${escHtml(meta.label || a.name)} <span class="suite-wb-text">${escHtml(textValue)}</span>
                                </span>`;
                            }
                        });
                    });
                    widgetArea.innerHTML = html;
                }
                /* Après mise à jour du DOM, recalculer combien d'items sont visibles */
                requestAnimationFrame(clampAllListWidgets);
            }).catch(() => {});
        });
    }

    // Suite widget refresh button
    document.addEventListener('click', e => {
        const btn = e.target.closest('.gw-suite-refresh');
        if (btn) {
            btn.classList.add('spin');
            api('POST', '/api/suite/apps/refresh').then(() => {
                loadSuiteDashboard();
                setTimeout(() => btn.classList.remove('spin'), 1000);
            });
        }
    });

    // Load suite dashboard on init + interval
    if (qsa('.gw-fabsuite').length) {
        loadSuiteDashboard();
        setInterval(loadSuiteDashboard, 120000); // 2 min
    }

    // ── Launchpad status refresh (P0.5) ──
    /* Statuts et mises a jour sont deux blocs voisins : ces declarations
       restent au niveau de l'IIFE pour etre visibles des deux (en mode
       strict, une declaration dans un bloc n'existe pas dans le suivant). */
    var launchpadStatusMap = {
        running: { label: 'En ligne', tone: 'success' },
        degraded: { label: 'Attention', tone: 'warning' },
        maintenance: { label: 'Maintenance', tone: 'info' },
        unreachable: { label: 'Hors ligne', tone: 'offline' }
    };
    var launchpadUpdatedAt = '';
    var launchpadUpdated = qs('[data-launchpad-updated]');

    function setLaunchpadUpdated(text, stale) {
        if (!launchpadUpdated) return;
        launchpadUpdated.textContent = text;
        launchpadUpdated.classList.toggle('is-stale', !!stale);
    }

    function applyLaunchpadApps(apps) {
        (apps || []).forEach(function (app) {
            var tile = qs('.launchpad-app[data-suite-app-id="' + app.id + '"]');
            if (!tile) return;
            var meta = launchpadStatusMap[String(app.status || '').toLowerCase()]
                || { label: 'Inconnu', tone: 'neutral' };
            tile.className = 'launchpad-app launchpad-status-' + meta.tone;
            var label = qs('.launchpad-app-status-label', tile);
            if (label) label.textContent = meta.label;
            var version = qs('[data-launchpad-version]', tile);
            if (version) version.textContent = app.version ? 'v' + app.version : '—';
        });
        var summary = qs('.launchpad-summary');
        if (summary) {
            var enabled = (apps || []).filter(function (app) { return app.enabled; });
            var online = enabled.filter(function (app) {
                return app.status === 'running';
            }).length;
            summary.textContent = online + '/' + enabled.length + ' en ligne';
        }
        launchpadUpdatedAt = new Date().toLocaleTimeString('fr-FR', {
            hour: '2-digit',
            minute: '2-digit'
        });
        setLaunchpadUpdated('Mis à jour à ' + launchpadUpdatedAt, false);
    }

    if (qs('.launchpad')) {
        var launchpadRefreshing = false;
        var launchpadStatusGeneration = 0;
        var launchpadRefreshButton = qs('[data-launchpad-refresh]');

        function setLaunchpadRefreshing(refreshing) {
            if (!launchpadRefreshButton) return;
            launchpadRefreshButton.disabled = refreshing;
            launchpadRefreshButton.classList.toggle('is-spinning', refreshing);
        }

        function refreshLaunchpadStatuses() {
            if (launchpadRefreshing) return;
            launchpadRefreshing = true;
            launchpadStatusGeneration += 1;
            setLaunchpadRefreshing(true);
            api('GET', '/api/suite/apps').then(function (apps) {
                applyLaunchpadApps(apps);
            }).catch(function () {
                // Conserver le dernier statut connu si le réseau échoue.
                setLaunchpadUpdated(
                    launchpadUpdatedAt
                        ? 'Statuts indisponibles · dernière mise à jour à ' + launchpadUpdatedAt
                        : 'Statuts indisponibles',
                    true
                );
            }).then(function () {
                launchpadRefreshing = false;
                setLaunchpadRefreshing(false);
            });
        }

        if (launchpadRefreshButton) {
            launchpadRefreshButton.addEventListener('click', refreshLaunchpadStatuses);
        }
        setInterval(refreshLaunchpadStatuses, 120000);
        document.addEventListener('visibilitychange', function () {
            if (document.visibilityState === 'visible') {
                refreshLaunchpadStatuses();
            }
        });
    }

    // ── Launchpad : versions disponibles sur GitHub ──
    var launchpadUpdateBar = qs('[data-launchpad-update-bar]');
    if (launchpadUpdateBar) {
        var launchpadUpdateState = qs('[data-launchpad-update-state]');
        var launchpadUpdateDetail = qs('[data-launchpad-update-detail]');
        var launchpadUpdateButton = qs('[data-launchpad-check-updates]');
        var launchpadCopyButton = qs('[data-launchpad-copy-command]');
        var launchpadCopyTimer = null;
        var launchpadReleasePanel = qs('[data-launchpad-release-notes]');
        var launchpadReleaseList = qs('[data-launchpad-release-list]');
        var launchpadReleaseTemplate = qs('[data-launchpad-release-template]');

        function setLaunchpadCopyFeedback(copied) {
            var label = qs('[data-launchpad-copy-label]', launchpadCopyButton);
            label.textContent = copied ? 'Commande copiée' : 'Copie impossible';
            launchpadCopyButton.classList.toggle('is-copied', copied);
            clearTimeout(launchpadCopyTimer);
            launchpadCopyTimer = setTimeout(function () {
                label.textContent = 'Copier pour CMD';
                launchpadCopyButton.classList.remove('is-copied');
            }, 2000);
        }

        function copyLaunchpadCommand() {
            var command = launchpadCopyButton.dataset.copyCommand;
            if (!command) return;

            function legacyCopy() {
                var area = document.createElement('textarea');
                area.value = command;
                area.setAttribute('readonly', '');
                area.style.position = 'fixed';
                area.style.opacity = '0';
                document.body.appendChild(area);
                area.select();
                var copied = false;
                try {
                    copied = document.execCommand('copy');
                } catch (err) {
                    copied = false;
                }
                document.body.removeChild(area);
                setLaunchpadCopyFeedback(copied);
            }

            if (navigator.clipboard && navigator.clipboard.writeText && window.isSecureContext) {
                navigator.clipboard.writeText(command).then(function () {
                    setLaunchpadCopyFeedback(true);
                }).catch(legacyCopy);
            } else {
                legacyCopy();
            }
        }

        function initLaunchpadFavicons() {
            qsa('[data-launchpad-favicon]').forEach(function (img) {
                var icon = img.parentNode;
                function showFavicon() {
                    icon.classList.add('has-favicon');
                }
                function removeFavicon() {
                    img.remove();
                }
                if (img.complete) {
                    if (img.naturalWidth) showFavicon();
                    else removeFavicon();
                } else {
                    img.addEventListener('load', showFavicon);
                    img.addEventListener('error', removeFavicon);
                }
            });
        }

        function setLaunchpadUpdateState(status, label, detail) {
            launchpadUpdateBar.className = 'launchpad-update-bar is-' + status;
            launchpadUpdateState.textContent = label;
            launchpadUpdateDetail.textContent = detail;
        }

        function setLaunchpadBadge(badge, status, label, title) {
            badge.className = 'launchpad-app-update is-' + status;
            badge.textContent = label;
            badge.hidden = false;
            badge.title = title;
        }

        function renderLaunchpadUpdateBadges(apps) {
            (apps || []).forEach(function (item) {
                var tile = qs('.launchpad-app[data-suite-app-id="' + item.id + '"]');
                if (!tile) return;
                setLaunchpadBadge(
                    qs('[data-launchpad-update-badge]', tile),
                    item.status,
                    item.label,
                    item.installed && item.latest
                        ? 'Installé : v' + item.installed + ' · Dernière : v' + item.latest
                        : 'Version inconnue'
                );
            });
        }

        function renderLaunchpadReleaseNotes(apps) {
            if (!launchpadReleasePanel || !launchpadReleaseList || !launchpadReleaseTemplate) return;
            launchpadReleaseList.replaceChildren();
            var updates = (apps || []).filter(function (item) {
                return item.status === 'update_available' && item.latest;
            });
            if (!updates.length) {
                launchpadReleasePanel.hidden = true;
                return;
            }
            updates.forEach(function (item) {
                var node = launchpadReleaseTemplate.content.cloneNode(true);
                qs('[data-launchpad-release-app]', node).textContent = item.name || item.app_id;
                qs('[data-launchpad-release-version]', node).textContent = 'v' + item.latest;
                var excerpt = qs('[data-launchpad-release-excerpt]', node);
                if (item.release_excerpt) excerpt.textContent = item.release_excerpt;
                var link = qs('[data-launchpad-release-link]', node);
                if (item.release_url) {
                    link.href = item.release_url;
                } else {
                    link.hidden = true;
                }
                launchpadReleaseList.appendChild(node);
            });
            launchpadReleasePanel.hidden = false;
        }

        function markLaunchpadBadgesUnknown() {
            qsa('[data-launchpad-update-badge]').forEach(function (badge) {
                setLaunchpadBadge(badge, 'unknown', 'Inconnu', 'Vérification GitHub indisponible');
            });
        }

        var launchpadUpdatesPending = false;
        var launchpadActiveCheck = null;

        function setLaunchpadUpdateBusy(busy) {
            launchpadUpdateButton.disabled = busy;
            launchpadUpdateButton.classList.toggle('is-spinning', busy);
        }

        function refreshLaunchpadUpdates(refresh) {
            if (launchpadUpdatesPending) return Promise.resolve();
            launchpadUpdatesPending = true;
            var statusGeneration = launchpadStatusGeneration;
            var check = {};
            launchpadActiveCheck = check;

            function isCurrentCheck() {
                return launchpadActiveCheck === check;
            }

            function releaseCheck() {
                if (!isCurrentCheck()) return;
                launchpadActiveCheck = null;
                launchpadUpdatesPending = false;
                setLaunchpadUpdateBusy(false);
            }

            function showCheckFailure(detail) {
                if (!isCurrentCheck()) return;
                setLaunchpadUpdateBusy(false);
                try {
                    setLaunchpadUpdateState(
                        'unknown', 'Vérification impossible', detail);
                    markLaunchpadBadgesUnknown();
                    renderLaunchpadReleaseNotes([]);
                } catch (error) {
                    console.error('Erreur de rendu des mises à jour:', error);
                    launchpadUpdateState.textContent = 'Vérification impossible';
                    launchpadUpdateDetail.textContent = detail;
                }
            }

            /* Une app lente ne doit pas laisser la vérification sans fin. */
            var watchdog = setTimeout(function () {
                showCheckFailure(
                    'Délai dépassé : GitHub ou une app ne répond pas.');
                releaseCheck();
            }, 15000);

            /* Seule une vérification demandée occupe le bouton : la lecture
               automatique au chargement le laisse cliquable. */
            setLaunchpadUpdateBusy(refresh);
            launchpadUpdateState.textContent = 'Vérification des mises à jour…';
            launchpadUpdateDetail.textContent = refresh
                ? 'Synchronisation des versions installées'
                : 'Comparaison avec GitHub';
            var url = '/api/suite/updates' + (refresh ? '?refresh=1' : '');

            /* 6 s : marge au-dessus du timeout serveur de 5 s pour laisser
               un manifeste lent finir avant de lire les versions. */
            var syncTimer = null;
            var synced = refresh
                ? Promise.resolve().then(function () {
                    return api('POST', '/api/suite/apps/refresh');
                }).catch(function () {
                    // La vérification GitHub reste utile si un manifeste ne répond pas.
                    return null;
                })
                : Promise.resolve(null);
            var syncReady = refresh
                ? Promise.race([synced, new Promise(function (resolve) {
                    syncTimer = setTimeout(resolve, 6000);
                })])
                : synced;

            return Promise.allSettled([
                syncReady.then(function () { return api('GET', url); }),
                syncReady.then(function () { return api('GET', '/api/suite/apps'); })
            ]).then(function (results) {
                if (!isCurrentCheck()) return;
                var updatesResult = results[0];
                var appsResult = results[1];
                // Un rafraîchissement de statuts lancé entre-temps est prioritaire.
                if (statusGeneration === launchpadStatusGeneration) {
                    if (appsResult.status === 'fulfilled') {
                        applyLaunchpadApps(appsResult.value);
                    } else {
                        // Conserver les derniers statuts et signaler l'échec réseau.
                        setLaunchpadUpdated(
                            launchpadUpdatedAt
                                ? 'Statuts indisponibles · dernière mise à jour à ' + launchpadUpdatedAt
                                : 'Statuts indisponibles',
                            true
                        );
                    }
                }
                if (updatesResult.status === 'fulfilled') {
                    var data = updatesResult.value;
                    var detail = data.error;
                    var checkedAt = data.checked_at ? new Date(data.checked_at) : null;
                    if (!detail && checkedAt && !isNaN(checkedAt.getTime())) {
                        detail = 'Dernière vérification à ' + checkedAt.toLocaleTimeString('fr-FR', {
                            hour: '2-digit',
                            minute: '2-digit'
                        });
                    }
                    setLaunchpadUpdateState(data.status, data.label, detail || 'Comparaison avec GitHub');
                    renderLaunchpadUpdateBadges(data.apps);
                    renderLaunchpadReleaseNotes(data.apps);
                } else {
                    showCheckFailure('GitHub est momentanément inaccessible.');
                }
            }).catch(function (err) {
                console.error('Erreur de rendu des mises à jour:', err);
                showCheckFailure('Erreur pendant la vérification.');
            }).then(function () {
                clearTimeout(syncTimer);
                clearTimeout(watchdog);
                releaseCheck();
            });
        }

        launchpadUpdateButton.addEventListener('click', function () {
            refreshLaunchpadUpdates(true);
        });
        launchpadCopyButton.addEventListener('click', copyLaunchpadCommand);
        initLaunchpadFavicons();
        refreshLaunchpadUpdates(false);
    }

    initSuiteNotificationPanel();

    /* ══════════════════════════════════════
       INITIALISATION
       ══════════════════════════════════════ */
    initProfiles();
    if (PAGE_DATA.editOnLoad) {
        setEditMode(true);
    } else {
        try {
            if (sessionStorage.getItem('fh_edit') === '1') setEditMode(true);
        } catch (e) {}
    }
})();
