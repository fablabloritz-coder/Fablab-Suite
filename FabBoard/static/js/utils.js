// FabBoard — Utilitaires JavaScript

/**
 * Lit la configuration de disposition d'une slide.
 * Accepte un objet (API récente) ou une chaîne JSON (ancienne réponse).
 */
function getLayoutConfig(slide) {
    let config = slide && slide.layout_config;
    if (typeof config === 'string') {
        try {
            config = JSON.parse(config);
        } catch (e) {
            config = {};
        }
    }
    if (!config || typeof config !== 'object' || Array.isArray(config)) {
        config = {};
    }
    return config;
}

/**
 * Retourne les fractions d'un axe (cols/rows) pour un nombre de pistes donné.
 * Des valeurs absentes ou invalides retombent sur des pistes égales, ce qui
 * conserve le rendu historique des gabarits.
 */
// Proportions par défaut du gabarit mural Pundus (colonnes 73 % / 27 %,
// lignes 22 % / 20 % / 58 %) : une personnalisation de la slide prime.
const TRACONS_MURAL_PUNDUS = {
    cols: [0.73, 0.27],
    rows: [0.22, 0.20, 0.58],
};

function getLayoutTracks(slide, axis, count) {
    const config = getLayoutConfig(slide);
    let values = config[axis];
    if (!Array.isArray(values) || values.length !== count) {
        const defautMural = slide && slide.layout_code === 'mural_pundus'
            ? TRACONS_MURAL_PUNDUS[axis] : null;
        values = Array.isArray(defautMural) && defautMural.length === count
            ? defautMural.slice()
            : Array(count).fill(1);
    }
    values = values.map(value => {
        const number = Number(value);
        return Number.isFinite(number) && number > 0 ? number : 1;
    });
    const total = values.reduce((sum, value) => sum + value, 0) || count || 1;
    return values.map(value => value / total);
}

/** Vrai si l'axe a une configuration valide et donc prime sur le ratio. */
function layoutAxisPersonnalise(slide, axis, count) {
    const values = getLayoutConfig(slide)[axis];
    // Note : le gabarit mural a des proportions par défaut, pas une
    // personnalisation enregistrée ; elles ne sont donc pas figées au glisser.
    return Array.isArray(values) && values.length === count && values.every(value => {
        const number = Number(value);
        return Number.isFinite(number) && number > 0;
    });
}

/**
 * Pistes réellement affichées : une personnalisation de lignes prime sur le
 * ratio historique des gabarits large_top_*, qui reste sinon appliqué.
 */
function getLayoutTracksAffichees(slide, axis, count) {
    const tracks = getLayoutTracks(slide, axis, count);
    if (axis !== 'rows' || layoutAxisPersonnalise(slide, axis, count)) {
        return tracks;
    }

    const ratio = parseInt(slide.layout_ratio, 10);
    if ((slide.layout_code === 'large_top_2bottom' || slide.layout_code === 'large_top_3bottom')
            && count === 2 && Number.isFinite(ratio)) {
        const large = Math.max(50, Math.min(80, ratio)) / 100;
        return [large, 1 - large];
    }
    return tracks;
}

/**
 * Construit la configuration à sauvegarder après un glisser.
 * L'axe déplacé est toujours enregistré ; l'autre axe n'est conservé que s'il
 * avait déjà une personnalisation valide, afin de ne pas figer le ratio
 * historique des lignes lors d'un simple ajustement de colonnes.
 */
function construireLayoutConfig(slide, axis, tracks) {
    const arrondir = valeur => Math.round(valeur * 10000) / 10000;
    const config = {};
    config[axis] = tracks.map(arrondir);

    const autreAxe = axis === 'cols' ? 'rows' : 'cols';
    const autreNombre = autreAxe === 'cols' ? slide.colonnes : slide.lignes;
    if (layoutAxisPersonnalise(slide, autreAxe, autreNombre)) {
        config[autreAxe] = getLayoutConfig(slide)[autreAxe].map(arrondir);
    }
    return config;
}

/** Construit la valeur CSS grid-template-* à partir de fractions. */
function layoutTracksToGrid(tracks) {
    return tracks.map(track => `${Number(track).toFixed(4)}fr`).join(' ');
}

