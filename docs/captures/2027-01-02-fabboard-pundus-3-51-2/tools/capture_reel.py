"""Captures Playwright sur le vrai tableau fabboard.mawheart.fr (02/01/2027).

Avant : actifs servis par le stable déployé (3.51.1), sans surcharge CSS.
Après : mêmes données et mêmes API réelles, seuls les actifs statiques
modifiés (tokens, pundus, polices, mascotte) sont servis depuis le dépôt.

Variantes :
- mural : slide réelle `tout` (large gauche + 3 droite), widgets sombres
  d'origine ou passés en clair via /api/display/slides ;
- petite-tuile : grille 4×2 de huit tuiles (les quatre widgets réels répétés,
  identifiants de rendu uniques), en sombre et en clair ;
- deux viewports : 1920×1080 et 1366×768 (taille plausible au lycée).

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
VIEWPORTS = (('1920', 1920, 1080), ('1366', 1366, 768))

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


MESURES_JS = """() => {
  const cartes = [...document.querySelectorAll('.dashboard-widget')].map(c => {
    const w = c.querySelector(':scope > .widget');
    if (!w) return null;
    const r = c.getBoundingClientRect();
    const s = getComputedStyle(w);
    const grain = getComputedStyle(w, '::before');
    const mascotte = getComputedStyle(w, '::after');
    const hd = w.querySelector('.fb-entete');
    const titre = hd ? hd.querySelector('.fb-titre') : null;
    const hr = hd ? hd.getBoundingClientRect() : null;
    const tr = titre ? titre.getBoundingClientRect() : null;
    const hs = hd ? getComputedStyle(hd) : null;
    const notch = hs ? parseFloat(hs.getPropertyValue('--fb-ribbon-notch-size')) || 20 : 20;
    const bord = hs ? parseFloat(hs.borderTopWidth) || 3 : 3;
    // Losange : carré notch tourné 45°, posé à right:-bord ; bord gauche = right + bord - notch/2 - notch*sqrt(2)/2.
    const losangeGauche = hr ? hr.right + bord - notch / 2 - notch * Math.SQRT2 / 2 : null;
    const list = w.querySelector('.missions-liste-scroll');
    const piste = w.querySelector('.missions-liste-piste');
    const lr = list ? list.getBoundingClientRect() : null;
    const lignes = [...w.querySelectorAll('.missions-table tbody tr')].map(tr2 => {
      const rr = tr2.getBoundingClientRect();
      return {h: Math.round(rr.height), top: Math.round(rr.top), bottom: Math.round(rr.bottom)};
    });
    return {
      code: w.dataset.widgetCode || '', theme: w.dataset.widgetTheme || '',
      largeur: Math.round(r.width), hauteur: Math.round(r.height),
      overflowX: Math.max(0, w.scrollWidth - w.clientWidth),
      overflowY: Math.max(0, w.scrollHeight - w.clientHeight),
      fond: s.backgroundColor, bordure: s.borderTopWidth + ' ' + s.borderTopColor,
      grainOpacite: grain.opacity, grainMix: grain.mixBlendMode, grainZ: grain.zIndex,
      mascotteOpacite: mascotte.opacity, mascotteZ: mascotte.zIndex,
      mascotteImage: mascotte.backgroundImage,
      entete: hr ? {
        largeur: Math.round(hr.width), droite: Math.round(hr.right), paddingDroit: hs.paddingRight,
        titre: titre ? titre.textContent.trim() : '',
        titreDroite: tr ? Math.round(tr.right) : null,
        losangeGauche: Math.round(losangeGauche),
        chevauchement: tr ? Math.max(0, Math.round(tr.right - losangeGauche)) : 0,
        ellipse: titre ? titre.scrollWidth > titre.clientWidth + 1 : false,
      } : null,
      missions: list ? {
        listeHauteur: Math.round(lr.height), listeScroll: list.scrollHeight,
        lignes, defile: getComputedStyle(piste).transform,
        derniereLigneCoupee: lignes.length ? Math.max(0, Math.round(lignes[lignes.length - 1].bottom - lr.bottom)) : 0,
      } : null,
    };
  }).filter(Boolean);
  const secondaires = [...document.querySelectorAll('.missions-table .desc, .missions-table .service-cell, .timer-label')]
    .slice(0, 8).map(e => ({classe: e.className.slice(0, 40), couleur: getComputedStyle(e).color}));
  return {skin: document.body.dataset.fbSkin || '', themePage: document.body.dataset.fbTheme || '', cartes, secondaires};
}"""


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
        for vp_nom, width, height in VIEWPORTS:
            for variante in ('mural', 'petite-tuile'):
                for theme in ('sombre', 'clair'):
                    slide = slide_pour(base_slide, variante, theme)
                    payload = {'data': [slide], 'planning_actif': False, 'repli_utilise': False, 'success': True}
                    ctx = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=1)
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
                    nom = (f'{args.label}-{variante}-{theme}' if vp_nom == '1920'
                           else f'{args.label}-{vp_nom}-{variante}-{theme}')
                    page.screenshot(path=str(out / f'{nom}.png'))
                    mesures = page.evaluate(MESURES_JS)
                    rapport[nom] = {'viewport': f'{width}x{height}', 'mesures': mesures, 'erreurs': erreurs}
                    print(nom, 'cartes=', len(mesures['cartes']),
                          'chevauchements=', [c['entete']['chevauchement'] for c in mesures['cartes'] if c['entete'] and c['entete']['chevauchement']],
                          'erreurs=', erreurs)
                    ctx.close()
        # Vérification ciblée après : carte forcée à 130 px de large.
        if args.assets == 'local':
            slide = slide_pour(base_slide, 'mural', 'sombre')
            payload = {'data': [slide], 'planning_actif': False, 'repli_utilise': False, 'success': True}
            ctx = browser.new_context(viewport={'width': 1366, 'height': 768}, device_scale_factor=1)

            def handler2(route, request):
                url = request.url.split('?')[0]
                if url.endswith('/api/display/slides'):
                    route.fulfill(status=200, content_type='application/json', body=json.dumps(payload))
                    return
                corresp = {
                    '/static/css/fabboard-tokens.css': ('text/css; charset=utf-8', texte_local('FabBoard/static/css/fabboard-tokens.css')),
                    '/static/css/pundus.css': ('text/css; charset=utf-8', texte_local('FabBoard/static/css/pundus.css')),
                    '/static/fonts/fonts.css': ('text/css; charset=utf-8', texte_local('FabBoard/static/fonts/fonts.css')),
                    '/static/img/pundus-mascotte.svg': ('image/svg+xml; charset=utf-8', texte_local('FabBoard/static/img/pundus-mascotte.svg')),
                }
                if url.endswith('/static/fonts/Kalam-Bold-latin.woff2'):
                    route.fulfill(status=200, content_type='font/woff2',
                                  body=(FAB / 'static/fonts/Kalam-Bold-latin.woff2').read_bytes())
                    return
                if url.endswith('/static/fonts/Kalam-Bold-latin-ext.woff2'):
                    route.fulfill(status=200, content_type='font/woff2',
                                  body=(FAB / 'static/fonts/Kalam-Bold-latin-ext.woff2').read_bytes())
                    return
                for suffixe, (ctype, body) in corresp.items():
                    if url.endswith(suffixe):
                        route.fulfill(status=200, content_type=ctype, body=body)
                        return
                route.continue_()

            ctx.route('**/*', handler2)
            page = ctx.new_page()
            page.goto(BASE, wait_until='networkidle', timeout=60000)
            page.wait_for_function("document.querySelectorAll('.dashboard-widget .widget').length >= 4", timeout=30000)
            page.evaluate("document.fonts && document.fonts.ready")
            page.wait_for_timeout(1600)
            # Carte Horloge (haut droite) ramenée à 130 px de large.
            boite = page.evaluate("""() => {
              const carte = [...document.querySelectorAll('.dashboard-widget')].find(c => c.querySelector('.widget-horloge'));
              if (!carte) return null;
              carte.style.width = '130px';
              carte.style.minWidth = '130px';
              carte.style.flex = 'none';
              return true;
            }""")
            page.wait_for_timeout(400)
            mesure_130 = page.evaluate("""() => {
              const w = document.querySelector('.widget-horloge');
              const hd = w.querySelector('.fb-entete');
              const titre = hd.querySelector('.fb-titre');
              const hr = hd.getBoundingClientRect();
              const tr = titre.getBoundingClientRect();
              const hs = getComputedStyle(hd);
              const notch = parseFloat(hs.getPropertyValue('--fb-ribbon-notch-size')) || 20;
              const bord = parseFloat(hs.borderTopWidth) || 3;
              const gauche = hr.right + bord - notch / 2 - notch * Math.SQRT2 / 2;
              return {
                carteLargeur: Math.round(w.parentElement.getBoundingClientRect().width),
                enteteLargeur: Math.round(hr.width), paddingDroit: hs.paddingRight,
                titre: titre.textContent.trim(), titreDroite: Math.round(tr.right),
                losangeGauche: Math.round(gauche), chevauchement: Math.max(0, Math.round(tr.right - gauche)),
                ellipse: titre.scrollWidth > titre.clientWidth + 1,
                titreEntier: titre.scrollWidth <= titre.clientWidth + 1,
              };
            }""")
            page.screenshot(path=str(out / f'{args.label}-ruban-130px.png'))
            rapport['ruban-130px'] = {'boite': boite, 'mesures': mesure_130}
            print('ruban-130px', mesure_130)
            ctx.close()
            # Preuve du mode sans volet détail à 1920×1080 : la capture
            # utilisateur masquait le volet ; on retire la classe posée par le
            # script et on mesure la dernière ligne par rapport au widget.
            ctx2 = browser.new_context(viewport={'width': 1920, 'height': 1080}, device_scale_factor=1)
            ctx2.route('**/*', handler2)
            page2 = ctx2.new_page()
            page2.goto(BASE, wait_until='networkidle', timeout=60000)
            page2.wait_for_function("document.querySelectorAll('.dashboard-widget .widget').length >= 4", timeout=30000)
            page2.evaluate("document.fonts && document.fonts.ready")
            page2.wait_for_timeout(1600)
            page2.evaluate("""() => {
              const w = [...document.querySelectorAll('.widget-fabtrack-missions')].find(x => !x.classList.contains('missions-etroit'));
              if (w) w.classList.remove('missions-avec-detail');
            }""")
            page2.wait_for_timeout(500)
            mesure_sans_detail = page2.evaluate("""() => {
              const w = [...document.querySelectorAll('.widget-fabtrack-missions')].find(x => x.getBoundingClientRect().width > 900);
              if (!w) return null;
              const wr = w.getBoundingClientRect();
              const rows = [...w.querySelectorAll('.missions-table tbody tr')];
              const last = rows.length ? rows[rows.length - 1].getBoundingClientRect() : null;
              const desc = w.querySelector('.missions-table .desc');
              const service = w.querySelector('.missions-table .service-cell');
              return {
                widgetLargeur: Math.round(wr.width), widgetHauteur: Math.round(wr.height),
                voletDetail: w.classList.contains('missions-avec-detail'),
                lignes: rows.length, hauteurLigne: rows.length ? Math.round(rows[0].getBoundingClientRect().height) : 0,
                derniereLigneCoupee: last ? Math.max(0, Math.round(last.bottom - wr.bottom)) : 0,
                description: desc ? getComputedStyle(desc).display : null,
                service: service ? getComputedStyle(service).display : null,
                couleurDescription: desc ? getComputedStyle(desc).color : null,
              };
            }""")
            page2.screenshot(path=str(out / f'{args.label}-mural-sans-detail.png'))
            rapport['mural-sans-detail'] = {'mesures': mesure_sans_detail}
            print('mural-sans-detail', mesure_sans_detail)
            ctx2.close()
        browser.close()
    (out / f'{args.label}-mesures-reelles.json').write_text(
        json.dumps(rapport, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
