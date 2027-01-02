"""Captures Playwright sur le tableau réel fabboard.mawheart.fr (02/01/2027).

Avant : actifs servis par le stable déployé (3.51.0), sans surcharge CSS.
Après : mêmes données et mêmes API réelles, seuls les actifs statiques
modifiés (tokens, pundus, polices, mascotte) sont servis depuis le dépôt.

Variantes :
- mural : slide réelle `tout` (large gauche + 3 droite), widgets sombres
  d'origine ou passés en clair via /api/display/slides ;
- petite-tuile : grille 4×2 de huit tuiles (les quatre widgets réels répétés,
  identifiants de rendu uniques), en sombre et en clair.

Usage :
    python capture_reel.py --label avant --assets live --out-dir ..
    python capture_reel.py --label apres --assets local --out-dir ..
"""
import argparse
import copy
import json
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = 'https://fabboard.mawheart.fr/'
ROOT = Path(__file__).resolve().parents[4]
FAB = ROOT / 'FabBoard'

GRILLE_4X2 = [
    {'x': 0, 'y': 0, 'w': 1, 'h': 1}, {'x': 1, 'y': 0, 'w': 1, 'h': 1},
    {'x': 2, 'y': 0, 'w': 1, 'h': 1}, {'x': 3, 'y': 0, 'w': 1, 'h': 1},
    {'x': 0, 'y': 1, 'w': 1, 'h': 1}, {'x': 1, 'y': 1, 'w': 1, 'h': 1},
    {'x': 2, 'y': 1, 'w': 1, 'h': 1}, {'x': 3, 'y': 1, 'w': 1, 'h': 1},
]


def fetch_json(url):
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.loads(r.read().decode('utf-8'))


