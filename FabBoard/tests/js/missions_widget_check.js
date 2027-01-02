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

// ── DOM minimal pour tester la rotation des bandeaux chauds ──────────────
function classesDeSelecteur(selecteur) {
    return String(selecteur || '').split(',')
        .map(function (s) { return s.trim(); })
        .filter(function (s) { return s.charAt(0) === '.'; })
        .map(function (s) { return s.slice(1); });
}

function creerNoeud(tag, classes, attrs) {
    let propre = '';
    const noeud = {
        tag: tag,
        classes: classes || new Set(),
        attrs: attrs || {},
        children: [],
        parentNode: null,
        appendText: function (texte) { propre += texte; },
        get textContent() {
            return (propre + noeud.children.map(function (c) { return c.textContent; }).join('')).trim();
        },
        set textContent(valeur) {
            propre = valeur == null ? '' : String(valeur);
            noeud.children = [];
        },
        querySelectorAll: function (selecteur) {
            const classes = classesDeSelecteur(selecteur);
            const trouves = [];
            (function visiter(enfant) {
                (enfant.children || []).forEach(function (c) {
                    if (classes.some(function (cl) { return c.classes.has(cl); })) trouves.push(c);
                    visiter(c);
                });
            })(noeud);
            return trouves;
        },
        querySelector: function (selecteur) {
            return noeud.querySelectorAll(selecteur)[0] || null;
        },
        closest: function (selecteur) {
            const classes = classesDeSelecteur(selecteur);
            let courant = noeud.parentNode;
            while (courant) {
                if (courant.classes && classes.some(function (cl) { return courant.classes.has(cl); })) {
                    return courant;
                }
                courant = courant.parentNode;
            }
            return null;
        },
        classList: {
            contains: function (classe) { return noeud.classes.has(classe); },
            add: function (classe) { noeud.classes.add(classe); },
            remove: function (classe) { noeud.classes.delete(classe); },
            toggle: function (classe, force) {
                const actif = force === undefined ? !noeud.classes.has(classe) : Boolean(force);
                if (actif) noeud.classes.add(classe);
                else noeud.classes.delete(classe);
                return actif;
            },
        },
    };
    return noeud;
}

function analyserFragmentHtml(html) {
    const racine = creerNoeud('#racine');
    const pile = [racine];
    const vides = new Set(['br', 'img', 'input', 'hr', 'meta', 'link', 'source', 'col']);
    const re = /<\s*(\/?)\s*([a-zA-Z0-9]+)([^>]*)>/g;
    let dernier = 0;
    let m;
    while ((m = re.exec(html))) {
        const texte = html.slice(dernier, m.index);
        if (texte && pile.length > 1) pile[pile.length - 1].appendText(texte);
        dernier = re.lastIndex;
        const fermeture = m[1] === '/';
        const tag = m[2].toLowerCase();
        if (vides.has(tag)) continue;
        if (fermeture) {
            for (let i = pile.length - 1; i > 0; i -= 1) {
                if (pile[i].tag === tag) { pile.length = i; break; }
            }
            continue;
        }
        const attrs = {};
        const attrRe = /([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*"([^"]*)"/g;
        let am;
        while ((am = attrRe.exec(m[3] || ''))) attrs[am[1].toLowerCase()] = am[2];
        const classes = new Set(String(attrs.class || '').split(/\s+/).filter(Boolean));
        const noeud = creerNoeud(tag, classes, attrs);
        noeud.parentNode = pile[pile.length - 1];
        pile[pile.length - 1].children.push(noeud);
        pile.push(noeud);
    }
    const reste = html.slice(dernier);
    if (reste && pile.length > 1) pile[pile.length - 1].appendText(reste);
    return racine;
}

function rapportBannieres(corps) {
    return corps.querySelectorAll('.missions-chaudes').map(function (conteneur) {
        const section = conteneur.closest('.missions-section--chaudes');
        const groupe = conteneur.closest('.missions-groupe');
        const compteur = section ? section.querySelector('.js-missions-chaud-compteur') : null;
        const bannieres = conteneur.querySelectorAll('.mission-chaud-banniere').map(function (b) {
            const titre = b.querySelector('.mission-titre');
            return {
                titre: titre ? titre.textContent : '',
                actif: b.classList.contains('est-active'),
                epingle: Boolean(b.querySelector('.mission-epingle')),
            };
        });
        return {
            service: groupe && groupe.attrs['data-service'] ? groupe.attrs['data-service'] : null,
            compteur: compteur ? compteur.textContent : '',
            bannieres: bannieres,
        };
    });
}

