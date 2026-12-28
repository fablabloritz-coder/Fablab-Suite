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

    /* Formulaire Annuaire : évite le double clic pendant l'envoi. Le serveur
       reste la protection réelle avec le jeton de soumission. Si la fenêtre
       de confirmation d'accès est annulée, le bouton est réactivé. */
    document.querySelectorAll('form[data-ann-once]').forEach(function (form) {
        var timer = null;
        form.addEventListener('submit', function (event) {
            if (event.defaultPrevented) { return; }
            /* acces.js intercepte puis rejoue l'envoi natif avec ce marqueur :
               ne pas bloquer ce second passage comme un double clic. */
            if (form.dataset.fsAccesEnvoi === '1') { return; }
            var btn = event.submitter || form.querySelector('[type="submit"]');
            if (!btn) { return; }
            if (btn.dataset.annSubmitting === '1') {
                event.preventDefault();
                return;
            }
            btn.dataset.annSubmitting = '1';
            btn.setAttribute('aria-busy', 'true');
            btn.setAttribute('aria-disabled', 'true');
            btn.classList.add('disabled');
            if (timer) { clearTimeout(timer); }
            timer = setTimeout(function () {
                if (btn && document.body.contains(btn)) {
                    btn.removeAttribute('aria-busy');
                    btn.removeAttribute('aria-disabled');
                    btn.classList.remove('disabled');
                    delete btn.dataset.annSubmitting;
                }
            }, 2500);
        });
    });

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

// ── Règles de tri : constructeur de conditions (vocabulaire fermé) ──
(function () {
    'use strict';
    var configNode = document.getElementById('ann-tri-config');
    if (!configNode) return;
    var config = {};
    try { config = JSON.parse(configNode.textContent || '{}'); } catch (e) { return; }
    var vocab = config.conditions || {};
    var ops = config.operateurs || {};
    var types = config.types || {};
    var situations = config.situations || {};

    function optionsForOperateur(champ, current) {
        var def = vocab[champ] || {};
        var liste = def.operateurs || ['est'];
        return liste.map(function (code) {
            return { value: code, label: ops[code] || code, selected: code === current };
        });
    }

    function remplirSelection(select, items) {
        select.replaceChildren();
        items.forEach(function (item) {
            var option = document.createElement('option');
            option.value = String(item.value);
            option.textContent = String(item.label);
            if (item.selected) option.selected = true;
            select.appendChild(option);
        });
    }

    function majLigne(row) {
        var champ = row.querySelector('[data-tri-champ]');
        var op = row.querySelector('[data-tri-operateur]');
        var val = row.querySelector('[data-tri-valeur]');
        var portee = row.querySelector('[data-tri-portee]');
        if (!champ || !op || !val) return;
        var code = champ.value;
        var def = vocab[code] || {};
        var valeurCourante = val.value || '';
        remplirSelection(op, optionsForOperateur(code, op.value));
        if (portee) portee.textContent = 'Porte sur : ' + (def.portee || '');
        if (def.valeurs) {
            var select = document.createElement('select');
            select.name = 'cond_valeur';
            select.setAttribute('data-tri-valeur', '');
            select.setAttribute('aria-label', 'Valeur de la condition');
            var choix = def.valeurs.indexOf(valeurCourante) !== -1
                ? valeurCourante : def.valeurs[0];
            remplirSelection(select, def.valeurs.map(function (v) {
                var libelle = v;
                if (code === 'type') libelle = types[v] || v;
                else if (code === 'situation') libelle = situations[v] || v;
                else if (code === 'compte_actif' || code === 'fiche_archivee') libelle = (v === 'oui' ? 'Oui' : 'Non');
                return { value: v, label: libelle, selected: v === choix };
            }));
            select.value = choix;
            val.replaceWith(select);
        } else if (def.valeur) {
            if (val.tagName !== 'INPUT') {
                var input = document.createElement('input');
                input.name = 'cond_valeur';
                input.type = 'text';
                input.maxLength = 120;
                input.placeholder = 'Valeur';
                input.value = valeurCourante;
                input.setAttribute('data-tri-valeur', '');
                input.setAttribute('aria-label', 'Valeur de la condition');
                val.replaceWith(input);
            } else if (val.value !== valeurCourante) {
                val.value = valeurCourante;
            }
        } else {
            var hidden = document.createElement('input');
            hidden.name = 'cond_valeur';
            hidden.type = 'hidden';
            hidden.value = '';
            hidden.setAttribute('data-tri-valeur', '');
            val.replaceWith(hidden);
        }
    }

    function brancherForm(form) {
        var rows = form.querySelector('[data-tri-rows]');
        if (!rows) return;
        function bindRow(row) {
            var champ = row.querySelector('[data-tri-champ]');
            if (champ) champ.addEventListener('change', function () { majLigne(row); });
            var retirer = row.querySelector('[data-tri-retirer]');
            if (retirer) retirer.addEventListener('click', function () {
                if (rows.querySelectorAll('[data-tri-row]').length <= 1) return;
                row.remove();
            });
        }
        rows.querySelectorAll('[data-tri-row]').forEach(function (row) {
            bindRow(row);
            majLigne(row);
        });
        var ajouter = form.querySelector('[data-tri-ajouter]');
        if (ajouter) ajouter.addEventListener('click', function () {
            var premiere = rows.querySelector('[data-tri-row]');
            if (!premiere) return;
            var copie = premiere.cloneNode(true);
            var champ = copie.querySelector('[data-tri-champ]');
            if (champ) champ.value = 'nom';
            var op = copie.querySelector('[data-tri-operateur]');
            if (op) op.value = 'contient';
            var val = copie.querySelector('[data-tri-valeur]');
            if (val) {
                if (val.tagName !== 'INPUT') {
                    var input = document.createElement('input');
                    input.name = 'cond_valeur';
                    input.type = 'text';
                    input.maxLength = 120;
                    input.placeholder = 'Valeur';
                    input.setAttribute('data-tri-valeur', '');
                    input.setAttribute('aria-label', 'Valeur de la condition');
                    val.replaceWith(input);
                } else {
                    val.value = '';
                }
            }
            rows.appendChild(copie);
            bindRow(copie);
            majLigne(copie);
        });
    }
    document.querySelectorAll('[data-tri-form]').forEach(brancherForm);

    document.querySelectorAll('[data-tri-supprimer]').forEach(function (form) {
        form.addEventListener('submit', function (event) {
            var nom = form.getAttribute('data-nom-regle') || 'cette règle';
            if (!window.confirm('Supprimer la règle « ' + nom + ' » ? Les classements déjà appliqués par cette règle seront retirés.')) {
                event.preventDefault();
            }
        });
    });

    var formAppliquer = document.querySelector('[data-tri-appliquer]');
    if (formAppliquer) {
        formAppliquer.addEventListener('submit', function (event) {
            var nb = formAppliquer.getAttribute('data-nb-comptes') || '0';
            var actives = formAppliquer.getAttribute('data-nb-actives') || '0';
            var message = 'Appliquer les règles actives ?\n\n' +
                nb + ' compte(s) seront classés par ' + actives + ' règle(s) active(s).\n' +
                'Aucun lien de correspondance ne sera créé ni modifié.\n\nConfirmer ?';
            if (!window.confirm(message)) event.preventDefault();
        });
    }
})();
