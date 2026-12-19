/* FabHome — Annuaire : la classe n'est active que pour le type élève. */
(function () {
    'use strict';
    var select = document.querySelector('[data-ann-type]');
    var field = document.querySelector('[data-ann-classe-field]');
    if (!select || !field) return;
    var input = field.querySelector('input');
    if (!input) return;

    function refresh() {
        var isEleve = select.value === 'eleve';
        input.disabled = !isEleve;
        field.classList.toggle('ann-classe-off', !isEleve);
        if (!isEleve) {
            input.value = '';
        }
        input.placeholder = isEleve ? 'ex. 2GT3, BTS CPI1' : 'Réservée au type élève';
    }

    select.addEventListener('change', refresh);
    refresh();
})();
