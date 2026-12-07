/**
 * Pilote Node des widgets FabBoard « Tournée du jour » et « Menu de la semaine ».
 *
 * Les widgets rendent leurs données côté navigateur : ce pilote exécute le
 * script du template avec un DOM minimal et un faux `fetch` qui renvoie le
 * payload injecté. Il produit le HTML et l'état des éléments clés en JSON ;
 * les assertions restent dans test_pretgo_widgets_js.py.
 *
 * Usage : node pretgo_widgets_check.js <dossier templates/widgets>
 */
'use strict';

const fs = require('fs');
const path = require('path');

const dossier = process.argv[2];
if (!dossier) {
    console.error('usage : node pretgo_widgets_check.js <dossier widgets>');
    process.exit(2);
}

function extraireScript(html) {
    const ouverture = html.lastIndexOf('<script>');
    const fermeture = html.lastIndexOf('</script>');
    if (ouverture === -1 || fermeture <= ouverture) {
        throw new Error('script du widget introuvable dans le template');
    }
    return html.slice(ouverture + '<script>'.length, fermeture);
}

function echapper(valeur) {
    return String(valeur)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;');
}

function element() {
    let html = '';
    let texte = '';
    const classes = new Set();
    return {
        innerHTML: '',
        textContent: '',
        hidden: false,
        title: '',
        className: '',
        isConnected: true,
        style: {
            setProperty: function () {},
            removeProperty: function () {},
        },
        get innerHTML() { return html; },
        set innerHTML(valeur) { html = String(valeur); },
        get textContent() { return texte; },
        set textContent(valeur) { texte = valeur == null ? '' : String(valeur); },
        insertAdjacentHTML: function (_position, valeur) { html += String(valeur); },
        classList: {
            add: function (nom) { classes.add(nom); },
            remove: function (nom) { classes.delete(nom); },
            contains: function (nom) { return classes.has(nom); },
        },
    };
}

function executer(template, config, payload) {
    const source = fs.readFileSync(path.join(dossier, template), 'utf8');
    const script = extraireScript(source)
        .replace(/\{\{\s*widget_id\s*\}\}/g, 'check')
        .replace(/\{\{\s*config\s*\|\s*tojson\s*\|\s*safe\s*\}\}/g, JSON.stringify(config));

    const stops = element();
    const count = element();
    const date = element();
    const partial = element();
    const partialText = element();
    const state = element();
    const fetched = element();
    const grid = element();
    const week = element();
    const compact = element();
    compact.hidden = true;
    const todayBadge = element();
    todayBadge.hidden = true;

    const elements = {
        '.js-stops': stops,
        '.js-count': count,
        '.js-date': date,
        '.js-partial': partial,
        '.js-partial-text': partialText,
        '.js-state': state,
        '.js-fetched': fetched,
        '.js-grid': grid,
        '.js-week': week,
        '.js-compact': compact,
        '.js-today-badge': todayBadge,
    };
    const root = element();
    root.querySelector = function (selecteur) { return elements[selecteur] || null; };

    const fauxDocument = {
        getElementById: function (id) {
            return id === 'widget-pretgo-tournee-check' || id === 'widget-pretgo-menus-check'
                ? root
                : null;
        },
        createElement: function () {
            let valeur = '';
            return {
                set textContent(v) { valeur = v == null ? '' : String(v); },
                get innerHTML() { return echapper(valeur); },
            };
        },
    };

    // Les minuteurs ne doivent pas garder le processus en vie.
    const fauxSetTimeout = function () { return 1; };
    const fauxClearTimeout = function () {};
    const fauxSetInterval = function () { return 1; };
    const fauxClearInterval = function () {};

    let appelsFetch = 0;
    const fauxFetch = async function () {
        appelsFetch += 1;
        return {
            ok: true,
            status: 200,
            json: async function () { return payload; },
        };
    };

    // eslint-disable-next-line no-new-func
    new Function(
        'document', 'fetch', 'AbortController', 'setTimeout', 'clearTimeout',
        'setInterval', 'clearInterval', script
    )(
        fauxDocument, fauxFetch, AbortController, fauxSetTimeout,
        fauxClearTimeout, fauxSetInterval, fauxClearInterval
    );

    return {
        stops: stops,
        count: count,
        date: date,
        partial: partial,
        partialText: partialText,
        state: state,
        fetched: fetched,
        grid: grid,
        week: week,
        compact: compact,
        todayBadge: todayBadge,
        appelsFetch: function () { return appelsFetch; },
    };
}

