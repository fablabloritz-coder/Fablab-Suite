/**
 * DASHBOARD.JS v3.0 — Shared Data Store + Slides
 * Un seul fetch centralisé alimente tous les widgets.
 */

// ========== STATE ==========
let slides = [];
let currentSlideIndex = 0;
let slideTimer = null;
let clockTimer = null;
let serverTimeOffset = 0;  // ms: serverTime - clientTime
let isOverrideActive = false;
let overrideState = null;
let overridePollTimer = null;
let currentEcran = 1;  // 1 = /, 2 = /ecran/2

/** Normalise une valeur d'écran (chaîne, nombre, absente) en 1 ou 2. */
const ecranDe = (valeur) => (Number(valeur) === 2 ? 2 : 1);

// ========== SHARED DATA STORE ==========
const FabBoardStore = {
    /** Données issues de /api/dashboard/data */
    data: null,
    /** Vrai si le dernier chargement de /api/dashboard/data a echoue. */
    dashboardError: false,
    /** Données par source : { sourceId: data } */
    sourceData: {},
    /** Données météo par ville : { ville: data } */
    meteoData: {},
    /** Intervalle de rafraîchissement (secondes) */
    refreshInterval: 30,
    /** IDs de sources utilisées par les widgets courants */
    _sourceIds: new Set(),
    /** Villes météo utilisées par les widgets courants */
    _meteoVilles: new Set(),
    _timer: null,

    /** Initialise le store : charge le refresh_interval puis fetch tout. */
    async init() {
        try {
            const resp = await fetch('/api/display/config');
            const params = await resp.json();
            if (params.refresh_interval) {
                this.refreshInterval = Math.max(10, parseInt(params.refresh_interval) || 30);
            }
        } catch (e) { /* default 30s */ }

        await this.fetchAll();
        this._startLoop();
    },

    /** Enregistre un source_id à pré-charger. */
    registerSource(id) { if (id) this._sourceIds.add(id); },

    /** Enregistre une ville météo à pré-charger. */
    registerMeteo(ville) { if (ville) this._meteoVilles.add(ville); },

    /** Collecte les source_ids et villes depuis les widgets de toutes les slides. */
    collectFromSlides(allSlides) {
        this._sourceIds.clear();
        this._meteoVilles.clear();
        for (const slide of allSlides) {
            for (const w of (slide.widgets || [])) {
                const cfg = JSON.parse(w.config_json || '{}');
                if (cfg.source_id) this._sourceIds.add(cfg.source_id);
                if (w.widget_code === 'meteo' && !cfg.source_id) {
                    this._meteoVilles.add(cfg.ville || 'Nancy, FR');
                }
            }
        }
    },

    /** Charge toutes les données en une seule passe. */
    async fetchAll() {
        const promises = [];

        // 1) Données dashboard principales
        promises.push(
            fetch('/api/dashboard/data')
                .then(r => {
                    if (!r.ok) throw new Error(`HTTP ${r.status}`);
                    return r.json();
                })
                .then(d => {
                    this.data = d;
                    this.dashboardError = false;
                    hideDataUnavailable();
                })
                .catch(e => {
                    this.dashboardError = true;
                    console.error('Store: erreur dashboard/data', e);
                })
        );

        // 2) Données par source
        for (const sid of this._sourceIds) {
            promises.push(
                fetch('/api/widget-data/' + sid)
                    .then(r => r.json())
                    .then(result => {
                        if (result.success && result.data) {
                            this.sourceData[sid] = result.data;
                        } else {
                            delete this.sourceData[sid];
                        }
                    })
                    .catch(e => {
                        delete this.sourceData[sid];
                        console.error('Store: erreur source', sid, e);
                    })
            );
        }

        // 3) Météo par ville
        for (const ville of this._meteoVilles) {
            promises.push(
                fetch('/api/meteo?ville=' + encodeURIComponent(ville))
                    .then(r => r.json())
                    .then(result => {
                        if (result.success && result.data) {
                            this.meteoData[ville] = result.data;
                        }
                    })
                    .catch(e => console.error('Store: erreur meteo', ville, e))
            );
        }

        await Promise.all(promises);

        // Notifier tous les widgets
        document.dispatchEvent(new CustomEvent('fabboard:refresh'));

        if (this.dashboardError) {
            showDataUnavailable();
            // Les widgets qui restent sur « Chargement… » recoivent un etat
            // d'erreur explicite (le bouton « Réessayer » reste disponible).
            setTimeout(afficherErreurChargementWidgets, 0);
        }
    },

    /** Raccourci : clé depuis data principale. */
    get(key) { return this.data ? this.data[key] : null; },

    /** Raccourci : données d'une source. */
    getSource(sid) { return this.sourceData[sid] || null; },

    /** Raccourci : données météo d'une ville. */
    getMeteo(ville) { return this.meteoData[ville] || null; },

    _startLoop() {
        if (this._timer) clearInterval(this._timer);
        this._timer = setInterval(() => this.fetchAll(), this.refreshInterval * 1000);
    }
};
window.FabBoardStore = FabBoardStore;

// ========== INIT ==========
document.addEventListener('DOMContentLoaded', async () => {
    // Écran de cette fenêtre : `/` = écran 1, `/ecran/2` = second écran.
    const containerEl = document.getElementById('dashboard-container');
    currentEcran = ecranDe(containerEl?.dataset.ecran);

    // Plateau Pundus : appliquer l'échelle dès le départ (classe posée par le
    // serveur), avant même la réponse de /api/theme, pour éviter un saut visuel.
    appliquerEchellePundus();

    // Démarrer l'horloge globale : attendre la synchronisation serveur pour
    // que le premier affichage des widgets utilise déjà l'heure du serveur.
    await startClockTimer();

    // Charger le thème
    await loadThemeSettings();

    const boutonReessayer = document.getElementById('data-unavailable-retry');
    if (boutonReessayer) boutonReessayer.addEventListener('click', retryDataUnavailable);

    // Charger les slides
    await loadSlides();

    if (slides.length > 0) {
        // Collecter les sources nécessaires et initialiser le store
        FabBoardStore.collectFromSlides(slides);
        await FabBoardStore.init();

        // Vérifier l'override plein écran avant de lancer le cycle.
        await refreshDisplayOverride();
        if (!isOverrideActive) {
            await startSlideCycle();
        }
    } else {
        showEmptyState();
        await refreshDisplayOverride();
    }

    startDisplayOverridePolling();
});

