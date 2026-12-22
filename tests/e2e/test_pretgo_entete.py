"""Scénario de non-régression de l'en-tête PretGo (coquille 1.33.3).

La maquette validée par Steven remplace la rangée de liens par deux zones :
des onglets de section à droite du logo, puis des actions pleines à droite.
Ce scénario vérifie ce que la maquette promet, et ce que la refonte devait
supprimer :

1. le filet plein de 5 px `#0369a1` est en bas de la barre, qui reste
   collée en haut de la fenêtre (`position: sticky`) ;
2. la barre ne déborde pas à 1440, 1400 et 1280 px, et le logo, « Admin » et
   le compte restent entièrement dans la fenêtre (défaut connu à 1440 px
   avant la refonte : 119 px de débordement, compte hors écran) ;
3. les onglets sont ceux des cinq sections (Tournée masquée quand Pronote
   est désactivé), dans l'ordre, et l'onglet de la
   page en cours porte le fond blanc translucide à 10 % (`.fs-onglets-fond`)
   avec un texte blanc en gras ;
4. chaque action a son fond plein, son rayon de 8 px et sa hauteur de 32 px ;
5. sous 1440 px, le hamburger ouvre un tiroir vertical : chaque entrée est sur
   sa propre ligne, pleine largeur, sans débordement ;
6. chaque onglet porte une icône décorative de 20 px, à 8 px de son libellé,
   de la couleur du libellé (blanche sur l'onglet actif), et la police
   d'icônes est réellement chargée ;
7. les icônes des actions font aussi 20 px, à 8 px de leur libellé, le bouton
   à icône seule reste carré (32 × 32) et la pastille d'alertes reste centrée
   à droite du texte ;
8. les actions sont écartées régulièrement : 6 px entre deux boutons, à 1920
   comme à 1440 px, sans chevauchement.
"""

import unittest
from dataclasses import replace

from playwright.sync_api import sync_playwright

from apps import SPECS
from support import SmokeRun

NEW_PASSWORD = "E2e-entete-refonte-2026!"
VIEWPORT = {"width": 1440, "height": 900}

ONGLETS = ["Accueil", "Réservations", "Étiquettes", "Recherche", "Historique"]
# Icone decoratrice de chaque onglet, dans l'ordre. Meme jeu que les autres
# apps de la suite quand le sens est identique.
ICONES = {
    "Accueil": "bi bi-house-door",
    "Réservations": "bi bi-calendar-check",
    "Étiquettes": "bi bi-printer",
    "Recherche": "bi bi-search",
    "Historique": "bi bi-clock-history",
    "Tournée": "bi bi-signpost-split",
}
# Libellé de l'action -> fond attendu.
ACTIONS = {
    "Nouveau Prêt": "rgb(3, 105, 161)",
    "Retour": "rgb(28, 122, 75)",
    "Alertes": "rgb(178, 59, 59)",
    "Admin": "rgb(74, 79, 85)",
}