async function attendreRendu() {
    await Promise.resolve();
    await new Promise(function (resolve) { setImmediate(resolve); });
    await Promise.resolve();
    await new Promise(function (resolve) { setImmediate(resolve); });
}

async function scenario(template, config, payload) {
    const resultat = executer(template, config, payload);
    await attendreRendu();
    return {
        html: resultat.stops.innerHTML || resultat.grid.innerHTML,
        count: resultat.count.textContent,
        date: resultat.date.textContent,
        partialHidden: resultat.partial.hidden,
        partialText: resultat.partialText.textContent,
        state: resultat.state.textContent,
        stateClass: resultat.state.className,
        fetched: resultat.fetched.textContent,
        week: resultat.week.textContent,
        compact: resultat.compact.textContent,
        compactHidden: resultat.compact.hidden,
        todayHidden: resultat.todayBadge.hidden,
        appelsFetch: resultat.appelsFetch(),
    };
}

function tournee(extra) {
    return Object.assign({
        date: '2026-12-07',
        at: '10:30',
        sort_mode: 'salle',
        count: 1,
        total: 2,
        truncated: true,
        stops: [
            {
                start: '10:15',
                end: '11:10',
                room: 'L120',
                students: [
                    {
                        name: 'DUPONT Marie',
                        class: '506',
                        materiel: ['Calculatrice'],
                        status: 'en_cours',
                    },
                ],
            },
        ],
    }, extra);
}

function menus(extra) {
    return Object.assign({
        week_start: '2026-12-07',
        week_end: '2026-12-13',
        today: '2026-12-07',
        source: 'PageMenus',
        days: [
            {
                date: '2026-12-07',
                weekday: 'lundi',
                meals: [
                    {
                        kind: 'midi',
                        label: 'DÉJEUNER',
                        dishes: [
                            {
                                category: 'Entrée',
                                items: [
                                    {
                                        name: 'Salade composée',
                                        allergens: ['Arachides'],
                                        quality_labels: ['Produits locaux'],
                                    },
                                ],
                            },
                        ],
                    },
                    {
                        kind: 'soir',
                        label: 'DÎNER',
                        dishes: [
                            {
                                category: 'Plat',
                                items: [{ name: 'Gratin', allergens: [], quality_labels: [] }],
                            },
                        ],
                    },
                ],
            },
            {
                date: '2026-12-14',
                weekday: 'lundi',
                meals: [{ kind: 'midi', label: 'DÉJEUNER', dishes: [] }],
            },
        ],
    }, extra);
}

function menusLongue() {
    const jours = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi'];
    const days = [];
    for (let i = 0; i < jours.length; i += 1) {
        const numero = String(7 + i).padStart(2, '0');
        days.push({
            date: '2026-12-' + numero,
            weekday: jours[i],
            meals: ['midi', 'soir'].map(function (kind) {
                return {
                    kind: kind,
                    label: kind === 'midi' ? 'DÉJEUNER' : 'DÎNER',
                    dishes: [
                        { category: 'Entrée', items: [{ name: 'Salade de lentilles vertes, œuf mimosa et vinaigrette à l\'échalote', allergens: ['Œuf', 'Moutarde'], quality_labels: ['Produits locaux'] }] },
                        { category: 'Plat', items: [{ name: 'Filet de poulet rôti aux herbes, purée de pommes de terre maison', allergens: ['Lait'], quality_labels: ['Fait maison'] }] },
                        { category: 'Accompagnement', items: [{ name: 'Haricots verts persillés', allergens: [], quality_labels: ['Produits locaux'] }] },
                        { category: 'Dessert', items: [{ name: 'Compote de pommes et biscuit sablé', allergens: ['Gluten', 'Lait'], quality_labels: [] }] },
                    ],
                };
            }),
        });
    }
    days.push({
        date: '2026-12-14',
        weekday: 'lundi',
        meals: [{ kind: 'midi', label: 'DÉJEUNER', dishes: [
            { category: 'Plat', items: [{ name: 'NE DOIT PAS APPARAÎTRE', allergens: [], quality_labels: [] }] },
        ] }],
    });
    return {
        week_start: '2026-12-07',
        week_end: '2026-12-13',
        today: '2026-12-09',
        source: 'PageMenus',
        days: days,
    };
}

const JOURS = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi'];