async function startClockTimer() {
    if (clockTimer) clearInterval(clockTimer);
    await syncServerTime();
    updateClock();
    clockTimer = setInterval(updateClock, 1000);
    // Re-synchroniser avec le serveur toutes les 5 minutes
    setInterval(syncServerTime, 5 * 60 * 1000);
}

async function syncServerTime() {
    try {
        const before = Date.now();
        const resp = await fetch('/api/server-time');
        const after = Date.now();
        const data = await resp.json();
        const rtt = after - before;
        // Estimer l'heure du serveur au moment de la réception
        serverTimeOffset = data.timestamp * 1000 - (before + rtt / 2);
    } catch (e) {
        console.warn('Impossible de synchroniser l\'heure serveur:', e);
    }
}

function getServerNow() {
    return new Date(Date.now() + serverTimeOffset);
}

// État de rotation partagé avec les widgets : « fixe » quand une seule slide
// est affectée à l'écran ou quand l'écran de pause/override est actif, afin de
// suspendre le défilement automatique des listes.
window.FabBoardRotationAuto = false;

function appliquerEtatRotationAuto(force) {
    const auto = typeof force === 'boolean' ? force : (slides.length > 1 && !isOverrideActive);
    const change = window.FabBoardRotationAuto !== auto;
    window.FabBoardRotationAuto = auto;
    if (document.body) {
        document.body.dataset.slideRotation = auto ? 'auto' : 'fixe';
    }
    if (change && typeof CustomEvent === 'function') {
        document.dispatchEvent(new CustomEvent('fabboard:rotation', { detail: { auto: auto } }));
    }
}

// ── Horloge : formatage unique pour tous les widgets (premier affichage et tick)
function formatHorlogeParts(now, formatHoraire, showSeconds) {
    const heures24 = now.getHours();
    const minutes = String(now.getMinutes()).padStart(2, '0');
    const secondes = String(now.getSeconds()).padStart(2, '0');
    if (formatHoraire === '12h') {
        const heures12 = heures24 % 12 || 12;
        return {
            heure: String(heures12).padStart(2, '0') + ':' + minutes + (showSeconds ? ':' + secondes : ''),
            periode: heures24 < 12 ? 'AM' : 'PM'
        };
    }
    return {
        heure: String(heures24).padStart(2, '0') + ':' + minutes + (showSeconds ? ':' + secondes : ''),
        periode: ''
    };
}

function formatHorlogeDate(now) {
    return now.toLocaleDateString('fr-FR', {
        weekday: 'long',
        day: 'numeric',
        month: 'long'
    }).toLocaleLowerCase('fr-FR');
}

function appliquerHeureHorloge(el, now) {
    // Pundus : chiffres groupés + bascule de la minute (couche pundus-animations.js).
    // Le style Classique garde exactement l'écriture d'origine ci-dessous.
    if (window.PundusAnim && window.PundusAnim.actif() && window.PundusAnim.majHorloge) {
        window.PundusAnim.majHorloge(el, now);
        return;
    }
    const root = el.closest ? el.closest('.widget-horloge') : null;
    const formatHoraire = (root?.dataset.timeFormat || '24h').toLowerCase();
    const showSeconds = (root?.dataset.showSeconds || '1') !== '0';
    const parts = formatHorlogeParts(now, formatHoraire, showSeconds);
    el.textContent = parts.heure;
    if (parts.periode) {
        const periode = document.createElement('span');
        periode.className = 'horloge-period';
        periode.textContent = parts.periode;
        el.appendChild(periode);
    }
}

function appliquerDateHorloge(el, now) {
    const root = el.closest ? el.closest('.widget-horloge') : null;
    const showDate = (root?.dataset.showDate || '1') !== '0';
    if (!showDate) {
        el.classList.add('d-none');
        if (root) root.classList.add('horloge-sans-date');
        return;
    }
    el.classList.remove('d-none');
    if (root) root.classList.remove('horloge-sans-date');
    el.textContent = formatHorlogeDate(now);
}

window.FabBoardClock = {
    formatHeure: formatHorlogeParts,
    formatDate: formatHorlogeDate,
    appliquerHeure: appliquerHeureHorloge,
    appliquerDate: appliquerDateHorloge
};

// ========== THÈME ==========
// Plateau Pundus : 1600×900 px de dessin, mis à l'échelle d'un bloc.
// Échelle = min(largeur / 1600, hauteur / 900) ; le style Classique n'utilise
// pas ces variables et garde exactement sa mise en page d'origine.
const PUNDUS_LARGEUR = 1600;
const PUNDUS_HAUTEUR = 900;

function appliquerEchellePundus() {
    const body = document.body;
    if (!body) return null;
    const styleBody = body.style;
    if (!body.classList.contains('pundus')) {
        styleBody.removeProperty('--p-scale');
        styleBody.removeProperty('--p-offx');
        styleBody.removeProperty('--p-offy');
        return null;
    }
    const largeur = window.innerWidth || document.documentElement.clientWidth || PUNDUS_LARGEUR;
    const hauteur = window.innerHeight || document.documentElement.clientHeight || PUNDUS_HAUTEUR;
    // Le bandeau d'état non bloquant reste au-dessus du plateau : on lui
    // réserve sa hauteur pour ne pas recouvrir les widgets.
    let bandeau = 0;
    if (body.classList.contains('status-banner-active')) {
        const banner = document.getElementById('status-banner');
        if (banner && !banner.hidden) bandeau = banner.offsetHeight || 0;
    }
    const hauteurDispo = Math.max(1, hauteur - bandeau);
    const echelle = Math.min(largeur / PUNDUS_LARGEUR, hauteurDispo / PUNDUS_HAUTEUR);
    const offx = (largeur - PUNDUS_LARGEUR * echelle) / 2;
    const offy = bandeau + (hauteurDispo - PUNDUS_HAUTEUR * echelle) / 2;
    styleBody.setProperty('--p-scale', String(echelle));
    styleBody.setProperty('--p-offx', offx.toFixed(2) + 'px');
    styleBody.setProperty('--p-offy', offy.toFixed(2) + 'px');
    return { echelle, offx, offy, bandeau };
}

