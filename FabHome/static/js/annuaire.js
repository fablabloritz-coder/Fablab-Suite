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
})();