/** Semaine ordinaire : entrée et dessert identiques, plat différent. */
function semaineCompacte(modifs) {
    const plats = [
        'Filet de poulet rôti aux herbes',
        'Poisson pané et frites',
        'Bœuf bourguignon',
        'Pâtes à la bolognaise',
        'Hachis parmentier',
    ];
    const days = JOURS.map(function (nom, i) {
        const date = '2026-12-' + String(7 + i).padStart(2, '0');
        const day = {
            date: date,
            weekday: nom,
            meals: [{
                kind: 'midi',
                label: 'DÉJEUNER',
                dishes: [
                    { category: 'Entrée', items: [{ name: 'Salade verte', allergens: [], quality_labels: [] }] },
                    { category: 'Plat', items: [{ name: plats[i], allergens: [], quality_labels: [] }] },
                    { category: 'Dessert', items: [{ name: 'Yaourt nature', allergens: ['Lait'], quality_labels: [] }] },
                ],
            }],
        };
        if (modifs && modifs[date]) modifs[date](day);
        return day;
    });
    return {
        week_start: '2026-12-07',
        week_end: '2026-12-13',
        today: '2026-12-09',
        days: days,
    };
}

/** Jeudi de Noël : l'entrée change, le dessert reste identique. */
function semaineNoel() {
    return semaineCompacte({
        '2026-12-10': function (day) {
            day.meals[0].dishes[0].items[0].name = 'Foie gras et pain brioché';
        },
    });
}

/** Toute la semaine est spéciale : chaque ligne diffère au moins un jour. */
function semaineTouteSpeciale() {
    return semaineCompacte({
        '2026-12-08': function (day) {
            day.meals[0].dishes[0].items[0].name = 'Velouté de potiron';
            day.meals[0].dishes[2].items[0].name = 'Bûche de Noël';
        },
        '2026-12-10': function (day) {
            day.meals[0].dishes[0].items[0].name = 'Foie gras et pain brioché';
            day.meals[0].dishes[2].items[0].name = 'Tarte aux pommes';
        },
    });
}

/** Semaine entièrement identique : tout masquer viderait les colonnes. */
function semaineIdentique() {
    const days = JOURS.map(function (nom, i) {
        return {
            date: '2026-12-' + String(7 + i).padStart(2, '0'),
            weekday: nom,
            meals: [{
                kind: 'midi',
                label: 'DÉJEUNER',
                dishes: [
                    { category: 'Entrée', items: [{ name: 'Salade verte', allergens: [], quality_labels: [] }] },
                    { category: 'Plat', items: [{ name: 'Poulet rôti', allergens: [], quality_labels: [] }] },
                    { category: 'Dessert', items: [{ name: 'Yaourt nature', allergens: [], quality_labels: [] }] },
                ],
            }],
        };
    });
    return { week_start: '2026-12-07', week_end: '2026-12-13', today: '2026-12-09', days: days };
}

function semaineDeuxServices() {
    const data = semaineCompacte();
    data.days.forEach(function (day) {
        day.meals.push({
            kind: 'soir',
            label: 'DÎNER',
            dishes: [{ category: 'Plat', items: [{ name: 'Soupe maison', allergens: [], quality_labels: [] }] }],
        });
    });
    return data;
}

/** Mardi sans menu publié : l'état dégradé doit rester lisible. */
function semaineJourSansMenu() {
    return semaineCompacte({
        '2026-12-08': function (day) {
            day.meals = [];
        },
    });
}

/** Emojis par mots-clés : casse, accents et pluriels. */
function semaineEmojis() {
    return {
        week_start: '2026-12-07',
        week_end: '2026-12-13',
        today: '2026-12-07',
        days: [{
            date: '2026-12-07',
            weekday: 'lundi',
            meals: [{
                kind: 'midi',
                label: 'DÉJEUNER',
                dishes: [
                    { category: 'Plat', items: [{ name: 'FRITES maison', allergens: [], quality_labels: [] }] },
                    { category: 'Entrée', items: [{ name: 'Œufs mimosa', allergens: ['Œuf'], quality_labels: [] }] },
                    { category: 'Plat', items: [{ name: 'Pâtes au beurre', allergens: ['Gluten'], quality_labels: [] }] },
                    { category: 'Plat', items: [{ name: 'Hachis parmentier', allergens: [], quality_labels: [] }] },
                    { category: 'Plat', items: [{ name: 'Filet de poulet rôti et purée de pommes de terre', allergens: [], quality_labels: [] }] },
                    { category: 'Plat', items: [{ name: 'Dos de cabillaud pané et frites maison', allergens: [], quality_labels: [] }] },
                    { category: 'Accompagnement', items: [{ name: 'Pommes vapeur', allergens: [], quality_labels: [] }] },
                    { category: 'Dessert', items: [{ name: 'Tarte aux pommes', allergens: [], quality_labels: [] }] },
                ],
            }],
        }],
    };
}