window.addEventListener('resize', () => {
    appliquerEchellePundus();
    placeVisibleWebpageFrames();
});

async function loadThemeSettings() {
    try {
        const response = await apiCall('/api/theme');
        const theme = response.data || {};
        const stylePundus = theme.style !== 'classique';

        // Style global : Pundus (défaut) ou Classique (stable).
        document.body.classList.toggle('pundus', stylePundus);
        appliquerEchellePundus();

        // Appliquer le mode (clair/sombre) à tout le tableau de bord.
        document.body.classList.toggle('light-mode', theme.mode === 'light');
        // Verre & halo et Pundus : le fond de page suit le thème global.
        document.body.classList.toggle('vh-clair', theme.mode === 'light');
        
        // Appliquer les couleurs personnalisées
        const root = document.documentElement;
        root.style.setProperty('--primary-color', theme.couleur_primaire);
        root.style.setProperty('--secondary-color', theme.couleur_secondaire);
        root.style.setProperty('--success-color', theme.couleur_succes);
        root.style.setProperty('--danger-color', theme.couleur_danger);
        root.style.setProperty('--warning-color', theme.couleur_warning);
        root.style.setProperty('--info-color', theme.couleur_info);
        
    } catch (error) {
        // Le thème est cosmétique : les slides restent la source de vérité.
        // Pas de message global ici, sinon une seule réponse abîmée masquerait
        // un tableau de bord qui fonctionne.
    }

    // Charger les paramètres (police, etc.)
    try {
        const params = await fetch('/api/display/config').then(r => r.json());
        const police = params.police_dashboard || params.font_family || 'inter';
        const FONT_MAP = {
            inter: "'Inter', sans-serif",
            roboto: "'Roboto', sans-serif",
            poppins: "'Poppins', sans-serif",
            montserrat: "'Montserrat', sans-serif",
            opensans: "'Open Sans', sans-serif",
            sourcesans: "'Source Sans 3', sans-serif",
            orbitron: "'Orbitron', sans-serif",
            rajdhani: "'Rajdhani', sans-serif",
        };
        const fontValue = FONT_MAP[police] || FONT_MAP.inter;
        document.documentElement.style.setProperty('--app-font-family', fontValue);
        // Pundus impose ses trois polices locales ; la police Classique ne
        // s'applique qu'au style Classique.
        if (document.body.classList.contains('pundus')) {
            document.body.style.removeProperty('font-family');
        } else {
            document.body.style.fontFamily = fontValue;
        }

        applyScreenOrientation(params[`ecran_${currentEcran}_orientation`] || 'paysage');

        // Animations Pundus : réglage « Animations réduites » et transition des
        // diapos (fondu par défaut, glisse, papier tourné ou aucune). Le style
        // Classique les ignore : son rendu reste identique.
        const animationsReduites = String(params.animations_reduites || '0') === '1';
        document.body.classList.toggle('anim-reduit', animationsReduites);
        const transitions = ['fondu', 'glisse', 'papier', 'aucune'];
        const transition = String(params.transition_slides || '').trim().toLowerCase();
        document.body.dataset.transitionSlides = transitions.includes(transition) ? transition : 'fondu';
    } catch (e) { /* default Inter */ }
}

// ========== ORIENTATION ==========
/**
 * Applique l'orientation réglée pour cet écran.
 *
 * La rotation est faite dans FabBoard (l'écran reste en paysage côté OS) et
 * s'applique au <body> : l'overlay pause et le calque des iframes suivent.
 * Les valeurs viennent de `/api/display/config` (`ecran_1_orientation`, etc.).
 */
function applyScreenOrientation(orientation) {
    document.body.classList.remove('screen-portrait', 'screen-portrait-inverse');
    if (orientation === 'portrait') {
        document.body.classList.add('screen-portrait');
    } else if (orientation === 'portrait_inverse') {
        document.body.classList.add('screen-portrait-inverse');
    }
}

// ========== SLIDES ==========
async function loadSlides() {
    try {
        // Le serveur applique le planning (jours, plage, priorité) et la slide
        // de repli de cet écran : le cycle reçu est directement affichable.
        const response = await apiCall(`/api/display/slides?ecran=${currentEcran}`);
        slides = (response.data || []).filter(s => s.actif === 1);
        hideDataUnavailable();
        return true;
    } catch (error) {
        showDataUnavailable();
        return false;
    }
}

// ========== DONNÉES INDISPONIBLES ==========
function showDataUnavailable() {
    const box = document.getElementById('data-unavailable');
    if (box) box.hidden = false;
}

function hideDataUnavailable() {
    const box = document.getElementById('data-unavailable');
    if (box) box.hidden = true;
}

function afficherErreurChargementWidgets() {
    if (!FabBoardStore.dashboardError || FabBoardStore.data) return;
    document.querySelectorAll('.dashboard-widget').forEach(cellule => {
        if (!cellule.querySelector('.spinner-border, .missions-chargement, .widget-empty--inline, .dep-vide, .pm-loading, .pt-loading, .pm-week, .pt-date')) return;
        cellule.innerHTML = `
            <div class="widget-error">
                <i class="bi bi-exclamation-triangle" style="font-size: 2rem; color: #fbbf24;"></i>
                <p><strong>Données indisponibles</strong></p>
                <small>Impossible de charger les données du tableau de bord. Cliquez sur « Réessayer ».</small>
            </div>
        `;
    });
}

async function retryDataUnavailable() {
    const bouton = document.getElementById('data-unavailable-retry');
    if (!bouton || bouton.disabled) return;
    bouton.disabled = true;
    bouton.textContent = 'Chargement…';
    try {
        await loadThemeSettings();
        const ok = await loadSlides();
        if (!ok) return;
        if (slides.length === 0) {
            showEmptyState();
            return;
        }
        // Reprise sur place : mêmes slides, même écran, aucun rechargement.
        FabBoardStore.collectFromSlides(slides);
        await FabBoardStore.init();
        if (!isOverrideActive) await startSlideCycle();
    } finally {
        bouton.disabled = false;
        bouton.textContent = 'Réessayer';
    }
}

