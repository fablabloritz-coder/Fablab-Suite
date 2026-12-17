/**
 * Pilote Node du widget FabBoard « Missions Fabtrack » (disposition G).
 *
 * Le rendu (bandeau 1 à 3 missions chaudes + tableau compact) se fait dans le
 * script du template : ce pilote l'execute hors navigateur avec un DOM minimal
 * et un faux `FabBoardStore`, puis renvoie le HTML (résumé + corps) de chaque
 * scénario. Les assertions restent dans la suite unittest
 * (test_missions_widget_dependances.py).
 *
 * Usage : node missions_widget_check.js <chemin du template>
 */
'use strict';

const fs = require('fs');

const templatePath = process.argv[2];
if (!templatePath) {
    console.error('usage : node missions_widget_check.js <template>');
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

function echapper(valeur) {
    return String(valeur)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;');
}

function executer(config, missions) {
    const script = extraireScript(source)
        .replace(/\{\{\s*widget_id\s*\}\}/g, 'check')
        .replace(/\{\{\s*config\s*\|\s*tojson\s*\|\s*safe\s*\}\}/g, JSON.stringify(config));

    let htmlCorps = '';
    let htmlResume = '';
    const corps = {
        get innerHTML() { return htmlCorps; },
        set innerHTML(valeur) { htmlCorps = String(valeur); },
    };
    const resume = {
        get innerHTML() { return htmlResume; },
        set innerHTML(valeur) { htmlResume = String(valeur); },
    };
    const root = {
        isConnected: true,
        querySelector: function (selecteur) {
            if (selecteur === '.js-missions-corps') return corps;
            if (selecteur === '.js-missions-resume') return resume;
            return null;
        },
    };

    const fauxDocument = {
        getElementById: function (id) {
            return id === 'widget-fabtrack-missions-check' ? root : null;
        },
        // `esc()` du widget passe par un <div> : on reproduit l'echappement
        // d'un noeud texte (les guillemets n'y sont pas echappes).
        createElement: function () {
            let texte = '';
            return {
                set textContent(valeur) { texte = valeur == null ? '' : String(valeur); },
                get textContent() { return texte; },
                get innerHTML() { return echapper(texte); },
            };
        },
        addEventListener: function () {},
        removeEventListener: function () {},
        dispatchEvent: function () {},
    };

    const fauxWindow = {
        FabBoardStore: {
            data: { missions: missions },
            getSource: function () { return null; },
        },
    };

    // eslint-disable-next-line no-new-func
    new Function('document', 'window', 'console', script)(fauxDocument, fauxWindow, console);
    return '<!--RESUME-->' + htmlResume + '<!--CORPS-->' + htmlCorps;
}

function isoDans(jours) {
    const d = new Date();
    d.setHours(0, 0, 0, 0);
    d.setDate(d.getDate() + jours);
    const mois = String(d.getMonth() + 1).padStart(2, '0');
    const jour = String(d.getDate()).padStart(2, '0');
    return d.getFullYear() + '-' + mois + '-' + jour;
}

function mission(extra) {
    return Object.assign({ id: 1, statut: 'a_faire', priorite: 0, epingle: 0 }, extra);
}

// Fixture commune : deux missions rattachees a un service, une mission interne.
const missionsMixte = [
    mission({ id: 1, titre: 'Rapport CMIL', service_nom: 'CMIL', depend_service_externe: 1 }),
    mission({ id: 2, titre: 'Atelier interne' }),
    mission({ id: 3, titre: 'Brochure Rectorat', statut: 'en_cours', service_nom: 'Rectorat' }),
];

const scenarios = {
    // Sans clé dans la configuration : toutes les missions sont affichées.
    defaut: {
        config: {},
        missions: missionsMixte,
    },
    option_activee: {
        config: { afficher_dependances: true },
        missions: missionsMixte,
    },
    option_desactivee: {
        config: { afficher_dependances: false },
        missions: missionsMixte,
    },
    option_chaine_zero: {
        config: { afficher_dependances: '0' },
        missions: missionsMixte,
    },
    option_false_chaine: {
        config: { afficher_dependances: 'false' },
        missions: missionsMixte,
    },
    service_id_sans_nom: {
        config: { afficher_dependances: false },
        missions: [
            mission({ id: 1, titre: 'Service supprimé', service_id: 7, service_nom: '' }),
            mission({ id: 2, titre: 'Sans service' }),
        ],
    },
    termine: {
        config: { afficher_termine: true, afficher_dependances: false },
        missions: [
            mission({ id: 1, titre: 'Archive CMIL', statut: 'termine', service_nom: 'CMIL' }),
            mission({ id: 2, titre: 'Archive interne', statut: 'termine' }),
        ],
    },
    // Auteur de la derniere etape : initiales, anneau et nom complet.
    auteur_etape: {
        config: {},
        missions: [
            mission({
                id: 1,
                titre: 'Relance CMIL',
                statut: 'en_cours',
                priorite: 2,
                derniere_etape_texte: 'Relancé le service',
                derniere_etape_at: '2026-12-01 10:30:00',
                derniere_etape_auteur_nom: 'Ada Lovelace',
            }),
        ],
    },
    auteur_etape_caracteres_speciaux: {
        config: {},
        missions: [
            mission({
                id: 1,
                titre: 'Relance CMIL',
                statut: 'en_cours',
                priorite: 2,
                derniere_etape_texte: 'Relancé le service',
                derniere_etape_auteur_nom: 'Ada "AL" Lovelace',
            }),
        ],
    },

    // ── Critère Épinglées + Mix ───────────────────────────────
    // Trois cartes chaudes : épinglées d'abord (triées par le mix), puis le
    // meilleur score non épinglé. Le 2e score non épinglé reste au tableau.
    epinglees_prioritaires_mix: {
        config: {},
        missions: [
            mission({ id: 1, titre: 'Épinglée faible', epingle: 1 }),
            mission({ id: 2, titre: 'Épinglée forte', epingle: 1, priorite: 2, date_echeance: isoDans(1) }),
            mission({ id: 3, titre: 'Mix premier non épinglée', priorite: 2, date_echeance: isoDans(-2) }),
            mission({ id: 4, titre: 'Mix deuxième non épinglée', priorite: 1, date_echeance: isoDans(5) }),
            mission({ id: 5, titre: 'Sans échéance ni urgence' }),
        ],
    },
    // Sans épingle, le mix seul décide : 3 cartes chaudes, le score 0 au tableau.
    mix_sans_epingle_3: {
        config: {},
        missions: [
            mission({ id: 1, titre: 'Mix A retard urgent', priorite: 2, date_echeance: isoDans(-1) }),
            mission({ id: 2, titre: 'Mix B haute', priorite: 1, date_echeance: isoDans(10) }),
            mission({ id: 3, titre: 'Mix C dans 7 jours', priorite: 0, date_echeance: isoDans(7) }),
            mission({ id: 4, titre: 'Mix D score zéro' }),
        ],
    },
    // Quatre épinglées : le bandeau garde les 3 meilleures, la 4e reste au tableau.
    quatre_epinglees: {
        config: {},
        missions: [
            mission({ id: 1, titre: 'Épingle urgence', epingle: 1, priorite: 2 }),
            mission({ id: 2, titre: 'Épingle haute', epingle: 1, priorite: 1 }),
            mission({ id: 3, titre: 'Épingle neutre', epingle: 1 }),
            mission({ id: 4, titre: 'Épingle proche', epingle: 1, date_echeance: isoDans(2) }),
        ],
    },
    // Une seule mission chaude : une seule carte, pleine largeur, pas de vide.
    une_carte_chaude: {
        config: {},
        missions: [
            mission({ id: 1, titre: 'Seule chaude', priorite: 2 }),
            mission({ id: 2, titre: 'Reste neutre' }),
        ],
    },
    // Un score 0 ne complète jamais un bandeau incomplet.
    score_zero_ne_complete_pas: {
        config: {},
        missions: [
            mission({ id: 1, titre: 'Unique chaude', priorite: 1 }),
            mission({ id: 2, titre: 'Neutre sans échéance' }),
        ],
    },
    // Aucune mission chaude possible : message, jamais de carte vide.
    aucune_mission_chaude: {
        config: {},
        missions: [
            mission({ id: 1, titre: 'Neutre un' }),
            mission({ id: 2, titre: 'Neutre deux', statut: 'en_cours' }),
        ],
    },
    aucune_mission: {
        config: {},
        missions: [],
    },
    // Une mission terminée épinglée n'entre jamais dans le bandeau, même avec
    // afficher_termine : elle reste au tableau avec une échéance neutre.
    terminees_exclues: {
        config: { afficher_termine: true },
        missions: [
            mission({
                id: 1, titre: 'Terminée épinglée', statut: 'termine', epingle: 1,
                priorite: 2, date_echeance: isoDans(-5),
            }),
            mission({ id: 2, titre: 'Active chaude', priorite: 2 }),
            mission({ id: 3, titre: 'Active neutre' }),
        ],
    },
    // Égalité de score : l'ordre de la liste départage, pas l'identifiant.
    egalites_ordre_liste: {
        config: {},
        missions: [
            mission({ id: 30, titre: 'Tie liste première', priorite: 1 }),
            mission({ id: 10, titre: 'Tie liste seconde', priorite: 1 }),
        ],
    },
    // Égalité de score : la plus en retard d'abord.
    egalites_retard: {
        config: {},
        missions: [
            mission({ id: 1, titre: 'Plus en retard', date_echeance: isoDans(-4) }),
            mission({ id: 2, titre: 'Moins en retard', date_echeance: isoDans(-1) }),
            mission({ id: 3, titre: 'Échéance proche', date_echeance: isoDans(2) }),
        ],
    },
    // Égalité de score et de retard : la plus urgente d'abord.
    egalites_urgence: {
        config: {},
        missions: [
            mission({ id: 1, titre: 'Haute moins proche', priorite: 1, date_echeance: isoDans(10) }),
            mission({ id: 2, titre: 'Normale plus proche', priorite: 0, date_echeance: isoDans(5) }),
        ],
    },
    filtre_statuts: {
        config: { afficher_en_cours: false },
        missions: [
            mission({ id: 1, titre: 'Visible à faire', priorite: 2 }),
            mission({ id: 2, titre: 'Masquée en cours', statut: 'en_cours', priorite: 2 }),
        ],
    },
    nombre_max_table: {
        config: { nombre_max: 2 },
        missions: [
            mission({ id: 1, titre: 'Table un' }),
            mission({ id: 2, titre: 'Table deux' }),
            mission({ id: 3, titre: 'Table trois' }),
            mission({ id: 4, titre: 'Table quatre' }),
            mission({ id: 5, titre: 'Table cinq' }),
        ],
    },
    // Catégories connues : pastille colorée + point de catégorie.
    categories: {
        config: {},
        missions: [
            mission({ id: 1, titre: 'Cat maintenance', priorite: 2, categorie_nom: 'Maintenance' }),
            mission({ id: 2, titre: 'Cat inconnue', categorie_nom: 'Autre' }),
        ],
    },
};

const sortie = { scenarios: {} };
for (const nom of Object.keys(scenarios)) {
    sortie.scenarios[nom] = executer(scenarios[nom].config, scenarios[nom].missions);
}

process.stdout.write(JSON.stringify(sortie));