def slide_pour(base_slide, variante, theme):
    slide = copy.deepcopy(base_slide)
    for w in slide['widgets']:
        cfg = json.loads(w.get('config_json') or '{}')
        cfg['theme'] = theme
        if w['widget_code'] == 'fabtrack_missions':
            cfg['rotation'] = False
            cfg['defilement'] = False
        w['config_json'] = json.dumps(cfg)
    if variante == 'petite-tuile':
        slide['layout_code'] = 'grid_4x2'
        slide['layout_nom'] = 'Grille (4×2)'
        slide['colonnes'] = 4
        slide['lignes'] = 2
        slide['layout_config'] = {'cols': [0.25, 0.25, 0.25, 0.25], 'rows': [0.5, 0.5]}
        slide['layout_config_json'] = json.dumps(slide['layout_config'])
        slide['grille_json'] = json.dumps(GRILLE_4X2)
        originaux = slide['widgets']
        slide['widgets'] = []
        for i in range(8):
            w = copy.deepcopy(originaux[i % len(originaux)])
            w['position'] = i
            w['id'] = int(w['id']) + (1000 if i >= len(originaux) else 0)
            w['widget_id'] = int(w['widget_id']) + (1000 if i >= len(originaux) else 0)
            slide['widgets'].append(w)
    return slide


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--label', required=True, choices=('avant', 'apres'))
    ap.add_argument('--assets', required=True, choices=('live', 'local'))
    ap.add_argument('--out-dir', required=True)
    args = ap.parse_args()
    out = Path(args.out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)

    slides = fetch_json(BASE + 'api/display/slides')['data']
    base_slide = slides[0]
    rapport = {}

    def texte_local(rel):
        return (ROOT / rel).read_text(encoding='utf-8')

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for variante in ('mural', 'petite-tuile'):
            for theme in ('sombre', 'clair'):
                slide = slide_pour(base_slide, variante, theme)
                payload = {'data': [slide], 'planning_actif': False, 'repli_utilise': False, 'success': True}
                ctx = browser.new_context(viewport={'width': 1920, 'height': 1080}, device_scale_factor=1)
                erreurs = []

                def handler(route, request, payload=payload):
                    url = request.url.split('?')[0]
                    if url.endswith('/api/display/slides'):
                        route.fulfill(status=200, content_type='application/json', body=json.dumps(payload))
                        return
                    if args.assets == 'local':
                        if url.endswith('/static/css/fabboard-tokens.css'):
                            route.fulfill(status=200, content_type='text/css; charset=utf-8',
                                          body=texte_local('FabBoard/static/css/fabboard-tokens.css'))
                            return
                        if url.endswith('/static/css/pundus.css'):
                            route.fulfill(status=200, content_type='text/css; charset=utf-8',
                                          body=texte_local('FabBoard/static/css/pundus.css'))
                            return
                        if url.endswith('/static/fonts/fonts.css'):
                            route.fulfill(status=200, content_type='text/css; charset=utf-8',
                                          body=texte_local('FabBoard/static/fonts/fonts.css'))
                            return
                        if url.endswith('/static/fonts/Kalam-Bold-latin.woff2'):
                            route.fulfill(status=200, content_type='font/woff2',
                                          body=(FAB / 'static/fonts/Kalam-Bold-latin.woff2').read_bytes())
                            return
                        if url.endswith('/static/fonts/Kalam-Bold-latin-ext.woff2'):
                            route.fulfill(status=200, content_type='font/woff2',
                                          body=(FAB / 'static/fonts/Kalam-Bold-latin-ext.woff2').read_bytes())
                            return
                        if url.endswith('/static/img/pundus-mascotte.svg'):
                            route.fulfill(status=200, content_type='image/svg+xml; charset=utf-8',
                                          body=texte_local('FabBoard/static/img/pundus-mascotte.svg'))
                            return
                    route.continue_()

                ctx.route('**/*', handler)
                page = ctx.new_page()
                page.on('pageerror', lambda e, errs=erreurs: errs.append(str(e)))
                page.goto(BASE, wait_until='networkidle', timeout=60000)
                page.wait_for_function("document.querySelectorAll('.dashboard-widget .widget').length >= 4", timeout=30000)
                page.evaluate("document.fonts && document.fonts.ready")
                page.wait_for_timeout(1800)
                nom = f'{args.label}-{variante}-{theme}'
                page.screenshot(path=str(out / f'{nom}.png'))
                mesures = page.evaluate("""() => {
                  const cartes = [...document.querySelectorAll('.dashboard-widget')].map(c => {
                    const w = c.querySelector(':scope > .widget');
                    if (!w) return null;
                    const r = c.getBoundingClientRect();
                    const s = getComputedStyle(w);
                    const grain = getComputedStyle(w, '::before');
                    const mascotte = getComputedStyle(w, '::after');
                    return {
                      code: w.dataset.widgetCode || '',
                      theme: w.dataset.widgetTheme || '',
                      largeur: Math.round(r.width), hauteur: Math.round(r.height),
                      overflowX: Math.max(0, w.scrollWidth - w.clientWidth),
                      overflowY: Math.max(0, w.scrollHeight - w.clientHeight),
                      fond: s.backgroundColor, bordure: s.borderTopWidth + ' ' + s.borderTopColor,
                      grainOpacite: grain.opacity, grainMix: grain.mixBlendMode, grainZ: grain.zIndex,
                      mascotteOpacite: mascotte.opacity, mascotteZ: mascotte.zIndex,
                      mascotteImage: mascotte.backgroundImage,
                    };
                  }).filter(Boolean);
                  const titres = [...document.querySelectorAll('.mission-chaud-banniere .mission-titre, .missions-detail-titre, .missions-table .titre')].slice(0, 4).map(e => {
                    const s = getComputedStyle(e);
                    return {classe: e.className, police: s.fontFamily, taille: s.fontSize, casse: s.textTransform};
                  });
                  const vides = [...document.querySelectorAll('.missions-vide')].map(e => getComputedStyle(e).display);
                  const entetes = [...document.querySelectorAll('.fb-entete')].map(e => {
                    const r = e.getBoundingClientRect(); const p = e.parentElement.getBoundingClientRect();
                    return {largeur: Math.round(r.width), parentLargeur: Math.round(p.width), hauteur: Math.round(r.height)};
                  });
                  return {
                    skin: document.body.dataset.fbSkin || '', themePage: document.body.dataset.fbTheme || '',
                    cartes, titres, vides, entetes,
                    polices: [...document.fonts].filter(f => f.status === 'loaded').map(f => f.family),
                  };
                }""")
                rapport[nom] = {'mesures': mesures, 'erreurs': erreurs}
                print(nom, 'cartes=', len(mesures['cartes']), 'erreurs=', erreurs)
                ctx.close()
        browser.close()
    (out / f'{args.label}-mesures-reelles.json').write_text(
        json.dumps(rapport, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
