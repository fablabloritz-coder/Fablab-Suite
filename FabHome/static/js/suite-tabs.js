/* FabHome — un clic sur une application de la suite ramene son onglet.
 *
 * Chrome ne reutilise un onglet nomme (target="fabsuite-<app>") que lorsque la
 * page qui clique fait partie du meme groupe d'onglets que celle qui l'a
 * ouvert : c'est le cas tant que FabHome est l'onglet d'origine, mais pas
 * depuis un second onglet FabHome, un favori, une session restauree ou une
 * fenetre en mode application. Firefox est plus permissif, d'ou l'ecart entre
 * les deux navigateurs.
 *
 * Ce fichier garde donc en memoire la reference renvoyee par window.open et la
 * reutilise : un clic ramene l'onglet existant (focus) au lieu d'en ouvrir un
 * autre. Les onglets FabHome se coordonnent par BroadcastChannel et
 * localStorage pour retrouver la reference detenue par un autre onglet.
 *
 * Le balisage ne change pas : les tuiles gardent leur href et leur target, qui
 * restent le repli du navigateur quand ce script ne peut rien faire.
 */
(function () {
    'use strict';

    var PREFIXE = 'fabsuite-';
    var STORAGE_KEY = 'fabhome:suite-onglets';
    var CANAL = 'fabhome-suite-onglets';
    /* Temps laisse a un autre onglet FabHome pour ramener l'application. Le
       clic garde son activation utilisateur bien plus longtemps (environ 5 s
       dans Chrome) : ouvrir apres cette attente reste autorise. */
    var ATTENTE_AUTRE_ONGLET = 350;
    var VALIDITE_OUVERTURE = 8 * 60 * 60 * 1000;

    var references = Object.create(null);
    var adresses = Object.create(null);
    var attentes = Object.create(null);
    var identifiantPage = 'fh-' + Math.random().toString(36).slice(2, 10);
    var ignorerClic = false;
    var canal = null;
    var compteur = 0;

    try {
        if (typeof window.BroadcastChannel === 'function') {
            canal = new window.BroadcastChannel(CANAL);
        }
    } catch (erreur) {
        canal = null;
    }

    function maintenant() {
        return Date.now();
    }

    function lireOuvertures() {
        try {
            var brut = window.localStorage.getItem(STORAGE_KEY);
            var donnees = brut ? JSON.parse(brut) : null;
            return donnees && typeof donnees === 'object' ? donnees : {};
        } catch (erreur) {
            return {};
        }
    }

    function ecrireOuvertures(donnees) {
        try {
            window.localStorage.setItem(STORAGE_KEY, JSON.stringify(donnees));
        } catch (erreur) {
            /* Mode prive ou stockage plein : la memoire de la page suffit. */
        }
    }

    function marquerOuverte(cle, url) {
        var donnees = lireOuvertures();
        donnees[cle] = {
            url: url,
            page: identifiantPage,
            date: maintenant()
        };
        ecrireOuvertures(donnees);
    }

    function oublierOuverte(cle) {
        var donnees = lireOuvertures();
        if (!donnees[cle]) return;
        if (donnees[cle].page && donnees[cle].page !== identifiantPage) return;
        delete donnees[cle];
        ecrireOuvertures(donnees);
    }

    function ouvertureConnue(cle) {
        var donnees = lireOuvertures();
        var entree = donnees[cle];
        if (!entree) return null;
        if (typeof entree.date === 'number'
                && maintenant() - entree.date > VALIDITE_OUVERTURE) {
            delete donnees[cle];
            ecrireOuvertures(donnees);
            return null;
        }
        return entree;
    }

    /* Ramene l'onglet dont cette page detient la reference. */
    function ramener(cle) {
        var fenetre = references[cle];
        if (!fenetre || fenetre.closed) {
            if (fenetre) {
                delete references[cle];
                /* La reference appartient a cette page : le marqueur ne doit
                   pas faire attendre les autres onglets pour rien. */
                oublierOuverte(cle);
            }
            return false;
        }
        try {
            fenetre.focus();
        } catch (erreur) {
            /* L'onglet existe encore : ne pas en ouvrir un second pour autant. */
        }
        return true;
    }

    function envoyer(message) {
        if (!canal) return false;
        try {
            canal.postMessage(message);
            return true;
        } catch (erreur) {
            return false;
        }
    }

    function resoudre(reponse, valeurs) {
        var attente = attentes[reponse];
        if (!attente) return;
        delete attentes[reponse];
        attente(valeurs);
    }

    /* Demande aux autres onglets FabHome de ramener l'application. */
    function demanderFocus(cle) {
        if (!canal || typeof Promise !== 'function') return null;
        compteur += 1;
        var reponse = identifiantPage + '-' + compteur;
        return new Promise(function (resolve) {
            var termine = false;
            attentes[reponse] = function (ramene) {
                if (termine) return;
                termine = true;
                resolve(ramene);
            };
            window.setTimeout(function () {
                if (termine) return;
                termine = true;
                delete attentes[reponse];
                resolve(false);
            }, ATTENTE_AUTRE_ONGLET);
            envoyer({
                type: 'focus',
                app: cle,
                de: identifiantPage,
                reponse: reponse
            });
        });
    }

    function ouvrir(cle, url, lien) {
        var fenetre = null;
        try {
            fenetre = window.open(url, PREFIXE + cle);
        } catch (erreur) {
            fenetre = null;
        }
        if (fenetre) {
            references[cle] = fenetre;
            adresses[cle] = url;
            marquerOuverte(cle, url);
            return;
        }
        /* Ouverture bloquee : on rend la main au lien d'origine (target), qui
           reste le comportement de secours du navigateur. */
        if (!lien) return;
        ignorerClic = true;
        try {
            lien.click();
        } finally {
            ignorerClic = false;
        }
    }

    function ouvrirOuRamener(cle, url, lien) {
        if (ramener(cle)) {
            marquerOuverte(cle, url);
            return;
        }
        var connue = ouvertureConnue(cle);
        if (!connue) {
            ouvrir(cle, url, lien);
            return;
        }
        var attente = demanderFocus(cle);
        if (!attente) {
            ouvrir(cle, url, lien);
            return;
        }
        attente.then(function (ramene) {
            if (!ramene) ouvrir(cle, url, lien);
        });
    }

    function cleDepuisLien(lien) {
        if (!lien) return '';
        var cle = '';
        try {
            cle = lien.getAttribute('data-suite-tab') || '';
        } catch (erreur) {
            cle = '';
        }
        return cle.trim();
    }

    /* Un clic simple ramene l'onglet ; Ctrl, Cmd, Maj, Alt et le clic milieu
       gardent leur comportement (nouvel onglet volontaire). */
    function surClic(evenement) {
        if (ignorerClic) return;
        if (!evenement || evenement.defaultPrevented) return;
        if (evenement.button !== undefined && evenement.button !== 0) return;
        if (evenement.metaKey || evenement.ctrlKey
                || evenement.shiftKey || evenement.altKey) {
            return;
        }
        var cible = evenement.target;
        var lien = cible && cible.closest
            ? cible.closest('a[data-suite-tab]')
            : null;
        if (!lien) return;
        if (lien.hasAttribute && lien.hasAttribute('download')) return;
        var cle = cleDepuisLien(lien);
        if (!cle) return;
        evenement.preventDefault();
        ouvrirOuRamener(cle, lien.href, lien);
    }

    if (canal) {
        canal.addEventListener('message', function (evenement) {
            var message = evenement && evenement.data;
            if (!message || !message.type) return;
            if (message.type === 'focus') {
                if (!message.reponse || message.de === identifiantPage) return;
                var ramene = ramener(message.app);
                if (!ramene) oublierOuverte(message.app);
                envoyer({
                    type: ramene ? 'ramene' : 'absent',
                    app: message.app,
                    a: message.de,
                    reponse: message.reponse
                });
                return;
            }
            if (message.type === 'ramene' || message.type === 'absent') {
                if (message.a !== identifiantPage) return;
                resoudre(message.reponse, message.type === 'ramene');
            }
        });
    }

    window.addEventListener('pagehide', function (evenement) {
        if (evenement && evenement.persisted) return;
        Object.keys(references).forEach(function (cle) {
            oublierOuverte(cle);
        });
    });

    window.addEventListener('pageshow', function () {
        Object.keys(references).forEach(function (cle) {
            if (!references[cle] || references[cle].closed) {
                delete references[cle];
                return;
            }
            marquerOuverte(cle, adresses[cle] || '');
        });
    });

    document.addEventListener('click', surClic);

    window.FabHomeSuiteOnglets = {
        ouvrirOuRamener: ouvrirOuRamener,
        cleDepuisLien: cleDepuisLien,
        references: references
    };
})();
