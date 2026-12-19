/* ==========================================================================
   FabBoard — Pundus v2.1 : animations des widgets (intégration de la maquette)
   Couche additive, limitée au style Pundus (body.dashboard-tv.pundus) : le style
   Classique garde son rendu d'origine (aucun décor, aucune transition, aucun
   bornage d'échelle n'est posé hors Pundus). Aucun appel réseau, aucune donnée
   modifiée : on ne fait qu'habiller les vrais widgets et réagir à leurs mises à
   jour (fabboard:refresh, horloge globale, timer, changements de slide).
   Les mouvements sont dans static/css/pundus-animations.css.
   ========================================================================== */
(function () {
    'use strict';

    const mqReduit = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
    const etat = {
        compteurs: {},
        chaudes: {},
    };
    let enCours = false;
    let observateur = null;
    let planifie = false;
    let calqueEnCours = null;

    const actif = () => !!(document.body && document.body.classList.contains('pundus'));
    const estReduit = () => !!(document.body && document.body.classList.contains('anim-reduit'))
        || !!(mqReduit && mqReduit.matches);
    const conteneur = () => document.getElementById('dashboard-container');
    const grille = () => {
        const c = conteneur();
        if (!c) return null;
        const grilles = c.querySelectorAll('.dashboard-grid:not(.anim-calque-sortie)');
        return grilles.length ? grilles[grilles.length - 1] : null;
    };

    /* --------------------------------------------------------------------
       ÉCHELLE DES WIDGETS : plage du slider 0,50 → 4,00, sans plafond par widget
       FabBoard pose --ws (inline) et la classe widget-scale-* sur la cellule ;
       on recopie --ws dans --ws-dem, que pundus-animations.css applique tel quel
       (seuls les décors animés --anim-k restent bornés à 1,5).
       -------------------------------------------------------------------- */
    function normaliserTaille(valeur) {
        const n = Number(String(valeur).replace(',', '.'));
        if (!Number.isFinite(n)) return 1;
        return Math.round(Math.min(4, Math.max(0.5, n)) * 100) / 100;
    }

    function bornerEchelles() {
        if (!actif()) return;
        document.querySelectorAll('#dashboard-container .dashboard-widget').forEach((w) => {
            const brut = (w.style.getPropertyValue('--ws') || '').trim();
            const v = brut === '' ? 1 : normaliserTaille(brut);
            const attendu = (brut === '' || v === 1) ? '' : String(v);
            if (w.style.getPropertyValue('--ws-dem') !== attendu) {
                if (attendu === '') w.style.removeProperty('--ws-dem');
                else w.style.setProperty('--ws-dem', attendu);
            }
            if (w.classList.contains('anim-taille-petite') !== (v <= 0.65)) {
                w.classList.toggle('anim-taille-petite', v <= 0.65);
            }
        });
    }

    /* --------------------------------------------------------------------
       1. HORLOGE : cadran dessiné + bascule des chiffres à la minute
       Le texte de l'heure est écrit par dashboard.js (updateClock) via
       PundusAnim.majHorloge : chiffres groupés en trois blocs.
       -------------------------------------------------------------------- */
    function svgDial() {
        let ticks = '';
        for (let i = 0; i < 12; i++) {
            const a = (i * 30) * Math.PI / 180;
            const r1 = i % 3 === 0 ? 17.5 : 20;
            const r2 = 23;
            ticks += '<line x1="' + (30 + Math.sin(a) * r1).toFixed(2) + '" y1="' + (30 - Math.cos(a) * r1).toFixed(2) +
                '" x2="' + (30 + Math.sin(a) * r2).toFixed(2) + '" y2="' + (30 - Math.cos(a) * r2).toFixed(2) +
                '" stroke="currentColor" stroke-width="' + (i % 3 === 0 ? 2.2 : 1.2) + '" stroke-linecap="round"/>';
        }
        return '<svg viewBox="0 0 60 60" aria-hidden="true">' +
            '<circle cx="30" cy="30" r="25.5" fill="none" stroke="currentColor" stroke-width="2.2"/>' + ticks +
            '<line class="anim-aiguille-minute" x1="30" y1="30" x2="30" y2="15" stroke="currentColor" stroke-width="2.8" stroke-linecap="round"/>' +
            '<line class="anim-aiguille-seconde" x1="30" y1="33" x2="30" y2="8" stroke-width="1.8" stroke-linecap="round"/>' +
            '<circle cx="30" cy="30" r="2.4" fill="currentColor"/></svg>';
    }

    function initHorloge() {
        document.querySelectorAll('#dashboard-container .widget-horloge').forEach((w) => {
            if (w.querySelector('.anim-horloge-dial')) return;
            const dial = document.createElement('div');
            dial.className = 'anim-horloge-dial';
            dial.setAttribute('aria-hidden', 'true');
            dial.innerHTML = svgDial();
            w.appendChild(dial);
            const maintenant = (typeof getServerNow === 'function') ? getServerNow() : new Date();
            const s = maintenant.getSeconds();
            const m = maintenant.getMinutes();
            const sec = dial.querySelector('.anim-aiguille-seconde');
            const min = dial.querySelector('.anim-aiguille-minute');
            if (sec) {
                sec.style.transform = 'rotate(' + (s * 6) + 'deg)';
                sec.style.animationDelay = '-' + s + 's';
            }
            if (min) {
                min.style.transform = 'rotate(' + ((m + s / 60) * 6) + 'deg)';
                min.style.animationDelay = '-' + (m * 60 + s) + 's';
            }
        });
    }

    /** Écrit l'heure dans .horloge-heure (appelé par dashboard.js, chaque seconde). */
    function majHorloge(el, now) {
        if (!el) return;
        const root = el.closest ? el.closest('.widget-horloge') : null;
        const formatHoraire = (root && root.dataset.timeFormat || '24h').toLowerCase();
        const showSeconds = (root && root.dataset.showSeconds || '1') !== '0';
        let parts;
        if (window.FabBoardClock && typeof window.FabBoardClock.formatHeure === 'function') {
            parts = window.FabBoardClock.formatHeure(now, formatHoraire, showSeconds);
        } else {
            const p = (n) => String(n).padStart(2, '0');
            parts = {
                heure: p(now.getHours()) + ':' + p(now.getMinutes()) + (showSeconds ? ':' + p(now.getSeconds()) : ''),
                periode: '',
            };
        }
        const morceaux = parts.heure.split(':');
        if (el.dataset.animHeure !== '1' || !el.querySelector('.anim-horloge-heures')) {
            el.innerHTML = '<span class="anim-horloge-groupe anim-horloge-heures"></span>' +
                '<span class="anim-horloge-sep">:</span>' +
                '<span class="anim-horloge-groupe anim-horloge-minutes"></span>' +
                (morceaux.length > 2 ? '<span class="anim-horloge-sep">:</span><span class="anim-horloge-groupe anim-horloge-secondes"></span>' : '');
            el.dataset.animHeure = '1';
            el.dataset.animMinute = '';
        }
        const heures = el.querySelector('.anim-horloge-heures');
        const minutes = el.querySelector('.anim-horloge-minutes');
        const secondes = el.querySelector('.anim-horloge-secondes');
        if (heures) heures.textContent = morceaux[0] || '';
        if (minutes) minutes.textContent = morceaux[1] || '';
        if (secondes) secondes.textContent = morceaux[2] || '';
        const ancienne = el.dataset.animMinute;
        if (ancienne !== '' && ancienne !== morceaux[1] && minutes && !estReduit()) {
            minutes.animate([
                { translate: '0 0', rotate: '0deg', opacity: 1, offset: 0 },
                { translate: '0 -0.2em', rotate: '-2.5deg', opacity: 0.5, offset: 0.45 },
                { translate: '0 0', rotate: '0deg', opacity: 1, offset: 1 },
            ], { duration: 340, easing: 'cubic-bezier(0.2, 0.9, 0.25, 1)' });
        }
        el.dataset.animMinute = morceaux[1] || '';
        let periode = el.querySelector('.horloge-period');
        if (parts.periode) {
            if (!periode) {
                periode = document.createElement('span');
                periode.className = 'horloge-period';
                el.appendChild(periode);
            }
            if (periode.textContent !== parts.periode) periode.textContent = parts.periode;
        } else if (periode) {
            periode.remove();
        }
    }

    /* --------------------------------------------------------------------
       2. TIMER : sablier dessiné à la place de l'icône du titre + pulsation
       sous 1 minute (classe anim-urgent).
       -------------------------------------------------------------------- */
    function svgSablier() {
        return '<svg viewBox="0 0 24 24" aria-hidden="true">' +
            '<path d="M7 3h10M8 3v3.2L12 10l4-3.8V3M8 21h8M8 21v-3.2L12 14l4 3.8V21" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>' +
            '<path d="M9.3 4.8h5.4L12 8.2z" fill="currentColor"/>' +
            '<path class="anim-sable-bas" d="M9.2 19.2h5.6L12 15.8z" fill="currentColor"/>' +
            '<circle class="anim-sable-grain g1" cx="12" cy="9.4" r="1.05" fill="currentColor"/>' +
            '<circle class="anim-sable-grain g2" cx="11.6" cy="9.8" r="0.9" fill="currentColor"/>' +
            '<circle class="anim-sable-grain g3" cx="12.3" cy="9.6" r="0.85" fill="currentColor"/></svg>';
    }

    function initTimer() {
        document.querySelectorAll('#dashboard-container .widget-timer').forEach((w) => {
            const titre = w.querySelector('h3');
            if (!titre || titre.querySelector('.anim-sablier')) return;
            const icone = titre.querySelector('.bi');
            if (!icone) return;
            const sab = document.createElement('span');
            sab.className = 'anim-sablier';
            sab.setAttribute('aria-hidden', 'true');
            sab.innerHTML = svgSablier();
            icone.replaceWith(sab);
        });
    }

    function majUrgenceTimer() {
        const now = (typeof getServerNow === 'function') ? getServerNow() : new Date();
        document.querySelectorAll('#dashboard-container .widget-timer').forEach((w) => {
            const display = w.querySelector('.timer-display[data-target]');
            const cible = display ? new Date(display.dataset.target) : null;
            const reste = cible && !Number.isNaN(cible.getTime()) ? cible.getTime() - now.getTime() : -1;
            const urgent = reste > 0 && reste < 60000 && !display.hidden;
            if (w.classList.contains('anim-urgent') !== urgent) w.classList.toggle('anim-urgent', urgent);
        });
    }

    /* --------------------------------------------------------------------
       3. COMPTEURS : les chiffres modifiés roulent au changement de valeur.
       Le widget réécrit ses valeurs ; on garde la dernière valeur connue par
       compteur et on anime les seuls chiffres qui changent.
       -------------------------------------------------------------------- */
    function initCompteurs() {
        document.querySelectorAll('#dashboard-container .widget-compteurs .compteur-item').forEach((item) => {
            const el = item.querySelector('.compteur-value');
            if (!el || el.dataset.animChars === '1') return;
            const cle = Array.from(item.classList).find((c) => c.indexOf('compteur-item--') === 0) || 'compteur';
            const texte = el.textContent;
            const ancien = etat.compteurs[cle];
            el.dataset.animChars = '1';
            el.dataset.animTexte = texte;
            el.innerHTML = '';
            const aAnimer = [];
            for (let i = 0; i < texte.length; i++) {
                const sp = document.createElement('span');
                sp.className = 'anim-chiffre';
                sp.textContent = texte[i];
                el.appendChild(sp);
                if (ancien !== undefined && (texte[i] !== ancien[i] || i >= ancien.length)) aAnimer.push(sp);
            }
            etat.compteurs[cle] = texte;
            if (ancien === undefined || estReduit()) return;
            aAnimer.forEach((sp, i) => {
                sp.animate([
                    { translate: '0 0.58em', rotate: '3deg', opacity: 0 },
                    { translate: '0 0', rotate: '0deg', opacity: 1 },
                ], { duration: 320, delay: i * 25, easing: 'cubic-bezier(0.2, 0.9, 0.25, 1)', fill: 'both' });
            });
        });
    }

    /* --------------------------------------------------------------------
       5. MISSIONS : cachet sur la mission chaude, point sur les retards
       -------------------------------------------------------------------- */
    function initMissions() {
        document.querySelectorAll('#dashboard-container .widget-fabtrack-missions').forEach((w) => {
            const premier = w.querySelector('.mission-chaud-banniere');
            const entete = w.querySelector('.missions-widget-entete');
            w.querySelectorAll('.anim-cachet').forEach((c) => {
                // Le cachet vit dans l'en-tête du widget, jamais dans une carte,
                // et disparaît s'il n'y a plus de mission chaude.
                if (!premier || !entete || c.parentNode !== entete) c.remove();
            });
            if (premier && entete) {
                let cachet = Array.from(entete.children).find((c) => c.classList.contains('anim-cachet')) || null;
                const neuf = !cachet;
                if (!cachet) {
                    cachet = document.createElement('span');
                    cachet.className = 'anim-cachet';
                    cachet.setAttribute('aria-hidden', 'true');
                    cachet.innerHTML = 'NOUVEAU';
                    // Dans l'en-tête du widget, à droite du titre : hors du
                    // flux des cartes, il ne recouvre jamais leur contenu.
                    entete.appendChild(cachet);
                }
                const titre = premier.querySelector('.mission-titre');
                const ident = titre ? titre.textContent.trim() : '';
                const cle = w.id || 'missions';
                const change = etat.chaudes[cle] !== ident;
                etat.chaudes[cle] = ident;
                if (neuf) {
                    // Cachet visible dès le premier rendu (ou après réécriture du widget).
                    cachet.classList.add('anim-actif');
                } else if (change) {
                    // Nouvelle mission chaude : le cachet se repose.
                    cachet.classList.remove('anim-actif');
                    void cachet.offsetWidth;
                    cachet.classList.add('anim-actif');
                }
            }
            w.querySelectorAll('.mission-retard').forEach((pill) => {
                if (pill.querySelector('.anim-point-retard') || pill.closest('.missions-filtres-services')) return;
                const point = document.createElement('span');
                point.className = 'anim-point-retard';
                point.setAttribute('aria-hidden', 'true');
                pill.prepend(point);
            });
        });
    }

    /* --------------------------------------------------------------------
       6. IMPRIMANTES : buse qui dépose le filament + point d'état
       -------------------------------------------------------------------- */
    function svgBuse() {
        // Cadre serré sur le dessin (encre x 3..40, y 2..24) : toute la buse et
        // le trait restent dans la boîte .anim-buse, qui coupe le débordement.
        return '<svg viewBox="3 2 37 22" aria-hidden="true">' +
            '<g class="anim-buse-tete">' +
            '<rect x="3" y="2" width="13" height="7" rx="2" fill="currentColor"/>' +
            '<path d="M6 9h7l-2.2 4.2H8.2z" fill="currentColor"/>' +
            '<circle class="anim-buse-goutte" cx="9.5" cy="14.6" r="1.15" fill="currentColor"/>' +
            '</g>' +
            '<rect class="anim-buse-couche c1" x="3" y="21.4" width="34" height="2.6" rx="1.3" fill="currentColor"/>' +
            '<rect class="anim-buse-couche c2" x="3" y="17.2" width="34" height="2.6" rx="1.3" fill="currentColor"/>' +
            '</svg>';
    }

    function initImprimantes() {
        document.querySelectorAll('#dashboard-container .widget-imprimantes .printer-card').forEach((card) => {
            const badge = card.querySelector('.badge');
            // Nom tronqué visuellement (ellipse) : l'infobulle donne le nom complet.
            const nom = card.querySelector('.printer-name');
            if (nom && !nom.title) nom.title = (nom.textContent || '').trim();
            if (card.dataset.animPrint !== '1') {
                card.dataset.animPrint = '1';
                if (!badge) return;
                const texte = (badge.textContent || '').trim();
                const point = document.createElement('span');
                point.className = 'anim-etat';
                point.setAttribute('aria-hidden', 'true');
                if (/en cours/i.test(texte)) {
                    point.classList.add('anim-etat--actif');
                    const buse = document.createElement('span');
                    buse.className = 'anim-buse';
                    buse.setAttribute('aria-hidden', 'true');
                    buse.innerHTML = svgBuse();
                    card.appendChild(buse);
                } else if (/prêt/i.test(texte)) {
                    point.classList.add('anim-etat--pret');
                } else {
                    point.classList.add('anim-etat--panne');
                }
                badge.prepend(point);
            }
            // Classe d'état posée en JS (pas de sélecteur :has, absent de certains
            // navigateurs de TV) : les hachures ne défilent que si le point d'état
            // porte anim-etat--actif (« En cours »).
            card.classList.toggle('anim-print-actif', !!(badge && badge.querySelector('.anim-etat--actif')));
        });
    }

    /* --------------------------------------------------------------------
       7. MÉTÉO : rayons, dérive, gouttes ; trois états alimentés par les
       vraies données (classes meteo-sunny / cloudy / rain posées par le
       widget d'après le code météo).
       -------------------------------------------------------------------- */
    function svgRayons() {
        let traits = '';
        for (let i = 0; i < 8; i++) {
            const a = (i * 45) * Math.PI / 180;
            const r1 = 24, r2 = i % 2 === 0 ? 34 : 31;
            traits += '<line x1="' + (30 + Math.sin(a) * r1).toFixed(2) + '" y1="' + (30 - Math.cos(a) * r1).toFixed(2) +
                '" x2="' + (30 + Math.sin(a) * r2).toFixed(2) + '" y2="' + (30 - Math.cos(a) * r2).toFixed(2) +
                '" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/>';
        }
        return '<svg viewBox="0 0 60 60" aria-hidden="true">' + traits + '</svg>';
    }

    function majEtatMeteo(w) {
        const classes = w.classList;
        let mode = 'nuage';
        if (classes.contains('meteo-sunny')) mode = 'soleil';
        else if (classes.contains('meteo-rain') || classes.contains('meteo-storm')) mode = 'pluie';
        w.classList.toggle('anim-meteo-nuage', mode === 'nuage');
        w.classList.toggle('anim-meteo-pluie', mode === 'pluie');
        w.classList.toggle('anim-meteo-soleil', mode === 'soleil');
    }

    function initMeteo() {
        document.querySelectorAll('#dashboard-container .widget-meteo').forEach((w) => {
            if (!w.querySelector('.anim-meteo-rayons')) {
                const rayons = document.createElement('span');
                rayons.className = 'anim-meteo-rayons';
                rayons.setAttribute('aria-hidden', 'true');
                rayons.innerHTML = svgRayons();
                w.appendChild(rayons);
                const gouttes = document.createElement('span');
                gouttes.className = 'anim-meteo-gouttes';
                gouttes.setAttribute('aria-hidden', 'true');
                gouttes.innerHTML = '<i></i><i></i><i></i>';
                w.appendChild(gouttes);
            }
            majEtatMeteo(w);
        });
    }

    /* --------------------------------------------------------------------
       8. ACTIVITÉS : nouvelle ligne qui glisse + trait de feutre.
       On compare la première ligne à celle du rafraîchissement précédent.
       -------------------------------------------------------------------- */
    function initActivites() {
        document.querySelectorAll('#dashboard-container .widget-activites .activites-list').forEach((liste) => {
            const premiere = liste.querySelector('.activite-item');
            if (!premiere) return;
            const cle = (premiere.textContent || '').replace(/\s+/g, ' ').trim();
            const ancienne = liste.dataset.animCle;
            liste.dataset.animCle = cle;
            if (ancienne === undefined || ancienne === cle) return;
            liste.querySelectorAll('.activite-item.anim-nouvelle').forEach((el) => el.classList.remove('anim-nouvelle'));
            premiere.classList.add('anim-nouvelle');
            clearTimeout(liste._animNouvelle);
            liste._animNouvelle = setTimeout(() => premiere.classList.remove('anim-nouvelle'), 900);
        });
    }

    /* --------------------------------------------------------------------
       Arrivée sur une diapo : cadres tracés + tuiles posées, barres qui
       poussent (répartition), lignes tracées + cachet (Missions).
       -------------------------------------------------------------------- */
    function rejouerArrivee() {
        if (!actif()) return;
        const g = grille();
        if (!g) return;
        rafraichir();
        if (estReduit()) return;
        g.querySelectorAll(':scope > .dashboard-widget').forEach((cell, i) => {
            cell.style.setProperty('--anim-i', String(i));
            cell.querySelectorAll('.timer-unit, .printer-card, .mission-chaud-banniere').forEach((t) => {
                t.style.setProperty('--anim-i', String(i));
            });
        });
        g.classList.remove('anim-entree');
        void g.offsetWidth;
        g.classList.add('anim-entree');
        g.querySelectorAll('.widget-fabtrack-stats, .widget-fabtrack-missions').forEach((w) => {
            w.classList.remove('anim-arrivee');
            void w.offsetWidth;
            w.classList.add('anim-arrivee');
        });
        g.querySelectorAll('.widget-fabtrack-missions .anim-cachet.anim-actif').forEach((c) => {
            c.classList.remove('anim-actif');
            void c.offsetWidth;
            c.classList.add('anim-actif');
        });
        clearTimeout(rejouerArrivee._timer);
        rejouerArrivee._timer = setTimeout(() => {
            g.classList.remove('anim-entree');
            g.querySelectorAll('.anim-arrivee').forEach((w) => w.classList.remove('anim-arrivee'));
        }, 1400);
    }

    /* --------------------------------------------------------------------
       Transitions de diapo : fondu (défaut), glissement, papier tourné.
       Calque de sortie = copie statique de l'ancienne grille ; la nouvelle
       grille entre ensuite. Seuls opacity / translate / rotate / scale sont
       animés (le transform du plateau 1600×900 reste intouché).
       -------------------------------------------------------------------- */
    function transitionner(type, changerContenu) {
        if (!actif() || estReduit() || !type || type === 'aucune' || typeof changerContenu !== 'function') {
            return Promise.resolve(changerContenu());
        }
        const c = conteneur();
        const ancien = grille();
        if (!c || !ancien) return Promise.resolve(changerContenu());
        // Calque de sortie : copie statique de l'ancienne grille, posée sur le
        // plateau et animée tout de suite. Le contenu change en parallèle ;
        // displayCurrentSlide réécrit #dashboard-container et rappelle
        // restaurerCalque() pour que le calque reste visible pendant le chargement.
        const calque = ancien.cloneNode(true);
        calque.classList.add('anim-calque-sortie');
        calque.removeAttribute('id');
        calque.setAttribute('aria-hidden', 'true');
        calque.querySelectorAll('[id]').forEach((n) => n.removeAttribute('id'));
        calque.querySelectorAll('.anim-cachet.anim-actif').forEach((n) => n.classList.remove('anim-actif'));
        calque.style.zIndex = '60';
        calque.style.pointerEvents = 'none';
        calqueEnCours = calque;
        c.appendChild(calque);

        const vif = 'cubic-bezier(0.4, 0, 1, 1)';
        const doux = 'cubic-bezier(0, 0.6, 0.2, 1)';
        // Durées et délais de la maquette validée.
        let animOut;
        if (type === 'papier') {
            animOut = calque.animate([
                { rotate: '0deg', translate: '0 0', scale: 1, opacity: 1 },
                { rotate: '-1.3deg', translate: '-4px 0', scale: 0.985, opacity: 0 },
            ], { duration: 200, easing: vif, fill: 'both' });
        } else if (type === 'glisse') {
            animOut = calque.animate([
                { translate: '0 0', opacity: 1 },
                { translate: '-44px 0', opacity: 0 },
            ], { duration: 220, easing: vif, fill: 'both' });
        } else {
            animOut = calque.animate([
                { opacity: 1 }, { opacity: 0 },
            ], { duration: 190, easing: 'ease-in', fill: 'both' });
        }

        return Promise.resolve(changerContenu()).then(() => new Promise((resolve) => {
            requestAnimationFrame(() => {
                if (calqueEnCours === calque && c.isConnected && calque.parentNode !== c) c.appendChild(calque);
                const nouveau = grille();
                let animIn = null;
                if (nouveau) {
                    if (type === 'papier') {
                        animIn = nouveau.animate([
                            { rotate: '1.2deg', translate: '0 8px', scale: 0.99, opacity: 0 },
                            { rotate: '0deg', translate: '0 0', scale: 1, opacity: 1 },
                        ], { duration: 280, delay: 90, easing: 'cubic-bezier(0.2, 0.8, 0.2, 1)', fill: 'both' });
                    } else if (type === 'glisse') {
                        animIn = nouveau.animate([
                            { translate: '44px 0', opacity: 0 },
                            { translate: '0 0', opacity: 1 },
                        ], { duration: 260, delay: 90, easing: doux, fill: 'both' });
                    } else {
                        animIn = nouveau.animate([
                            { opacity: 0 }, { opacity: 1 },
                        ], { duration: 210, delay: 80, easing: 'ease-out', fill: 'both' });
                    }
                }
                const fin = () => {
                    if (calque.parentNode) calque.remove();
                    if (calqueEnCours === calque) calqueEnCours = null;
                    if (animIn) { try { animIn.cancel(); } catch (e) { /* ignore */ } }
                    resolve();
                };
                const attentes = [animOut.finished.catch(() => {})];
                if (animIn) attentes.push(animIn.finished.catch(() => {}));
                Promise.race([Promise.all(attentes), new Promise((r) => setTimeout(r, 900))]).then(fin);
            });
        }));
    }

    /** Remet le calque de transition sur le plateau après réécriture du conteneur. */
    function restaurerCalque() {
        if (!calqueEnCours) return;
        const c = conteneur();
        if (c && calqueEnCours.parentNode !== c) c.appendChild(calqueEnCours);
    }

    /* --------------------------------------------------------------------
       Rafraîchissement des décors : idempotent, appelé au chargement, à
       chaque changement du DOM (widgets réécrits, rafraîchissement des
       données, tick du timer) et à l'arrivée sur une diapo.
       -------------------------------------------------------------------- */
    function rafraichir() {
        if (!actif() || enCours) return;
        enCours = true;
        try {
            bornerEchelles();
            initHorloge();
            initTimer();
            majUrgenceTimer();
            initCompteurs();
            initMissions();
            initImprimantes();
            initMeteo();
            initActivites();
        } finally {
            if (observateur) observateur.takeRecords();
            enCours = false;
        }
    }

    function planifier() {
        if (planifie || enCours) return;
        planifie = true;
        const lancer = () => { planifie = false; rafraichir(); };
        if (typeof requestAnimationFrame === 'function') requestAnimationFrame(lancer);
        else setTimeout(lancer, 30);
    }

    function init() {
        if (!document.body || !actif()) return;
        const c = conteneur();
        if (!c) return;
        rafraichir();
        if (window.MutationObserver) {
            // Les mutations faites par cette couche sont drainées dans rafraichir().
            observateur = new MutationObserver(() => {
                if (!enCours) planifier();
            });
            observateur.observe(c, {
                childList: true, subtree: true, characterData: true,
                attributes: true, attributeFilter: ['class', 'style'],
            });
        }
        if (mqReduit && typeof mqReduit.addEventListener === 'function') {
            mqReduit.addEventListener('change', () => rafraichir());
        }
        document.addEventListener('fabboard:refresh', () => planifier());
    }

    window.PundusAnim = {
        actif,
        reduit: estReduit,
        init,
        rafraichir,
        bornerEchelles,
        majHorloge,
        rejouerArrivee,
        transitionner,
        restaurerCalque,
    };

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
