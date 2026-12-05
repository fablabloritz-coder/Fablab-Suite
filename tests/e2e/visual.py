"""Régression visuelle du launchpad FabHome.

Les captures de référence vivent dans ``snapshots/fabhome-launchpad``. La
comparaison reste tolérante : les deux images sont ramenées à 320 px de large,
puis un pixel compte comme différent au-delà de ``MAX_CHANNEL_DELTA`` par canal.
Un rendu différent échoue seulement si la part de pixels différents ou l'écart
moyen dépasse son seuil, ce qui absorbe les variations d'antialiasing et de
polices sans masquer un thème, un flou, un voile ou une disposition qui change.

Les références sont produites là où le test s'exécute. La voie normale est un
``workflow_dispatch`` du workflow e2e avec ``update_snapshots`` : le job écrit
les captures et publie l'artefact ``snapshots-visuels-<n>``, à committer. En
local, la même régénération passe par l'image Docker Playwright :

    docker run --rm -v "$PWD:/work" -w /work \
        -e FABSUITE_UPDATE_SNAPSHOTS=1 \
        mcr.microsoft.com/playwright/python:v1.65.2-noble \
        bash -lc "pip install -q -r FabHome/requirements.txt \
            -r tests/e2e/requirements.txt \
            && cd tests/e2e && python -m unittest -v test_visual_regression"

Sans ``FABSUITE_UPDATE_SNAPSHOTS=1``, la même commande vérifie les références.
"""

from __future__ import annotations

import io
import os
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter

from support import ARTIFACTS

REFERENCES = Path(__file__).with_name("snapshots") / "fabhome-launchpad"
SELECTOR = ".launchpad-apps"

# Ramener l'image à cette largeur avant comparaison : les détails de police
# disparaissent, les aplats, les illustrations et la mise en page restent.
WIDTH = 320
# Un léger flou absorbe les écarts d'antialiasing entre moteurs graphiques
# (par exemple Ubuntu 24.04 et 26.04) sans effacer un thème, un voile ou une
# illustration qui change.
BLUR_RADIUS = 2
MAX_CHANNEL_DELTA = 18
MAX_DIFF_RATIO = 0.02
MAX_MEAN_DELTA = 6.0

UPDATE = os.environ.get("FABSUITE_UPDATE_SNAPSHOTS") == "1"

# Le bandeau de mise à jour et les statuts changent après le chargement : la
# capture se limite aux cartes. Les animations et transitions sont coupées et
# les éléments fixes (en-tête système, bouton flottant, toasts) masqués : ils
# recouvriraient les cartes selon la position de défilement.
FREEZE_CSS = """
*,
*::before,
*::after {
    animation: none !important;
    transition: none !important;
    caret-color: transparent !important;
}
[data-launchpad-update-badge] { display: none !important; }
.system-header,
.fab,
.toast-container { display: none !important; }
"""


def _scaled(image: Image.Image) -> Image.Image:
    height = max(1, round(image.height * WIDTH / image.width))
    resized = image.convert("RGB").resize((WIDTH, height), Image.LANCZOS)
    return resized.filter(ImageFilter.GaussianBlur(BLUR_RADIUS))


def _metrics(actual: Image.Image, expected: Image.Image) -> tuple[float, float]:
    left = _scaled(actual)
    right = _scaled(expected)
    if left.size != right.size:
        raise AssertionError(
            f"hauteurs différentes après mise à l'échelle : "
            f"{left.size} contre {right.size}"
        )
    data = ImageChops.difference(left, right).tobytes()
    total = len(data) // 3
    different = 0
    channel_sum = 0
    for index in range(0, len(data), 3):
        red = data[index]
        green = data[index + 1]
        blue = data[index + 2]
        channel_sum += red + green + blue
        if max(red, green, blue) > MAX_CHANNEL_DELTA:
            different += 1
    return different / total, channel_sum / (3 * total)


def _save(path: Path, image: Image.Image) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)


def prepare(page) -> None:
    """Attend un rendu stable : polices, images et favicons résolus."""
    page.wait_for_function("() => document.fonts.status === 'loaded'")
    page.wait_for_function(
        "() => Array.from(document.images).every(img => img.complete)"
    )
    # Les favicons disparaissent quand l'application ne répond pas ; attendre
    # leur retrait évite une capture prise entre deux états.
    page.wait_for_function(
        "() => Array.from(document.querySelectorAll("
        "'[data-launchpad-favicon]'))"
        ".every(img => !img.isConnected || img.naturalWidth > 0)"
    )
    page.add_style_tag(content=FREEZE_CSS)
    page.locator(SELECTOR).evaluate(
        "el => el.scrollIntoView({block: 'center', inline: 'nearest'})"
    )
    page.evaluate(
        "() => new Promise(resolve => "
        "requestAnimationFrame(() => requestAnimationFrame(resolve)))"
    )
    page.wait_for_timeout(150)


def assert_snapshot(page, name: str) -> None:
    """Capture ``SELECTOR`` et la compare à la référence ``name`` (PNG)."""
    prepare(page)
    actual_bytes = page.locator(SELECTOR).screenshot()
    actual = Image.open(io.BytesIO(actual_bytes)).convert("RGB")

    reference_path = REFERENCES / f"{name}.png"
    if UPDATE:
        _save(reference_path, actual)
        print(f"[visuel] référence enregistrée : {reference_path}")
        return
    if not reference_path.exists():
        raise AssertionError(
            f"référence absente : {reference_path}. "
            "Relancer avec FABSUITE_UPDATE_SNAPSHOTS=1 dans l'image "
            "Playwright, puis committer le PNG."
        )

    expected = Image.open(reference_path).convert("RGB")
    ratio, mean = _metrics(actual, expected)
    print(
        f"[visuel] {name} : {ratio * 100:.2f} % de pixels différents, "
        f"écart moyen {mean:.2f}"
    )
    if ratio <= MAX_DIFF_RATIO and mean <= MAX_MEAN_DELTA:
        return

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    actual_path = ARTIFACTS / f"visuel-{name}-obtenu.png"
    diff_path = ARTIFACTS / f"visuel-{name}-difference.png"
    _save(actual_path, actual)
    diff = ImageChops.difference(_scaled(actual), _scaled(expected))
    _save(diff_path, diff.point(lambda value: min(255, value * 4)))
    raise AssertionError(
        f"{name} : {ratio * 100:.2f} % de pixels différents "
        f"(maximum {MAX_DIFF_RATIO * 100:.0f} %), écart moyen {mean:.2f} "
        f"(maximum {MAX_MEAN_DELTA:.0f}).\n"
        f"  référence : {reference_path}\n"
        f"  capture   : {actual_path}\n"
        f"  différence : {diff_path}"
    )