function showEmptyState() {
    appliquerEtatRotationAuto(false);
    const container = document.getElementById('dashboard-container');
    const autreEcran = currentEcran === 1 ? 2 : 1;
    const autreUrl = autreEcran === 1 ? '/' : '/ecran/' + autreEcran;
    container.innerHTML = `
        <div class="empty-state">
            <i class="bi bi-tv" style="font-size: 4rem; color: var(--primary-color);"></i>
            <h2>Aucune slide affectée à l'écran ${currentEcran}</h2>
            <p>
                Affectez des slides à cet écran dans
                <a href="/slides">Configuration → Slides</a>,
                ou ouvrez <a href="${autreUrl}">l'écran ${autreEcran}</a>.
            </p>
        </div>
    `;
}

// ========== CYCLE DES SLIDES ==========
async function startSlideCycle() {
    if (isOverrideActive) {
        return;
    }
    if (slideTimer) clearTimeout(slideTimer);
    await displayCurrentSlide();

    const currentSlide = slides[currentSlideIndex] || { temps_affichage: 30 };
    slideTimer = setTimeout(() => {
        nextSlide();
    }, currentSlide.temps_affichage * 1000);
}

async function reloadSlidesAfterCycle() {
    var currentSlide = slides[currentSlideIndex];
    var previousSlideId = currentSlide ? currentSlide.id : undefined;
    await loadSlides();
    pruneWebpageFrames(slides);

    if (slides.length === 0) {
        showEmptyState();
        return false;
    }

    // Re-collecter les sources depuis les nouvelles slides et rafraîchir le store
    FabBoardStore.collectFromSlides(slides);
    await FabBoardStore.fetchAll();

    if (previousSlideId) {
        const index = slides.findIndex((s) => s.id === previousSlideId);
        currentSlideIndex = index >= 0 ? index : 0;
    }

    if (currentSlideIndex >= slides.length) {
        currentSlideIndex = 0;
    }

    return true;
}

async function nextSlide() {
    if (slideTimer) clearTimeout(slideTimer);

    if (isOverrideActive) {
        return;
    }

    if (slides.length === 0) {
        showEmptyState();
        return;
    }

    const isEndOfCycle = (currentSlideIndex + 1) >= slides.length;
    if (isEndOfCycle) {
        try {
            const ok = await reloadSlidesAfterCycle();
            if (!ok) return;
        } catch (error) {
            console.error('Erreur rechargement des slides apres cycle:', error);
        }
    }

    currentSlideIndex = (currentSlideIndex + 1) % slides.length;

    const container = document.getElementById('dashboard-container');
    hideWebpageFrames();

    const programmerSuivante = () => {
        const currentSlide = slides[currentSlideIndex] || { temps_affichage: 30 };
        slideTimer = setTimeout(() => {
            nextSlide();
        }, currentSlide.temps_affichage * 1000);
    };

    // Pundus : transition choisie dans les paramètres (fondu par défaut, glisse,
    // papier tourné ou aucune), par calque + opacité/translation/rotation.
    if (window.PundusAnim && window.PundusAnim.actif() && window.PundusAnim.transitionner) {
        window.PundusAnim.transitionner(document.body.dataset.transitionSlides || 'fondu', async () => {
            await displayCurrentSlide();
        }).then(programmerSuivante, programmerSuivante);
        return;
    }

    // Classique : fondu d'origine (inchangé).
    container.classList.add('slide-transition');

    setTimeout(async () => {
        await displayCurrentSlide();
        container.classList.remove('slide-transition');
        programmerSuivante();
    }, 500);
}

// ========== AFFICHAGE DE LA SLIDE ==========
async function displayCurrentSlide() {
    if (isOverrideActive) {
        return;
    }
    appliquerEtatRotationAuto();
    const slide = slides[currentSlideIndex];
    const container = document.getElementById('dashboard-container');

    // Gabarit « Mural Pundus » : décor de feuilles et marges du plateau,
    // uniquement sur cette slide (les autres gabarits ne changent pas).
    const estMuralPundus = slide.layout_code === 'mural_pundus';
    container.classList.toggle('slide-mural-pundus', estMuralPundus);
    if (container.dataset) container.dataset.layoutCode = slide.layout_code || '';
    
    // Appliquer le fond de slide
    container.classList.remove('slide-bg-color', 'slide-bg-image');
    container.style.removeProperty('background-color');
    container.style.removeProperty('background-image');
    container.style.removeProperty('background');
    
    const fondType = slide.fond_type || 'defaut';
    const fondValeur = slide.fond_valeur || '';
    if (fondType === 'couleur' && fondValeur) {
        container.classList.add('slide-bg-color');
        container.style.backgroundColor = fondValeur;
    } else if (fondType === 'image' && fondValeur) {
        container.classList.add('slide-bg-image');
        container.style.backgroundImage = 'url(' + fondValeur + ')';
    }
    
    // Parser la grille layout
    hideWebpageFrames();
    const grille = JSON.parse(slide.grille_json);
    // Largeurs de colonnes et hauteurs de lignes personnalisées par slide.
    // Sans configuration, les colonnes restent égales et les lignes suivent
    // le ratio historique des gabarits large_top_*.
    const colTracks = getLayoutTracksAffichees(slide, 'cols', slide.colonnes);
    const rowTracks = getLayoutTracksAffichees(slide, 'rows', slide.lignes);

    const gridStyle = estMuralPundus
        ? `
        grid-template-columns: ${layoutTracksToGrid(colTracks)};
        grid-template-rows: ${layoutTracksToGrid(rowTracks)};
        gap: 14px;
        padding: 54px 22px 20px 26px;
    `
        : `
        grid-template-columns: ${layoutTracksToGrid(colTracks)};
        grid-template-rows: ${layoutTracksToGrid(rowTracks)};
        gap: 0.8rem;
        padding: 0.8rem;
    `;
    
    // Afficher les placeholders loading : seules les cases utiles sont créées.
    // Les widgets visibles remplissent les premières cases du gabarit dans
    // l'ordre de lecture ; une case libérée par un widget masqué est retirée
    // du rendu (pas de panneau vide, pas de trou entre deux widgets).
    const totalCols = grille.reduce((max, pos) => Math.max(max, pos.x + pos.w), 1);
    const totalRows = grille.reduce((max, pos) => Math.max(max, pos.y + pos.h), 1);
    const widgetsVisibles = widgetsVisiblesOrdonnes(slide);
    const casesAffichees = etendreDerniereCase(
        grille.slice(0, widgetsVisibles.length).map((pos, index) => ({
            pos, index, widgetData: widgetsVisibles[index],
        })),
        totalCols, totalRows
    );
    container.innerHTML = `
        <div class="dashboard-grid" style="${gridStyle}">
            ${casesAffichees.map(({pos, index}) => {
                const style = `
                    grid-column: ${pos.x + 1} / span ${pos.w};
                    grid-row: ${pos.y + 1} / span ${pos.h};
                `;
                const plein = pos.x === 0 && pos.y === 0 && pos.w === totalCols && pos.h === totalRows;
                return `
                    <div class="dashboard-widget" style="${style}" data-position="${index}" data-vh-variant="${plein ? 'plein' : 'carte'}">
                        <div class="spinner-border text-primary" role="status"></div>
                    </div>
                `;
            }).join('')}
        </div>
        
        <!-- Indicateur de slide -->
        <div class="slide-indicator">
            ${slides.map((s, i) => `
                <span class="slide-dot ${i === currentSlideIndex ? 'active' : ''}"></span>
            `).join('')}
        </div>
    `;
    // Pundus : si une transition de diapo est en cours, le calque de sortie
    // (ancienne grille) revient sur le plateau au-dessus des chargements.
    if (window.PundusAnim && window.PundusAnim.restaurerCalque) window.PundusAnim.restaurerCalque();
    
    // Rendre tous les widgets en parallèle
    const renderPromises = [];
    for (const {index, widgetData} of casesAffichees) {
        const widgetElement = container.querySelector(`[data-position="${index}"]`);
        const cfg = JSON.parse(widgetData.config_json || '{}');
        preparerCelluleVerreHalo(widgetElement, widgetData.widget_code, cfg);
        appliquerEchelleWidget(widgetElement, cfg);

        if (widgetData.widget_code === 'webpage') {
            showWebpageFrame(slide.id, index, cfg, widgetElement);
            continue;
        }

        renderPromises.push(
            renderWidget(widgetData, slide.id, index).then(html => {
                injectWidgetHtml(widgetElement, html);
            })
        );
    }
    await Promise.all(renderPromises);
    if (FabBoardStore.dashboardError && !FabBoardStore.data) {
        afficherErreurChargementWidgets();
    }
    poserAmbiantsVerreHalo(container.querySelector('.dashboard-grid'));
    
    // Mettre à jour l'horloge immédiatement
    updateClock();

    // Pundus : décors animés (cadran, sablier, buse, rayons, bornes
    // d'échelle) et arrivée des tuiles et des cadres.
    if (window.PundusAnim && window.PundusAnim.actif()) window.PundusAnim.rejouerArrivee();
}

