// ============================================================
//  PRETGO — JavaScript
// ============================================================

// ============================================================
//  UTILITAIRE : Échappement HTML (anti-XSS)
// ============================================================
function escapeHtml(str) {
    if (str == null) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
}

// ============================================================
//  AUTOCOMPLÉTION POUR LA RECHERCHE DE PERSONNES
// ============================================================

function normaliseEmprunteur(valeur) {
    return (valeur || '')
        .toString()
        .normalize('NFD')
        .replace(/[\u0300-\u036f]/g, '')
        .toLowerCase()
        .replace(/\s+/g, ' ')
        .trim();
}

function formatEmprunteurDetails(emprunteur) {
    const details = [];
    if (emprunteur.classe) details.push(emprunteur.classe);
    const type = emprunteur.type_libelle || emprunteur.categorie_libelle || '';
    if (type) details.push(type);
    return details.join(' · ');
}

function formatEmprunteurDisplay(emprunteur) {
    const details = formatEmprunteurDetails(emprunteur);
    return `${emprunteur.nom || ''}${details ? ' — ' + details : ''}`;
}

function initAutocomplete() {
    const searchInput = document.getElementById('personne-search');
    const searchBox = searchInput ? searchInput.closest('.search-box') : null;
    const resultsDiv = document.getElementById('autocomplete-results');
    const personneIdInput = document.getElementById('personne_id');
    const ficheIdInput = document.getElementById('emprunteur_fiche_id');
    const libreInput = document.getElementById('emprunteur_libre');
    const selectedDiv = document.getElementById('personne-selected');

    if (!searchInput) return;

    let timeout = null;
    let rechercheSeq = 0;

    function preparerEmprunteur(emprunteur) {
        return Object.assign({}, emprunteur, {
            display: formatEmprunteurDisplay(emprunteur),
        });
    }

    function renderSelection(emprunteur) {
        const details = formatEmprunteurDetails(emprunteur);
        selectedDiv.innerHTML =
            '<div class="alert alert-info d-flex justify-content-between align-items-center mb-0">'
            + '<div><strong>' + escapeHtml(emprunteur.nom) + '</strong>'
            + (details ? ' <span class="ms-2">' + escapeHtml(details) + '</span>' : '')
            + '</div>'
            + '<button type="button" class="btn btn-sm btn-outline-secondary" onclick="resetPersonne()">'
            + '<i class="bi bi-x-lg"></i> Changer</button>'
            + '</div><div id="prets-actifs-zone"></div>';
        selectedDiv.style.display = 'block';
    }

    function choisirEmprunteur(emprunteur) {
        personneIdInput.value = emprunteur.personne_id ? String(emprunteur.personne_id) : '';
        if (ficheIdInput) ficheIdInput.value = emprunteur.fiche_id || '';
        if (libreInput) libreInput.value = '';
        searchInput.value = emprunteur.nom || emprunteur.display || '';
        if (searchBox) {
            searchBox.style.display = 'none';
        } else {
            searchInput.style.display = 'none';
        }
        renderSelection(emprunteur);
        resultsDiv.style.display = 'none';
        majAlerteListeRouge(!!emprunteur.liste_rouge);

        if (!emprunteur.personne_id) return;
        fetch('/api/personnes/' + emprunteur.personne_id + '/prets-actifs')
            .then(r => r.ok ? r.json() : [])
            .then(prets => {
                const zone = document.getElementById('prets-actifs-zone');
                if (!zone || !prets.length) return;
                let html = '<div class="alert alert-warning mt-2 mb-0 py-2">'
                    + '<i class="bi bi-exclamation-triangle-fill me-2"></i>'
                    + '<strong>' + prets.length + ' emprunt(s) en cours pour cette personne :</strong>'
                    + '<ul class="mb-0 mt-1 ps-3">';
                prets.forEach(p => {
                    const dateStr = p.date_emprunt ? new Date(p.date_emprunt).toLocaleDateString('fr-FR') : '';
                    const retourStr = p.date_retour_prevue
                        ? ' — retour prévu : ' + new Date(p.date_retour_prevue).toLocaleDateString('fr-FR') : '';
                    html += '<li class="small">' + escapeHtml(p.descriptif_objets) + (dateStr ? ' <span class="text-muted">(' + dateStr + retourStr + ')</span>' : '') + '</li>';
                });
                html += '</ul></div>';
                zone.innerHTML = html;
            })
            .catch(() => {});
    }

    if (personneIdInput && (personneIdInput.value || (ficheIdInput && ficheIdInput.value)) && selectedDiv && !selectedDiv.innerHTML.trim()) {
        renderSelection({
            nom: searchInput.value || 'Personne sélectionnée',
            fiche_id: ficheIdInput ? ficheIdInput.value : '',
            personne_id: personneIdInput.value,
        });
    }

    searchInput.addEventListener('input', function () {
        const rawQuery = this.value || '';
        const query = rawQuery.replace(/\s+/g, ' ').trim();
        clearTimeout(timeout);
        rechercheSeq += 1;
        resultsDiv.innerHTML = '';
        if (query.length < 1) {
            resultsDiv.style.display = 'none';
            return;
        }

        const seq = rechercheSeq;
        timeout = setTimeout(() => {
            if (seq !== rechercheSeq) return;
            resultsDiv.innerHTML =
                '<div class="autocomplete-item" aria-live="polite"><em>Recherche…</em></div>';
            resultsDiv.style.display = 'block';
            fetch('/api/annuaire/emprunteurs?q=' + encodeURIComponent(query))
                .then(response => {
                    if (!response.ok) throw new Error('recherche ' + response.status);
                    return response.json();
                })
                .then(data => {
                    if (seq !== rechercheSeq) return;
                    resultsDiv.innerHTML = '';
                    data = (data || []).map(preparerEmprunteur)
                        .filter(emprunteur => emprunteur.nom);

                    if (data.length === 0) {
                        const ajoutUrl = window.ANNUAIRE_AJOUTER_URL || '';
                        resultsDiv.innerHTML =
                            '<div class="autocomplete-item"><em>Aucun résultat dans l\'Annuaire'
                            + (ajoutUrl
                                ? ' — <a href="' + escapeHtml(ajoutUrl) + '">Ajouter une fiche dans l\'Annuaire</a>'
                                : '.')
                            + '</em></div>';
                        resultsDiv.style.display = 'block';
                        return;
                    }

                    data.forEach(emprunteur => {
                        const item = document.createElement('div');
                        item.className = 'autocomplete-item';
                        const details = formatEmprunteurDetails(emprunteur);
                        item.innerHTML =
                            '<div class="name">' + escapeHtml(emprunteur.nom) + '</div>'
                            + '<div class="details">' + escapeHtml(details) + '</div>';
                        item.addEventListener('click', () => choisirEmprunteur(emprunteur));
                        resultsDiv.appendChild(item);
                    });
                    resultsDiv.style.display = 'block';
                })
                .catch(err => {
                    if (seq !== rechercheSeq) return;
                    console.error('Erreur recherche emprunteur:', err);
                    resultsDiv.innerHTML =
                        '<div class="autocomplete-item text-danger"><em>'
                        + 'Recherche impossible (réseau ou serveur indisponible).'
                        + '</em></div>';
                    resultsDiv.style.display = 'block';
                });
        }, 200);
    });

    document.addEventListener('click', function (e) {
        if (!searchInput.contains(e.target) && !resultsDiv.contains(e.target)) {
            resultsDiv.style.display = 'none';
        }
    });
}

