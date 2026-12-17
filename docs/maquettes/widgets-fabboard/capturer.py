"""Capture les pages de la maquette des widgets FabBoard en PNG (clair et sombre).

Usage : python docs/maquettes/widgets-fabboard/capturer.py
Les pages sont statiques ; seules les images de reference locales sont lues.
Le theme est passe par ?theme=clair|sombre, comme le selecteur de la page.
"""

from pathlib import Path

from playwright.sync_api import sync_playwright

ICI = Path(__file__).resolve().parent


def capturer(page, fichier, sortie, largeur, hauteur, theme="clair", pleine_page=False):
    page.set_viewport_size({"width": largeur, "height": hauteur})
    page.goto((ICI / fichier).as_uri() + f"?theme={theme}", wait_until="load")
    page.wait_for_function(
        "() => Array.from(document.images).every(i => i.complete && i.naturalWidth > 0)"
    )
    page.wait_for_function(
        "theme => document.documentElement.dataset.theme === theme",
        arg=theme,
    )
    page.wait_for_timeout(350)
    page.screenshot(path=str(ICI / sortie), full_page=pleine_page)
    print("capture", sortie)


# Pages capturees dans les deux themes (fichiers HTML, taille, pleine page).
PAGES = [
    ("01-tableau-de-bord-avant.html", "01-tableau-de-bord-avant", 1440, 900, False),
    ("02-tableau-de-bord-apres.html", "02-tableau-de-bord-apres", 1440, 900, False),
    ("03-missions-avant-apres.html", "03-missions-avant-apres", 1440, 900, True),
    ("05-missions-proposition-b.html", "05-missions-proposition-b", 1440, 900, True),
    ("06-missions-proposition-c.html", "06-missions-proposition-c", 1440, 900, True),
    ("07-missions-proposition-d.html", "07-missions-proposition-d", 1440, 900, True),
    ("08-missions-proposition-e.html", "08-missions-proposition-e", 1440, 900, True),
    ("09-missions-proposition-f.html", "09-missions-proposition-f", 1440, 900, True),
    ("10-missions-proposition-g.html", "10-missions-proposition-g", 1440, 900, True),
    ("04-autres-apps.html", "04-autres-apps", 1440, 900, True),
]


def main():
    with sync_playwright() as pw:
        navigateur = pw.chromium.launch(args=["--no-sandbox"])
        page = navigateur.new_page(device_scale_factor=1)
        for fichier, base, largeur, hauteur, pleine_page in PAGES:
            for theme in ("clair", "sombre"):
                capturer(page, fichier, f"{base}-{theme}.png",
                         largeur, hauteur, theme=theme, pleine_page=pleine_page)
        # La planche s'affiche apres les captures : ses vignettes changent de theme.
        for theme in ("clair", "sombre"):
            capturer(page, "index.html", f"00-planche-{theme}.png",
                     1440, 900, theme=theme, pleine_page=True)
        navigateur.close()


if __name__ == "__main__":
    main()