// ========== WIDGET PAGE WEB (iframes persistantes) ==========
// Les iframes vivent dans un calque fixe, hors de la grille reconstruite à chaque slide :
// elles ne sont donc ni détruites ni rechargées lors des changements de slide.
const webpageFrames = new Map();

function getWebpageLayer() {
    let layer = document.getElementById('webpage-layer');
    if (!layer) {
        layer = document.createElement('div');
        layer.id = 'webpage-layer';
        layer.className = 'webpage-layer';
        document.body.appendChild(layer);
    }
    return layer;
}

/**
 * Position d'un élément dans le repère local de <body>.
 *
 * `getBoundingClientRect()` renvoie des coordonnées visuelles : en mode portrait
 * le body est tourné, ces coordonnées ne sont donc plus celles du calque des
 * iframes (fixé dans le body). La chaîne `offsetParent` reste en coordonnées
 * locales, identiques en paysage et en portrait.
 */
function localOffset(el) {
    let x = 0;
    let y = 0;
    let node = el;
    while (node && node !== document.body) {
        x += node.offsetLeft;
        y += node.offsetTop;
        node = node.offsetParent;
    }
    return { x, y, width: el.offsetWidth, height: el.offsetHeight };
}

function placeWebpageFrame(entry) {
    if (!entry.cell || !entry.cell.isConnected) return;
    const box = localOffset(entry.cell);
    const s = entry.iframe.style;
    s.left = box.x + 'px';
    s.top = box.y + 'px';
    s.width = box.width + 'px';
    s.height = box.height + 'px';
    s.visibility = 'visible';
}

function placeVisibleWebpageFrames() {
    webpageFrames.forEach(placeWebpageFrame);
}

/** Widgets visibles de la slide, dans l'ordre de lecture de leurs positions.
 *  Les widgets masqués (ex. Menu de la semaine tant que Pronote est clos) sont
 *  déjà retirés par le serveur : on compacte les suivants pour qu'ils remontent
 *  dans les premières cases du gabarit, sans trou ni panneau vide. */
function widgetsVisiblesOrdonnes(slide) {
    return (slide.widgets || [])
        .filter(w => w && Number.isFinite(Number(w.position)))
        .slice()
        .sort((a, b) => Number(a.position) - Number(b.position));
}

/** Étend la dernière case visible sur la fin de grille libre (droite puis bas)
 *  pour occuper l'espace laissé par un widget masqué sans panneau vide. */
function etendreDerniereCase(cases, totalCols, totalRows) {
    if (!cases.length) return cases;
    const last = cases[cases.length - 1];
    const key = (x, y) => x + ',' + y;
    const occupees = new Set();
    cases.slice(0, -1).forEach(({pos}) => {
        for (let x = pos.x; x < pos.x + pos.w; x++) {
            for (let y = pos.y; y < pos.y + pos.h; y++) occupees.add(key(x, y));
        }
    });
    const libre = (x, y) => x >= 0 && y >= 0 && x < totalCols && y < totalRows && !occupees.has(key(x, y));
    let {x, y, w, h} = last.pos;
    while (x + w < totalCols) {
        let ok = true;
        for (let yy = y; yy < y + h; yy++) {
            if (!libre(x + w, yy)) { ok = false; break; }
        }
        if (!ok) break;
        w++;
    }
    while (y + h < totalRows) {
        let ok = true;
        for (let xx = x; xx < x + w; xx++) {
            if (!libre(xx, y + h)) { ok = false; break; }
        }
        if (!ok) break;
        h++;
    }
    return cases.map((c, i) => i === cases.length - 1 ? {...c, pos: {...c.pos, w, h}} : c);
}

function hideWebpageFrames() {
    webpageFrames.forEach((entry) => {
        entry.iframe.style.visibility = 'hidden';
        entry.cell = null;
    });
}

