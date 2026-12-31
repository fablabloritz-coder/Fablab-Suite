/**
 * Pilote Node du défilement automatique partagé FabBoard (auto_scroll.js).
 *
 * Vérifie le calcul des pages, la pause hors rotation automatique et
 * l'avancement d'une page à chaque intervalle avec des minuteurs factices.
 *
 * Usage : node auto_scroll_check.js <chemin auto_scroll.js>
 */
'use strict';

const fs = require('fs');
const chemin = process.argv[2];
if (!chemin) {
    console.error('usage : node auto_scroll_check.js <auto_scroll.js>');
    process.exit(2);
}

const ecouteurs = {};
global.document = {
    hidden: false,
    addEventListener: function (type, fn) {
        if (!ecouteurs[type]) ecouteurs[type] = [];
        ecouteurs[type].push(fn);
    },
    removeEventListener: function (type, fn) {
        ecouteurs[type] = (ecouteurs[type] || []).filter(function (f) { return f !== fn; });
    },
};
function dispatcher(type) {
    (ecouteurs[type] || []).slice().forEach(function (fn) { fn({ type: type }); });
}

const minuteurs = new Map();
let prochainId = 0;
const delais = [];
global.setTimeout = function (fn, ms) {
    const id = ++prochainId;
    delais.push(Number(ms) || 0);
    minuteurs.set(id, { fn: fn, unique: true });
    return id;
};
global.clearTimeout = function (id) {
    minuteurs.delete(id);
};
function tic() {
    Array.from(minuteurs.entries()).forEach(function (entree) {
        if (entree[1].unique) minuteurs.delete(entree[0]);
        entree[1].fn();
    });
}

require(chemin.startsWith('/') || /^[A-Za-z]:/.test(chemin)
    ? chemin
    : require('path').resolve(process.cwd(), chemin));
const api = globalThis.FabBoardAutoScroll;

function element(top, hauteur) {
    return {
        getBoundingClientRect: function () { return { top: top, left: 0, width: 100, height: hauteur || 100 }; },
    };
}

function conteneur(pages) {
    const elements = pages.map(function (top) { return element(top); });
    const conteneurObjet = {
        scrollTop: 0,
        scrollHeight: pages[pages.length - 1] + 200,
        clientHeight: 300,
        isConnected: true,
        dataset: {},
        querySelectorAll: function () { return elements; },
        getBoundingClientRect: function () { return { top: 0, left: 0, width: 300, height: 300 }; },
        scrollTo: function (options) { conteneurObjet.scrollTop = options.top; },
    };
    return conteneurObjet;
}

const resultat = {
    pages: api.pagesDeDefilement(1000, 300, [0, 280, 560, 800]),
    pages_courtes: api.pagesDeDefilement(250, 300, [0, 100]),
    rotation_auto_defaut: api.estRotationAuto(),
};

let c = conteneur([0, 300, 600]);
globalThis.FabBoardRotationAuto = false;
const attache = api.attacher(c, { elements: '.element', intervalleMs: 1000 });
resultat.fixe_pages = attache.pages();
resultat.fixe_minuteurs = minuteurs.size;
resultat.fixe_scroll_apres_tic = (tic(), c.scrollTop);
resultat.etat_auto_false = api.estRotationAuto();

globalThis.FabBoardRotationAuto = true;
dispatcher('fabboard:rotation');
resultat.auto_minuteurs = minuteurs.size;
tic();
resultat.auto_page_1 = c.scrollTop;
tic();
resultat.auto_page_suivante = c.scrollTop;
tic();
resultat.auto_retour = c.scrollTop;

// Pause demandée en cours de route : le minuteur ne doit plus avancer.
globalThis.FabBoardRotationAuto = false;
dispatcher('fabboard:rotation');
const avantPause = c.scrollTop;
tic();
resultat.pause_avant = avantPause;
resultat.pause_apres = c.scrollTop;
resultat.pause_minuteurs = minuteurs.size;

globalThis.document.hidden = true;
globalThis.FabBoardRotationAuto = true;
resultat.onglet_masque = api.estRotationAuto();
globalThis.document.hidden = false;
resultat.onglet_visible = api.estRotationAuto();

attache.detruire();
resultat.detruit_minuteurs = minuteurs.size;

// Reprise : position initiale conservee, re-appliquee et signalee.
const c2 = conteneur([0, 300, 600]);
const changements = [];
const attache2 = api.attacher(c2, {
    elements: '.element',
    intervalleMs: 1000,
    indexInitial: 2,
    onChangement: function (rang) { changements.push(rang); },
});
const pages2 = attache2.pages();
resultat.reprise_derniere = pages2[pages2.length - 1];
resultat.reprise_scroll = c2.scrollTop;
attache2.rafraichir();
resultat.reprise_apres_rafraichir = c2.scrollTop;
tic();
resultat.reprise_retour = c2.scrollTop;
resultat.reprise_changements = changements;
attache2.detruire();

// Position enregistree hors limites : bornee a la derniere page.
const c3 = conteneur([0, 300, 600]);
const attache3 = api.attacher(c3, { elements: '.element', intervalleMs: 1000, indexInitial: 99 });
const pages3 = attache3.pages();
resultat.bornee_derniere = pages3[pages3.length - 1];
resultat.bornee_scroll = c3.scrollTop;
attache3.rafraichir();
resultat.bornee_apres_rafraichir = c3.scrollTop;
attache3.detruire();

// Delai initial fourni par l'appelant (temps restant mémorisé) : un widget
// reconstruit avant la fin du délai termine quand même son tour.
const c4 = conteneur([0, 300, 600]);
delais.length = 0;
const reprises4 = [];
const attache4 = api.attacher(c4, {
    elements: '.element',
    intervalleMs: 9000,
    indexInitial: 1,
    delaiInitialMs: 250,
    onChangement: function (rang, prochaine) { reprises4.push({ rang: rang, prochaine: prochaine }); },
});
resultat.delai_reprise = delais.slice();
resultat.reprise_rang = reprises4.length ? reprises4[reprises4.length - 1].rang : -1;
resultat.reprise_echeance = reprises4.length && reprises4[reprises4.length - 1].prochaine > Date.now() - 1000;
tic();
resultat.reprise_apres_delai = c4.scrollTop;
resultat.delai_suivant = delais.slice();
attache4.detruire();

process.stdout.write(JSON.stringify(resultat));
