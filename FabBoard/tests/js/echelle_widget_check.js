"use strict";

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const racine = path.join(__dirname, '..', '..');
const utils = fs.readFileSync(path.join(racine, 'static', 'js', 'utils.js'), 'utf8');
const dashboard = fs.readFileSync(path.join(racine, 'static', 'js', 'dashboard.js'), 'utf8');

const context = {};
vm.createContext(context);
vm.runInContext(utils, context);

// La fonction d'application est autonome (classList + style) : on la charge
// seule pour éviter les dépendances DOM du reste de dashboard.js.
const debut = dashboard.indexOf('function appliquerEchelleWidget(');
if (debut < 0) {
    throw new Error('appliquerEchelleWidget introuvable dans dashboard.js');
}
const fin = dashboard.indexOf('\n}', debut);
if (fin < 0) {
    throw new Error('fin de appliquerEchelleWidget introuvable');
}
vm.runInContext(dashboard.slice(debut, fin + 2), context);

function elementFactice() {
    const classes = [];
    const variables = {};
    return {
        classList: {
            add: (classe) => {
                if (!classes.includes(classe)) classes.push(classe);
            }
        },
        style: {
            setProperty: (nom, valeur) => {
                variables[nom] = valeur;
            }
        },
        _classes: classes,
        _variables: variables
    };
}

const resultats = {
    legacy: ['1', '1.25', '1.5', '2', '2.5', '3', '4', 1, 1.25, 4]
        .map(valeur => context.normaliserEchelle(valeur)),
    fin_1_1: context.normaliserEchelle('1.1'),
    nombre_1_1: context.normaliserEchelle(1.1),
    virgule: context.normaliserEchelle(' 1,10× '),
    grammaire: {
        underscore: context.normaliserEchelle('1_5'),
        hexa: context.normaliserEchelle('0x10'),
        negatif: context.normaliserEchelle('-1'),
        arrondi: context.normaliserEchelle('0.505')
    },
    invalides: ['abc', '', null, undefined, true, NaN, Infinity, -Infinity]
        .map(valeur => context.normaliserEchelle(valeur)),
    bornes: [
        context.normaliserEchelle(0.2),
        context.normaliserEchelle(9)
    ],
    attributs: {
        normal: context.attributsEchelleWidget('1'),
        fin: context.attributsEchelleWidget('1.15')
    },
    format: [
        context.formaterEchelle(1),
        context.formaterEchelle('1.1'),
        context.formaterEchelle('1.25')
    ],
    pas: {
        plus: context.normaliserEchelle(1.1 + 0.05),
        moins: context.normaliserEchelle(1.1 - 0.05)
    },
    widgets: {}
};

const configurations = {
    defaut: {},
    un: { echelle: '1' },
    fine: { echelle: '1.1' },
    virgule: { echelle: '1,15x' },
    legacy: { echelle: '1.25' },
    ancienne_4: { echelle: '4' },
    sous_un: { echelle: '0.8' },
    invalide: { echelle: 'abc' }
};

for (const [nom, config] of Object.entries(configurations)) {
    const element = elementFactice();
    context.appliquerEchelleWidget(element, config);
    resultats.widgets[nom] = {
        classes: element._classes,
        ws: element._variables['--ws'] || null
    };
}

console.log(JSON.stringify(resultats));

function egal(gauche, droite) {
    return JSON.stringify(gauche) === JSON.stringify(droite);
}

if (!egal(resultats.legacy, [1, 1.25, 1.5, 2, 2.5, 3, 4, 1, 1.25, 4])) {
    throw new Error('les anciennes valeurs d\'échelle doivent être conservées');
}
if (resultats.fin_1_1 !== 1.1 || resultats.nombre_1_1 !== 1.1) {
    throw new Error('1.1 doit être conservé');
}
if (resultats.virgule !== 1.1) {
    throw new Error('« 1,10× » doit être accepté et normalisé à 1.1');
}
if (!egal(resultats.grammaire, {
    underscore: 1, hexa: 1, negatif: 0.5, arrondi: 0.51
})) {
    throw new Error('la grammaire et l\'arrondi client doivent rester stricts');
}
if (!egal(resultats.attributs, {
    normal: { echelle: 1, classe: '', ws: '' },
    fin: { echelle: 1.15, classe: 'widget-scale-1-15', ws: '1.15' }
})) {
    throw new Error('attributsEchelleWidget doit fournir classe et --ws');
}
if (!egal(resultats.invalides, [1, 1, 1, 1, 1, 1, 1, 1])) {
    throw new Error('les valeurs invalides doivent retomber sur 1');
}
if (!egal(resultats.bornes, [0.5, 4])) {
    throw new Error('les bornes 0.5 à 4 doivent être appliquées');
}
if (!egal(resultats.format, ['1,00×', '1,10×', '1,25×'])) {
    throw new Error('le format français attendu est « 1,10× »');
}
if (!egal(resultats.pas, { plus: 1.15, moins: 1.05 })) {
    throw new Error('le pas de 0.05 doit être appliqué');
}
if (!egal(resultats.widgets.defaut, { classes: [], ws: null })) {
    throw new Error('le défaut (aucune échelle) doit rester à 1× sans classe ni variable');
}
if (!egal(resultats.widgets.un, { classes: [], ws: null })) {
    throw new Error('1× ne doit rien appliquer');
}
if (!egal(resultats.widgets.fine, { classes: ['widget-scale-1-1'], ws: '1.1' })) {
    throw new Error('1.1 doit poser la classe widget-scale-1-1 et --ws à 1.1');
}
if (!egal(resultats.widgets.virgule, { classes: ['widget-scale-1-15'], ws: '1.15' })) {
    throw new Error('1,15x doit poser la classe widget-scale-1-15 et --ws à 1.15');
}
if (!egal(resultats.widgets.legacy, { classes: ['widget-scale-1-25'], ws: '1.25' })) {
    throw new Error('l\'ancienne valeur 1.25 doit garder sa classe et --ws');
}
if (!egal(resultats.widgets.ancienne_4, { classes: ['widget-scale-4'], ws: '4' })) {
    throw new Error('l\'ancienne valeur 4 doit garder sa classe et --ws');
}
if (!egal(resultats.widgets.sous_un, { classes: ['widget-scale-0-8'], ws: '0.8' })) {
    throw new Error('une échelle sous 1× doit être appliquée');
}
if (!egal(resultats.widgets.invalide, { classes: [], ws: null })) {
    throw new Error('une valeur invalide dans la config doit retomber sur 1×');
}