function destroyWebpageFrame(key) {
    const entry = webpageFrames.get(key);
    if (!entry) return;
    if (entry.timer) clearInterval(entry.timer);
    entry.iframe.remove();
    webpageFrames.delete(key);
}

function pruneWebpageFrames(allSlides) {
    const valid = new Set();
    allSlides.forEach((slide) => {
        widgetsVisiblesOrdonnes(slide).forEach((w, index) => {
            if (w.widget_code === 'webpage') valid.add(slide.id + ':' + index);
        });
    });
    Array.from(webpageFrames.keys()).forEach((key) => {
        if (!valid.has(key)) destroyWebpageFrame(key);
    });
}

function showWebpageFrame(slideId, position, cfg, cell) {
    const key = slideId + ':' + position;
    const url = String(cfg.page_url || '').trim();
    const refresh = Math.max(0, parseInt(cfg.rafraichir_secondes, 10) || 0);
    const refreshSec = refresh > 0 ? Math.max(5, refresh) : 0;

    const theme = (cfg.theme === 'clair' || cfg.theme === 'light') ? 'clair' : 'sombre';
    cell.classList.remove('fs-widget-theme-clair', 'fs-widget-theme-sombre');
    cell.classList.add('fs-widget-theme-' + theme);
    cell.dataset.widgetTheme = theme;

    if (!/^https?:\/\//i.test(url)) {
        destroyWebpageFrame(key);
        cell.innerHTML = `
            <div class="widget-empty">
                <i class="bi bi-globe"></i>
                <p>Aucune page web configurée</p>
                <small>Saisissez une URL http(s) dans les options du widget</small>
            </div>`;
        return;
    }

    let entry = webpageFrames.get(key);
    if (entry && entry.url !== url) {
        destroyWebpageFrame(key);
        entry = null;
    }

    if (!entry) {
        const iframe = document.createElement('iframe');
        iframe.className = 'webpage-frame';
        iframe.referrerPolicy = 'no-referrer';
        iframe.setAttribute('sandbox', 'allow-scripts allow-same-origin allow-forms allow-popups');
        iframe.setAttribute('allowfullscreen', '');
        iframe.style.visibility = 'hidden';
        iframe.src = url;
        getWebpageLayer().appendChild(iframe);
        entry = { iframe, url, refresh: 0, timer: null, cell: null };
        webpageFrames.set(key, entry);
    }

    // Le rafraîchissement continue en arrière-plan, même quand la slide n'est pas affichée
    if (entry.refresh !== refreshSec) {
        if (entry.timer) clearInterval(entry.timer);
        entry.refresh = refreshSec;
        entry.timer = refreshSec > 0
            ? setInterval(() => { entry.iframe.src = entry.url; }, refreshSec * 1000)
            : null;
    }

    cell.innerHTML = '';
    entry.cell = cell;
    placeWebpageFrame(entry);
    // La grille peut encore bouger (transition de slide, mise en page)
    requestAnimationFrame(placeVisibleWebpageFrames);
    setTimeout(placeVisibleWebpageFrames, 600);
}

window.addEventListener('resize', placeVisibleWebpageFrames);

function formatResumeLabel(isoDate) {
    if (!isoDate) return '';
    const d = new Date(isoDate);
    if (Number.isNaN(d.getTime())) return '';
    return d.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
}

function showOverrideOverlay(data) {
    const overlay = document.getElementById('override-overlay');
    const videoEl = document.getElementById('override-video');
    const imgEl = document.getElementById('override-img');
    const textWrapper = document.getElementById('override-text-wrapper');
    if (!overlay) return;

    overlay.classList.remove('text-mode');

    if (data.mode === 'image' && data.image_url) {
        const isVideo = /\.(mp4|webm|ogg)(\?|$)/i.test(data.image_url);
        overlay.style.background = '#000';

        if (isVideo) {
            // Ne mettre à jour src QUE si l'URL change → la vidéo ne redémarre jamais inutilement
            if (videoEl.dataset.overrideSrc !== data.image_url) {
                videoEl.dataset.overrideSrc = data.image_url;
                videoEl.src = data.image_url;
                videoEl.load();
                videoEl.play().catch(() => {});
            }
            videoEl.style.display = 'block';
            imgEl.style.display = 'none';
        } else {
            if (imgEl.dataset.overrideSrc !== data.image_url) {
                imgEl.dataset.overrideSrc = data.image_url;
                imgEl.src = data.image_url;
            }
            imgEl.style.display = 'block';
            videoEl.style.display = 'none';
        }
        if (textWrapper) textWrapper.style.display = 'none';

    } else {
        // Mode texte
        videoEl.style.display = 'none';
        imgEl.style.display = 'none';
        if (textWrapper) textWrapper.style.display = 'flex';
        overlay.classList.add('text-mode');

        const bgColor = data.bg_color || '#0b1120';
        const textColor = data.text_color || '#f8fafc';
        const rawTextScale = Number(data.text_scale || 100);
        const safeTextScale = Number.isFinite(rawTextScale) ? Math.min(180, Math.max(70, rawTextScale)) : 100;
        const textScaleFactor = safeTextScale / 100;

        overlay.style.background = bgColor;
        if (textWrapper) {
            textWrapper.style.color = textColor;
            textWrapper.style.setProperty('--override-text-scale', textScaleFactor);
        }

        const overrideType = data.override_type || 'pause';
        const defaultTitle = overrideType === 'pause' ? 'Pause en cours' : 'FabLab indisponible';

        const badgeEl = document.getElementById('override-badge');
        const titleEl = document.getElementById('override-title');
        const msgEl = document.getElementById('override-msg');
        const resumeEl = document.getElementById('override-resume');

        if (badgeEl) {
            badgeEl.className = 'pause-override-badge';
            if (overrideType === 'pause') {
                badgeEl.classList.add('pause-override-badge-pause');
                badgeEl.textContent = 'PAUSE';
            } else if (overrideType === 'unavailable_timed') {
                badgeEl.classList.add('pause-override-badge-unavailable');
                badgeEl.textContent = 'INDISPONIBILITE AVEC HORAIRE';
            } else {
                badgeEl.classList.add('pause-override-badge-unavailable-no-time');
                badgeEl.textContent = 'INDISPONIBILITE SANS HORAIRE';
            }
        }

        if (titleEl) titleEl.textContent = data.title || defaultTitle;

        if (msgEl) {
            if (data.message) {
                msgEl.textContent = data.message;
                msgEl.style.display = '';
            } else {
                msgEl.textContent = '';
                msgEl.style.display = 'none';
            }
        }

        if (resumeEl) {
            const resume = data.resume_label || formatResumeLabel(data.resume_at);
            if (resume) {
                const prefix = overrideType === 'unavailable_timed' ? 'Réouverture prévue à' : 'Reprise prévue à';
                resumeEl.textContent = `${prefix} ${resume}`;
                resumeEl.style.display = '';
            } else {
                resumeEl.textContent = '';
                resumeEl.style.display = 'none';
            }
        }
    }

    overlay.classList.add('active');
}