function executer(config, missions, options) {
    options = options || {};
    const script = extraireScript(source)
        .replace(/\{\{\s*widget_id\s*\}\}/g, 'check')
        .replace(/\{\{\s*config\s*\|\s*tojson\s*\|\s*safe\s*\}\}/g, JSON.stringify(config));

    let htmlCorps = '';
    let arbreCorps = analyserFragmentHtml('');
    let htmlResume = '';
    let htmlFiltres = '';
    let filtresHidden = true;
    const corps = {
        get innerHTML() { return htmlCorps; },
        set innerHTML(valeur) {
            htmlCorps = String(valeur);
            arbreCorps = analyserFragmentHtml(htmlCorps);
        },
        querySelectorAll: function (selecteur) { return arbreCorps.querySelectorAll(selecteur); },
        querySelector: function (selecteur) { return arbreCorps.querySelector(selecteur); },
    };
    const resume = {
        get innerHTML() { return htmlResume; },
        set innerHTML(valeur) { htmlResume = String(valeur); },
    };
    const filtres = {
        get innerHTML() { return htmlFiltres; },
        set innerHTML(valeur) { htmlFiltres = String(valeur); },
        get hidden() { return filtresHidden; },
        set hidden(valeur) { filtresHidden = Boolean(valeur); },
        ecouteurs: [],
        addEventListener: function (type, fn) {
            if (type === 'click') filtres.ecouteurs.push(fn);
        },
        removeEventListener: function () {},
    };
    const root = {
        isConnected: true,
        dataset: { fbSkin: options.fbSkin || 'classique' },
        querySelector: function (selecteur) {
            if (selecteur === '.js-missions-corps') return corps;
            if (selecteur === '.js-missions-resume') return resume;
            if (selecteur === '.js-missions-filtres') return filtres;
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

    const donneesStore = Object.assign({ missions: missions }, options.data || {});
    const sourceStore = options.source
        ? Object.assign({ missions: missions }, options.source)
        : null;
    const fauxWindow = {
        location: options.location || undefined,
        FabBoardStore: {
            data: donneesStore,
            getSource: function (id) {
                if (sourceStore && String(id) === String(options.source_id)) {
                    return sourceStore;
                }
                return null;
            },
        },
    };
    // Permet de simuler une slide fixe (rotation auto en pause).
    if (options.rotationAuto === false) {
        fauxWindow.FabBoardAutoScroll = { estRotationAuto: function () { return false; } };
    }

    const intervalles = [];
    let prochainId = 1;
    function fauxSetInterval(fn, ms) {
        const id = prochainId++;
        intervalles.push({ id: id, fn: fn, ms: ms, actif: true });
        return id;
    }
    function fauxClearInterval(id) {
        const trouve = intervalles.find(function (i) { return i.id === id; });
        if (trouve) trouve.actif = false;
    }
    function fauxSetTimeout(fn, ms) {
        const id = prochainId++;
        intervalles.push({ id: id, fn: fn, ms: ms, actif: true, unique: true });
        return id;
    }
    function fauxClearTimeout(id) {
        fauxClearInterval(id);
    }

    // eslint-disable-next-line no-new-func
    new Function(
        'document', 'window', 'console',
        'setInterval', 'clearInterval', 'setTimeout', 'clearTimeout',
        script
    )(
        fauxDocument, fauxWindow, console,
        fauxSetInterval, fauxClearInterval, fauxSetTimeout, fauxClearTimeout
    );

    // Simule un clic sur une pastille de filtre par service (filtre actif).
    if (options.clickFiltre) {
        const cible = {
            getAttribute: function (nom) { return nom === 'data-service-filtre' ? options.clickFiltre : null; },
        };
        filtres.ecouteurs.forEach(function (fn) {
            fn({ target: { closest: function () { return cible; } } });
        });
    }

    const ticks = Number(options.tickBanniere) || 0;
    for (let t = 0; t < ticks; t += 1) {
        intervalles
            .filter(function (i) { return i.actif && i.ms >= 7000 && i.ms <= 9000; })
            .forEach(function (i) {
                if (i.unique) i.actif = false;
                i.fn();
            });
    }

    let rapport = '';
    if (options.rapportBannieres) {
        rapport = '<!--BANNIERES-->' + JSON.stringify(rapportBannieres(corps));
    }
    let rapportP = '';
    if (options.rapportPundus) {
        const api = fauxWindow.FabBoardMissionsPundus || null;
        rapportP = '<!--PUNDUS-->' + JSON.stringify(api ? rapportPundus(api, missions) : null);
    }
    return '<!--RESUME-->' + htmlResume + '<!--CORPS-->' + htmlCorps
        + '<!--FILTRES-->' + (filtresHidden ? '' : htmlFiltres) + rapport + rapportP;
}

// Rapport des fonctions pures du grand panneau mural Pundus : classement par
// echeance, missions chaudes (urgentes ou en retard) et cycle de defilement.
function rapportPundus(api, missions) {
    const groupes = api.classerParEcheance(missions, new Date());
    const sep = api.separerChaudMural(missions);
    return {
        groupes: groupes.map(function (g) {
            return { cle: g.cle, titre: g.titre, ids: g.missions.map(function (m) { return m.id; }) };
        }),
        chaudes: sep.chaud.map(function (m) { return m.id; }),
        reste: sep.reste.map(function (m) { return m.id; }),
        cycle_541: api.calculerCycleDefilement(541, 30, 2000),
        cycle_8: api.calculerCycleDefilement(8, 30, 2000),
        cycle_0: api.calculerCycleDefilement(0, 30, 2000),
        rotation: {
            reprise: api.rangCourantRotation(['a', 'b', 'c', 'd'], 'c', 2),
            suivant: api.rangSuivantRotation(['a', 'b', 'c', 'd'], 'c', 2),
            disparue: api.rangSuivantRotation(['a', 'b', 'd'], 'c', 2),
            disparue_premiere: api.rangSuivantRotation(['b', 'c', 'd'], 'a', 0),
            reordonnee: api.rangSuivantRotation(['c', 'a', 'b', 'd'], 'c', 2),
            fin_tour: api.rangSuivantRotation(['a', 'b', 'c', 'd'], 'd', 3),
            disparue_derniere: api.rangSuivantRotation(['a', 'b', 'c'], 'd', 3),
            vide: api.rangSuivantRotation([], 'a', 0),
        },
    };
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

// Fait de Steven : une mission rattachee a un service est epinglee ; une
// mission interne epinglee sert de temoin pour le filtre « sans_externe ».
const missionsRegressionServices = [
    mission({
        id: 1, titre: 'CMIL convention épinglée', service_id: 7, service_nom: 'CMIL',
        service_couleur: '#75c4ed', depend_service_externe: 1, epingle: 1,
    }),
    mission({
        id: 2, titre: 'CMIL affiche urgente', service_id: 7, service_nom: 'CMIL',
        service_couleur: '#75c4ed', depend_service_externe: 1, priorite: 2,
    }),
    mission({
        id: 3, titre: 'Rectorat courrier épinglé', service_id: 8, service_nom: 'Rectorat',
        service_couleur: '#fea087', depend_service_externe: 1, epingle: 1,
    }),
    mission({ id: 4, titre: 'Interne épinglée', epingle: 1 }),
    mission({ id: 5, titre: 'Interne simple' }),
];

// Fixture des détails de mission : description (commentaire), dernière étape
// (note datée), auteur, échéance en retard et mission épinglée dans chaque vue.
const missionsDetails = [
    mission({
        id: 1, titre: 'CMIL détail épinglé', service_id: 7, service_nom: 'CMIL',
        service_couleur: '#75c4ed', depend_service_externe: 1, epingle: 1, priorite: 2,
        date_echeance: isoDans(-3), description: 'Commentaire CMIL à afficher',
        derniere_etape_texte: 'Note CMIL à afficher', derniere_etape_auteur_nom: 'Ada Lovelace',
    }),
    mission({
        id: 2, titre: 'Rectorat détail', service_id: 8, service_nom: 'Rectorat',
        service_couleur: '#fea087', depend_service_externe: 1, statut: 'en_cours',
        date_echeance: isoDans(3), description: 'Commentaire Rectorat à afficher',
        derniere_etape_texte: 'Note Rectorat à afficher', derniere_etape_auteur_nom: 'Grace Hopper',
    }),
    mission({
        id: 3, titre: 'Interne détail épinglé', epingle: 1, priorite: 1,
        description: 'Commentaire interne à afficher',
        derniere_etape_texte: 'Note interne à afficher', derniere_etape_auteur_nom: 'Linus Torvalds',
    }),
    mission({
        id: 4, titre: 'Interne simple détail',
        description: 'Commentaire simple à afficher',
        derniere_etape_texte: 'Note simple à afficher', derniere_etape_auteur_nom: 'Ada Lovelace',
    }),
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
    // Auteur de la derniere etape : initiales, anneau et nom en infobulle.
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
    // Hote interne Docker remplace par l'hote de la page (poste du LAN).
    etape_photo_hote_docker: {
        config: {},
        location: { hostname: '192.168.1.65' },
        data: { fabtrack_url: 'http://host.docker.internal:5655' },
        missions: [
            mission({
                id: 1,
                titre: 'Relance CMIL',
                statut: 'en_cours',
                priorite: 2,
                derniere_etape_texte: 'Relancé le service',
                derniere_etape_auteur_nom: 'Ada Lovelace',
                derniere_etape_auteur_image: '/static/uploads/ada.png',
            }),
        ],
    },
    // Localhost serveur remplace lui aussi par l'hote de la page.
    etape_photo_localhost: {
        config: {},
        location: { hostname: '192.168.1.65' },
        data: { fabtrack_url: 'http://localhost:5555' },
        missions: [
            mission({
                id: 1,
                titre: 'Relance CMIL',
                statut: 'en_cours',
                priorite: 2,
                derniere_etape_texte: 'Relancé le service',
                derniere_etape_auteur_nom: 'Ada Lovelace',
                derniere_etape_auteur_image: '/static/uploads/ada.png',
            }),
        ],
    },
    // Photo du preparateur : chemin relatif Fabtrack prefixe par l'URL source.
    etape_photo_avatar: {
        config: {},
        data: { fabtrack_url: 'http://fabtrack.local:5555' },
        missions: [
            mission({
                id: 1,
                titre: 'Relance CMIL',
                statut: 'en_cours',
                priorite: 2,
                derniere_etape_texte: 'Relancé le service',
                derniere_etape_auteur_nom: 'Ada Lovelace',
                derniere_etape_auteur_image: '/static/uploads/ada.png',
            }),
        ],
    },
    // Source choisie dans le widget : son URL propre sert de base.
    etape_photo_source: {
        config: { source_id: 2 },
        source_id: 2,
        source: { source_url: 'http://10.0.0.5:5555' },
        data: { fabtrack_url: 'http://autre-source.local:5555' },
        missions: [
            mission({
                id: 1,
                titre: 'Relance CMIL',
                statut: 'en_cours',
                priorite: 2,
                derniere_etape_texte: 'Relancé le service',
                derniere_etape_auteur_nom: 'Ada Lovelace',
                derniere_etape_auteur_image: '/static/uploads/ada.png',
            }),
        ],
    },
    // URL absolue gardee telle quelle, sans prefixe.
    etape_photo_absolue: {
        config: {},
        data: { fabtrack_url: 'http://fabtrack.local:5555' },
        missions: [
            mission({
                id: 1,
                titre: 'Relance CMIL',
                statut: 'en_cours',
                derniere_etape_texte: 'Relancé le service',
                derniere_etape_auteur_nom: 'Ada Lovelace',
                derniere_etape_auteur_image: 'https://cdn.example.org/ada.png',
            }),
        ],
    },
    // Photo absente : repli sur les initiales et le code couleur.
    etape_sans_photo: {
        config: {},
        data: { fabtrack_url: 'http://fabtrack.local:5555' },
        missions: [
            mission({
                id: 1,
                titre: 'Relance CMIL',
                statut: 'en_cours',
                derniere_etape_texte: 'Relancé le service',
                derniere_etape_auteur_nom: 'Ada Lovelace',
                derniere_etape_auteur_image: '',
            }),
        ],
    },
    etape_texte_long: {
        config: {},
        missions: [
            mission({
                id: 1,
                titre: 'Relance CMIL',
                statut: 'en_cours',
                derniere_etape_texte: 'Prévoir une copie du courrier au recteur et relancer le secrétariat du lycée pour obtenir le retour signé avant la fin de la semaine prochaine',
                derniere_etape_auteur_nom: 'Ada Lovelace',
            }),
        ],
    },
    // Filtre des dependances externes et regroupement par service.
    filtre_externes: {
        config: { filtre_dependances: 'externes' },
        missions: [
            mission({
                id: 1, titre: 'Rapport CMIL', service_id: 7, service_nom: 'CMIL',
                service_couleur: '#75c4ed', priorite: 2, depend_service_externe: 1,
            }),
            mission({ id: 2, titre: 'Atelier interne' }),
            mission({
                id: 3, titre: 'Brochure Rectorat', statut: 'en_cours', service_id: 8,
                service_nom: 'Rectorat', service_couleur: '#fea087', depend_service_externe: 1,
            }),
            mission({
                id: 4, titre: 'Relance CMIL', service_id: 7, service_nom: 'CMIL',
                service_couleur: '#75c4ed', depend_service_externe: 1,
            }),
        ],
    },
    filtre_sans_externe: {
        config: { filtre_dependances: 'sans_externe' },
        missions: missionsMixte,
    },
    filtre_externes_vide: {
        config: { filtre_dependances: 'externes' },
        missions: [mission({ id: 1, titre: 'Atelier interne' })],
    },
    filtre_externes_prioritaire_sur_legacy: {
        config: { filtre_dependances: 'externes', afficher_dependances: false },
        missions: missionsMixte,
    },
    filtre_inconnu_retombe_sur_toutes: {
        config: { filtre_dependances: 'inconnu' },
        missions: missionsMixte,
    },
    filtre_externes_nombre_max: {
        config: { filtre_dependances: 'externes', nombre_max: 1 },
        missions: [
            mission({ id: 1, titre: 'CMIL un', service_id: 7, service_nom: 'CMIL' }),
            mission({ id: 2, titre: 'CMIL deux', service_id: 7, service_nom: 'CMIL' }),
            mission({ id: 3, titre: 'Rectorat un', service_id: 8, service_nom: 'Rectorat' }),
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
    // Nombre de missions chaudes réglable (1 à 3) : le reste passe au tableau.
    nombre_chaudes_1: {
        config: { nombre_chaudes: 1 },
        missions: [
            mission({ id: 1, titre: 'Épingle un', epingle: 1 }),
            mission({ id: 2, titre: 'Épingle deux', epingle: 1, priorite: 2 }),
            mission({ id: 3, titre: 'Épingle trois', epingle: 1, priorite: 1 }),
            mission({ id: 4, titre: 'Épingle quatre', epingle: 1, date_echeance: isoDans(2) }),
        ],
    },
    nombre_chaudes_2: {
        config: { nombre_chaudes: 2 },
        missions: [
            mission({ id: 1, titre: 'Épingle un', epingle: 1 }),
            mission({ id: 2, titre: 'Épingle deux', epingle: 1, priorite: 2 }),
            mission({ id: 3, titre: 'Épingle trois', epingle: 1, priorite: 1 }),
            mission({ id: 4, titre: 'Épingle quatre', epingle: 1, date_echeance: isoDans(2) }),
        ],
    },
    nombre_chaudes_borne: {
        config: { nombre_chaudes: 9 },
        missions: [
            mission({ id: 1, titre: 'Épingle un', epingle: 1 }),
            mission({ id: 2, titre: 'Épingle deux', epingle: 1 }),
            mission({ id: 3, titre: 'Épingle trois', epingle: 1 }),
            mission({ id: 4, titre: 'Épingle quatre', epingle: 1 }),
        ],
    },
    // Filtre par service : pastilles défilantes avec compteurs.
    pastilles_services: {
        config: {},
        missions: [
            mission({ id: 1, titre: 'CMIL un', service_id: 7, service_nom: 'CMIL', service_couleur: '#75c4ed' }),
            mission({ id: 2, titre: 'CMIL deux', service_id: 7, service_nom: 'CMIL', service_couleur: '#75c4ed' }),
            mission({ id: 3, titre: 'Rectorat un', service_id: 8, service_nom: 'Rectorat', service_couleur: '#fea087' }),
            mission({ id: 4, titre: 'Interne', service_id: 0, service_nom: '' }),
        ],
    },

    // Détails d'une mission (commentaire, note/étape, auteur) et épingle dans
    // tous les filtres : Toutes, externes (groupé), sans externe, et pastille
    // de service active.
    details_toutes: {
        config: {},
        missions: missionsDetails,
    },
    details_externes: {
        config: { filtre_dependances: 'externes' },
        missions: missionsDetails,
    },
    details_sans_externe: {
        config: { filtre_dependances: 'sans_externe' },
        missions: missionsDetails,
    },
    details_retard: {
        config: { nombre_chaudes: 1 },
        missions: missionsDetails,
    },
    details_filtre_service: {
        config: {},
        missions: missionsDetails,
        clickFiltre: 'id:7',
    },

    // Régression 17/12 : mission de service épinglée et rotation par groupe.
    // Deux services : CMIL (mission épinglée + mission urgente) et Rectorat
    // (mission épinglée seule). Un minuteur global masquait le bandeau du
    // Rectorat dès que le groupe CMIL tournait.
    regression_service_epinglee_externes: {
        config: { filtre_dependances: 'externes', nombre_chaudes: 3 },
        missions: missionsRegressionServices,
        tickBanniere: 0,
        rapportBannieres: true,
    },
    regression_service_epinglee_externes_rotation: {
        config: { filtre_dependances: 'externes', nombre_chaudes: 3 },
        missions: missionsRegressionServices,
        tickBanniere: 1,
        rapportBannieres: true,
    },
    regression_service_epinglee_sans_externe: {
        config: { filtre_dependances: 'sans_externe' },
        missions: missionsRegressionServices,
        tickBanniere: 0,
        rapportBannieres: true,
    },
    regression_service_epinglee_toutes: {
        config: {},
        missions: missionsRegressionServices,
    },
    regression_service_imbrique_externes: {
        config: { filtre_dependances: 'externes' },
        missions: [
            mission({
                id: 1, titre: 'Collectivité imbriquée', epingle: 1,
                service: { id: 9, nom: 'Collectivité', couleur: '#fea087' },
            }),
            mission({ id: 2, titre: 'Interne simple' }),
        ],
    },
    // Grand panneau mural : classement par échéance en trois groupes,
    // missions chaudes (urgentes ou en retard) et cycle de défilement.
    pundus_classement: {
        config: {},
        missions: [
            mission({ id: 1, titre: 'Urgente demain', priorite: 2, date_echeance: isoDans(1) }),
            mission({ id: 2, titre: 'Retard deux jours', date_echeance: isoDans(-2) }),
            mission({ id: 3, titre: "Aujourd'hui", date_echeance: isoDans(0) }),
            mission({ id: 4, titre: 'Cette semaine', date_echeance: isoDans(4) }),
            mission({ id: 5, titre: 'Plus tard datée', date_echeance: isoDans(12) }),
            mission({ id: 6, titre: 'Sans échéance urgente', priorite: 2 }),
            mission({ id: 7, titre: 'Sans échéance simple' }),
        ],
        rapportPundus: true,
    },
    // Sur une slide fixe, la rotation des missions chaudes continue : toutes
    // les missions chaudes défilent dans le même bandeau.
    regression_banniere_rotation_slide_fixe: {
        config: { filtre_dependances: 'externes', nombre_chaudes: 3 },
        missions: missionsRegressionServices,
        tickBanniere: 1,
        rotationAuto: false,
        rapportBannieres: true,
    },
};

const sortie = { scenarios: {} };
for (const nom of Object.keys(scenarios)) {
    const scenario = scenarios[nom];
    sortie.scenarios[nom] = executer(scenario.config, scenario.missions, {
        data: scenario.data,
        location: scenario.location,
        source: scenario.source,
        source_id: scenario.source_id,
        tickBanniere: scenario.tickBanniere,
        rotationAuto: scenario.rotationAuto,
        clickFiltre: scenario.clickFiltre,
        rapportBannieres: Boolean(scenario.rapportBannieres || scenario.tickBanniere !== undefined),
        rapportPundus: Boolean(scenario.rapportPundus),
    });
}

process.stdout.write(JSON.stringify(sortie));
