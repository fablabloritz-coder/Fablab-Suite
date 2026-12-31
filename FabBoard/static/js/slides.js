/**
 * SLIDES.JS — Gestion de l'interface d'administration des slides
 * Phase 1.5 : Système configurable de slides
 */

// ========== HELPERS ==========
/**
 * Échappe le HTML pour éviter les injections XSS
 * Fallback si utils.js n'est pas chargé
 */
function safeEscape(str) {
    if (typeof escapeHtml !== 'undefined') {
        return escapeHtml(str);
    }
    if (!str) return '';
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

/**
 * Upload une image via /api/upload et met à jour le champ caché correspondant.
 */
function uploadImageField(fileInput, configKey) {
    const file = fileInput.files[0];
    if (!file) return;

    const formData = new FormData();
    formData.append('file', file);

    fetch('/api/upload', { method: 'POST', body: formData })
        .then(r => r.json())
        .then(result => {
            if (result.success) {
                const hidden = fileInput.closest('.mb-3').querySelector('[data-config-key="' + configKey + '"]');
                if (hidden) hidden.value = result.url;
                // Mettre à jour l'aperçu
                let preview = fileInput.closest('.mb-3').querySelector('img');
                if (!preview) {
                    const div = document.createElement('div');
                    div.className = 'mb-2';
                    div.innerHTML = '<img style="max-width:100%;max-height:120px;border-radius:6px;border:1px solid #dee2e6;">';
                    fileInput.closest('.mb-3').insertBefore(div, fileInput.closest('.mb-3').querySelector('label').nextSibling);
                    preview = div.querySelector('img');
                }
                preview.src = result.url;
                showToast('Image uploadée', 'success');
            } else {
                showToast(result.error || 'Erreur upload', 'error');
            }
        })
        .catch(() => showToast('Erreur lors de l\'upload', 'error'));
}

/**
 * Upload une vidéo via /api/upload-video et met à jour le champ caché correspondant.
 */
function uploadVideoField(fileInput, configKey) {
    const file = fileInput.files[0];
    if (!file) return;

    const formData = new FormData();
    formData.append('file', file);

    showToast('Upload en cours...', 'info');

    fetch('/api/upload-video', { method: 'POST', body: formData })
        .then(r => r.json())
        .then(result => {
            if (result.success) {
                const hidden = fileInput.closest('.mb-3').querySelector('[data-config-key="' + configKey + '"]');
                if (hidden) hidden.value = result.url;
                // Mettre à jour l'indication textuelle
                const textInput = fileInput.closest('.mb-3').querySelector('input[type="text"]');
                if (textInput) textInput.value = result.url;
                showToast('Vidéo uploadée', 'success');
            } else {
                showToast(result.error || 'Erreur upload', 'error');
            }
        })
        .catch(() => showToast('Erreur lors de l\'upload vidéo', 'error'));
}

/**
 * Sélectionne un média déjà uploadé et met à jour les champs de config.
 */
function selectExistingMedia(selectEl, configKey, mediaType) {
    const selectedUrl = selectEl.value || '';
    if (!selectedUrl) return;

    const container = selectEl.closest('.mb-3');
    if (!container) return;

    const hidden = container.querySelector('[data-config-key="' + configKey + '"]');
    if (hidden) hidden.value = selectedUrl;

    if (mediaType === 'image') {
        let preview = container.querySelector('img');
        if (!preview) {
            const div = document.createElement('div');
            div.className = 'mb-2';
            div.innerHTML = '<img style="max-width:100%;max-height:120px;border-radius:6px;border:1px solid #dee2e6;">';
            const firstInput = container.querySelector('input[type="hidden"]');
            if (firstInput) {
                container.insertBefore(div, firstInput.nextSibling);
            } else {
                container.appendChild(div);
            }
            preview = div.querySelector('img');
        }
        preview.src = selectedUrl;
    }

    if (mediaType === 'video') {
        const textInput = container.querySelector('input[type="text"]');
        if (textInput) textInput.value = selectedUrl;
    }

    showToast('Média sélectionné', 'success');
}

/**
 * Affiche/masque les options de fond selon le type sélectionné.
 */
function toggleFondOptions() {
    const type = document.getElementById('slideFondType').value;
    document.getElementById('fondCouleurGroup').style.display = type === 'couleur' ? '' : 'none';
    document.getElementById('fondImageGroup').style.display = type === 'image' ? '' : 'none';
}

/**
 * Upload d'image de fond de slide.
 */
function uploadSlideBg(fileInput) {
    const file = fileInput.files[0];
    if (!file) return;

    const formData = new FormData();
    formData.append('file', file);

    fetch('/api/upload', { method: 'POST', body: formData })
        .then(r => r.json())
        .then(result => {
            if (result.success) {
                document.getElementById('slideFondImage').value = result.url;
                document.getElementById('fondImagePreview').innerHTML =
                    '<img src="' + escapeHtml(result.url) + '" style="max-width:100%;max-height:80px;border-radius:6px;">';
                showToast('Image de fond uploadée', 'success');
            } else {
                showToast(result.error || 'Erreur upload', 'error');
            }
        })
        .catch(() => showToast('Erreur lors de l\'upload', 'error'));
}

function updateLayoutRatioLabel(value) {
    const large = parseInt(value, 10) || 60;
    const small = 100 - large;
    const largeEl = document.getElementById('layoutHeightRatioValue');
    const smallEl = document.getElementById('layoutHeightSmallRatioValue');
    if (largeEl) largeEl.textContent = String(large);
    if (smallEl) smallEl.textContent = String(small);
}

function toggleLayoutHeightOptions() {
    const group = document.getElementById('layoutHeightRatioGroup');
    if (!group) return;

    const selectedLayout = document.querySelector('.layout-option.selected');
    if (!selectedLayout) {
        group.style.display = 'none';
        return;
    }

    const layoutCode = selectedLayout.getAttribute('data-layout-code') || '';
    const supportsRatio = layoutCode === 'large_top_2bottom' || layoutCode === 'large_top_3bottom';
    group.style.display = supportsRatio ? '' : 'none';
}

// ========== STATE ==========
let currentSlides = [];
let currentLayouts = [];
let currentWidgets = [];
let selectedSlideId = null;
let slideSubmitToken = '';
let slideSaveEnCours = false;
let sortableInstance = null;
let isRenderingSlides = false; // Flag pour éviter les rendus concurrents
let currentEditingWidgetConfig = null; // Contexte d'édition config avancée
let layoutEditMode = false; // Séparateurs de colonnes/lignes visibles
let layoutResizeState = null; // Glisser en cours sur un séparateur

/** Écran d'affichage d'une slide : 1 par défaut, 2 pour le second écran. */
function ecranDeSlide(slide) {
    return Number(slide && slide.ecran) === 2 ? 2 : 1;
}

function planningConfigure(slide) {
    const planning = (slide && slide.planning) || {};
    return !!((planning.jours && planning.jours.length) || planning.debut);
}

function togglePlanningFields() {
    const enabled = document.getElementById('slidePlanningEnabled')?.checked;
    const fields = document.getElementById('slidePlanningFields');
    if (fields) {
        fields.style.display = enabled ? '' : 'none';
    }
}

// ========== INIT ==========
document.addEventListener('DOMContentLoaded', () => {
    console.log('[SLIDES] DOM Content Loaded');
    try {
        setupEventListeners();
        loadInitialData();
        
        // Réinitialiser le mode config avancée quand le modal se ferme
        const wcModal = document.getElementById('widgetConfigModal');
        if (wcModal) {
            wcModal.addEventListener('hidden.bs.modal', function() {
                currentEditingWidgetConfig = null;
            });
        }
    } catch (error) {
        console.error('[SLIDES] Erreur fatale lors de l\'initialisation:', error);
        const container = document.getElementById('slidesList');
        if (container) {
            container.innerHTML = '<div class="alert alert-danger m-2">Erreur critique d\'initialisation. Vérifiez la console.</div>';
        }
    }
});

async function loadInitialData() {
    try {
        console.log('[SLIDES] Chargement des données...');
        
        // Charger toutes les données en parallèle
        const [slidesRes, layoutsRes, widgetsRes] = await Promise.all([
            apiCall('/api/slides?include_inactive=true'),
            apiCall('/api/layouts'),
            apiCall('/api/widgets')
        ]);
        
        console.log('[SLIDES] Réponses reçues API:', {
            slides: slidesRes,
            layouts: layoutsRes,
            widgets: widgetsRes
        });
        
        // Validation des réponses
        if (!slidesRes || !slidesRes.data) {
            throw new Error('Réponse invalide pour /api/slides');
        }
        if (!layoutsRes || !layoutsRes.data) {
            throw new Error('Réponse invalide pour /api/layouts');
        }
        if (!widgetsRes || !widgetsRes.data) {
            throw new Error('Réponse invalide pour /api/widgets');
        }
        
        currentSlides = Array.isArray(slidesRes.data) ? slidesRes.data : [];
        currentLayouts = Array.isArray(layoutsRes.data) ? layoutsRes.data : [];
        currentWidgets = Array.isArray(widgetsRes.data) ? widgetsRes.data : [];
        
        console.log('[SLIDES] Données chargées avec succès:', {
            slides: currentSlides.length,
            layouts: currentLayouts.length,
            widgets: currentWidgets.length
        });
        
        // Vérifier que currentSlides est un array avant le rendu
        if (!Array.isArray(currentSlides)) {
            console.error('[SLIDES] currentSlides n\'est pas un array:', currentSlides);
            currentSlides = [];
        }
        
        renderSlidesList(); // renderSlidesList appelle initSortable() à la fin
        
        // Sélectionner la première slide par défaut
        if (currentSlides.length > 0) {
            selectSlide(currentSlides[0].id);
            console.log('[SLIDES] Slide sélectionnée:', currentSlides[0].id);
        } else {
            console.warn('[SLIDES] Aucune slide disponible');
        }
        
    } catch (error) {
        console.error('[SLIDES] Erreur lors du chargement:', error);
        showToast('Erreur lors du chargement des données', 'error');
    }
}

function setupEventListeners() {
    // Boutons principaux - avec protection contre les éléments manquants
    const buttons = {
        'btnAddSlide': openAddSlideModal,
        'btnAddMuralPundus': ajouterSlideMuralPundus,
        'btnSaveSlide': saveSlide,
        'btnDeleteSlide': deleteCurrentSlide,
        'btnDeleteAllSlides': deleteAllSlides,
        'btnRefreshPreview': refreshPreview,
        'btnToggleLayoutEdit': toggleLayoutEditMode,
        'btnFullscreenPreview': openFullscreenPreview,
        'btnSaveWidgetConfig': saveWidgetConfig
    };
    
    for (const [btnId, handler] of Object.entries(buttons)) {
        const btn = document.getElementById(btnId);
        if (btn) {
            btn.addEventListener('click', handler);
        } else {
            console.warn(`[SLIDES] Bouton ${btnId} non trouvé dans le DOM`);
        }
    }
    
    console.log('[SLIDES] Event listeners configurés');
}

// ========== SLIDES LIST ==========
function renderSlidesList() {
    // Éviter les rendus concurrents
    if (isRenderingSlides) {
        console.warn('[SLIDES] Rendu déjà en cours, ignoré');
        return;
    }
    
    const container = document.getElementById('slidesList');
    if (!container) {
        console.error('[SLIDES] Container slidesList introuvable');
        return;
    }
    
    if (currentSlides.length === 0) {
        container.innerHTML = `
            <div class="text-center text-muted p-4">
                <i class="bi bi-inbox"></i>
                <p>Aucune slide créée</p>
            </div>
        `;
        return;
    }
    
    isRenderingSlides = true;
    
    try {
        const items = currentSlides.map((slide, index) => {
            try {
                if (!slide || typeof slide !== 'object') {
                    console.warn('[SLIDES] Slide invalide a l\'index ' + index + ':', slide);
                    return '';
                }
                
                const isActive = slide.id === selectedSlideId;
                const isInactive = !slide.actif;
                const nom = safeEscape(slide.nom || 'Sans nom');
                const layoutNom = slide.layout_nom || 'Gabarit';
                const temps = slide.temps_affichage || 30;
                // Le numéro suit la position affichée : un champ stocké
                // gardait un trou (1, 3) après une suppression.
                const ordre = index + 1;
                const ecran = ecranDeSlide(slide);
                const planningBadge = planningConfigure(slide)
                    ? '<span><i class="bi bi-calendar-check"></i> Planifiée</span>'
                    : '';
                
                return `
                    <div class="slide-item ${isInactive ? 'inactive' : ''} ${isActive ? 'active' : ''}" 
                         data-slide-id="${slide.id}"
                         onclick="selectSlide(${slide.id})">
                        <div class="slide-item-handle">
                            <i class="bi bi-grip-vertical"></i>
                        </div>
                        <div class="slide-item-order">${ordre}</div>
                        <div class="slide-item-content">
                            <div class="slide-item-title">${nom}</div>
                            <div class="slide-item-meta">
                                <span><i class="bi bi-grid-3x2"></i> ${layoutNom}</span>
                                <span><i class="bi bi-clock"></i> ${temps}s</span>
                                <span><i class="bi bi-display"></i> Écran ${ecran}</span>
                                ${planningBadge}
                            </div>
                        </div>
                    </div>
                `;
            } catch (slideError) {
                console.error(`[SLIDES] Erreur rendering slide index ${index}:`, slideError, slide);
                return '';
            }
        });
        
        const htmlContent = items.filter(item => item).join('');
        container.innerHTML = htmlContent || '<div class="text-center text-muted p-4"><i class="bi bi-inbox"></i><p>Aucune slide valide</p></div>';
        
        console.log('[SLIDES] Liste rendue:', currentSlides.length, 'slides');
        
        // Réinitialiser SortableJS après que le DOM soit complètement rendu
        // Utiliser requestAnimationFrame pour s'assurer que innerHTML a fini de s'appliquer
        requestAnimationFrame(() => {
            if (sortableInstance) {
                try {
                    sortableInstance.destroy();
                    sortableInstance = null;
                } catch (e) {
                    console.warn('[SLIDES] Erreur destruction Sortable:', e);
                    sortableInstance = null;
                }
            }
            initSortable();
            // Libérer le flag après l'initialisation de Sortable
            isRenderingSlides = false;
        });
    } catch (e) {
        isRenderingSlides = false; // Libérer le flag en cas d'erreur
        console.error('[SLIDES] Erreur renderSlidesList:', e, 'Stack:', e.stack);
        console.error('[SLIDES] currentSlides:', currentSlides);
        container.innerHTML = '<div class="alert alert-danger m-2"><strong>Erreur d\'affichage des slides:</strong><br/>' + e.message + '</div>';
    }
}

function initSortable() {
    const container = document.getElementById('slidesList');
    
    // Vérifications de sécurité
    if (!container) {
        console.warn('[SLIDES] Container slidesList introuvable pour Sortable');
        return;
    }
    
    if (currentSlides.length === 0) {
        console.log('[SLIDES] Aucune slide, Sortable non initialisé');
        return;
    }
    
    // Vérifier que le conteneur a effectivement des éléments .slide-item
    const slideItems = container.querySelectorAll('.slide-item');
    if (slideItems.length === 0) {
        console.warn('[SLIDES] Aucun élément .slide-item trouvé dans le conteneur');
        return;
    }
    
    // Vérifier que SortableJS est chargé
    if (typeof Sortable === 'undefined') {
        console.warn('[SLIDES] SortableJS n\'est pas chargé. Drag/drop désactivé. Vérifiez le CDN jsdelivr.net');
        return;
    }
    
    // S'assurer qu'il n'y a pas déjà une instance
    if (sortableInstance) {
        try {
            sortableInstance.destroy();
            sortableInstance = null;
        } catch (e) {
            console.warn('[SLIDES] Erreur destruction instance Sortable existante:', e);
            sortableInstance = null;
        }
    }
    
    try {
        sortableInstance = Sortable.create(container, {
            animation: 200,
            handle: '.slide-item-handle',
            ghostClass: 'sortable-ghost',
            draggable: '.slide-item',
            onEnd: handleReorder
        });
        console.log('[SLIDES] SortableJS initialisé avec succès sur', slideItems.length, 'slides');
    } catch (error) {
        console.error('[SLIDES] Erreur lors de l\'initialisation de Sortable:', error);
        sortableInstance = null;
    }
}

async function handleReorder(evt) {
    const newOrder = Array.from(evt.to.children).map(el => {
        return parseInt(el.getAttribute('data-slide-id'));
    });
    
    try {
        await apiCall('/api/slides/reorder', 'PATCH', { order: newOrder });
        
        // Mettre à jour l'ordre localement
        currentSlides.sort((a, b) => {
            return newOrder.indexOf(a.id) - newOrder.indexOf(b.id);
        });
        currentSlides.forEach((slide, index) => {
            slide.ordre = index + 1;
        });
        
        renderSlidesList();
        showToast('Ordre des slides mis à jour', 'success');
    } catch (error) {
        showToast('Erreur lors de la réorganisation', 'error');
        renderSlidesList(); // Revenir à l'état précédent
    }
}

// ========== SLIDE SELECTION ==========
function selectSlide(slideId) {
    console.log('[SLIDES] Sélection de la slide:', slideId);
    selectedSlideId = slideId;
    renderSlidesList();
    
    try {
        renderPreview();
        console.log('[SLIDES] Aperçu rendu');
    } catch (e) {
        console.error('[SLIDES] Erreur renderPreview:', e);
    }
    
    try {
        renderConfig();
        console.log('[SLIDES] Configuration rendue');
    } catch (e) {
        console.error('[SLIDES] Erreur renderConfig:', e);
    }
    
    // Afficher le bouton de suppression
    const btnDelete = document.getElementById('btnDeleteSlide');
    if (btnDelete) {
       btnDelete.style.display = 'block';
    }
}

// ========== APERÇU ==========
function resetPreviewInfo() {
    // Le pied d'aperçu garde le nom du dernier gabarit et sa durée : il doit
    // revenir à l'état vide dès qu'aucune slide n'est sélectionnée.
    const nom = document.getElementById('previewLayoutName');
    const duree = document.getElementById('previewDuration');
    if (nom) nom.textContent = 'Aucune slide';
    if (duree) duree.textContent = '';
}

function etendreDerniereCasePreview(cases, totalCols, totalRows) {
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

function renderPreview() {
    const slide = currentSlides.find(s => s.id === selectedSlideId);
    if (!slide) return;
    
    const container = document.getElementById('previewContainer');
    const layout = JSON.parse(slide.grille_json);
    const slideWidgets = (slide.widgets || [])
        .filter(w => w && Number.isFinite(Number(w.position)))
        .slice()
        .sort((a, b) => Number(a.position) - Number(b.position));
    const colTracks = getLayoutTracksAffichees(slide, 'cols', slide.colonnes);
    const rowTracks = getLayoutTracksAffichees(slide, 'rows', slide.lignes);

    const gridStyle = `
        grid-template-columns: ${layoutTracksToGrid(colTracks)};
        grid-template-rows: ${layoutTracksToGrid(rowTracks)};
    `;
    
    // Les widgets visibles remplissent les premières cases du gabarit dans
    // l'ordre de lecture, comme sur le tableau TV ; la dernière case s'étend
    // sur la fin de grille libre. Aucun emplacement vide n'est dessiné.
    const totalColsPreview = layout.reduce((max, pos) => Math.max(max, pos.x + pos.w), 1);
    const totalRowsPreview = layout.reduce((max, pos) => Math.max(max, pos.y + pos.h), 1);
    const casesPreview = etendreDerniereCasePreview(
        layout.slice(0, slideWidgets.length).map((pos, index) => ({pos, widget: slideWidgets[index]})),
        totalColsPreview, totalRowsPreview
    );

    // Construire les widgets
    const widgetsHTML = casesPreview.map(({pos, widget}, index) => {
        const style = `
            grid-column: ${pos.x + 1} / span ${pos.w};
            grid-row: ${pos.y + 1} / span ${pos.h};
        `;
        
        if (widget) {
            let echelleInfo = attributsEchelleWidget();
            try {
                echelleInfo = attributsEchelleWidget(JSON.parse(widget.config_json || '{}').echelle);
            } catch (e) {
                // Config illisible : échelle normale.
            }
            const echelleClasse = echelleInfo.classe ? ` ${echelleInfo.classe}` : '';
            const echelleStyle = echelleInfo.ws ? ` --ws: ${echelleInfo.ws};` : '';
            const echelleBadge = echelleInfo.echelle !== 1
                ? `<span class="preview-widget-echelle">${formaterEchelle(echelleInfo.echelle)}</span>` : '';
            return `
                <div class="preview-widget${echelleClasse}" style="${style}${echelleStyle}">
                    ${echelleBadge}
                    <div class="preview-widget-icon">${widget.icone || '📦'}</div>
                    <div class="preview-widget-name">${widget.widget_nom || 'Widget'}</div>
                </div>
            `;
        } else {
            return `
                <div class="preview-widget preview-widget-empty" style="${style}">
                    <div class="preview-widget-icon">📦</div>
                    <div class="preview-widget-name">Position ${index + 1}</div>
                </div>
            `;
        }
    }).join('');
    
    container.innerHTML = `
        <div class="preview-grid${layoutEditMode ? ' layout-edit' : ''}" style="${gridStyle}">
            ${widgetsHTML}
            ${buildLayoutHandles(layout, colTracks, rowTracks)}
        </div>
    `;
    updateLayoutEditUi();
    
    // Mettre à jour les infos
    document.getElementById('previewLayoutName').textContent = slide.layout_nom || 'Gabarit personnalisé';
    const ecran = ecranDeSlide(slide);
    document.getElementById('previewDuration').textContent = `Durée : ${slide.temps_affichage}s · Écran ${ecran}`;
}

/**
 * Construit les séparateurs de pistes réellement utiles pour ce gabarit.
 * Un séparateur situé à l'intérieur de toutes les cellules (aucune cellule
 * ne commence ou ne finit dessus) est masqué : le glisser ne changerait rien.
 */
function buildLayoutHandles(layout, colTracks, rowTracks) {
    function handles(axis, tracks) {
        let total = 0;
        const cumul = tracks.map(track => {
            total += track;
            return total;
        });
        return cumul.slice(0, -1).map((fraction, index) => {
            const boundary = index + 1;
            const utile = layout.some(pos => axis === 'cols'
                ? (pos.x === boundary || pos.x + pos.w === boundary)
                : (pos.y === boundary || pos.y + pos.h === boundary));
            if (!utile) return '';

            const position = (fraction * 100).toFixed(4);
            const classe = axis === 'cols' ? 'layout-resize-col' : 'layout-resize-row';
            const style = axis === 'cols' ? `left:${position}%` : `top:${position}%`;
            return `<div class="layout-resize-handle ${classe}" style="${style}"
                        data-boundary="${boundary}"
                        onpointerdown="startLayoutResize(event, '${axis}', ${boundary})"
                        title="Glisser pour redimensionner"></div>`;
        }).join('');
    }

    return handles('cols', colTracks) + handles('rows', rowTracks);
}

function updateLayoutEditUi() {
    const bouton = document.getElementById('btnToggleLayoutEdit');
    const aide = document.getElementById('layoutEditHint');
    if (bouton) {
        bouton.classList.toggle('active', layoutEditMode);
        bouton.setAttribute('aria-pressed', layoutEditMode ? 'true' : 'false');
    }
    if (aide) {
        aide.style.display = layoutEditMode ? '' : 'none';
    }
}

function toggleLayoutEditMode() {
    if (!selectedSlideId) {
        showToast('Sélectionnez une slide pour ajuster sa disposition', 'warning');
        return;
    }
    layoutEditMode = !layoutEditMode;
    const grille = document.querySelector('#previewContainer .preview-grid');
    if (grille) {
        grille.classList.toggle('layout-edit', layoutEditMode);
    }
    updateLayoutEditUi();
}

function startLayoutResize(event, axis, boundary) {
    if (!layoutEditMode || event.button !== 0) return;

    const grille = event.currentTarget.closest('.preview-grid');
    const slide = currentSlides.find(s => s.id === selectedSlideId);
    if (!grille || !slide) return;

    const nombre = axis === 'cols' ? slide.colonnes : slide.lignes;
    const tracks = getLayoutTracksAffichees(slide, axis, nombre);
    const rect = grille.getBoundingClientRect();
    const totalPx = axis === 'cols' ? rect.width : rect.height;
    if (!totalPx) return;

    event.preventDefault();
    event.stopPropagation();

    layoutResizeState = {
        axis,
        boundary,
        grille,
        slide,
        totalPx,
        depart: axis === 'cols' ? event.clientX : event.clientY,
        baseTracks: tracks,
        currentTracks: tracks.slice(),
        moved: false
    };

    grille.classList.add('layout-resizing');
    document.body.classList.add('layout-resizing');
    document.addEventListener('pointermove', onLayoutResizeMove);
    document.addEventListener('pointerup', finishLayoutResize);
    document.addEventListener('pointercancel', finishLayoutResize);
}

function onLayoutResizeMove(event) {
    const state = layoutResizeState;
    if (!state) return;

    const position = state.axis === 'cols' ? event.clientX : event.clientY;
    const delta = (position - state.depart) / state.totalPx;
    const minimum = 0.08;
    let gauche = state.baseTracks[state.boundary - 1] + delta;
    let droite = state.baseTracks[state.boundary] - delta;

    if (gauche < minimum) {
        droite -= minimum - gauche;
        gauche = minimum;
    }
    if (droite < minimum) {
        gauche -= minimum - droite;
        droite = minimum;
    }
    if (gauche < minimum - 1e-9 || droite < minimum - 1e-9) return;

    const tracks = state.baseTracks.slice();
    tracks[state.boundary - 1] = gauche;
    tracks[state.boundary] = droite;
    state.currentTracks = tracks;
    if (Math.abs(delta) > 0.002) state.moved = true;

    applyLayoutTracks(state.grille, state.axis, tracks);
}

function applyLayoutTracks(grille, axis, tracks) {
    if (axis === 'cols') {
        grille.style.gridTemplateColumns = layoutTracksToGrid(tracks);
    } else {
        grille.style.gridTemplateRows = layoutTracksToGrid(tracks);
    }

    let total = 0;
    const cumul = tracks.map(track => {
        total += track;
        return total;
    });
    grille.querySelectorAll(axis === 'cols' ? '.layout-resize-col' : '.layout-resize-row').forEach(handle => {
        const boundary = parseInt(handle.getAttribute('data-boundary'), 10);
        const fraction = cumul[boundary - 1];
        if (!Number.isFinite(fraction)) return;
        if (axis === 'cols') {
            handle.style.left = `${(fraction * 100).toFixed(4)}%`;
        } else {
            handle.style.top = `${(fraction * 100).toFixed(4)}%`;
        }
    });
}

async function finishLayoutResize() {
    const state = layoutResizeState;
    if (!state) return;
    layoutResizeState = null;

    document.removeEventListener('pointermove', onLayoutResizeMove);
    document.removeEventListener('pointerup', finishLayoutResize);
    document.removeEventListener('pointercancel', finishLayoutResize);
    state.grille.classList.remove('layout-resizing');
    document.body.classList.remove('layout-resizing');

    if (!state.moved) return;

    const slide = state.slide;
    const index = currentSlides.findIndex(s => s.id === slide.id);
    if (index < 0) return;

    const configAvant = getLayoutConfig(slide);
    const config = construireLayoutConfig(slide, state.axis, state.currentTracks);

    slide.layout_config = config;
    renderPreview();

    try {
        const resultat = await apiCall(`/api/slides/${slide.id}`, 'PUT', { layout_config: config });
        currentSlides[index] = resultat.data;
        if (selectedSlideId === slide.id) {
            renderPreview();
            renderConfig();
        }
        showToast('Disposition ajustée', 'success');
    } catch (error) {
        slide.layout_config = configAvant;
        renderPreview();
        showToast('Impossible d\'enregistrer la disposition', 'error');
        console.error(error);
    }
}

async function resetLayoutConfig() {
    const slide = currentSlides.find(s => s.id === selectedSlideId);
    if (!slide) return;
    if (!confirm('Réinitialiser les tailles de colonnes et de lignes de cette slide ?')) return;

    const configAvant = getLayoutConfig(slide);
    const index = currentSlides.findIndex(s => s.id === slide.id);
    slide.layout_config = {};
    renderPreview();

    try {
        const resultat = await apiCall(`/api/slides/${slide.id}`, 'PUT', { layout_config: {} });
        currentSlides[index] = resultat.data;
        renderPreview();
        renderConfig();
        showToast('Disposition réinitialisée', 'success');
    } catch (error) {
        slide.layout_config = configAvant;
        renderPreview();
        showToast('Impossible de réinitialiser la disposition', 'error');
        console.error(error);
    }
}

function refreshPreview() {
    renderPreview();
    showToast('Aperçu actualisé', 'info');
}

function openFullscreenPreview() {
    // Ouvrir le dashboard de l'écran de la slide sélectionnée
    const slide = currentSlides.find(s => s.id === selectedSlideId);
    const ecran = ecranDeSlide(slide);
    window.open(ecran === 2 ? '/ecran/2' : '/', '_blank');
}

// ========== CONFIGURATION ==========
function renderConfig() {
    const container = document.getElementById('configContainer');
    if (!container) {
        console.error('[SLIDES] Container configContainer introuvable');
        return;
    }
    
    const slide = currentSlides.find(s => s.id === selectedSlideId);
    if (!slide) {
        container.innerHTML = `
            <div class="empty-message">
                <p>Sélectionnez une slide pour la configurer</p>
            </div>
        `;
        return;
    }
    
    try {
        const layout = JSON.parse(slide.grille_json || '[]');
        const slideWidgets = slide.widgets || [];
        const personnalisee = layoutAxisPersonnalise(slide, 'cols', slide.colonnes)
            || layoutAxisPersonnalise(slide, 'rows', slide.lignes);
        
        container.innerHTML = `
            <!-- Infos générales -->
            <div class="config-section">
                <div class="config-section-title">
                    <i class="bi bi-info-circle"></i> Informations
                </div>
                <div class="mb-2">
                    <strong>Nom :</strong> ${safeEscape(slide.nom || 'Sans nom')}
                </div>
                <div class="mb-2">
                    <strong>Layout :</strong> ${slide.layout_nom || 'Gabarit personnalisé'}
                </div>
                <div class="mb-2">
                    <strong>Durée :</strong> ${slide.temps_affichage || 30} secondes
                </div>
                <div class="mb-2">
                    <strong>Écran :</strong>
                    <span class="badge bg-dark">Écran ${ecranDeSlide(slide)}</span>
                </div>
                <div class="mb-2">
                    <strong>Statut :</strong>
                    <span class="badge ${slide.actif ? 'bg-success' : 'bg-secondary'}">
                        ${slide.actif ? 'Active' : 'Inactive'}
                    </span>
                </div>
                <button class="btn btn-sm btn-outline-primary w-100" onclick="editSlide(${slide.id})">
                    <i class="bi bi-pencil"></i> Modifier
                </button>
                <div class="small text-muted mt-2">
                    <i class="bi bi-sliders"></i> Cliquez sur l'outil d'ajustement au-dessus de l'aperçu, puis glissez les séparateurs pour modifier la taille des zones.
                </div>
                ${personnalisee ? `
                    <button class="btn btn-sm btn-outline-secondary w-100 mt-2" onclick="resetLayoutConfig()">
                        <i class="bi bi-arrow-counterclockwise"></i> Réinitialiser la disposition
                    </button>
                ` : ''}
            </div>
            
            <!-- Widgets -->
            <div class="config-section">
                <div class="config-section-title">
                    <i class="bi bi-grid-3x3"></i> Widgets (${slideWidgets.length}/${layout.length})
                </div>
                <div class="widget-position-grid">
                    ${layout.map((pos, index) => renderWidgetPosition(slide, index)).join('')}
                </div>
            </div>
        `;
        
        console.log('[SLIDES] Configuration rendue pour slide', slide.id);
    } catch (e) {
        console.error('[SLIDES] Erreur renderConfig:', e);
        container.innerHTML = '<div class="alert alert-danger">Erreur d\'affichage de la configuration</div>';
    }
}

function renderWidgetPosition(slide, position) {
    const slideWidgets = slide.widgets || [];
    const widget = slideWidgets.find(w => w.position === position);
    
    return `
        <div class="widget-position-item" onclick="selectWidgetForPosition(${slide.id}, ${position})">
            <div class="widget-position-header">
                <span class="widget-position-label">Position ${position + 1}</span>
                ${widget ? `
                    <div class="widget-position-actions">
                        <button class="btn btn-xs btn-outline-secondary" onclick="event.stopPropagation(); configureWidget(${slide.id}, ${position})">
                            <i class="bi bi-gear"></i>
                        </button>
                        <button class="btn btn-xs btn-outline-danger" onclick="event.stopPropagation(); removeWidget(${slide.id}, ${position})">
                            <i class="bi bi-x"></i>
                        </button>
                    </div>
                ` : ''}
            </div>
            <div class="widget-position-content">
                ${widget ? `
                    <div class="widget-position-icon">${widget.icone || '📦'}</div>
                    <div class="widget-position-name">${widget.widget_nom || 'Widget'}</div>
                ` : `
                    <div class="widget-position-icon">➕</div>
                    <div class="widget-position-name widget-position-empty">Cliquer pour ajouter</div>
                `}
            </div>
        </div>
    `;
}

// ========== MODAL : Ajouter/Modifier Slide ==========
function genererJetonSoumission() {
    if (window.crypto && typeof window.crypto.randomUUID === 'function') {
        return window.crypto.randomUUID();
    }
    return 'slide-' + Date.now() + '-' + Math.random().toString(36).slice(2, 14);
}

// Gabarit « Mural Pundus » : bouton d'ajout rapide pour une installation
// existante. Crée une slide complète (gabarit + 4 widgets réglés), sans
// jamais modifier les slides déjà présentes.
const MURAL_PUNDUS_CONFIG = { cols: [0.73, 0.27], rows: [0.22, 0.20, 0.58] };
const MURAL_PUNDUS_WIDGETS = [
    { code: 'fabtrack_missions', config: { filtre_dependances: 'sans_externe', groupement: 'echeance', rotation: true, defilement: true, theme: 'clair' } },
    { code: 'horloge', config: { theme: 'clair' } },
    { code: 'meteo', config: { theme: 'clair' } },
    { code: 'fabtrack_dependances', config: { theme: 'clair' } },
];

async function ajouterSlideMuralPundus() {
    const layout = currentLayouts.find(l => l.code === 'mural_pundus');
    if (!layout) {
        showToast('Gabarit Mural Pundus introuvable (redémarrez FabBoard pour appliquer les migrations)', 'error');
        return;
    }
    const widgets = [];
    MURAL_PUNDUS_WIDGETS.forEach((modele, position) => {
        const widget = currentWidgets.find(w => w.code === modele.code);
        if (widget) widgets.push({ widget_id: widget.id, position, config: modele.config });
    });
    try {
        const result = await apiCall('/api/slides', 'POST', {
            nom: 'Mural Pundus',
            layout_id: layout.id,
            layout_config: MURAL_PUNDUS_CONFIG,
            temps_affichage: 30,
            actif: 1,
            ecran: 1,
            planning: {},
            widgets,
            request_token: genererJetonSoumission(),
        });
        const nouvelle = result.data;
        const existante = currentSlides.findIndex(s => s.id === nouvelle.id);
        if (existante >= 0) currentSlides[existante] = nouvelle;
        else currentSlides.push(nouvelle);
        renderSlidesList();
        selectSlide(nouvelle.id);
        showToast(result.deja_creee ? 'Cette slide était déjà enregistrée' : 'Slide Mural Pundus créée', 'success');
    } catch (error) {
        showToast(error.message || 'Erreur lors de la création de la slide Mural Pundus', 'error');
        console.error(error);
    }
}

function openAddSlideModal() {
    document.getElementById('slideModalTitle').textContent = 'Nouvelle Slide';
    document.getElementById('slideId').value = '';
    slideSubmitToken = genererJetonSoumission();
    document.getElementById('slideName').value = '';
    document.getElementById('slideDuration').value = '30';
    const ecranNouvelleSlide = document.getElementById('slideEcran');
    if (ecranNouvelleSlide) ecranNouvelleSlide.value = '1';
    document.getElementById('slideActive').checked = true;
    document.getElementById('slideFondType').value = 'defaut';
    document.getElementById('slideFondCouleur').value = '#0b1120';
    document.getElementById('slideFondImage').value = '';
    document.getElementById('layoutHeightRatio').value = '60';
    updateLayoutRatioLabel('60');
    document.getElementById('fondImagePreview').innerHTML = '';
    const planningEnabled = document.getElementById('slidePlanningEnabled');
    if (planningEnabled) planningEnabled.checked = false;
    document.querySelectorAll('.slide-planning-day').forEach(el => { el.checked = true; });
    const planningStart = document.getElementById('slidePlanningStart');
    const planningEnd = document.getElementById('slidePlanningEnd');
    const planningPriority = document.getElementById('slidePlanningPriority');
    if (planningStart) planningStart.value = '';
    if (planningEnd) planningEnd.value = '';
    if (planningPriority) planningPriority.value = '0';
    togglePlanningFields();
    toggleFondOptions();
    
    renderLayoutSelector();
    
    const modal = new bootstrap.Modal(document.getElementById('slideModal'));
    modal.show();
}

function editSlide(slideId) {
    const slide = currentSlides.find(s => s.id === slideId);
    if (!slide) return;
    slideSubmitToken = '';
    
    document.getElementById('slideModalTitle').textContent = 'Modifier la Slide';
    document.getElementById('slideId').value = slide.id;
    document.getElementById('slideName').value = slide.nom;
    document.getElementById('slideDuration').value = slide.temps_affichage;
    const ecranSlide = document.getElementById('slideEcran');
    if (ecranSlide) ecranSlide.value = String(ecranDeSlide(slide));
    document.getElementById('slideActive').checked = slide.actif === 1;

    // Fond de slide
    const fondType = slide.fond_type || 'defaut';
    const fondValeur = slide.fond_valeur || '';
    document.getElementById('slideFondType').value = fondType;
    if (fondType === 'couleur') {
        document.getElementById('slideFondCouleur').value = fondValeur || '#0b1120';
    } else if (fondType === 'image') {
        document.getElementById('slideFondImage').value = fondValeur;
        const preview = document.getElementById('fondImagePreview');
        preview.innerHTML = fondValeur ? '<img src="' + escapeHtml(fondValeur) + '" style="max-width:100%;max-height:80px;border-radius:6px;">' : '';
    }

    const ratio = slide.layout_ratio !== null && slide.layout_ratio !== undefined ? String(slide.layout_ratio) : '60';
    document.getElementById('layoutHeightRatio').value = ratio;
    updateLayoutRatioLabel(ratio);

    const planning = slide.planning || {};
    const planningEnabled = document.getElementById('slidePlanningEnabled');
    if (planningEnabled) planningEnabled.checked = planningConfigure(slide);
    const planningDays = planning.jours || [];
    document.querySelectorAll('.slide-planning-day').forEach(el => {
        el.checked = planningDays.length === 0 || planningDays.includes(parseInt(el.value, 10));
    });
    const planningStart = document.getElementById('slidePlanningStart');
    const planningEnd = document.getElementById('slidePlanningEnd');
    const planningPriority = document.getElementById('slidePlanningPriority');
    if (planningStart) planningStart.value = planning.debut || '';
    if (planningEnd) planningEnd.value = planning.fin || '';
    if (planningPriority) planningPriority.value = String(planning.priorite || 0);
    togglePlanningFields();
    toggleFondOptions();
    
    renderLayoutSelector(slide.layout_id);
    
    const modal = new bootstrap.Modal(document.getElementById('slideModal'));
    modal.show();
}

function renderLayoutSelector(selectedLayoutId = null) {
    const container = document.getElementById('layoutSelector');
    
    container.innerHTML = currentLayouts.map(layout => {
        const grille = JSON.parse(layout.grille_json);
        const gridStyle = `
            grid-template-columns: repeat(${layout.colonnes}, 1fr);
            grid-template-rows: repeat(${layout.lignes}, 1fr);
        `;
        
        const cellsHTML = grille.map(pos => `
            <div class="layout-preview-cell" style="
                grid-column: ${pos.x + 1} / span ${pos.w};
                grid-row: ${pos.y + 1} / span ${pos.h};
            "></div>
        `).join('');
        
        return `
            <div class="layout-option ${layout.id === selectedLayoutId ? 'selected' : ''}" 
                 data-layout-id="${layout.id}"
                 data-layout-code="${safeEscape(layout.code || '')}"
                 onclick="selectLayout(${layout.id})">
                <div class="layout-preview" style="${gridStyle}">
                    ${cellsHTML}
                </div>
                <div class="layout-name">${layout.nom}</div>
            </div>
        `;
    }).join('');

    toggleLayoutHeightOptions();
}

function selectLayout(layoutId) {
    // Retirer la sélection précédente
    document.querySelectorAll('.layout-option').forEach(el => {
        el.classList.remove('selected');
    });
    
    // Ajouter la sélection
    document.querySelector(`[data-layout-id="${layoutId}"]`).classList.add('selected');
    toggleLayoutHeightOptions();
}

async function saveSlide() {
    if (slideSaveEnCours) return;
    const slideId = document.getElementById('slideId').value;
    const nom = document.getElementById('slideName').value.trim();
    const temps_affichage = parseInt(document.getElementById('slideDuration').value);
    const actif = document.getElementById('slideActive').checked ? 1 : 0;
    // Si le selecteur d'ecran manque (HTML en cache), conserver l'affectation
    // courante de la slide au lieu de la rapatrier en silence sur l'ecran 1.
    const ecranField = document.getElementById('slideEcran');
    const slideCourante = slideId ? currentSlides.find(s => s.id == slideId) : null;
    const ecranParDefaut = ecranDeSlide(slideCourante);
    const ecran = ecranField
        ? (parseInt(ecranField.value, 10) === 2 ? 2 : 1)
        : ecranParDefaut;
    
    // Fond
    const fond_type = document.getElementById('slideFondType').value;
    let fond_valeur = '';
    if (fond_type === 'couleur') {
        fond_valeur = document.getElementById('slideFondCouleur').value;
    } else if (fond_type === 'image') {
        fond_valeur = document.getElementById('slideFondImage').value;
    }
    
    // Récupérer le layout sélectionné
    const selectedLayout = document.querySelector('.layout-option.selected');
    if (!selectedLayout) {
        showToast('Veuillez sélectionner un gabarit', 'warning');
        return;
    }
    
    const layout_id = parseInt(selectedLayout.getAttribute('data-layout-id'));
    const selectedLayoutCode = selectedLayout.getAttribute('data-layout-code') || '';
    const ratioInput = document.getElementById('layoutHeightRatio');
    let layout_ratio = 60;
    if (selectedLayoutCode === 'large_top_2bottom' || selectedLayoutCode === 'large_top_3bottom') {
        layout_ratio = parseInt(ratioInput.value, 10) || 60;
        layout_ratio = Math.max(50, Math.min(80, layout_ratio));
    }
    
    if (!nom) {
        showToast('Le nom est requis', 'warning');
        return;
    }
    
    let planning = {};
    if (document.getElementById('slidePlanningEnabled')?.checked) {
        const jours = Array.from(document.querySelectorAll('.slide-planning-day:checked'))
            .map(el => parseInt(el.value, 10));
        const debut = document.getElementById('slidePlanningStart')?.value || '';
        const fin = document.getElementById('slidePlanningEnd')?.value || '';
        if (!!debut !== !!fin) {
            showToast('Renseignez le début et la fin de la plage horaire', 'warning');
            return;
        }
        if (jours.length === 0 && !debut) {
            showToast('Choisissez au moins un jour ou une plage horaire', 'warning');
            return;
        }
        const priorite = parseInt(document.getElementById('slidePlanningPriority')?.value, 10) || 0;
        planning = { jours, debut, fin, priorite };
    }

    const boutonEnregistrer = document.getElementById('btnSaveSlide');
    const libelleBouton = boutonEnregistrer ? boutonEnregistrer.innerHTML : '';
    slideSaveEnCours = true;
    if (boutonEnregistrer) {
        boutonEnregistrer.disabled = true;
        boutonEnregistrer.innerHTML = '<span class="spinner-border spinner-border-sm" aria-hidden="true"></span> Enregistrement…';
    }
    try {
        const data = { nom, layout_id, temps_affichage, actif, fond_type, fond_valeur, layout_ratio, ecran, planning };
        let result;
        let newSlideId;
        
        if (slideId) {
            // Modification — si le layout change, nettoyer les widgets hors bornes
            const slide = currentSlides.find(s => s.id == slideId);
            if (slide && slide.layout_id !== layout_id) {
                // Le nouveau gabarit a ses propres proportions : ne pas reporter
                // la personnalisation de l'ancien layout.
                data.layout_config = {};
                const newLayout = currentLayouts.find(l => l.id === layout_id);
                if (newLayout) {
                    const maxPositions = JSON.parse(newLayout.grille_json).length;
                    const validWidgets = (slide.widgets || [])
                        .filter(w => w.position < maxPositions)
                        .map(w => ({
                            widget_id: w.widget_id,
                            position: w.position,
                            config: JSON.parse(w.config_json || '{}')
                        }));
                    data.widgets = validWidgets;
                }
            }
            result = await apiCall(`/api/slides/${slideId}`, 'PUT', data);
            const index = currentSlides.findIndex(s => s.id == slideId);
            currentSlides[index] = result.data;
            newSlideId = slideId;
            showToast('Slide modifiée avec succès', 'success');
        } else {
            // Création idempotente : le même jeton (double clic, réessai) renvoie
            // la slide déjà créée au lieu d'en créer une seconde.
            data.request_token = slideSubmitToken || genererJetonSoumission();
            slideSubmitToken = data.request_token;
            result = await apiCall('/api/slides', 'POST', data);
            const indexExistante = currentSlides.findIndex(s => s.id === result.data.id);
            if (indexExistante >= 0) currentSlides[indexExistante] = result.data;
            else currentSlides.push(result.data);
            newSlideId = result.data.id;
            slideSubmitToken = '';
            showToast(
                result.deja_creee ? 'Cette slide était déjà enregistrée' : 'Slide créée avec succès',
                result.deja_creee ? 'info' : 'success'
            );
        }
        
        renderSlidesList();
        selectSlide(parseInt(newSlideId));
        
        // Fermer le modal
        const modalSlide = document.getElementById('slideModal');
        const instanceModal = modalSlide ? bootstrap.Modal.getInstance(modalSlide) : null;
        if (instanceModal) instanceModal.hide();
        
    } catch (error) {
        showToast(error.message || 'Erreur lors de l\'enregistrement', 'error');
        console.error(error);
    } finally {
        slideSaveEnCours = false;
        if (boutonEnregistrer) {
            boutonEnregistrer.disabled = false;
            boutonEnregistrer.innerHTML = libelleBouton;
        }
    }
}

async function deleteCurrentSlide() {
    if (!selectedSlideId) return;
    
    if (!confirm('Voulez-vous vraiment supprimer cette slide ?')) {
        return;
    }
    
    try {
        await apiCall(`/api/slides/${selectedSlideId}`, 'DELETE');
        
        currentSlides = currentSlides.filter(s => s.id !== selectedSlideId);
        selectedSlideId = null;
        
        renderSlidesList();
        document.getElementById('configContainer').innerHTML = `
            <div class="config-placeholder">
                <i class="bi bi-info-circle"></i>
                <p>Slide supprimée</p>
            </div>
        `;
        document.getElementById('previewContainer').innerHTML = `
            <div class="preview-placeholder">
                <i class="bi bi-tv-fill"></i>
                <p>Sélectionnez une slide</p>
            </div>
        `;
        document.getElementById('btnDeleteSlide').style.display = 'none';
        resetPreviewInfo();
        
        showToast('Slide supprimée', 'success');
        
        // Sélectionner une autre slide si disponible
        if (currentSlides.length > 0) {
            selectSlide(currentSlides[0].id);
        }
        
    } catch (error) {
        showToast('Erreur lors de la suppression', 'error');
        console.error(error);
    }
}

async function deleteAllSlides() {
    if (currentSlides.length === 0) {
        showToast('Aucune slide à supprimer', 'info');
        return;
    }

    if (!confirm(`Voulez-vous vraiment supprimer les ${currentSlides.length} slide(s) ? Cette action est irréversible.`)) {
        return;
    }

    try {
        await apiCall('/api/slides/all', 'DELETE');

        currentSlides = [];
        selectedSlideId = null;

        renderSlidesList();
        document.getElementById('configContainer').innerHTML = `
            <div class="config-placeholder">
                <i class="bi bi-info-circle"></i>
                <p>Toutes les slides ont été supprimées</p>
            </div>
        `;
        document.getElementById('previewContainer').innerHTML = `
            <div class="preview-placeholder">
                <i class="bi bi-tv-fill"></i>
                <p>Sélectionnez une slide</p>
            </div>
        `;
        document.getElementById('btnDeleteSlide').style.display = 'none';
        resetPreviewInfo();

        showToast('Toutes les slides ont été supprimées', 'success');
    } catch (error) {
        showToast('Erreur lors de la suppression', 'error');
        console.error(error);
    }
}

// ========== GESTION DES WIDGETS ==========
let currentEditingPosition = null;

function selectWidgetForPosition(slideId, position) {
    currentEditingPosition = { slideId, position };
    
    const container = document.getElementById('widgetConfigForm');
    
    container.innerHTML = `
        <div class="mb-3">
            <label class="form-label">Choisir un widget</label>
            <div class="widget-selector">
                ${currentWidgets.map(widget => `
                    <div class="widget-option" data-widget-id="${widget.id}" onclick="selectWidget(${widget.id})">
                        <div class="widget-option-icon">${widget.icone}</div>
                        <div class="widget-option-name">${widget.nom}</div>
                    </div>
                `).join('')}
            </div>
        </div>
    `;
    
    const modal = new bootstrap.Modal(document.getElementById('widgetConfigModal'));
    modal.show();
}

function selectWidget(widgetId) {
    document.querySelectorAll('.widget-option').forEach(el => el.classList.remove('selected'));
    document.querySelector(`[data-widget-id="${widgetId}"]`).classList.add('selected');
}

async function saveWidgetConfig() {
    // Mode configuration avancée
    if (currentEditingWidgetConfig) {
        return saveWidgetAdvancedConfig();
    }
    
    // Mode sélection de widget
    if (!currentEditingPosition) return;
    
    const selectedWidget = document.querySelector('.widget-option.selected');
    if (!selectedWidget) {
        showToast('Veuillez sélectionner un widget', 'warning');
        return;
    }
    
    const widgetId = parseInt(selectedWidget.getAttribute('data-widget-id'));
    const { slideId, position } = currentEditingPosition;
    
    try {
        // Récupérer la slide actuelle
        const slide = currentSlides.find(s => s.id === slideId);
        
        // Mettre à jour ou ajouter le widget
        const existingWidgetIndex = slide.widgets.findIndex(w => w.position === position);
        if (existingWidgetIndex >= 0) {
            slide.widgets[existingWidgetIndex] = {
                ...slide.widgets[existingWidgetIndex],
                widget_id: widgetId,
                position: position
            };
        } else {
            slide.widgets.push({
                slide_id: slideId,
                widget_id: widgetId,
                position: position,
                config_json: '{}'
            });
        }
        
        // Sauvegarder via l'API
        await apiCall(`/api/slides/${slideId}`, 'PUT', {
            nom: slide.nom,
            layout_id: slide.layout_id,
            temps_affichage: slide.temps_affichage,
            actif: slide.actif,
            widgets: slide.widgets.map(w => ({
                widget_id: w.widget_id,
                position: w.position,
                config: JSON.parse(w.config_json || '{}')
            }))
        });
        
        // Rafraîchir l'affichage
        const updatedSlide = await apiCall(`/api/slides/${slideId}`);
        const index = currentSlides.findIndex(s => s.id === slideId);
        currentSlides[index] = updatedSlide.data;
        
        renderPreview();
        renderConfig();
        
        bootstrap.Modal.getInstance(document.getElementById('widgetConfigModal')).hide();
        showToast('Widget ajouté avec succès', 'success');
        
    } catch (error) {
        showToast('Erreur lors de l\'ajout du widget', 'error');
        console.error(error);
    }
}

// ========== CONFIGURATION AVANCÉE DES WIDGETS ==========

/**
 * Définitions des options de configuration par type de widget
 */
const ECHELLE_FIELD = {
    key: 'echelle', label: "Échelle d'affichage (TV)", type: 'echelle',
    min: ECHELLE_WIDGET_MIN, max: ECHELLE_WIDGET_MAX,
    step: ECHELLE_WIDGET_PAS, default: '1'
};

// Réglage simple (même logique que l'Affichage Clair/Sombre) : la teinte de
// catégorie du widget. « Automatique » applique le mapping Verre & halo
// (Compteurs/Répartition = Production, Imprimantes = Parc, Missions = Planning).
const ACCENT_FIELD = {
    key: 'accent', label: 'Accent de catégorie', type: 'select', options: [
        { value: 'auto', label: 'Automatique (selon le widget)' },
        { value: 'production', label: 'Production — bleu' },
        { value: 'planning', label: 'Planning — ambre' },
        { value: 'parc', label: 'Parc — menthe' },
        { value: 'accueil', label: 'Accueil — sarcelle' },
        { value: 'rouge', label: 'Rouge' },
        { value: 'rose', label: 'Rose' },
        { value: 'violet', label: 'Violet' },
        { value: 'orange', label: 'Orange' },
        { value: 'brun', label: 'Brun' },
        { value: 'ardoise', label: 'Ardoise' },
        { value: 'aucun', label: 'Aucun (accent neutre)' }
    ], default: 'auto'
};

/** Met à jour la valeur affichée d'un champ échelle (« 1,10× »). */
function majChampEchelle(input, valeur) {
    if (!input) return;
    const nombre = normaliserEchelle(valeur);
    input.value = String(nombre);
    const champ = input.closest('.echelle-field');
    const sortie = champ ? champ.querySelector('.echelle-valeur') : null;
    if (sortie) sortie.textContent = formaterEchelle(nombre);
}

/** Bouton − / + du champ échelle : avance ou recule d'un pas de 0,05. */
function pasEchelle(bouton, delta) {
    const champ = bouton.closest('.echelle-field');
    const input = champ ? champ.querySelector('input[type="range"]') : null;
    if (!input) return;
    majChampEchelle(input, normaliserEchelle(input.value) + delta);
}

const PERIODE_FIELD = {
    key: 'periode', label: 'Période affichée', type: 'select', options: [
        { value: 'annee_scolaire', label: 'Année scolaire en cours' },
        { value: 'mois', label: 'Mois en cours' },
        { value: 'semaine', label: 'Semaine en cours' },
        { value: 'jour', label: "Aujourd'hui" },
        { value: 'cumul', label: 'Cumul depuis le début' }
    ], default: 'annee_scolaire'
};

const WIDGET_CONFIG_DEFINITIONS = {
    horloge: {
        titre: 'Horloge',
        fields: [
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            { key: 'format', label: 'Format horaire', type: 'select', options: [
                { value: '24h', label: '24 heures' },
                { value: '12h', label: '12 heures (AM/PM)' }
            ], default: '24h' },
            { key: 'afficher_secondes', label: 'Afficher les secondes', type: 'checkbox', default: true },
            { key: 'afficher_date', label: 'Afficher la date', type: 'checkbox', default: true },
            { key: 'style_horloge', label: 'Style visuel', type: 'select', options: [
                { value: 'classic', label: 'Classique' },
                { value: 'focus', label: 'Focus horaire' }
            ], default: 'classic' },
            { key: 'fond_type', label: 'Fond du widget', type: 'select', options: [
                { value: 'gradient_night', label: 'Gradient nuit' },
                { value: 'gradient_day', label: 'Gradient jour' },
                { value: 'tech', label: 'Style techno' },
                { value: 'image', label: 'Image personnalisée' }
            ], default: 'gradient_night' },
            { key: 'fond_image', label: 'Image de fond (si activée)', type: 'image_upload', default: '' },
            ECHELLE_FIELD
        ]
    },
    texte_libre: {
        titre: 'Texte libre',
        fields: [
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            { key: 'titre', label: 'Titre', type: 'text', default: 'Information', placeholder: 'Titre du bloc' },
            { key: 'contenu', label: 'Contenu', type: 'textarea', default: '', placeholder: 'Texte à afficher...' },
            { key: 'taille_texte', label: 'Taille du texte', type: 'select', options: [
                { value: 'small', label: 'Petit' },
                { value: 'normal', label: 'Normal' },
                { value: 'large', label: 'Grand' },
                { value: 'xlarge', label: 'Très grand' }
            ], default: 'normal' },
            { key: 'alignement', label: 'Alignement', type: 'select', options: [
                { value: 'left', label: 'Gauche' },
                { value: 'center', label: 'Centré' },
                { value: 'right', label: 'Droite' }
            ], default: 'left' },
            ECHELLE_FIELD
        ]
    },
    compteurs: {
        titre: 'Compteurs FabTrack',
        fields: [
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            { key: 'source_id', label: 'Source FabTrack', type: 'source_select', source_type: 'fabtrack', default: '' },
            PERIODE_FIELD,
            { key: 'afficher_en_attente', label: 'Afficher "À faire"', type: 'checkbox', default: true },
            { key: 'afficher_en_cours', label: 'Afficher "En cours"', type: 'checkbox', default: true },
            { key: 'afficher_termines', label: 'Afficher "Terminées"', type: 'checkbox', default: true },
            ECHELLE_FIELD
        ]
    },
    activites: {
        titre: 'Activités FabTrack',
        fields: [
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            { key: 'source_id', label: 'Source FabTrack', type: 'source_select', source_type: 'fabtrack', default: '' },
            PERIODE_FIELD,
            { key: 'nombre_max', label: "Nombre max d'activités", type: 'number', default: 5, min: 1, max: 20 },
            ECHELLE_FIELD
        ]
    },
    pretgo_tournee: {
        titre: 'Tournée du jour',
        fields: [
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            { key: 'nombre_max_arrets', label: "Nombre max d'arrêts affichés", type: 'number', default: 10, min: 1, max: 30 },
            { key: 'afficher_eleves', label: 'Afficher le nom des élèves', type: 'checkbox', default: true },
            { key: 'tri', label: 'Ordre de la tournée', type: 'select', options: [
                { value: 'heure_salle', label: 'Heure puis salle' },
                { value: 'salle', label: 'Salle' },
                { value: 'urgence', label: 'Urgence (retard)' },
                { value: 'etablissement', label: "Ordre de l'établissement" }
            ], default: 'heure_salle' },
            { key: 'intervalle_rafraichissement', label: 'Rafraîchir toutes les N secondes (min 30)', type: 'number', default: 120, min: 30, max: 3600 },
            ECHELLE_FIELD
        ]
    },
    pretgo_menus: {
        titre: 'Menu de la semaine',
        fields: [
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            { key: 'service', label: 'Service affiché', type: 'select', options: [
                { value: 'midi', label: 'Midi seul' },
                { value: 'soir', label: 'Soir seul' },
                { value: 'les_deux', label: 'Midi et soir' }
            ], default: 'midi' },
            { key: 'mode_compact', label: 'Mode compact : masquer les lignes identiques chaque jour', type: 'checkbox', default: true },
            { key: 'afficher_weekend', label: 'Afficher samedi et dimanche', type: 'checkbox', default: false },
            { key: 'afficher_allergenes', label: 'Afficher les allergènes', type: 'checkbox', default: true },
            { key: 'afficher_labels', label: 'Afficher les labels qualité', type: 'checkbox', default: true },
            { key: 'intervalle_rafraichissement', label: 'Rafraîchir toutes les N secondes (min 30)', type: 'number', default: 300, min: 30, max: 3600 },
            ECHELLE_FIELD
        ]
    },
    meteo: {
        titre: 'Météo',
        fields: [
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            { key: 'source_id', label: 'Source OpenWeatherMap', type: 'source_select', source_type: 'openweathermap', default: '' },
            { key: 'ville', label: 'Ville (override)', type: 'text', default: '', placeholder: 'Ex: Nancy, FR' },
            { key: 'unite', label: 'Unité', type: 'select', options: [
                { value: 'celsius', label: 'Celsius (°C)' },
                { value: 'fahrenheit', label: 'Fahrenheit (°F)' }
            ], default: 'celsius' },
            ECHELLE_FIELD
        ]
    },
    fabtrack_stats: {
        titre: 'Stats FabTrack',
        fields: [
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            { key: 'source_id', label: 'Source FabTrack', type: 'source_select', source_type: 'fabtrack', default: '' },
            PERIODE_FIELD,
            { key: 'nombre_max', label: "Nombre max de types affichés (0 = tous)", type: 'number', default: 0, min: 0, max: 50 },
            ECHELLE_FIELD
        ]
    },
    fabtrack_conso: {
        titre: 'Consommations FabTrack',
        fields: [
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            { key: 'source_id', label: 'Source FabTrack', type: 'source_select', source_type: 'fabtrack', default: '' },
            PERIODE_FIELD,
            { key: 'nombre_max', label: 'Nombre max de consommations', type: 'number', default: 10, min: 1, max: 100 },
            ECHELLE_FIELD
        ]
    },
    fabtrack_machines: {
        titre: 'État machines',
        fields: [
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            { key: 'source_id', label: 'Source FabTrack', type: 'source_select', source_type: 'fabtrack', default: '' },
            { key: 'afficher_inactives', label: 'Afficher les machines inactives', type: 'checkbox', default: false },
            ECHELLE_FIELD
        ]
    },
    fabtrack_missions: {
        titre: 'Missions FabTrack',
        fields: [
            { key: 'titre', label: 'Intitulé du widget', type: 'text', default: 'Missions', placeholder: 'Missions' },
            { key: 'source_id', label: 'Source FabTrack', type: 'source_select', source_type: 'fabtrack', default: '' },
            { key: 'nombre_max', label: 'Nombre max de missions dans le tableau', type: 'number', default: 10, min: 1, max: 50 },
            { key: 'nombre_chaudes', label: 'Nombre de missions chaudes (1 à 3)', type: 'number', default: 3, min: 1, max: 3 },
            { key: 'afficher_a_faire', label: 'Afficher "À faire"', type: 'checkbox', default: true },
            { key: 'afficher_en_cours', label: 'Afficher "En cours"', type: 'checkbox', default: true },
            { key: 'afficher_termine', label: 'Afficher "Terminé"', type: 'checkbox', default: false },
            { key: 'filtre_dependances', label: 'Missions avec service externe', type: 'select', options: [
                { value: 'toutes', label: 'Toutes les missions' },
                { value: 'externes', label: 'Uniquement avec service externe' },
                { value: 'sans_externe', label: 'Masquer celles avec service externe' }
            ], default: 'toutes' },
            { key: 'groupement', label: 'Groupement des missions (style Pundus)', type: 'select', options: [
                { value: 'chaudes', label: 'Missions chaudes puis le reste' },
                { value: 'echeance', label: "Par échéance : Aujourd'hui, Cette semaine, Plus tard" }
            ], default: 'chaudes' },
            { key: 'rotation', label: 'Rotation du détail des missions (9 s, style Pundus)', type: 'checkbox', default: true },
            { key: 'defilement', label: 'Défilement vertical automatique de la liste (style Pundus, si elle dépasse)', type: 'checkbox', default: true },
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            ECHELLE_FIELD
        ]
    },
    fabtrack_dependances: {
        titre: 'Dépendances externes',
        fields: [
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            { key: 'source_id', label: 'Source FabTrack', type: 'source_select', source_type: 'fabtrack', default: '' },
            { key: 'services', label: 'Services à surveiller (noms séparés par des virgules, vide = tous ; saisie partielle acceptée)', type: 'text', default: '', placeholder: 'Ex: CMIL, Rectorat' },
            { key: 'nombre_max', label: 'Nombre max de missions', type: 'number', default: 12, min: 1, max: 50 },
            { key: 'inclure_terminees', label: 'Inclure les missions terminées', type: 'checkbox', default: false },
            { key: 'afficher_etape', label: 'Afficher la dernière étape', type: 'checkbox', default: true },
            ECHELLE_FIELD
        ]
    },
    fabtrack_depassements: {
        titre: 'Dépassements de seuil',
        fields: [
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            { key: 'source_id', label: 'Source FabTrack', type: 'source_select', source_type: 'fabtrack', default: '' },
            { key: 'max_items', label: 'Nombre max de dépassements', type: 'number', default: 8, min: 1, max: 50 },
            ECHELLE_FIELD
        ]
    },
    imprimantes: {
        titre: 'Imprimantes 3D',
        fields: [
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            { key: 'source_id', label: 'Source imprimantes (Repetier / PrusaLink)', type: 'source_select', source_types: ['repetier', 'prusalink'], default: '' },
            { key: 'afficher_inactives', label: 'Afficher les imprimantes hors-ligne', type: 'checkbox', default: false },
            ECHELLE_FIELD
        ]
    },
    image: {
        titre: 'Image',
        fields: [
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            { key: 'image_url', label: 'Image', type: 'image_upload', default: '' },
            { key: 'titre_image', label: 'Titre (optionnel)', type: 'text', default: '', placeholder: 'Légende sous l\'image' },
            { key: 'object_fit', label: 'Ajustement', type: 'select', options: [
                { value: 'contain', label: 'Contenir (proportions gardées)' },
                { value: 'cover', label: 'Couvrir (recadré)' },
                { value: 'fill', label: 'Étirer' }
            ], default: 'contain' }
        ]
    },
    video: {
        titre: 'Vidéo',
        fields: [
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            { key: 'video_type', label: 'Type de source', type: 'select', options: [
                { value: 'local', label: 'Vidéo locale (uploadée)' },
                { value: 'youtube', label: 'YouTube (ID de la vidéo)' },
                { value: 'dailymotion', label: 'Dailymotion (ID de la vidéo)' },
                { value: 'url', label: 'URL directe (mp4, webm)' }
            ], default: 'local' },
            { key: 'video_src', label: 'Source vidéo', type: 'video_upload', default: '',
              placeholder: 'Upload une vidéo ou saisissez l\'ID YouTube / Dailymotion' },
            { key: 'autoplay', label: 'Lecture automatique', type: 'checkbox', default: true },
            { key: 'boucle', label: 'Boucle', type: 'checkbox', default: true },
            { key: 'muet', label: 'Muet (obligatoire pour autoplay)', type: 'checkbox', default: true }
        ]
    },
    webpage: {
        titre: 'Page web',
        fields: [
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            { key: 'page_url', label: 'URL de la page', type: 'text', default: '', placeholder: 'https://exemple.fr' },
            { key: 'rafraichir_secondes', label: 'Rafraîchir toutes les N secondes (0 = jamais, min 5)', type: 'number', default: 0, min: 0, max: 3600 }
        ]
    },
    timer: {
        titre: 'Timer',
        fields: [
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            { key: 'titre', label: 'Titre', type: 'text', default: 'Compte à rebours', placeholder: 'Ex: Portes ouvertes' },
            { key: 'date_cible', label: 'Date cible', type: 'date', default: '' },
            { key: 'heure_cible', label: 'Heure cible', type: 'time', default: '00:00' },
            { key: 'afficher_secondes', label: 'Afficher les secondes', type: 'checkbox', default: true },
            { key: 'affichage_compact', label: 'Affichage compact automatique (jours + heures au-delà de 24 h, secondes seulement sous 1 h)', type: 'checkbox', default: true },
            { key: 'message_fin', label: 'Message à l\'échéance (vide = « Terminé depuis … »)', type: 'text', default: '', placeholder: 'Ex: C\'est l\'heure !' },
            { key: 'fond_type', label: 'Fond du widget', type: 'select', options: [
                { value: 'countdown', label: 'Compte à rebours (chaud)' },
                { value: 'alert', label: 'Alerte événement' },
                { value: 'image', label: 'Image personnalisée' }
            ], default: 'countdown' },
            { key: 'fond_image', label: 'Image de fond (si activée)', type: 'image_upload', default: '' },
            ECHELLE_FIELD
        ]
    },
    gif: {
        titre: 'GIF',
        fields: [
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            { key: 'gif_type', label: 'Source du GIF', type: 'select', options: [
                { value: 'local', label: 'GIF local (uploadé)' },
                { value: 'url', label: 'URL directe' }
            ], default: 'local' },
            { key: 'gif_url', label: 'GIF local', type: 'image_upload', default: '' },
            { key: 'gif_direct_url', label: 'URL du GIF (.gif)', type: 'text', default: '', placeholder: 'https://media.tenor.com/.../tenor.gif' },
            { key: 'gif_object_fit', label: 'Ajustement', type: 'select', options: [
                { value: 'none', label: 'Taille d\'origine' },
                { value: 'contain', label: 'Centré (contenir)' },
                { value: 'cover', label: 'Couvrir' },
                { value: 'fill', label: 'Étendu (étirer)' },
                { value: 'scale-down', label: 'Réduire si nécessaire' }
            ], default: 'cover' },
            { key: 'gif_position', label: 'Position', type: 'select', options: [
                { value: 'center', label: 'Centre' },
                { value: 'top', label: 'Haut' },
                { value: 'bottom', label: 'Bas' },
                { value: 'left', label: 'Gauche' },
                { value: 'right', label: 'Droite' },
                { value: 'top left', label: 'Haut gauche' },
                { value: 'top right', label: 'Haut droite' },
                { value: 'bottom left', label: 'Bas gauche' },
                { value: 'bottom right', label: 'Bas droite' }
            ], default: 'center' },
            ECHELLE_FIELD
        ]
    },
    // Alias legacy conservés pour ouvrir la configuration même si un ancien code subsiste.
    fabtrack: {
        titre: 'Stats FabTrack',
        fields: [
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            { key: 'source_id', label: 'Source FabTrack', type: 'source_select', source_type: 'fabtrack', default: '' },
            PERIODE_FIELD,
            { key: 'nombre_max', label: "Nombre max de types affichés (0 = tous)", type: 'number', default: 0, min: 0, max: 50 },
            ECHELLE_FIELD
        ]
    },
    graph_conso: {
        titre: 'Consommations FabTrack',
        fields: [
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            { key: 'source_id', label: 'Source FabTrack', type: 'source_select', source_type: 'fabtrack', default: '' },
            PERIODE_FIELD,
            { key: 'nombre_max', label: 'Nombre max de consommations', type: 'number', default: 10, min: 1, max: 100 },
            ECHELLE_FIELD
        ]
    },
    machines: {
        titre: 'État machines',
        fields: [
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            { key: 'source_id', label: 'Source FabTrack', type: 'source_select', source_type: 'fabtrack', default: '' },
            { key: 'afficher_inactives', label: 'Afficher les machines inactives', type: 'checkbox', default: false },
            ECHELLE_FIELD
        ]
    },
    missions: {
        titre: 'Missions FabTrack',
        fields: [
            { key: 'source_id', label: 'Source FabTrack', type: 'source_select', source_type: 'fabtrack', default: '' },
            { key: 'nombre_max', label: 'Nombre max de missions dans le tableau', type: 'number', default: 10, min: 1, max: 50 },
            { key: 'nombre_chaudes', label: 'Nombre de missions chaudes (1 à 3)', type: 'number', default: 3, min: 1, max: 3 },
            { key: 'afficher_a_faire', label: 'Afficher "À faire"', type: 'checkbox', default: true },
            { key: 'afficher_en_cours', label: 'Afficher "En cours"', type: 'checkbox', default: true },
            { key: 'afficher_termine', label: 'Afficher "Terminé"', type: 'checkbox', default: false },
            { key: 'filtre_dependances', label: 'Missions avec service externe', type: 'select', options: [
                { value: 'toutes', label: 'Toutes les missions' },
                { value: 'externes', label: 'Uniquement avec service externe' },
                { value: 'sans_externe', label: 'Masquer celles avec service externe' }
            ], default: 'toutes' },
            { key: 'theme', label: 'Affichage', type: 'select', options: [
                { value: 'sombre', label: 'Sombre (par défaut)' },
                { value: 'clair', label: 'Clair' }
            ], default: 'sombre' },
            ECHELLE_FIELD
        ]
    }
};

// Ajoute le réglage d'accent à chaque widget qui a déjà un thème d'affichage.
Object.keys(WIDGET_CONFIG_DEFINITIONS).forEach(function(code) {
    const def = WIDGET_CONFIG_DEFINITIONS[code];
    if (!def || !Array.isArray(def.fields)) return;
    if (def.fields.some(function(f) { return f.key === 'accent'; })) return;
    if (!def.fields.some(function(f) { return f.key === 'theme'; })) return;
    const indexEchelle = def.fields.findIndex(function(f) { return f.key === 'echelle'; });
    if (indexEchelle >= 0) def.fields.splice(indexEchelle, 0, ACCENT_FIELD);
    else def.fields.push(ACCENT_FIELD);
});

function configureWidget(slideId, position) {
    const slide = currentSlides.find(s => s.id === slideId);
    if (!slide) return;
    
    const widget = slide.widgets.find(w => w.position === position);
    if (!widget) {
        showToast('Aucun widget à cette position', 'warning');
        return;
    }
    
    const widgetCode = widget.widget_code;
    const configDef = WIDGET_CONFIG_DEFINITIONS[widgetCode];
    
    if (!configDef || configDef.fields.length === 0) {
        showToast('Aucune option de configuration pour ce widget', 'info');
        return;
    }
    
    // Charger la config existante
    let currentConfig = {};
    try { currentConfig = JSON.parse(widget.config_json || '{}'); } catch(e) {}

    // Compatibilité : migrer l'ancienne config Tenor vers URL directe
    if (widgetCode === 'gif') {
        if (currentConfig.gif_type === 'tenor') {
            currentConfig.gif_type = 'url';
        }
        if (!currentConfig.gif_direct_url && currentConfig.tenor_gif_url) {
            currentConfig.gif_direct_url = currentConfig.tenor_gif_url;
        }
    }
    
    // Stocker le contexte d'édition
    currentEditingWidgetConfig = { slideId, position, widgetCode };
    
    // Construire le formulaire (async pour source_select)
    const formEl = document.getElementById('widgetConfigForm');
    buildWidgetConfigFormAsync(configDef, currentConfig).then(html => {
        formEl.innerHTML = html;
    });
    
    // Mettre à jour le titre du modal
    const modalTitle = document.querySelector('#widgetConfigModal .modal-title');
    modalTitle.textContent = 'Configurer : ' + configDef.titre;
    
    // Ouvrir le modal
    const modal = new bootstrap.Modal(document.getElementById('widgetConfigModal'));
    modal.show();
}

async function buildWidgetConfigFormAsync(configDef, currentConfig) {
    // Pre-fetch sources for source_select fields
    const sourceTypes = new Set();
    configDef.fields.forEach(f => {
        if (f.type === 'source_select') {
            const types = Array.isArray(f.source_types)
                ? f.source_types
                : (f.source_type ? [f.source_type] : []);
            types.forEach(st => sourceTypes.add(st));
        }
    });
    
    const sourcesCache = {};
    for (const st of sourceTypes) {
        try {
            const resp = await apiCall('/api/sources/by-type/' + st);
            sourcesCache[st] = resp.data || [];
        } catch (e) {
            sourcesCache[st] = [];
        }
    }

    // Précharger les médias déjà uploadés (images/vidéos) pour permettre la re-sélection.
    const mediaCache = { image: [], video: [] };
    try {
        const mediaResp = await apiCall('/api/medias');
        const medias = Array.isArray(mediaResp.data) ? mediaResp.data : [];
        mediaCache.image = medias.filter(m => m && m.type === 'image');
        mediaCache.video = medias.filter(m => m && m.type === 'video');
    } catch (e) {
        mediaCache.image = [];
        mediaCache.video = [];
    }
    
    return configDef.fields.map(field => {
        const value = currentConfig[field.key] !== undefined ? currentConfig[field.key] : field.default;
        return buildFieldHtml(field, value, sourcesCache, mediaCache);
    }).join('');
}

function buildFieldHtml(field, value, sourcesCache, mediaCache) {
    switch (field.type) {
        case 'source_select': {
            const types = Array.isArray(field.source_types)
                ? field.source_types
                : (field.source_type ? [field.source_type] : []);
            const vus = new Set();
            const sources = [];
            types.forEach(st => {
                ((sourcesCache || {})[st] || []).forEach(src => {
                    if (!vus.has(String(src.id))) {
                        vus.add(String(src.id));
                        sources.push(src);
                    }
                });
            });
            let optionsHtml = '<option value="">Auto (par défaut)</option>';
            sources.forEach(function(src) {
                const sel = String(value) === String(src.id) ? ' selected' : '';
                const status = src.derniere_erreur ? ' ⚠️' : (src.derniere_sync ? ' ✓' : '');
                const activeLabel = src.actif ? '' : ' (inactive)';
                optionsHtml += '<option value="' + src.id + '"' + sel + '>'
                    + escapeHtml(src.nom) + activeLabel + status + '</option>';
            });
            return '<div class="mb-3">' +
                '<label class="form-label">' + escapeHtml(field.label) + '</label>' +
                '<select class="form-select" data-config-key="' + field.key + '">' +
                optionsHtml +
                '</select>' +
                '<small class="form-text text-muted">Sélectionnez une source configurée dans Paramètres.</small>' +
                '</div>';
        }

        case 'text':
            return '<div class="mb-3">' +
                '<label class="form-label">' + escapeHtml(field.label) + '</label>' +
                '<input type="text" class="form-control" data-config-key="' + field.key + '" ' +
                'value="' + escapeHtml(String(value || '')) + '" ' +
                'placeholder="' + escapeHtml(field.placeholder || '') + '">' +
                '</div>';

        case 'number':
            return '<div class="mb-3">' +
                '<label class="form-label">' + escapeHtml(field.label) + '</label>' +
                '<input type="number" class="form-control" data-config-key="' + field.key + '" ' +
                'value="' + value + '" ' +
                (field.min !== undefined ? 'min="' + field.min + '" ' : '') +
                (field.max !== undefined ? 'max="' + field.max + '" ' : '') + '>' +
                '</div>';

        case 'echelle': {
            const echelle = normaliserEchelle(value);
            const min = field.min !== undefined ? field.min : ECHELLE_WIDGET_MIN;
            const max = field.max !== undefined ? field.max : ECHELLE_WIDGET_MAX;
            const pas = field.step !== undefined ? field.step : ECHELLE_WIDGET_PAS;
            const pasTexte = Number(pas).toFixed(2).replace('.', ',');
            return '<div class="mb-3 echelle-field">' +
                '<label class="form-label">' + escapeHtml(field.label) + '</label>' +
                '<div class="d-flex align-items-center gap-2">' +
                '<button type="button" class="btn btn-sm btn-outline-secondary" ' +
                'onclick="pasEchelle(this, -' + pas + ')" aria-label="Diminuer">&minus;</button>' +
                '<input type="range" class="form-range flex-grow-1" data-config-key="' + field.key + '" ' +
                'min="' + min + '" max="' + max + '" step="' + pas + '" value="' + echelle + '" ' +
                'oninput="majChampEchelle(this, this.value)">' +
                '<button type="button" class="btn btn-sm btn-outline-secondary" ' +
                'onclick="pasEchelle(this, ' + pas + ')" aria-label="Augmenter">+</button>' +
                '<output class="echelle-valeur badge bg-secondary">' + formaterEchelle(echelle) + '</output>' +
                '</div>' +
                '<small class="form-text text-muted">De ' + formaterEchelle(min) +
                ' à ' + formaterEchelle(max) + ', par pas de ' + pasTexte + '×. ' +
                'La valeur s\'applique au widget sur l\'écran TV.</small>' +
                '</div>';
        }

        case 'textarea':
            return '<div class="mb-3">' +
                '<label class="form-label">' + escapeHtml(field.label) + '</label>' +
                '<textarea class="form-control" data-config-key="' + field.key + '" rows="4" ' +
                'placeholder="' + escapeHtml(field.placeholder || '') + '">' +
                escapeHtml(String(value || '')) + '</textarea>' +
                '</div>';

        case 'select':
            return '<div class="mb-3">' +
                '<label class="form-label">' + escapeHtml(field.label) + '</label>' +
                '<select class="form-select" data-config-key="' + field.key + '">' +
                field.options.map(function(opt) {
                    return '<option value="' + escapeHtml(opt.value) + '"' +
                        (String(value) === String(opt.value) ? ' selected' : '') + '>' +
                        escapeHtml(opt.label) + '</option>';
                }).join('') +
                '</select>' +
                '</div>';

        case 'checkbox':
            return '<div class="mb-3">' +
                '<div class="form-check form-switch">' +
                '<input class="form-check-input" type="checkbox" data-config-key="' + field.key + '" ' +
                (value ? 'checked' : '') + '>' +
                '<label class="form-check-label">' + escapeHtml(field.label) + '</label>' +
                '</div>' +
                '</div>';

        case 'image_upload':
            const images = (mediaCache && Array.isArray(mediaCache.image)) ? mediaCache.image : [];
            const imageOptions = ['<option value="">Sélectionner une image déjà uploadée</option>'];
            images.forEach(function(media) {
                const mediaUrl = String(media.url || '');
                const selected = String(value || '') === mediaUrl ? ' selected' : '';
                const label = media.filename || mediaUrl;
                imageOptions.push('<option value="' + escapeHtml(mediaUrl) + '"' + selected + '>' + escapeHtml(label) + '</option>');
            });
            return '<div class="mb-3">' +
                '<label class="form-label">' + escapeHtml(field.label) + '</label>' +
                (value ? '<div class="mb-2"><img src="' + escapeHtml(value) + '" style="max-width:100%;max-height:120px;border-radius:6px;border:1px solid #dee2e6;"></div>' : '') +
                '<input type="hidden" data-config-key="' + field.key + '" value="' + escapeHtml(String(value || '')) + '">' +
                '<select class="form-select mb-2" onchange="selectExistingMedia(this, \'' + field.key + '\', \'image\')">' +
                imageOptions.join('') +
                '</select>' +
                '<input type="file" class="form-control" accept="image/*" onchange="uploadImageField(this, \'' + field.key + '\')">' +
                '<small class="form-text text-muted">JPG, PNG, GIF, WebP, SVG acceptés.</small>' +
                '</div>';

        case 'video_upload':
            const videos = (mediaCache && Array.isArray(mediaCache.video)) ? mediaCache.video : [];
            const videoOptions = ['<option value="">Sélectionner une vidéo déjà uploadée</option>'];
            videos.forEach(function(media) {
                const mediaUrl = String(media.url || '');
                const selected = String(value || '') === mediaUrl ? ' selected' : '';
                const label = media.filename || mediaUrl;
                videoOptions.push('<option value="' + escapeHtml(mediaUrl) + '"' + selected + '>' + escapeHtml(label) + '</option>');
            });
            return '<div class="mb-3">' +
                '<label class="form-label">' + escapeHtml(field.label) + '</label>' +
                '<input type="hidden" data-config-key="' + field.key + '" value="' + escapeHtml(String(value || '')) + '">' +
                (value ? '<div class="mb-2"><small class="text-success"><i class="bi bi-check-circle"></i> ' + escapeHtml(value) + '</small></div>' : '') +
                '<select class="form-select mb-2" onchange="selectExistingMedia(this, \'' + field.key + '\', \'video\')">' +
                videoOptions.join('') +
                '</select>' +
                '<input type="file" class="form-control mb-2" accept="video/mp4,video/webm,video/ogg" onchange="uploadVideoField(this, \'' + field.key + '\')">' +
                '<input type="text" class="form-control" placeholder="Ou saisissez l\'ID YouTube/Dailymotion ou une URL" ' +
                'value="' + escapeHtml(String(value || '')) + '" ' +
                'onchange="this.closest(\'.mb-3\').querySelector(\'[data-config-key=\\x22' + field.key + '\\x22]\').value = this.value">' +
                '<small class="form-text text-muted">Upload MP4/WebM ou saisissez un ID (ex: dQw4w9WgXcQ pour YouTube).</small>' +
                '</div>';

        case 'date':
            return '<div class="mb-3">' +
                '<label class="form-label">' + escapeHtml(field.label) + '</label>' +
                '<input type="date" class="form-control" data-config-key="' + field.key + '" ' +
                'value="' + escapeHtml(String(value || '')) + '">' +
                '</div>';

        case 'time':
            return '<div class="mb-3">' +
                '<label class="form-label">' + escapeHtml(field.label) + '</label>' +
                '<input type="time" class="form-control" data-config-key="' + field.key + '" ' +
                'value="' + escapeHtml(String(value || '')) + '">' +
                '</div>';

        case 'hidden':
            return '<input type="hidden" data-config-key="' + field.key + '" value="' + escapeHtml(String(value || '')) + '">';

        default:
            return '';
    }
}

function buildWidgetConfigForm(configDef, currentConfig) {
    return configDef.fields.map(field => {
        const value = currentConfig[field.key] !== undefined ? currentConfig[field.key] : field.default;
        return buildFieldHtml(field, value, {}, { image: [], video: [] });
    }).join('');
}

async function saveWidgetAdvancedConfig() {
    if (!currentEditingWidgetConfig) return;
    
    const { slideId, position, widgetCode } = currentEditingWidgetConfig;
    const configDef = WIDGET_CONFIG_DEFINITIONS[widgetCode];
    if (!configDef) return;
    
    // Collecter les valeurs du formulaire
    const newConfig = {};
    const formEl = document.getElementById('widgetConfigForm');
    
    configDef.fields.forEach(function(field) {
        const input = formEl.querySelector('[data-config-key="' + field.key + '"]');
        if (!input) return;
        
        switch (field.type) {
            case 'checkbox':
                newConfig[field.key] = input.checked;
                break;
            case 'number':
                newConfig[field.key] = parseInt(input.value) || field.default;
                break;
            case 'echelle':
                newConfig[field.key] = String(normaliserEchelle(input.value));
                break;
            case 'source_select':
                newConfig[field.key] = input.value ? parseInt(input.value) : null;
                break;
            default:
                newConfig[field.key] = input.value;
                break;
        }
    });
    
    // Accepter un code <iframe ...> collé tel quel : on en extrait l'URL du src
    if (widgetCode === 'webpage' && newConfig.page_url) {
        const iframeMatch = String(newConfig.page_url).match(/<iframe[^>]*\ssrc\s*=\s*["']([^"']+)["']/i);
        if (iframeMatch) {
            const tmp = document.createElement('textarea');
            tmp.innerHTML = iframeMatch[1];
            newConfig.page_url = tmp.value.trim();
            showToast("URL extraite du code iframe", 'info');
        }
    }

    try {
        // Normaliser/résoudre les URLs GIF avant sauvegarde (ex: lien Tenor non direct)
        if (widgetCode === 'gif' && newConfig.gif_type === 'url' && newConfig.gif_direct_url) {
            const rawGifUrl = String(newConfig.gif_direct_url || '').trim();
            if (rawGifUrl) {
                newConfig.gif_direct_url = rawGifUrl;
                try {
                    const resolved = await apiCall('/api/gif/resolve?url=' + encodeURIComponent(rawGifUrl));
                    if (resolved && resolved.success && resolved.url) {
                        if (resolved.url !== rawGifUrl) {
                            showToast('URL GIF convertie vers un lien direct', 'info');
                        }
                        newConfig.gif_direct_url = resolved.url;
                    }
                } catch (resolveError) {
                    // On garde l'URL brute pour ne pas bloquer l'utilisateur.
                    console.warn('Impossible de résoudre l\'URL GIF:', resolveError);
                    showToast('URL GIF non vérifiée. Utilisez de préférence un lien direct .gif', 'warning');
                }
            }
        }

        // Mettre à jour la config du widget dans la slide
        const slide = currentSlides.find(s => s.id === slideId);
        const widget = slide.widgets.find(w => w.position === position);
        widget.config_json = JSON.stringify(newConfig);
        
        // Sauvegarder via l'API
        await apiCall('/api/slides/' + slideId, 'PUT', {
            nom: slide.nom,
            layout_id: slide.layout_id,
            temps_affichage: slide.temps_affichage,
            actif: slide.actif,
            widgets: slide.widgets.map(function(w) {
                return {
                    widget_id: w.widget_id,
                    position: w.position,
                    config: JSON.parse(w.config_json || '{}')
                };
            })
        });
        
        // Rafraîchir les données
        const updatedSlide = await apiCall('/api/slides/' + slideId);
        const index = currentSlides.findIndex(s => s.id === slideId);
        currentSlides[index] = updatedSlide.data;
        
        renderPreview();
        renderConfig();
        
        bootstrap.Modal.getInstance(document.getElementById('widgetConfigModal')).hide();
        showToast('Configuration sauvegardée', 'success');
        
    } catch (error) {
        showToast('Erreur lors de la sauvegarde', 'error');
        console.error(error);
    }
    
    currentEditingWidgetConfig = null;
}

async function removeWidget(slideId, position) {
    if (!confirm('Retirer ce widget ?')) return;
    
    try {
        const slide = currentSlides.find(s => s.id === slideId);
        slide.widgets = slide.widgets.filter(w => w.position !== position);
        
        // Sauvegarder
        await apiCall(`/api/slides/${slideId}`, 'PUT', {
            nom: slide.nom,
            layout_id: slide.layout_id,
            temps_affichage: slide.temps_affichage,
            actif: slide.actif,
            widgets: slide.widgets.map(w => ({
                widget_id: w.widget_id,
                position: w.position,
                config: JSON.parse(w.config_json || '{}')
            }))
        });
        
        // Rafraîchir
        const updatedSlide = await apiCall(`/api/slides/${slideId}`);
        const index = currentSlides.findIndex(s => s.id === slideId);
        currentSlides[index] = updatedSlide.data;
        
        renderPreview();
        renderConfig();
        showToast('Widget retiré', 'success');
        
    } catch (error) {
        showToast('Erreur lors de la suppression', 'error');
        console.error(error);
    }
}