function hideOverrideOverlay() {
    const overlay = document.getElementById('override-overlay');
    if (!overlay) return;
    overlay.classList.remove('active', 'text-mode');

    // Mettre la vidéo en pause (économie CPU), mais NE PAS effacer src
    // → si même vidéo au prochain affichage, pas de rechargement réseau
    const videoEl = document.getElementById('override-video');
    if (videoEl && !videoEl.paused) {
        videoEl.pause();
    }
}

async function refreshDisplayOverride() {
    // Le bandeau d'état suit le même battement que l'override prioritaire.
    refreshStatusBanner();
    try {
        const response = await fetch('/api/display/override-status', {
            headers: { 'Content-Type': 'application/json' }
        });
        if (!response.ok) {
            throw new Error('HTTP ' + response.status);
        }
        const data = await response.json();
        overrideState = data;

        if (data.active) {
            if (slideTimer) {
                clearTimeout(slideTimer);
                slideTimer = null;
            }
            isOverrideActive = true;
            appliquerEtatRotationAuto(false);
            showOverrideOverlay(data);
            return;
        }

        if (isOverrideActive) {
            isOverrideActive = false;
            hideOverrideOverlay();
            appliquerEtatRotationAuto();
            if (slides.length > 0) {
                await startSlideCycle();
            } else {
                showEmptyState();
            }
        }
    } catch (error) {
        console.error('Erreur verification override affichage:', error);
    }
}

function startDisplayOverridePolling() {
    if (overridePollTimer) clearInterval(overridePollTimer);
    overridePollTimer = setInterval(() => {
        refreshDisplayOverride();
    }, 5000);
}

// ========== BANDEAU D'ÉTAT (NON BLOQUANT) ==========
function renderStatusBanner(data) {
    const banner = document.getElementById('status-banner');
    if (!banner) return;

    const textEl = document.getElementById('status-banner-text');
    const untilEl = document.getElementById('status-banner-until');
    const active = !!(data && data.active && data.message);

    if (!active) {
        banner.hidden = true;
        document.body.classList.remove('status-banner-active');
        document.documentElement.style.removeProperty('--status-banner-height');
        appliquerEchellePundus();
        requestAnimationFrame(placeVisibleWebpageFrames);
        return;
    }

    if (textEl) textEl.textContent = data.message;
    if (untilEl) {
        untilEl.textContent = data.until_label || '';
        untilEl.hidden = !data.until_label;
    }

    banner.hidden = false;
    document.body.classList.add('status-banner-active');
    requestAnimationFrame(() => {
        document.documentElement.style.setProperty(
            '--status-banner-height', `${banner.offsetHeight}px`
        );
        appliquerEchellePundus();
        requestAnimationFrame(placeVisibleWebpageFrames);
    });
}

async function refreshStatusBanner() {
    try {
        const response = await fetch('/api/display/status-banner', {
            headers: { 'Content-Type': 'application/json' }
        });
        if (!response.ok) {
            throw new Error('HTTP ' + response.status);
        }
        renderStatusBanner(await response.json());
    } catch (error) {
        console.error('Erreur verification bandeau etat:', error);
    }
}

window.addEventListener('resize', () => {
    const banner = document.getElementById('status-banner');
    if (banner && !banner.hidden) {
        document.documentElement.style.setProperty(
            '--status-banner-height', `${banner.offsetHeight}px`
        );
    }
    requestAnimationFrame(placeVisibleWebpageFrames);
});

function renderEmptyWidget(position) {
    return `
        <div class="widget-empty">
            <i class="bi bi-inbox"></i>
            <p>Position ${position + 1}</p>
            <small>Aucun widget assigné</small>
        </div>
    `;
}

// ========== VERRE & HALO (direction retenue) ==========
const TONS_PAR_DEFAUT = {
    compteurs: 'production',
    fabtrack_stats: 'production',
    imprimantes: 'parc',
    fabtrack_missions: 'planning',
};
const TONS_ACCENT = [
    'production', 'planning', 'parc', 'accueil',
    'rouge', 'rose', 'violet', 'orange', 'brun', 'ardoise'
];

/**
 * Teinte d'un widget : le mapping par type par défaut, ou le choix explicite
 * de la modale (`accent` = auto, aucun, une des teintes de TONS_ACCENT).
 */
function resoudreTeinteWidget(widgetCode, cfg) {
    const choix = String((cfg && cfg.accent) || 'auto').trim().toLowerCase();
    if (choix === 'aucun' || choix === 'none') return '';
    if (TONS_ACCENT.includes(choix)) return choix;
    return TONS_PAR_DEFAUT[widgetCode] || '';
}

/** Pose thème de carte, code widget et teinte avant le rendu du widget. */
function preparerCelluleVerreHalo(cell, widgetCode, cfg) {
    cell.dataset.widgetCode = widgetCode || '';
    const theme = (cfg && (cfg.theme === 'clair' || cfg.theme === 'light')) ? 'clair' : 'sombre';
    cell.classList.remove('fs-widget-theme-clair', 'fs-widget-theme-sombre');
    cell.classList.add('fs-widget-theme-' + theme);
    cell.dataset.widgetTheme = theme;
    // Choix explicite du thème dans les options du widget : Pundus mural
    // l'applique (clair = papier de la maquette, sombre = variante encre).
    // Sans clé `theme` (configs existantes), le rendu de la maquette reste.
    if (cfg && Object.prototype.hasOwnProperty.call(cfg, 'theme')) {
        cell.dataset.widgetThemeChoisi = theme;
    } else {
        delete cell.dataset.widgetThemeChoisi;
    }
    const teinte = resoudreTeinteWidget(widgetCode, cfg);
    if (teinte) cell.dataset.tone = teinte;
    else delete cell.dataset.tone;
}

