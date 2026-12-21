/* FabHome — Annuaire : classe réservée au type élève et date de fin calculée. */
(function () {
    'use strict';
    var select = document.querySelector('[data-ann-type]');
    var field = document.querySelector('[data-ann-classe-field]');
    if (select && field) {
        var input = field.querySelector('input');
        if (input) {
            var refresh = function () {
                var isEleve = select.value === 'eleve';
                input.disabled = !isEleve;
                field.classList.toggle('ann-classe-off', !isEleve);
                if (!isEleve) {
                    input.value = '';
                }
                input.placeholder = isEleve ? 'ex. 2GT3, BTS CPI1' : 'Réservée au type élève';
            };
            select.addEventListener('change', refresh);
            refresh();
        }
    }

    var dateStart = document.querySelector('[data-ann-date-start]');
    var dateEnd = document.querySelector('[data-ann-date-end]');
    if (dateStart && dateEnd) {
        var months = [
            'janvier', 'février', 'mars', 'avril', 'mai', 'juin',
            'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'
        ];
        var refreshEnd = function () {
            var value = dateStart.value || '';
            var parts = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
            if (!parts) {
                return;
            }
            var year = parseInt(parts[1], 10);
            var month = parseInt(parts[2], 10);
            var day = parseInt(parts[3], 10);
            var end = new Date(year + 1, month - 1, day);
            end.setDate(end.getDate() - 1);
            var labelDay = end.getDate() === 1 ? '1er' : String(end.getDate());
            dateEnd.textContent = labelDay + ' ' + months[end.getMonth()] + ' ' + end.getFullYear();
        };
        dateStart.addEventListener('change', refreshEnd);
        dateStart.addEventListener('input', refreshEnd);
    }

    /* Écran Profils et autorisations : recherche, état des cases. */
    var permSearch = document.querySelector('[data-ann-perm-search]');
    if (permSearch) {
        var permRows = Array.prototype.slice.call(document.querySelectorAll('[data-ann-perm-row]'));
        var permSections = Array.prototype.slice.call(document.querySelectorAll('[data-ann-perm-section]'));
        var permCount = document.querySelector('[data-ann-perm-count]');
        var permEmpty = document.querySelector('[data-ann-perm-empty]');
        var clearBtn = document.querySelector('[data-ann-perm-clear]');
        var applyPermSearch = function () {
            var query = permSearch.value.trim().toLowerCase();
            var visible = 0;
            permRows.forEach(function (row) {
                var match = !query || row.getAttribute('data-search').indexOf(query) !== -1;
                row.classList.toggle('ann-perm-hidden', !match);
                if (match) { visible += 1; }
            });
            permSections.forEach(function (section) {
                var any = Array.prototype.some.call(
                    section.querySelectorAll('[data-ann-perm-row]'),
                    function (row) { return !row.classList.contains('ann-perm-hidden'); });
                section.classList.toggle('ann-perm-hidden', !any);
            });
            if (permEmpty) { permEmpty.hidden = visible !== 0; }
            if (permCount) {
                permCount.hidden = !query;
                permCount.textContent = visible + ' résultat' + (visible > 1 ? 's' : '') +
                    ' sur ' + permRows.length;
            }
        };
        permSearch.addEventListener('input', applyPermSearch);
        if (clearBtn) {
            clearBtn.addEventListener('click', function () {
                permSearch.value = '';
                applyPermSearch();
                permSearch.focus();
            });
        }
        permRows.forEach(function (row) {
            var box = row.querySelector('input[type="checkbox"]');
            var scope = row.querySelector('.ann-perm-scope');
            if (!box || !scope) { return; }
            box.addEventListener('change', function () {
                row.classList.toggle('is-checked', box.checked);
                row.classList.toggle('is-denied', !box.checked);
                scope.textContent = box.checked ? 'Autorisé' : 'Non coché';
            });
        });
    }

    /* Liste de l'Annuaire : confirmation claire avant archivage groupé.
     * Le formulaire reste natif ; acces.js prend ensuite le relais pour la
     * fenêtre de mot de passe administrateur si l'action est protégée. */
    var archiveForm = document.querySelector('[data-ann-archive-form]');
    var archiveDialog = document.getElementById('ann-archive-dialog');
    if (archiveForm) {
        var archiveConfirmed = false;
        var archiveTrigger = archiveForm.querySelector('[type="submit"]');
        var submitArchiveForm = function () {
            try {
                if (typeof archiveForm.requestSubmit === 'function') {
                    archiveForm.requestSubmit();
                } else {
                    HTMLFormElement.prototype.submit.call(archiveForm);
                }
            } finally {
                // Si la fenêtre de mot de passe est annulée, le prochain clic
                // doit repasser par la confirmation claire d'archivage.
                archiveConfirmed = false;
            }
        };
        archiveForm.addEventListener('submit', function (event) {
            // acces.js rejoue l'envoi natif (data-fs-acces-envoi) quand
            // l'action est déjà déverrouillée : ne pas rouvrir la confirmation.
            if (event.defaultPrevented || archiveConfirmed ||
                    archiveForm.dataset.fsAccesEnvoi === '1') { return; }
            event.preventDefault();
            if (archiveDialog && typeof archiveDialog.showModal === 'function') {
                archiveDialog.showModal();
                return;
            }
            var message = archiveForm.getAttribute('data-ann-archive-confirm') ||
                'Archiver ces fiches ? Aucune suppression définitive.';
            if (window.confirm(message)) {
                archiveConfirmed = true;
                submitArchiveForm();
            }
        });
        if (archiveDialog) {
            var archiveCancel = archiveDialog.querySelector('[data-ann-archive-cancel]');
            var archiveConfirm = archiveDialog.querySelector('[data-ann-archive-confirm]');
            if (archiveCancel) {
                archiveCancel.addEventListener('click', function () {
                    archiveDialog.close();
                });
            }
            if (archiveConfirm) {
                archiveConfirm.addEventListener('click', function () {
                    archiveConfirmed = true;
                    archiveDialog.close();
                    submitArchiveForm();
                });
            }
            archiveDialog.addEventListener('close', function () {
                if (!archiveConfirmed && archiveTrigger) {
                    archiveTrigger.focus();
                }
            });
        }
    }
})();