function majAlerteListeRouge(estSignalee) {
    const alerte = document.getElementById('liste-rouge-alerte');
    const champ = document.getElementById('admin_password');
    if (!alerte) return;

    alerte.style.display = estSignalee ? 'block' : 'none';
    if (!champ) return;
    champ.disabled = !estSignalee;
    champ.required = !!estSignalee;
    if (!estSignalee) champ.value = '';
}

function resetPersonne() {
    const searchInput = document.getElementById('personne-search');
    const searchBox = searchInput ? searchInput.closest('.search-box') : null;
    const personneIdInput = document.getElementById('personne_id');
    const selectedDiv = document.getElementById('personne-selected');

    majAlerteListeRouge(false);
    personneIdInput.value = '';
    const ficheIdInput = document.getElementById('emprunteur_fiche_id');
    const libreInput = document.getElementById('emprunteur_libre');
    if (ficheIdInput) ficheIdInput.value = '';
    if (libreInput) libreInput.value = '';
    searchInput.value = '';
    if (searchBox) {
        searchBox.style.display = 'block';
    } else {
        searchInput.style.display = 'block';
    }
    selectedDiv.style.display = 'none';
    searchInput.focus();
}


// ============================================================
//  HORLOGE EN TEMPS RÉEL
// ============================================================