// FabBoard — Échelle d'affichage des widgets (TV)

/** Bornes et pas de l'échelle d'affichage des widgets. */
const ECHELLE_WIDGET_MIN = 0.5;
const ECHELLE_WIDGET_MAX = 4;
const ECHELLE_WIDGET_PAS = 0.05;

/**
 * Normalise une échelle d'affichage : nombre fini entre 0,5 et 4, arrondi à
 * deux décimales. Accepte les anciennes valeurs (1, 1.25, 2, 4…), les chaînes
 * avec virgule (« 1,25 ») ou suffixe (« 1.25× »). Toute valeur invalide
 * retombe sur 1 (échelle normale).
 */
function normaliserEchelle(valeur) {
    if (valeur === null || valeur === undefined || typeof valeur === 'boolean') {
        return 1;
    }
    let texte = String(valeur).trim().toLowerCase().replace(',', '.');
    // Retire un éventuel suffixe « x » ou « × » (ex. « 1.25x »).
    if (texte.endsWith('x') || texte.endsWith('×')) {
        texte = texte.slice(0, -1).trimEnd();
    }
    if (!/^[+-]?(?:\d+(?:\.\d+)?|\.\d+)$/.test(texte)) return 1;
    const nombre = Number(texte);
    if (!Number.isFinite(nombre)) return 1;
    const borne = Math.min(ECHELLE_WIDGET_MAX, Math.max(ECHELLE_WIDGET_MIN, nombre));
    return Math.floor(borne * 100 + 0.5) / 100;
}

/**
 * Classe CSS et valeur --ws d'un widget pour une échelle donnée.
 * Retourne une classe vide et ws vide pour l'échelle normale 1×.
 */
function attributsEchelleWidget(valeur) {
    const echelle = normaliserEchelle(valeur);
    if (echelle === 1) {
        return { echelle: 1, classe: '', ws: '' };
    }
    return {
        echelle,
        classe: 'widget-scale-' + String(echelle).replace('.', '-'),
        ws: String(echelle)
    };
}

/** Formate une échelle pour l'affichage français : « 1,10× ». */
function formaterEchelle(valeur) {
    return normaliserEchelle(valeur).toFixed(2).replace('.', ',') + '×';
}

/**
 * Affiche une notification toast
 * @param {string} message - Le message à afficher
 * @param {string} type - Type : success, error, warning, info
 */
function showToast(message, type = 'info') {
    const toastContainer = document.getElementById('toast-container');
    if (!toastContainer) return;
    
    const colors = {
        success: 'bg-success',
        error: 'bg-danger',
        warning: 'bg-warning',
        info: 'bg-info'
    };
    
    const toastEl = document.createElement('div');
    toastEl.className = `toast align-items-center text-white ${colors[type] || colors.info} border-0`;
    toastEl.setAttribute('role', 'alert');
    toastEl.innerHTML = `
        <div class="d-flex">
            <div class="toast-body">${message}</div>
            <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>
        </div>
    `;
    
    toastContainer.appendChild(toastEl);
    const toast = new bootstrap.Toast(toastEl, { delay: 3000 });
    toast.show();
    
    toastEl.addEventListener('hidden.bs.toast', () => {
        toastEl.remove();
    });
}

/**
 * Formate une date ISO en format français
 * @param {string} isoString - Date au format ISO
 * @returns {string} Date formatée
 */
function formatDate(isoString) {
    if (!isoString) return '--';
    const date = new Date(isoString);
    return date.toLocaleDateString('fr-FR', {
        day: '2-digit',
        month: '2-digit',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit'
    });
}

/**
 * Formate une date ISO en format court (DD/MM à HH:MM)
 * @param {string} isoString - Date au format ISO
 * @returns {string} Date formatée
 */
function formatDateShort(isoString) {
    if (!isoString) return '--';
    const date = new Date(isoString);
    return date.toLocaleDateString('fr-FR', {
        day: '2-digit',
        month: '2-digit',
        hour: '2-digit',
        minute: '2-digit'
    });
}

