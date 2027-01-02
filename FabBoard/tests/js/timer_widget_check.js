/**
 * Pilote Node du widget FabBoard « Timer ».
 *
 * Exécute le script du template hors navigateur avec un DOM minimal, une
 * horloge serveur simulée et des minuteurs factices, puis renvoie l'état
 * affiché pour chaque scénario (mode compact/débrayé, expiration).
 *
 * Usage : node timer_widget_check.js <chemin du template>
 */
'use strict';

const fs = require('fs');

const templatePath = process.argv[2];
if (!templatePath) {
    console.error('usage : node timer_widget_check.js <template>');
    process.exit(2);
}
const source = fs.readFileSync(templatePath, 'utf8');

function extraireScript(html) {
    const ouverture = html.lastIndexOf('<script>');
    const fermeture = html.lastIndexOf('</script>');
    if (ouverture === -1 || fermeture <= ouverture) {
        throw new Error('script du widget introuvable dans le template');
    }
    return html.slice(ouverture + '<script>'.length, fermeture);
}

function isoLocal(ms) {
    const d = new Date(ms);
    const p = function (v) { return String(v).padStart(2, '0'); };
    return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate())
        + 'T' + p(d.getHours()) + ':' + p(d.getMinutes());
}

function classeListe(initial) {
    const classes = new Set(initial || []);
    return {
        add: function (c) { classes.add(c); },
        remove: function (c) { classes.delete(c); },
        toggle: function (c, force) {
            if (force === undefined) {
                if (classes.has(c)) classes.delete(c); else classes.add(c);
            } else if (force) classes.add(c); else classes.delete(c);
        },
        contains: function (c) { return classes.has(c); },
        lister: function () { return Array.from(classes); },
    };
}

function executer(options) {
    const opts = options || {};
    const maintenant = opts.maintenant !== undefined ? opts.maintenant : Date.now();
    const cible = maintenant + (opts.resteMs || 0);
    const script = extraireScript(source)
        .replace(/\{\{\s*widget_id\s*\}\}/g, 'check')
        .replace(/\{\{\s*'true'\s+if\s+afficher_secondes\s+else\s+'false'\s*\}\}/g,
            opts.showSeconds === false ? 'false' : 'true')
        .replace(/\{\{\s*'true'\s+if\s+affichage_compact\s+else\s+'false'\s*\}\}/g,
            opts.compact === false ? 'false' : 'true')
        .replace(/\{\{\s*message_fin\s*\|\s*tojson\s*\}\}/g,
            JSON.stringify(opts.message || ''));

    const spans = {};
    const display = {
        dataset: { target: isoLocal(cible) },
        hidden: false,
        classList: classeListe(['timer-display']),
        _html: '',
        querySelector: function (selecteur) {
            const m = /^\.timer-(jours|heures|minutes|secondes)$/.exec(selecteur);
            if (!m) return null;
            if (!spans[m[1]]) spans[m[1]] = { textContent: '--' };
            return spans[m[1]];
        },
    };
    Object.defineProperty(display, 'innerHTML', {
        get: function () { return display._html; },
        set: function (valeur) {
            display._html = String(valeur);
            for (const cle of Object.keys(spans)) delete spans[cle];
            const re = /timer-(jours|heures|minutes|secondes)\b/g;
            let m;
            while ((m = re.exec(display._html)) !== null) {
                if (!spans[m[1]]) spans[m[1]] = { textContent: '--' };
            }
        },
    });
    const termine = { hidden: true };
    const termineTexte = { textContent: '' };
    const cibleDate = { textContent: '' };
    const classesEl = classeListe([]);
    const el = {
        isConnected: true,
        dataset: { fbSkin: opts.skin || 'classique' },
        parentElement: null,
        classList: classesEl,
        querySelector: function (selecteur) {
            if (selecteur === '.timer-display') return display;
            if (selecteur === '.timer-termine') return termine;
            if (selecteur === '.timer-termine-texte') return termineTexte;
            if (selecteur === '.timer-target-date') return cibleDate;
            return null;
        },
    };

    let horloge = maintenant;
    const fauxDocument = {
        getElementById: function (id) {
            return id === 'widget-timer-check' ? el : null;
        },
    };

    const minuteurs = [];
    function setIntervalFaux(fn) {
        minuteurs.push(fn);
        return minuteurs.length;
    }
    function clearIntervalFaux() {}

    // eslint-disable-next-line no-new-func
    new Function('document', 'window', 'console', 'getServerNow', 'setInterval', 'clearInterval', script)(
        fauxDocument, {}, console, function () { return new Date(horloge); },
        setIntervalFaux, clearIntervalFaux
    );

    function avancer(ms) {
        horloge += ms;
        minuteurs.forEach(function (fn) { fn(); });
    }

    function htmlAvecValeurs() {
        let html = display._html;
        Object.keys(spans).forEach(function (unite) {
            html = html.replace('--', spans[unite].textContent);
        });
        return html;
    }

    return {
        etat: function () {
            return {
                html: htmlAvecValeurs(),
                unites: Object.keys(spans),
                compact: display.classList.contains('timer-display--compact'),
                displayHidden: display.hidden,
                expire: display.classList.contains('timer-expired'),
                termineHidden: termine.hidden,
                termineTexte: termineTexte.textContent,
                minuteurs: minuteurs.length,
            };
        },
        avancer: avancer,
        maintenant: function () { return horloge; },
    };
}

const maintenant = new Date(2026, 11, 17, 10, 0, 0).getTime();
const scenario = function (options) {
    const pilote = executer(options);
    const resultat = { depart: pilote.etat() };
    if (options && options.avanceMs) {
        pilote.avancer(options.avanceMs);
        resultat.apres = pilote.etat();
    }
    return resultat;
};

const sortie = {
    jours: scenario({ maintenant, resteMs: (2 * 86400 + 5 * 3600 + 12 * 60 + 30) * 1000 }),
    heures: scenario({ maintenant, resteMs: (3 * 3600 + 25 * 60 + 10) * 1000 }),
    minutes: scenario({ maintenant, resteMs: (12 * 60 + 34) * 1000 }),
    minutes_sans_secondes: scenario({ maintenant, showSeconds: false, resteMs: (12 * 60 + 34) * 1000 }),
    non_compact: scenario({ maintenant, compact: false, resteMs: (2 * 86400 + 5 * 3600 + 12 * 60 + 30) * 1000 }),
    expire_personnalise: scenario({ maintenant, message: 'C\'est l\'heure !', resteMs: -60000 }),
    expire_ecoule: scenario({ maintenant, resteMs: -60000 }),
    expire_ecoule_jours: scenario({ maintenant, resteMs: -(2 * 86400 + 3 * 3600) * 1000 }),
};

process.stdout.write(JSON.stringify(sortie));