function updateClock() {
    const clockEl = document.getElementById('current-datetime');
    if (!clockEl) return;

    const now = new Date();
    const options = {
        weekday: 'long',
        year: 'numeric',
        month: 'long',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit'
    };
    clockEl.textContent = now.toLocaleDateString('fr-FR', options);
}


// ============================================================
//  INITIALISATION AU CHARGEMENT DE LA PAGE
// ============================================================

document.addEventListener('DOMContentLoaded', function () {
    // Autocomplétion
    initAutocomplete();

    // Horloge
    updateClock();
    setInterval(updateClock, 1000);

    // Mettre en surbrillance le lien de navigation actif
    const currentPath = window.location.pathname;
    document.querySelectorAll('.pg-onglet').forEach(link => {
        const href = link.getAttribute('href');
        if (href === currentPath || (currentPath.startsWith(href) && href !== '/')) {
            link.classList.add('active');
        } else if (href === '/' && currentPath === '/') {
            link.classList.add('active');
        }
    });

    // Auto-fermer les alertes après 5 secondes
    document.querySelectorAll('.alert-dismissible').forEach(alert => {
        setTimeout(() => {
            const bsAlert = bootstrap.Alert.getOrCreateInstance(alert);
            if (bsAlert) bsAlert.close();
        }, 5000);
    });

    // ============================================================
    //  TRI DES COLONNES DE TABLEAUX (.table-sortable)
    // ============================================================
    document.querySelectorAll('table.table-sortable').forEach(function(table) {
        var headers = table.querySelectorAll('thead th[data-sort]');
        headers.forEach(function(th, colIndex) {
            th.style.cursor = 'pointer';
            th.style.userSelect = 'none';
            // Ajouter l'icône de tri
            var icon = document.createElement('i');
            icon.className = 'bi bi-arrow-down-up ms-1 text-muted';
            icon.style.fontSize = '0.75em';
            th.appendChild(icon);

            th.addEventListener('click', function() {
                var tbody = table.querySelector('tbody');
                if (!tbody) return;
                var rows = Array.from(tbody.querySelectorAll('tr'));
                var sortType = th.getAttribute('data-sort'); // 'text', 'num', 'date'
                var asc = th.getAttribute('data-sort-dir') !== 'asc';
                th.setAttribute('data-sort-dir', asc ? 'asc' : 'desc');

                // Reset toutes les icônes
                headers.forEach(function(h) {
                    var ic = h.querySelector('i.bi');
                    if (ic) ic.className = 'bi bi-arrow-down-up ms-1 text-muted';
                });
                icon.className = asc ? 'bi bi-arrow-up ms-1' : 'bi bi-arrow-down ms-1';

                var idx = Array.from(th.parentNode.children).indexOf(th);
                rows.sort(function(a, b) {
                    var aText = (a.children[idx] ? a.children[idx].textContent.trim() : '');
                    var bText = (b.children[idx] ? b.children[idx].textContent.trim() : '');
                    if (sortType === 'num') {
                        var aNum = parseFloat(aText.replace(/[^\d.,-]/g, '').replace(',', '.')) || 0;
                        var bNum = parseFloat(bText.replace(/[^\d.,-]/g, '').replace(',', '.')) || 0;
                        return asc ? aNum - bNum : bNum - aNum;
                    } else if (sortType === 'date') {
                        // Format DD/MM/YYYY ou YYYY-MM-DD
                        var aParts = aText.match(/(\d{2})\/(\d{2})\/(\d{4})/);
                        var bParts = bText.match(/(\d{2})\/(\d{2})\/(\d{4})/);
                        var aDate = aParts ? new Date(aParts[3], aParts[2]-1, aParts[1]) : new Date(aText);
                        var bDate = bParts ? new Date(bParts[3], bParts[2]-1, bParts[1]) : new Date(bText);
                        return asc ? aDate - bDate : bDate - aDate;
                    } else {
                        return asc ? aText.localeCompare(bText, 'fr') : bText.localeCompare(aText, 'fr');
                    }
                });
                rows.forEach(function(row) { tbody.appendChild(row); });
            });
        });
    });
});