/**
 * Halos ambiants derrière les cartes : au plus trois, un par teinte présente
 * (complété par le bleu Production si la slide n'a qu'une seule teinte).
 */
function poserAmbiantsVerreHalo(grid) {
    if (!grid) return;
    grid.querySelectorAll('.ambient').forEach(el => el.remove());
    const cellules = Array.from(grid.querySelectorAll('.dashboard-widget'))
        .filter(cell => !cell.classList.contains('widget-slot-empty'));
    const vus = [];
    cellules.forEach(cell => {
        const teinte = cell.dataset.tone;
        if (teinte && !vus.includes(teinte)) vus.push(teinte);
    });
    const ordre = [
        'production', 'parc', 'planning', 'accueil',
        'rouge', 'rose', 'violet', 'orange', 'brun', 'ardoise'
    ];
    vus.sort((a, b) => {
        const ia = ordre.indexOf(a), ib = ordre.indexOf(b);
        return (ia < 0 ? 999 : ia) - (ib < 0 ? 999 : ib);
    });
    if (vus.length === 1 && vus[0] !== 'production') vus.push('production');
    if (!vus.length && cellules.length) vus.push('production');
    const limites = vus.slice(0, 3);
    limites.forEach(teinte => {
        const halo = document.createElement('div');
        halo.className = 'ambient ambient--' + teinte;
        halo.setAttribute('aria-hidden', 'true');
        grid.appendChild(halo);
    });
    const unique = cellules.length === 1 && cellules[0].dataset.widgetCode === 'fabtrack_missions'
        && cellules[0].dataset.vhVariant === 'plein';
    document.body.dataset.vhScene = unique ? 'missions' : 'atelier';
}

// ========== ÉCHELLE D'AFFICHAGE DES WIDGETS ==========
/**
 * Applique l'échelle d'affichage d'un widget (0,5 à 4 ; pas de 0,05 côté UI).
 * La classe widget-scale-* déclenche les règles de tailles de dashboard.css ;
 * la variable CSS --ws en style inline porte la valeur fine (ex. 1.1), qui
 * prime sur les anciennes classes fixes et suit aussi les tailles en cqw.
 */
function appliquerEchelleWidget(widgetElement, cfg) {
    const echelle = attributsEchelleWidget(cfg && cfg.echelle);
    if (echelle.echelle === 1) return;
    widgetElement.classList.add(echelle.classe);
    widgetElement.style.setProperty('--ws', echelle.ws);
}

// ========== RENDU DES WIDGETS ==========
async function renderWidget(widgetData, slideId, position) {
    const widgetCode = widgetData.widget_code;
    const config = JSON.parse(widgetData.config_json || '{}');
    const sourceId = config.source_id || null;
    const widgetId = `slide-${slideId}-pos-${position}-wid-${widgetData.id || widgetCode}`;
    
    try {
        // Récupérer le HTML du widget depuis le serveur
        const response = await fetch(`/api/widgets/${widgetCode}/render`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ config, source_id: sourceId, widget_id: widgetId })
        });
        
        if (!response.ok) {
            const errorText = await response.text();
            throw new Error(`HTTP ${response.status}: ${errorText}`);
        }
        
        const result = await response.json();
        
        if (result.success) {
            return result.html;
        } else {
            return renderWidgetError(widgetData, result.error);
        }
    } catch (error) {
        console.error(`Erreur rendu widget ${widgetCode}:`, error);
        return renderWidgetError(widgetData, error.message);
    }
}

function injectWidgetHtml(container, html) {
    container.innerHTML = html;

    // Les scripts dans innerHTML ne s'executent pas automatiquement.
    const scripts = container.querySelectorAll('script');
    scripts.forEach((scriptEl) => {
        const executable = document.createElement('script');

        for (const attr of scriptEl.attributes) {
            executable.setAttribute(attr.name, attr.value);
        }

        executable.textContent = scriptEl.textContent;
        scriptEl.parentNode.replaceChild(executable, scriptEl);
    });
}

function renderWidgetError(widgetData, errorMsg) {
    return `
        <div class="widget-error">
            <i class="bi bi-exclamation-triangle" style="font-size: 2rem; color: #fbbf24;"></i>
            <p><strong>${widgetData.widget_nom}</strong></p>
            <small>${escapeHtml(errorMsg)}</small>
        </div>
    `;
}

// ========== RAFRAÎCHISSEMENT DES WIDGETS ==========
// Le FabBoardStore gère le refresh périodique et dispatch 'fabboard:refresh'.

// ========== HORLOGE GLOBALE ==========
function updateClock() {
    const now = getServerNow();

    // Mettre à jour tous les widgets horloge présents sur la slide avec le
    // même formatage que le script d'affichage initial du template.
    document.querySelectorAll('.widget-horloge-time, .horloge-heure').forEach(el => {
        appliquerHeureHorloge(el, now);
    });
    document.querySelectorAll('.widget-horloge-date, .horloge-date').forEach(el => {
        appliquerDateHorloge(el, now);
    });
}

// ========== HELPER : API CALL ==========
async function apiCall(endpoint, options = {}) {
    try {
        const response = await fetch(endpoint, {
            headers: { 'Content-Type': 'application/json' },
            ...options
        });
        
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }
        
        const data = await response.json();
        
        if (!data.success && data.error) {
            throw new Error(data.error);
        }
        
        return data;
    } catch (error) {
        console.error(`Erreur API ${endpoint}:`, error);
        const message = (error && error.message) ? String(error.message) : '';
        const reseau = (error instanceof TypeError)
            || /failed to fetch|networkerror|load failed/i.test(message);
        if (reseau) {
            throw new Error('Impossible de joindre le serveur. Vérifiez la connexion puis réessayez.');
        }
        throw error;
    }
}

// ========== HELPER : ESCAPE HTML ==========
function escapeHtml(unsafe) {
    if (!unsafe) return '';
    return String(unsafe)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}

// ========== HELPER : TOAST ==========
function showToast(message, type = 'info') {
    console.log(`[${type.toUpperCase()}] ${message}`);
    // TODO Phase 2 : Intégrer Bootstrap Toasts
}
