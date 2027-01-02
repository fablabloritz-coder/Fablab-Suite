"""Captures et mesures du calque Pundus sur le vrai tableau (02/01/2027).

Avant : actifs servis par le stable déployé (3.51.1), sans surcharge.
Après : mêmes données et mêmes API réelles ; seuls les actifs statiques
modifiés (tokens, pundus, polices, mascotte) et le rendu du héros Missions
Pundus (gabarit local injecté dans la réponse /api/widgets/fabtrack_missions/render)
sont servis depuis le dépôt.

Usage :
    python capture_calque.py --label avant --assets live --out-dir ..
    python capture_calque.py --label apres --assets local --out-dir ..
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


def fetch_json(url):
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.loads(r.read().decode('utf-8'))


def extraire_fonction(src, nom):
    i = src.index('function ' + nom)
    j = src.index('{', i)
    depth = 0
    for k in range(j, len(src)):
        if src[k] == '{':
            depth += 1
        elif src[k] == '}':
            depth -= 1
            if depth == 0:
                return src[i:k + 1]
    raise ValueError(nom)


def slide_pour(base_slide, variante, theme):
    slide = copy.deepcopy(base_slide)
    for w in slide['widgets']:
        cfg = json.loads(w.get('config_json') or '{}')
        cfg['theme'] = theme
        if w['widget_code'] == 'fabtrack_missions':
            cfg['rotation'] = False
            cfg['defilement'] = False
        w['config_json'] = json.dumps(cfg)
    return slide


MESURES_JS = """() => {
  const rgb = (e, p) => e ? getComputedStyle(e)[p] : null;
  const cartes = [...document.querySelectorAll('.dashboard-widget')].map(c => {
    const w = c.querySelector(':scope > .widget');
    if (!w) return null;
    const r = c.getBoundingClientRect();
    const s = getComputedStyle(w);
    const grain = getComputedStyle(w, '::before');
    const mascotte = getComputedStyle(w, '::after');
    const code = w.dataset.widgetCode || '';
    const out = {code, theme: w.dataset.widgetTheme || '',
      largeur: Math.round(r.width), hauteur: Math.round(r.height),
      fond: s.backgroundColor, bordure: s.borderTopWidth + ' ' + s.borderTopColor,
      rayon: s.borderTopLeftRadius, ombre: s.boxShadow,
      grainOpacite: grain.opacity, grainMix: grain.mixBlendMode,
      mascotteOpacite: mascotte.opacity, mascotteImage: mascotte.backgroundImage,
      mascotteTaille: mascotte.backgroundSize, mascotteFond: mascotte.backgroundPosition};
    const hd = w.querySelector('.fb-entete');
    const titre = hd ? hd.querySelector('.fb-titre') : null;
    if (hd) {
      const hs = getComputedStyle(hd);
      const av = getComputedStyle(hd, '::before');
      const ap = getComputedStyle(hd, '::after');
      out.entete = {fond: hs.backgroundColor, hauteur: Math.round(hd.getBoundingClientRect().height),
        titre: titre ? titre.textContent.trim() : '', titreCouleur: rgb(titre, 'color'),
        titrePolice: rgb(titre, 'fontFamily'), titreTaille: rgb(titre, 'fontSize'),
        rubanAvant: av.content, rubanApres: ap.content,
        rubanFond: ap.backgroundColor, rubanTransform: ap.transform,
        notch: hs.getPropertyValue('--fb-ribbon-notch-size')};
    }
    if (code === 'fabtrack_missions') {
      const hero = w.querySelector('.hero');
      const rows = [...w.querySelectorAll('.missions-table tbody tr')];
      const lr = w.querySelector('.missions-liste-scroll');
      const lignes = rows.map(tr => {
        const rr = tr.getBoundingClientRect();
        const ts = getComputedStyle(tr);
        const ttl = tr.querySelector('.titre, .mission-titre, td:first-child');
        return {h: Math.round(rr.height), top: Math.round(rr.top), bottom: Math.round(rr.bottom),
          fond: ts.backgroundColor, bordGauche: ts.borderLeftWidth + ' ' + ts.borderLeftColor,
          rayon: ts.borderTopLeftRadius,
          titrePolice: ttl ? getComputedStyle(ttl).fontFamily : null,
          titreTaille: ttl ? getComputedStyle(ttl).fontSize : null};
      });
      out.missions = {hero: hero ? {texte: hero.textContent.replace(/\\s+/g, ' ').trim(),
          fond: getComputedStyle(hero).backgroundColor, hauteur: Math.round(hero.getBoundingClientRect().height),
          check: !!hero.querySelector('.hero-check'), badge: !!hero.querySelector('.hero-badge'),
          badgeVisible: !!hero.querySelector('.hero-badge') && getComputedStyle(hero.querySelector('.hero-badge')).display !== 'none'}
          : null,
        lignes: lignes.length, hauteurLigne: lignes.length ? lignes[0].h : 0,
        premiere: lignes[0] || null,
        derniereCoupee: (() => { if (!lr || !rows.length) return null;
          return Math.max(0, Math.round(rows[rows.length - 1].getBoundingClientRect().bottom - lr.getBoundingClientRect().bottom)); })(),
        volet: (() => { const d = w.querySelector('.missions-detail'); if (!d) return null;
          const dr = d.getBoundingClientRect(); const ds = getComputedStyle(d);
          return {present: ds.display !== 'none' && dr.width > 0, largeur: Math.round(dr.width),
            fond: ds.backgroundColor, titre: (d.querySelector('h2, .missions-detail-titre') || {}).textContent || ''}; })(),
        compteursZone: (() => { const z = w.querySelector('.missions-compteurs-zone');
          return z ? getComputedStyle(z).display : null; })()};
    }
    if (code === 'timer') {
      const unites = [...w.querySelectorAll('.timer-unit')];
      out.timer = {unites: unites.length, display: (() => { const d = w.querySelector('.timer-display');
          return d ? getComputedStyle(d).display : null; })(),
        cases: unites.map(u => ({texte: u.textContent.replace(/\\s+/g, ' ').trim(),
          fond: getComputedStyle(u).backgroundColor,
          rayon: getComputedStyle(u).borderTopLeftRadius})),
        termine: (() => { const t = w.querySelector('.timer-termine');
          return t ? getComputedStyle(t).display : null; })()};
    }
    if (code === 'horloge') {
      const d = w.querySelector('.horloge-date');
      const h = w.querySelector('.horloge-heure');
      const t = w.querySelector('.fb-titre');
      out.horloge = {date: d ? d.textContent.trim() : null,
        dateVisible: d ? getComputedStyle(d).display !== 'none' && d.getBoundingClientRect().height > 0 : false,
        dateTaille: d ? getComputedStyle(d).fontSize : null,
        dateCouleur: d ? getComputedStyle(d).color : null,
        dateTransform: d ? getComputedStyle(d).textTransform : null,
        heure: h ? h.textContent.trim() : null,
        heureTaille: h ? getComputedStyle(h).fontSize : null,
        heureCouleur: h ? getComputedStyle(h).color : null,
        titre: t ? t.textContent.trim() : null,
        titrePolice: t ? getComputedStyle(t).fontFamily : null,
        titreTaille: t ? getComputedStyle(t).fontSize : null};
    }
    return out;
  }).filter(Boolean);
  const t = getComputedStyle(document.body);
  return {skin: document.body.dataset.fbSkin || '', cartes,
    jetons: ['--fb-ref-navy','--fb-ref-ochre','--fb-ref-lavande','--fb-ref-terracotta',
      '--fb-ref-creme','--fb-ref-creme-clair','--fb-ref-encre','--fb-ref-attenue','--fb-ref-filet',
      '--fb-skin-radius-card'].reduce((a, k) => { a[k] = t.getPropertyValue(k).trim(); return a; }, {})};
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

    nouveau_hero = None
    if args.assets == 'local':
        tpl = texte_local('FabBoard/templates/widgets/fabtrack_missions.html')
        nouveau_hero = extraire_fonction(tpl, 'heroHtml')

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for vp_nom, width, height in VIEWPORTS:
            for theme in ('sombre', 'clair'):
                slide = slide_pour(base_slide, 'mural', theme)
                payload = {'data': [slide], 'planning_actif': False, 'repli_utilise': False, 'success': True}
                ctx = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=1)
                erreurs = []

                def handler(route, request, payload=payload):
                    url = request.url.split('?')[0]
                    if url.endswith('/api/display/slides'):
                        route.fulfill(status=200, content_type='application/json', body=json.dumps(payload))
                        return
                    if args.assets == 'local' and url.endswith('/api/widgets/fabtrack_missions/render'):
                        data = route.fetch().json()

                        def patch(v):
                            if isinstance(v, str) and 'function heroHtml' in v:
                                try:
                                    return v.replace(extraire_fonction(v, 'heroHtml'), nouveau_hero, 1)
                                except ValueError:
                                    return v
                            if isinstance(v, dict):
                                return {k: patch(x) for k, x in v.items()}
                            if isinstance(v, list):
                                return [patch(x) for x in v]
                            return v

                        data = patch(data)
                        route.fulfill(status=200, content_type='application/json; charset=utf-8',
                                      body=json.dumps(data, ensure_ascii=False))
                        return
                    if args.assets == 'local':
                        corresp = {
                            '/static/css/fabboard-tokens.css': 'FabBoard/static/css/fabboard-tokens.css',
                            '/static/css/pundus.css': 'FabBoard/static/css/pundus.css',
                            '/static/fonts/fonts.css': 'FabBoard/static/fonts/fonts.css',
                            '/static/img/pundus-mascotte.svg': 'FabBoard/static/img/pundus-mascotte.svg',
                        }
                        for suffixe, rel in corresp.items():
                            if url.endswith(suffixe):
                                ctype = ('image/svg+xml; charset=utf-8' if suffixe.endswith('.svg')
                                         else 'text/css; charset=utf-8')
                                route.fulfill(status=200, content_type=ctype, body=texte_local(rel))
                                return
                        for police in ('Kalam-Bold-latin.woff2', 'Kalam-Bold-latin-ext.woff2'):
                            if url.endswith('/static/fonts/' + police):
                                route.fulfill(status=200, content_type='font/woff2',
                                              body=(FAB / 'static/fonts' / police).read_bytes())
                                return
                    route.continue_()

                ctx.route('**/*', handler)
                page = ctx.new_page()
                page.on('pageerror', lambda e, errs=erreurs: errs.append(str(e)))
                page.goto(BASE, wait_until='networkidle', timeout=60000)
                page.wait_for_function("document.querySelectorAll('.dashboard-widget .widget').length >= 4", timeout=30000)
                page.evaluate("document.fonts && document.fonts.ready")
                page.wait_for_timeout(1800)
                nom = f'{args.label}-mural-{theme}' if vp_nom == '1920' else f'{args.label}-{vp_nom}-mural-{theme}'
                page.screenshot(path=str(out / f'{nom}.png'))
                mesures = page.evaluate(MESURES_JS)
                rapport[nom] = {'viewport': f'{width}x{height}', 'mesures': mesures, 'erreurs': erreurs}
                print(nom, 'cartes=', len(mesures['cartes']), 'erreurs=', erreurs)
                ctx.close()
        browser.close()
    (out / f'{args.label}-mesures-reelles.json').write_text(
        json.dumps(rapport, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