MESURE = """
() => {
  const style = (el, prop) => (el ? getComputedStyle(el)[prop] : null);
  const rect = (el) => {
    if (!el) return null;
    const b = el.getBoundingClientRect();
    return {gauche: Math.round(b.left), droite: Math.round(b.right),
            haut: Math.round(b.top), bas: Math.round(b.bottom),
            largeur: Math.round(b.width), hauteur: Math.round(b.height)};
  };
  const nav = document.querySelector('.pg-entete');
  const boite = document.querySelector('.pg-entete-boite');
  const toggler = document.querySelector('.pg-entete .navbar-toggler');
  const collapse = document.getElementById('navbarNav');
  const onglets = [...document.querySelectorAll('.pg-entete .pg-onglet')];
  const actions = [...document.querySelectorAll('.pg-entete .pg-action')];
  const actif = document.querySelector('.pg-entete .pg-onglet.active');
  const fond = document.querySelector('.pg-entete .fs-onglets-fond');
  const visible = (el) => Boolean(el) && getComputedStyle(el).display !== 'none'
    && el.getBoundingClientRect().width > 0;
  return {
    fenetre: window.innerWidth,
    filet: {
      epaisseur: style(nav, 'borderBottomWidth'),
      couleur: style(nav, 'borderBottomColor'),
      haut: style(nav, 'borderTopWidth'),
      position: style(nav, 'position'),
    },
    debordement_boite: boite.scrollWidth - boite.clientWidth,
    debordement_page: document.documentElement.scrollWidth
      - document.documentElement.clientWidth,
    logo: rect(document.querySelector('.pg-entete .navbar-brand')),
    compte: rect(document.querySelector('.pg-compte')),
    admin: rect(document.querySelector('.pg-entete .pg-action--admin')),
    hamburger: visible(toggler),
    tiroir_ouvert: visible(collapse),
    tiroir: rect(collapse),
    invite: Boolean(document.querySelector('.pg-compte--invite')),
    scanner_ids: [...document.querySelectorAll('.pg-entete [id^="btn-scan-"]')]
      .map((el) => el.id),
    entrees_admin: document.querySelectorAll(
      '.pg-entete .dropdown-menu .dropdown-item').length,
    onglets: onglets.map((a) => ({
      texte: a.textContent.trim(),
      chemin: a.getAttribute('href'),
      actif: a.classList.contains('active'),
      couleur: style(a, 'color'),
      graisse: style(a, 'fontWeight'),
      ...rect(a),
      icone: (() => {
        const i = a.querySelector('i');
        if (!i) return null;
        const avant = getComputedStyle(i, '::before');
        return {
          classes: i.className,
          cache: i.getAttribute('aria-hidden'),
          taille: style(i, 'fontSize'),
          couleur: style(i, 'color'),
          glyphe: avant.content,
          ...rect(i),
        };
      })(),
      // Bord gauche du libelle seul : separe le texte de l'icone.
      libelle_gauche: (() => {
        const texte = [...a.childNodes].find(
          (n) => n.nodeType === 3 && n.textContent.trim());
        if (!texte) return null;
        const plage = document.createRange();
        plage.selectNodeContents(texte);
        return Math.round(plage.getBoundingClientRect().left);
      })(),
    })),
    images_cassees: [...document.querySelectorAll('.pg-entete img')]
      .filter((img) => !img.complete || img.naturalWidth === 0)
      .map((img) => img.getAttribute('src')),
    police_icones: document.fonts.check('20px bootstrap-icons'),
    actions: actions.map((a) => ({
      texte: a.textContent.trim().replace(/\\s+/g, ' '),
      fond: style(a, 'backgroundColor'),
      rayon: style(a, 'borderRadius'),
      hauteur: Math.round(a.getBoundingClientRect().height),
      couleur: style(a, 'color'),
      ...rect(a),
      icone: (() => {
        const i = a.querySelector('i');
        if (!i) return null;
        return {classes: i.className, taille: style(i, 'fontSize'), ...rect(i)};
      })(),
      libelle_gauche: (() => {
        const texte = [...a.childNodes].find(
          (n) => n.nodeType === 3 && n.textContent.trim());
        if (!texte) return null;
        const plage = document.createRange();
        plage.selectNodeContents(texte);
        return Math.round(plage.getBoundingClientRect().left);
      })(),
      badge: (() => {
        const badge = a.querySelector('.badge-alerte-nav');
        return badge ? rect(badge) : null;
      })(),
    })),
    actif: actif ? actif.textContent.trim() : null,
    fond_onglets: fond ? {
      opacite: style(fond, 'opacity'),
      couleur: style(fond, 'backgroundColor'),
      ...rect(fond),
    } : null,
    hors_fenetre: [...document.querySelectorAll(
      '.pg-entete .navbar-brand, .pg-entete .pg-onglet, .pg-entete .pg-action, .pg-compte'
    )]
      .filter(visible)
      .filter((el) => {
        const b = el.getBoundingClientRect();
        return b.left < 0 || b.right > window.innerWidth + 0.5
          || b.top < 0 || b.bottom > window.innerHeight + 0.5;
      })
      .map((el) => (el.textContent || '').trim().slice(0, 40)),
  };
}
"""


class PretGoEnteteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._playwright = sync_playwright().start()
        cls.browser = cls._playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._playwright.stop()

    def test_pretgo_entete_refonte(self):
        spec = replace(SPECS["pretgo"], viewport=VIEWPORT)
        with SmokeRun(spec, self.browser) as run:
            run.login_and_change_password(NEW_PASSWORD)
            with run.step("entete-1920"):
                self._barre_entiere(run, 1920, 1080)
            with run.step("entete-1440"):
                self._barre_entiere(run, 1440, 900)
            with run.step("entete-onglet-actif"):
                self._onglet_actif(run)
            with run.step("entete-icones"):
                self._icones_onglets(run)
            with run.step("entete-icones-actions"):
                self._icones_actions(run)
            with run.step("entete-ecart-actions"):
                self._ecart_actions(run)
            with run.step("entete-1400"):
                self._barre_repliee(run, 1400, 900)
            with run.step("entete-1280"):
                self._barre_repliee(run, 1280, 800)
            with run.step("entete-tiroir-1400"):
                self._tiroir_vertical(run, 1400, 900)
            with run.step("entete-tiroir-900"):
                self._tiroir_vertical(run, 900, 800)
            with run.step("entete-invite-1440"):
                self._entete_invite(run)
            run.assert_no_page_errors()

    def _ouvrir(self, run: SmokeRun, chemin: str, largeur: int, hauteur: int) -> dict:
        page = run.page
        page.set_viewport_size({"width": largeur, "height": hauteur})
        page.goto(run.base + chemin, wait_until="domcontentloaded")
        # Laisser l'animation de page (160 ms) et le fond glissant (140 ms)
        # se poser : une transition en cours fausserait la mesure.
        page.wait_for_timeout(700)
        run.dismiss_updates()
        return page.evaluate(MESURE)

    def _barre_entiere(self, run: SmokeRun, largeur: int, hauteur: int) -> None:
        mesure = self._ouvrir(run, "/etiquettes", largeur, hauteur)

        self.assertEqual(
            mesure["filet"],
            {
                "epaisseur": "5px",
                "couleur": "rgb(3, 105, 161)",
                "haut": "0px",
                "position": "sticky",
            },
            "le filet plein de 5 px #0369a1 doit être en bas d'une barre collante",
        )
        self.assertEqual(
            mesure["debordement_boite"], 0,
            f"la barre déborde de {mesure['debordement_boite']} px à {largeur} px",
        )
        self.assertEqual(
            mesure["debordement_page"], 0,
            f"la page défile horizontalement à {largeur} px",
        )
        self.assertEqual(
            mesure["hors_fenetre"], [],
            f"éléments hors de la fenêtre à {largeur} px : {mesure['hors_fenetre']}",
        )
        self.assertFalse(
            mesure["hamburger"],
            f"à {largeur} px le menu complet doit être affiché, sans hamburger",
        )

        self.assertEqual(
            [onglet["texte"] for onglet in mesure["onglets"]], ONGLETS,
            "les onglets doivent être les cinq sections, dans l'ordre",
        )
        self.assertEqual(
            [action["texte"].split(" ")[0] for action in mesure["actions"]],
            ["Nouveau", "Retour", "Alertes", "Webcam", "Douchette", "Admin"],
            "l'ordre des actions a changé",
        )
        for action in mesure["actions"]:
            libelle = next(
                (nom for nom in ACTIONS if action["texte"].startswith(nom)), None
            )
            if libelle is None:
                continue
            self.assertEqual(
                action["fond"], ACTIONS[libelle],
                f"fond de l'action « {libelle} » : {action['fond']}",
            )
            self.assertEqual(
                action["hauteur"], 32,
                f"hauteur de l'action « {libelle} » : {action['hauteur']} px",
            )
            self.assertEqual(
                action["rayon"], "8px",
                f"rayon de l'action « {libelle} » : {action['rayon']}",
            )
            self.assertEqual(
                action["couleur"], "rgb(255, 255, 255)",
                f"texte de l'action « {libelle} » : {action['couleur']}",
            )

        # Contrats que les scripts attendent : renommer un id du scanner ou
        # retirer une entree du menu Admin casserait une fonction muette.
        self.assertTrue(mesure["scanner_ids"], "aucun bouton de scan dans la barre")
        self.assertTrue(
            set(mesure["scanner_ids"])
            <= {"btn-scan-webcam", "btn-scan-douchette", "btn-scan-global"},
            f"ids du scanner inattendus : {mesure['scanner_ids']}",
        )
        self.assertEqual(
            mesure["entrees_admin"], 13,
            f"le menu Admin a {mesure['entrees_admin']} entrées au lieu de 13",
        )

    def _onglet_actif(self, run: SmokeRun) -> None:
        mesure = self._ouvrir(run, "/etiquettes", 1440, 900)
        self.assertEqual(
            mesure["actif"], "Étiquettes",
            f"onglet actif sur /etiquettes : {mesure['actif']}",
        )
        actif = next(o for o in mesure["onglets"] if o["actif"])
        self.assertEqual(
            actif["couleur"], "rgb(255, 255, 255)", "le texte actif doit être blanc"
        )
        self.assertEqual(
            actif["graisse"], "700", "le texte de l'onglet actif doit être en gras"
        )
        fond = mesure["fond_onglets"]
        self.assertIsNotNone(fond, "le fond glissant de l'onglet actif est absent")
        self.assertEqual(
            fond["opacite"], "1", "le fond de l'onglet actif n'est pas posé"
        )
        self.assertEqual(
            fond["couleur"], "rgba(255, 255, 255, 0.1)",
            f"fond de l'onglet actif : {fond['couleur']}",
        )
        # Arrondis du navigateur : le fond est placé au pixel entier, donc il
        # peut manquer 1 px à droite ou à gauche selon la police et l'échelle.
        self.assertLessEqual(
            abs(fond["gauche"] - actif["gauche"]), 1,
            f"le fond commence à {fond['gauche']} px, l'onglet à {actif['gauche']} px",
        )
        self.assertLessEqual(
            abs(fond["largeur"] - actif["largeur"]), 1,
            f"fond large de {fond['largeur']} px, onglet de {actif['largeur']} px",
        )
        for onglet in mesure["onglets"]:
            if not onglet["actif"]:
                self.assertEqual(
                    onglet["couleur"], "rgb(201, 204, 209)",
                    f"onglet inactif « {onglet['texte']} » : {onglet['couleur']}",
                )

    def _icones_onglets(self, run: SmokeRun) -> None:
        """Une icone decorative par onglet, au trait fin de 20 px."""
        mesure = self._ouvrir(run, "/etiquettes", 1440, 900)
        self.assertEqual(
            mesure["images_cassees"], [],
            f"images cassees dans la barre : {mesure['images_cassees']}",
        )
        self.assertEqual(
            [onglet["texte"] for onglet in mesure["onglets"]], ONGLETS,
            "les cinq onglets ou un libelle ont change",
        )
        # La police d'icones vient du CDN : sans elle, les glyphes
        # disparaissent en silence et le test passerait quand meme.
        self.assertTrue(
            mesure["police_icones"],
            "la police bootstrap-icons n'est pas chargee",
        )
        for onglet in mesure["onglets"]:
            self._verifier_icone(onglet)
        # La page ouverte est « Etiquettes » : son icone passe en blanc.
        actif = next(o for o in mesure["onglets"] if o["actif"])
        self.assertEqual(
            actif["icone"]["couleur"], "rgb(255, 255, 255)",
            "l'icone de l'onglet actif doit etre blanche",
        )

    def _icones_actions(self, run: SmokeRun) -> None:
        """Une seule taille d'icone dans la barre : 20 px des deux cotes."""
        mesure = self._ouvrir(run, "/etiquettes", 1440, 900)
        self.assertEqual(
            [a["texte"].split(" ")[0] for a in mesure["actions"]],
            ["Nouveau", "Retour", "Alertes", "Webcam", "Douchette", "Admin"],
            "l'ordre des actions a change",
        )
        for action in mesure["actions"]:
            icone = action["icone"]
            self.assertIsNotNone(
                icone, f"« {action['texte']} » n'a pas d'icone",
            )
            self.assertEqual(
                icone["taille"], "20px",
                f"taille de l'icone de « {action['texte']} » : {icone['taille']}",
            )
            self.assertGreaterEqual(
                icone["largeur"], 17,
                f"l'icone de « {action['texte']} » ne se dessine pas",
            )
            if action["libelle_gauche"] is None:
                # Icone seule (Webcam, Douchette) : bouton carre, icone centree.
                self.assertEqual(
                    (action["largeur"], action["hauteur"]), (32, 32),
                    f"« {action['texte']} » n'est pas carre : "
                    f"{action['largeur']} x {action['hauteur']} px",
                )
                centre_icone = (icone["gauche"] + icone["droite"]) / 2
                centre_bouton = (action["gauche"] + action["droite"]) / 2
                self.assertLessEqual(
                    abs(centre_icone - centre_bouton), 1,
                    f"l'icone de « {action['texte']} » n'est pas centree",
                )
                continue
            ecart = action["libelle_gauche"] - icone["droite"]
            self.assertLessEqual(
                abs(ecart - 8), 1,
                f"ecart icone-libelle de « {action['texte']} » : {ecart} px",
            )

        # Pastille d'alertes : le compteur du serveur est a 0 sur cette base.
        # On pose la meme pastille que le gabarit, puis on verifie qu'elle ne
        # fait pas deborder la barre, meme au plus large (« 99+ »).
        for valeur in ("3", "99+"):
            run.page.evaluate(
                """
                (valeur) => {
                  const bouton = [...document.querySelectorAll('.pg-entete .pg-action')]
                    .find((el) => el.textContent.trim().startsWith('Alertes'));
                  let pastille = bouton.querySelector('.badge-alerte-nav');
                  if (!pastille) {
                    pastille = document.createElement('span');
                    pastille.className = 'badge-alerte-nav';
                    bouton.appendChild(pastille);
                  }
                  pastille.textContent = valeur;
                }
                """,
                valeur,
            )
            run.page.wait_for_timeout(200)
            mesure = run.page.evaluate(MESURE)
            alerte = next(
                a for a in mesure["actions"] if a["texte"].startswith("Alertes")
            )
            badge = alerte["badge"]
            self.assertIsNotNone(badge, "pastille d'alertes introuvable")
            self.assertGreaterEqual(
                badge["gauche"], alerte["libelle_gauche"],
                "la pastille d'alertes passe avant le libelle",
            )
            self.assertLessEqual(
                badge["droite"], alerte["droite"],
                "la pastille d'alertes sort du bouton",
            )
            centre_badge = (badge["haut"] + badge["bas"]) / 2
            centre_bouton = (alerte["haut"] + alerte["bas"]) / 2
            self.assertLessEqual(
                abs(centre_badge - centre_bouton), 2,
                f"la pastille « {valeur} » n'est pas centree dans le bouton "
                f"({centre_badge} px au lieu de {centre_bouton} px)",
            )
            # Le defaut que la 1.33.3 avait supprime : la barre deborde et le
            # compte sort de la fenetre des qu'une alerte existe.
            self.assertEqual(
                mesure["debordement_boite"], 0,
                f"la barre deborde de {mesure['debordement_boite']} px "
                f"avec la pastille « {valeur} »",
            )
            self.assertEqual(
                mesure["debordement_page"], 0,
                f"la page defile horizontalement avec la pastille « {valeur} »",
            )
            self.assertEqual(
                mesure["hors_fenetre"], [],
                f"elements hors fenetre avec la pastille « {valeur} » : "
                f"{mesure['hors_fenetre']}",
            )

    def _ecart_actions(self, run: SmokeRun) -> None:
        """Meme ecart horizontal entre chaque action, sans chevauchement."""
        for largeur, hauteur in ((1920, 1080), (1440, 900)):
            mesure = self._ouvrir(run, "/etiquettes", largeur, hauteur)
            actions = mesure["actions"]
            self.assertEqual(
                [a["texte"].split(" ")[0] for a in actions],
                ["Nouveau", "Retour", "Alertes", "Webcam", "Douchette", "Admin"],
                "l'ordre des actions a change",
            )
            ecarts = [
                suivant["gauche"] - precedent["droite"]
                for precedent, suivant in zip(actions, actions[1:])
            ]
            self.assertEqual(
                set(ecarts), {6},
                f"ecarts entre actions a {largeur} px : {ecarts}",
            )
            self.assertEqual(
                {a["hauteur"] for a in actions}, {32},
                f"hauteur des actions a {largeur} px : "
                f"{sorted({a['hauteur'] for a in actions})}",
            )
            self.assertEqual(
                len({a["haut"] for a in actions}), 1,
                f"les actions ne sont plus sur une seule ligne a {largeur} px",
            )

    def _verifier_icone(self, onglet: dict, contexte: str = "") -> None:
        """Une icone decorative de 20 px, 8 px avant le libelle, a sa couleur."""
        icone = onglet["icone"]
        self.assertIsNotNone(
            icone, f"« {onglet['texte']} » n'a pas d'icone{contexte}",
        )
        self.assertEqual(
            icone["classes"], ICONES[onglet["texte"]],
            f"icone de « {onglet['texte']} »{contexte} : {icone['classes']}",
        )
        # Decorative : le libelle reste le seul nom lu.
        self.assertEqual(
            icone["cache"], "true",
            f"l'icone de « {onglet['texte']} » doit etre aria-hidden{contexte}",
        )
        self.assertEqual(
            icone["taille"], "20px",
            f"taille de l'icone de « {onglet['texte']} »{contexte} : {icone['taille']}",
        )
        self.assertGreaterEqual(
            icone["largeur"], 17,
            f"l'icone de « {onglet['texte']} » ne se dessine pas{contexte} "
            f"({icone['largeur']} px)",
        )
        self.assertIsNotNone(
            onglet["libelle_gauche"],
            f"libelle de « {onglet['texte']} » introuvable{contexte}",
        )
        self.assertLess(
            icone["droite"], onglet["libelle_gauche"],
            f"l'icone de « {onglet['texte']} » n'est pas a gauche du libelle{contexte}",
        )
        ecart = onglet["libelle_gauche"] - icone["droite"]
        self.assertLessEqual(
            abs(ecart - 8), 1,
            f"ecart icone-libelle de « {onglet['texte']} »{contexte} : {ecart} px",
        )
        self.assertEqual(
            icone["couleur"], onglet["couleur"],
            f"l'icone de « {onglet['texte']} » ne prend pas la couleur "
            f"du libelle{contexte} ({icone['couleur']} au lieu de "
            f"{onglet['couleur']})",
        )
        self.assertNotIn(
            icone["glyphe"], ("none", "normal", ""),
            f"le glyphe de « {onglet['texte']} » n'est pas dessine{contexte}",
        )

    def _barre_repliee(self, run: SmokeRun, largeur: int, hauteur: int) -> None:
        mesure = self._ouvrir(run, "/etiquettes", largeur, hauteur)
        self.assertEqual(mesure["debordement_page"], 0,
                         f"la page défile horizontalement à {largeur} px")
        self.assertEqual(mesure["debordement_boite"], 0,
                         f"la barre déborde de {mesure['debordement_boite']} px")
        self.assertTrue(
            mesure["hamburger"],
            f"à {largeur} px le hamburger doit prendre le relais",
        )
        self.assertFalse(mesure["tiroir_ouvert"], "le tiroir doit être fermé au chargement")
        self.assertEqual(mesure["hors_fenetre"], [],
                         f"éléments hors de la fenêtre à {largeur} px : {mesure['hors_fenetre']}")
        self.assertIsNotNone(mesure["logo"], "logo absent")
        self.assertLessEqual(mesure["logo"]["droite"], largeur, "logo rogné")
        self.assertGreaterEqual(mesure["logo"]["gauche"], 0, "logo rogné")

    def _tiroir_vertical(self, run: SmokeRun, largeur: int, hauteur: int) -> None:
        self._ouvrir(run, "/etiquettes", largeur, hauteur)
        page = run.page
        page.locator(".pg-entete .navbar-toggler").click()
        page.wait_for_timeout(600)
        mesure = page.evaluate(MESURE)

        self.assertTrue(mesure["tiroir_ouvert"], "le tiroir ne s'ouvre pas")
        # Le panneau passe sous la barre et prend toute la largeur : sans le
        # retour à la ligne, Bootstrap le place à droite du hamburger.
        self.assertIsNotNone(mesure["tiroir"], "panneau déplié introuvable")
        self.assertLessEqual(
            mesure["tiroir"]["gauche"], 40,
            f"le tiroir ne part pas du bord gauche ({mesure['tiroir']['gauche']} px)",
        )
        self.assertGreaterEqual(
            mesure["tiroir"]["largeur"], largeur - 60,
            "le tiroir n'occupe pas la largeur de la page",
        )
        self.assertLessEqual(
            mesure["logo"]["haut"], 30,
            f"le logo n'est plus en haut de la barre (y={mesure['logo']['haut']} px)",
        )
        self.assertEqual(mesure["debordement_page"], 0,
                         "le tiroir ouvert fait défiler la page horizontalement")
        self.assertEqual(mesure["hors_fenetre"], [],
                         f"entrées hors de la fenêtre : {mesure['hors_fenetre']}")
        self.assertEqual(
            [onglet["texte"] for onglet in mesure["onglets"]], ONGLETS,
            "les onglets doivent rester tous présents dans le tiroir",
        )
        # Vertical : une entrée par ligne, toutes de la même largeur pleine.
        entrees = mesure["onglets"] + mesure["actions"]
        self.assertGreater(len(entrees), len(ONGLETS), "actions absentes du tiroir")
        hauteurs = {entree["gauche"] for entree in entrees}
        self.assertEqual(len(hauteurs), 1, f"entrées non alignées : {sorted(hauteurs)}")
        for precedent, suivant in zip(entrees, entrees[1:]):
            self.assertGreater(
                suivant["haut"], precedent["bas"] - 1,
                f"« {suivant['texte']} » n'est pas sous « {precedent['texte']} » : "
                "le tiroir s'affiche en bande horizontale",
            )
        self.assertGreaterEqual(
            min(entree["largeur"] for entree in entrees), largeur - 60,
            "les entrées du tiroir ne prennent pas la largeur du tiroir",
        )
        # L'admin et le compte restent accessibles dans le tiroir.
        self.assertIn("Admin", [a["texte"] for a in mesure["actions"]])
        self.assertIsNotNone(mesure["compte"], "compte absent du tiroir")
        # Memes icones dans le tiroir, alignees sur une seule colonne.
        gauche_icones = set()
        for onglet in mesure["onglets"]:
            self._verifier_icone(onglet, " dans le tiroir")
            gauche_icones.add(onglet["icone"]["gauche"])
        self.assertEqual(
            len(gauche_icones), 1,
            f"les icones du tiroir ne sont pas alignees : {sorted(gauche_icones)}",
        )

    def _entete_invite(self, run: SmokeRun) -> None:
        """Sans session : « Connexion » à droite, pas d'Admin, pas de débordement."""
        contexte = self.browser.new_context(viewport=VIEWPORT, locale="fr-FR")
        try:
            page = contexte.new_page()
            page.goto(run.base + "/", wait_until="domcontentloaded")
            page.wait_for_timeout(500)
            mesure = page.evaluate(MESURE)
        finally:
            contexte.close()

        self.assertTrue(mesure["invite"], "le compte devrait être en état invité")
        self.assertIsNone(mesure["admin"], "l'action Admin s'affiche sans session")
        self.assertIsNotNone(mesure["compte"], "bouton « Connexion » absent")
        self.assertEqual(mesure["debordement_page"], 0,
                         "la barre déborde sans session à 1440 px")
        self.assertEqual(mesure["hors_fenetre"], [],
                         f"éléments hors fenêtre : {mesure['hors_fenetre']}")


if __name__ == "__main__":
    unittest.main()
