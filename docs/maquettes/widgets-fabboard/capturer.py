"""Capture les pages de la maquette des widgets FabBoard en PNG.

Usage : python docs/maquettes/widgets-fabboard/capturer.py
Les pages sont statiques ; seules les images de reference locales sont lues.
"""

from pathlib import Path

from playwright.sync_api import sync_playwright

ICI = Path(__file__).resolve().parent


def capturer(page, fichier, sortie, largeur, hauteur, pleine_page=False):
    page.set_viewport_size({"width": largeur, "height": hauteur})
    page.goto((ICI / fichier).as_uri(), wait_until="load")
    page.wait_for_timeout(350)
    page.screenshot(path=str(ICI / sortie), full_page=pleine_page)
    print("capture", sortie)


def main():
    with sync_playwright() as pw:
        navigateur = pw.chromium.launch(args=["--no-sandbox"])
        page = navigateur.new_page(device_scale_factor=1)
        capturer(page, "01-tableau-de-bord-avant.html",
                 "01-tableau-de-bord-avant.png", 1440, 900)
        capturer(page, "02-tableau-de-bord-apres.html",
                 "02-tableau-de-bord-apres.png", 1440, 900)
        capturer(page, "02b-tableau-de-bord-apres-tv.html",
                 "03-tableau-de-bord-apres-tv.png", 1440, 900)
        capturer(page, "03-missions-avant-apres.html",
                 "03-missions-avant-apres.png", 1440, 900, pleine_page=True)
        capturer(page, "04-autres-apps.html",
                 "04-autres-apps.png", 1440, 900, pleine_page=True)
        capturer(page, "index.html",
                 "00-planche.png", 1440, 900, pleine_page=True)
        navigateur.close()


if __name__ == "__main__":
    main()