/**
 * Convertit une date locale en format ISO pour SQLite
 * @param {string} localDatetime - Date du datetime-local input
 * @returns {string} Date ISO
 */
function toISOString(localDatetime) {
    if (!localDatetime) return '';
    return localDatetime.replace('T', ' ');
}

/**
 * Convertit une date ISO en format datetime-local
 * @param {string} isoString - Date ISO
 * @returns {string} Format datetime-local
 */
function toDatetimeLocal(isoString) {
    if (!isoString) return '';
    return isoString.replace(' ', 'T').substring(0, 16);
}

/**
 * Récupère la classe CSS pour un badge d'urgence
 * @param {string} niveau - Niveau d'urgence
 * @returns {string} Classe CSS
 */
function getBadgeUrgenceClass(niveau) {
    const classes = {
        'critique': 'badge-critique',
        'urgent': 'badge-urgent',
        'normal': 'badge-normal',
        'faible': 'badge-faible'
    };
    return classes[niveau] || 'badge-normal';
}

/**
 * Récupère la classe CSS pour un badge de statut
 * @param {string} statut - Statut de l'activité
 * @returns {string} Classe CSS
 */
function getBadgeStatutClass(statut) {
    const classes = {
        'en_attente': 'badge-en_attente',
        'en_cours': 'badge-en_cours',
        'termine': 'badge-termine',
        'annule': 'badge-annule'
    };
    return classes[statut] || 'badge-en_attente';
}

/**
 * Récupère le label français pour un statut
 * @param {string} statut - Statut de l'activité
 * @returns {string} Label
 */
function getStatutLabel(statut) {
    const labels = {
        'en_attente': 'En attente',
        'en_cours': 'En cours',
        'termine': 'Terminé',
        'annule': 'Annulé'
    };
    return labels[statut] || statut;
}

/**
 * Récupère le label français pour un niveau d'urgence
 * @param {string} niveau - Niveau d'urgence
 * @returns {string} Label
 */
function getUrgenceLabel(niveau) {
    const labels = {
        'auto': 'Auto',
        'critique': 'Critique',
        'urgent': 'Urgent',
        'normal': 'Normal',
        'faible': 'Faible'
    };
    return labels[niveau] || niveau;
}

/**
 * Échappe le HTML pour éviter les injections XSS
 * @param {string} text - Texte à échapper
 * @returns {string} Texte échappé
 */
function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML.replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

/**
 * Requête API générique
 * @param {string} url - URL de l'API
 * @param {string|object} methodOrOptions - Méthode HTTP (GET, POST, PUT, DELETE, PATCH) ou options directes
 * @param {object} data - Données à envoyer (optionnel)
 * @returns {Promise} Réponse JSON
 */
async function apiCall(url, methodOrOptions = {}, data = null) {
    try {
        let options = {};
        
        // Si le 2ème paramètre est une string, c'est la méthode HTTP
        if (typeof methodOrOptions === 'string') {
            options = {
                method: methodOrOptions.toUpperCase(),
                headers: {
                    'Content-Type': 'application/json'
                }
            };
            if (data) {
                options.body = JSON.stringify(data);
            }
        } else {
            // Sinon c'est l'objet options complet
            options = {
                headers: {
                    'Content-Type': 'application/json',
                    ...methodOrOptions.headers
                },
                ...methodOrOptions
            };
        }
        
        const response = await fetch(url, options);
        
        // Lire la réponse en texte d'abord pour éviter le crash JSON.parse sur du HTML
        const text = await response.text();
        let result;
        try {
            result = JSON.parse(text);
        } catch (e) {
            throw new Error(`Erreur serveur (HTTP ${response.status})`);
        }
        
        if (!response.ok) {
            throw new Error(result.error || `Erreur HTTP ${response.status}`);
        }
        
        return result;
    } catch (error) {
        console.error('API Error:', error);
        const message = (error && error.message) ? String(error.message) : '';
        const reseau = (error instanceof TypeError)
            || /failed to fetch|networkerror|load failed/i.test(message);
        if (reseau) {
            throw new Error('Impossible de joindre le serveur. Vérifiez la connexion puis réessayez.');
        }
        throw error;
    }
}