async function main() {
    const resultats = {};

    resultats.tournee_partielle = await scenario(
        'pretgo_tournee.html',
        { nombre_max_arrets: 10, afficher_eleves: true, tri: 'salle' },
        {
            state: 'fresh',
            data: tournee(),
            error: '',
            warning: '',
            fetched_at: '2026-12-07T09:30:00+00:00',
            age_seconds: 0,
        }
    );

    resultats.tournee_cache = await scenario(
        'pretgo_tournee.html',
        {},
        {
            state: 'cache',
            data: tournee({ count: 2, total: 2, truncated: false }),
            error: 'Pronote indisponible',
            warning: 'Pronote indisponible. Dernière donnée connue conservée (120 s).',
            fetched_at: '2026-12-07T09:30:00+00:00',
            age_seconds: 120,
        }
    );

    resultats.tournee_indisponible = await scenario(
        'pretgo_tournee.html',
        {},
        {
            state: 'unavailable',
            data: null,
            error: 'Pronote ou PretGo est indisponible.',
            fetched_at: '',
            age_seconds: 0,
        }
    );

    resultats.menus_semaine = await scenario(
        'pretgo_menus.html',
        { service: 'les_deux', afficher_weekend: false, afficher_allergenes: true, afficher_labels: true },
        {
            state: 'fresh',
            data: menus(),
            error: '',
            warning: '',
            fetched_at: '2026-12-07T09:30:00+00:00',
            age_seconds: 0,
        }
    );

    resultats.menus_semaine_longue = await scenario(
        'pretgo_menus.html',
        { service: 'les_deux', mode_compact: false, afficher_weekend: false, afficher_allergenes: true, afficher_labels: true },
        {
            state: 'fresh',
            data: menusLongue(),
            error: '',
            warning: '',
            fetched_at: '2026-12-09T09:30:00+00:00',
            age_seconds: 0,
        }
    );

    resultats.menus_defaut = await scenario(
        'pretgo_menus.html',
        {},
        {
            state: 'fresh',
            data: menus(),
            error: '',
            warning: '',
            fetched_at: '2026-12-07T09:30:00+00:00',
            age_seconds: 0,
        }
    );

    resultats.menus_sans_emoji = await scenario(
        'pretgo_menus.html',
        { service: 'midi', mode_compact: false },
        {
            state: 'fresh',
            data: {
                week_start: '2026-12-07',
                week_end: '2026-12-13',
                today: '2026-12-07',
                days: [{
                    date: '2026-12-07',
                    weekday: 'lundi',
                    meals: [{
                        kind: 'midi',
                        label: 'DÉJEUNER',
                        dishes: [
                            { category: 'Plat', items: [{ name: 'Hachis parmentier', allergens: [], quality_labels: [] }] },
                            { category: 'Plat', items: [{ name: 'Blanquette de veau', allergens: [], quality_labels: [] }] },
                        ],
                    }],
                }],
            },
            error: '',
            warning: '',
            fetched_at: '2026-12-07T09:30:00+00:00',
            age_seconds: 0,
        }
    );

    resultats.menus_compact = await scenario(
        'pretgo_menus.html',
        { service: 'midi', mode_compact: true },
        {
            state: 'fresh',
            data: semaineCompacte(),
            error: '',
            warning: '',
            fetched_at: '2026-12-09T09:30:00+00:00',
            age_seconds: 0,
        }
    );

    resultats.menus_noel = await scenario(
        'pretgo_menus.html',
        { service: 'midi', mode_compact: true },
        {
            state: 'fresh',
            data: semaineNoel(),
            error: '',
            warning: '',
            fetched_at: '2026-12-10T09:30:00+00:00',
            age_seconds: 0,
        }
    );

    resultats.menus_special = await scenario(
        'pretgo_menus.html',
        { service: 'midi', mode_compact: true },
        {
            state: 'fresh',
            data: semaineTouteSpeciale(),
            error: '',
            warning: '',
            fetched_at: '2026-12-10T09:30:00+00:00',
            age_seconds: 0,
        }
    );

    resultats.menus_soir = await scenario(
        'pretgo_menus.html',
        { service: 'soir', mode_compact: true },
        {
            state: 'fresh',
            data: {
                week_start: '2026-12-07',
                week_end: '2026-12-13',
                today: '2026-12-07',
                days: [{
                    date: '2026-12-07',
                    weekday: 'lundi',
                    meals: [
                        { kind: 'midi', label: 'DÉJEUNER', dishes: [{ category: 'Plat', items: [{ name: 'Plat du midi', allergens: [], quality_labels: [] }] }] },
                        { kind: 'soir', label: 'DÎNER', dishes: [{ category: 'Plat', items: [{ name: 'Soupe du soir', allergens: [], quality_labels: [] }] }] },
                    ],
                }],
            },
            error: '',
            warning: '',
            fetched_at: '2026-12-07T09:30:00+00:00',
            age_seconds: 0,
        }
    );

    resultats.menus_identique = await scenario(
        'pretgo_menus.html',
        { service: 'midi', mode_compact: true },
        {
            state: 'fresh',
            data: semaineIdentique(),
            error: '',
            warning: '',
            fetched_at: '2026-12-09T09:30:00+00:00',
            age_seconds: 0,
        }
    );

    resultats.menus_categorie_absente = await scenario(
        'pretgo_menus.html',
        { service: 'midi', mode_compact: true },
        {
            state: 'fresh',
            data: semaineCompacte({
                '2026-12-09': function (day) {
                    day.meals[0].dishes = day.meals[0].dishes.filter(function (dish) {
                        return dish.category !== 'Dessert';
                    });
                },
            }),
            error: '',
            warning: '',
            fetched_at: '2026-12-09T09:30:00+00:00',
            age_seconds: 0,
        }
    );

    resultats.menus_allergene_modifie = await scenario(
        'pretgo_menus.html',
        { service: 'midi', mode_compact: true },
        {
            state: 'fresh',
            data: semaineCompacte({
                '2026-12-10': function (day) {
                    day.meals[0].dishes[2].items[0].allergens = ['Lait', 'Gluten'];
                },
            }),
            error: '',
            warning: '',
            fetched_at: '2026-12-10T09:30:00+00:00',
            age_seconds: 0,
        }
    );

    resultats.menus_deux_services = await scenario(
        'pretgo_menus.html',
        { service: 'les_deux', mode_compact: true },
        {
            state: 'fresh',
            data: semaineDeuxServices(),
            error: '',
            warning: '',
            fetched_at: '2026-12-09T09:30:00+00:00',
            age_seconds: 0,
        }
    );

    resultats.menus_service_invalide = await scenario(
        'pretgo_menus.html',
        { service: 'brunch', mode_compact: true },
        {
            state: 'fresh',
            data: menus(),
            error: '',
            warning: '',
            fetched_at: '2026-12-07T09:30:00+00:00',
            age_seconds: 0,
        }
    );

    resultats.menus_sans_menu = await scenario(
        'pretgo_menus.html',
        { service: 'midi', mode_compact: true },
        {
            state: 'fresh',
            data: semaineJourSansMenu(),
            error: '',
            warning: '',
            fetched_at: '2026-12-08T09:30:00+00:00',
            age_seconds: 0,
        }
    );

    resultats.menus_emojis = await scenario(
        'pretgo_menus.html',
        { service: 'midi', mode_compact: false },
        {
            state: 'fresh',
            data: semaineEmojis(),
            error: '',
            warning: '',
            fetched_at: '2026-12-07T09:30:00+00:00',
            age_seconds: 0,
        }
    );

    resultats.menus_cache = await scenario(
        'pretgo_menus.html',
        {},
        {
            state: 'cache',
            data: menus(),
            error: 'Pronote indisponible',
            warning: 'Pronote indisponible. Dernière donnée connue conservée (300 s).',
            fetched_at: '2026-12-07T09:30:00+00:00',
            age_seconds: 300,
        }
    );

    resultats.menus_indisponible = await scenario(
        'pretgo_menus.html',
        {},
        {
            state: 'unavailable',
            data: null,
            error: 'Jeton PretGo absent ou refusé.',
            fetched_at: '',
            age_seconds: 0,
        }
    );

    process.stdout.write(JSON.stringify(resultats));
}

main().catch(function (error) {
    console.error(error && error.stack ? error.stack : error);
    process.exit(1);
});
