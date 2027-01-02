"""Captures Playwright des retours FabBoard 3.50.0 (2027-01-02).

Reproduit la slide réelle « tout » (large gauche + 3 droite) sur une base
SQLite temporaire et des données interceptées, puis capture la slide aux
quatre tailles demandées : 1280×720, 1600×900, 1920×1080 et 2560×1440.

Usage :
    python capture_retours.py --app-root /chemin/racine --label avant --out-dir ..
"""
import argparse
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright

os.environ.setdefault('FABSUITE_PRONOTE_ENABLED', '1')
os.environ.setdefault('FABSUITE_MENU_SEMAINE_ENABLED', '1')

ICI = Path(__file__).resolve().parent
BASE = ICI.parents[1] / '2026-01-01-fabboard-style-betha' / 'tools' / 'capture.py'
spec = importlib.util.spec_from_file_location('capture_base', BASE)
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

# Données non liées à un service : la liste de gauche déborde de la hauteur
# disponible comme sur le mur réel (huit lignes).
MISSIONS_SUP = [
    {'id': 110, 'titre': 'Ajouter tâche planifiée shutdown PC Laser', 'description': 'Éteindre à 19 h du lundi au vendredi.',
     'statut': 'a_faire', 'priorite': 0, 'epingle': 0, 'date_echeance': base.iso(14),
     'categorie_nom': 'Maintenance', 'service_id': 0, 'service_nom': '', 'service_couleur': '',
     'derniere_etape_texte': 'Script préparé.', 'derniere_etape_auteur_nom': 'Steven Lefrancois',
     'derniere_etape_at': base.iso(-4), 'nb_etapes': 1},
    {'id': 111, 'titre': 'Master DNMADE (Atelier donc)', 'description': 'Ajouter la bibliothèque de texture (Rhino 3D) et Blender kit.',
     'statut': 'a_faire', 'priorite': 0, 'epingle': 0, 'date_echeance': base.iso(21),
     'categorie_nom': 'Pédagogie', 'service_id': 0, 'service_nom': '', 'service_couleur': '',
     'derniere_etape_texte': '', 'derniere_etape_auteur_nom': '', 'derniere_etape_at': '', 'nb_etapes': 0},
    {'id': 112, 'titre': 'Geometre - Probleme d’accès au carte via Geoplatforme', 'description': 'Problème via le proxy ?',
     'statut': 'en_cours', 'priorite': 0, 'epingle': 0, 'date_echeance': base.iso(8),
     'categorie_nom': 'Maintenance', 'service_id': 0, 'service_nom': '', 'service_couleur': '',
     'derniere_etape_texte': 'Demande faite par mail à Romain.', 'derniere_etape_auteur_nom': 'Steven Lefrancois',
     'derniere_etape_at': base.iso(-2), 'nb_etapes': 1},
    {'id': 113, 'titre': 'Refaire master géomètre', 'description': '',
     'statut': 'en_cours', 'priorite': 0, 'epingle': 0, 'date_echeance': base.iso(12),
     'categorie_nom': 'Organisation', 'service_id': 0, 'service_nom': '', 'service_couleur': '',
     'derniere_etape_texte': 'Modèle repris sous Inkscape.', 'derniere_etape_auteur_nom': 'Ada Lovelace',
     'derniere_etape_at': base.iso(-3), 'nb_etapes': 2},
]
base.MISSIONS.extend(MISSIONS_SUP)
base.DASHBOARD['missions'] = base.MISSIONS

SLIDE_DEF = ('tout', 'large_left_3right', {
    'cols': [0.7055, 0.2945],
    'rows': [0.1393, 0.1445, 0.7162],
}, [
    ('fabtrack_missions', {'titre': 'Missions', 'source_id': None, 'nombre_max': 20, 'nombre_chaudes': 3,
                           'afficher_a_faire': True, 'afficher_en_cours': True, 'afficher_termine': False,
                           'filtre_dependances': 'sans_externe', 'groupement': 'chaudes',
                           'rotation': True, 'defilement': True, 'theme': 'sombre',
                           'accent': 'auto', 'echelle': '0.9'}),
    ('horloge', {'theme': 'sombre', 'format': '24h', 'afficher_secondes': True, 'afficher_date': True,
                 'style_horloge': 'classic', 'echelle': '0.65'}),
    ('timer', {'theme': 'sombre', 'titre': 'Compte à rebours', 'date_cible': '2027-01-01',
               'heure_cible': '01:00', 'afficher_secondes': False, 'affichage_compact': True,
               'message_fin': '', 'echelle': '1'}),
    ('fabtrack_missions', {'titre': 'Missions (services)', 'source_id': None, 'nombre_max': 10,
                           'nombre_chaudes': 3, 'afficher_a_faire': True, 'afficher_en_cours': True,
                           'afficher_termine': False, 'filtre_dependances': 'externes',
                           'groupement': 'chaudes', 'rotation': True, 'defilement': True,
                           'theme': 'sombre', 'accent': 'brun', 'echelle': '0.8'}),
])

VIEWPORTS = [(1280, 720), (1600, 900), (1920, 1080), (2560, 1440)]


def seed_slide(port):
    import models
    conn = models.get_db()
    try:
        conn.execute('DELETE FROM slide_widgets')
        conn.execute('DELETE FROM slides')
        widgets = {r['code']: r['id'] for r in conn.execute('SELECT id, code FROM widgets_disponibles')}
        layouts = {r['code']: r['id'] for r in conn.execute('SELECT id, code FROM layouts')}
        nom, layout_code, layout_config, widgets_def = SLIDE_DEF
        conn.execute(
            'INSERT INTO slides (nom, layout_id, ordre, temps_affichage, actif, layout_config_json, ecran) '
            'VALUES (?, ?, 1, 600, 1, ?, 1)',
            (nom, layouts[layout_code], json.dumps(layout_config)),
        )
        slide_id = conn.execute('SELECT last_insert_rowid() AS id').fetchone()['id']
        for position, (code, config) in enumerate(widgets_def):
            conn.execute(
                'INSERT INTO slide_widgets (slide_id, widget_id, position, config_json) VALUES (?, ?, ?, ?)',
                (slide_id, widgets[code], position, json.dumps(config)),
            )
        conn.commit()
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--app-root', required=True)
    parser.add_argument('--label', required=True)
    parser.add_argument('--out-dir', required=True)
    parser.add_argument('--port', type=int, default=5592)
    args = parser.parse_args()

    out_dir = Path(args.out_dir).resolve()
    app_root = Path(args.app_root).resolve()
    app_dir = app_root / 'FabBoard'
    sys.path.insert(0, str(app_dir))
    os.chdir(app_dir)
    tmpdir = tempfile.mkdtemp(prefix='fabboard-retours-')
    import models
    models.DB_PATH = str(Path(tmpdir) / 'fabboard.db')
    models.init_db()
    models.migrate_db()
    seed_slide(args.port)

    import app as app_module
    server = make_server('127.0.0.1', args.port, app_module.app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    time.sleep(0.3)

    client = app_module.app.test_client()
    slides = client.get('/api/display/slides?ecran=1').get_json()['data']
    slide_payload = {'success': True, 'data': slides, 'planning_actif': False, 'repli_utilise': False}

    def fixture_for(url):
        path = '/' + url.split('127.0.0.1', 1)[1].split('/', 1)[1].split('?')[0]
        if path == '/api/dashboard/data':
            return base.DASHBOARD
        if path == '/api/meteo':
            return base.METEO
        return None

    out_dir.mkdir(parents=True, exist_ok=True)
    rapport = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for (w, h) in VIEWPORTS:
            context = browser.new_context(viewport={'width': w, 'height': h}, device_scale_factor=1)
            erreurs = []

            def handler(route, request):
                path = request.url.split('?', 1)[0]
                if '/api/display/slides' in path:
                    route.fulfill(status=200, content_type='application/json', body=json.dumps(slide_payload))
                    return
                if '/api/' in path:
                    data = fixture_for(request.url)
                    if data is not None:
                        route.fulfill(status=200, content_type='application/json', body=json.dumps(data))
                        return
                route.continue_()

            context.route('**/*', handler)
            page = context.new_page()
            page.on('pageerror', lambda err, e=erreurs: e.append(str(err)))
            page.goto(f'http://127.0.0.1:{args.port}/', wait_until='networkidle', timeout=30000)
            page.wait_for_function("document.querySelectorAll('.dashboard-widget .widget').length > 0", timeout=15000)
            page.evaluate("document.fonts && document.fonts.ready")
            page.wait_for_timeout(900)

            mesures = page.evaluate("""() => {
                const rect = e => { if (!e) return null; const b = e.getBoundingClientRect();
                    return {t: Math.round(b.top), b: Math.round(b.bottom), l: Math.round(b.left), r: Math.round(b.right),
                            w: Math.round(b.width), h: Math.round(b.height)}; };
                const cartes = [...document.querySelectorAll('.dashboard-widget')].map(c => {
                    const w = c.querySelector(':scope > .widget');
                    if (!w) return null;
                    const r = c.getBoundingClientRect();
                    const wr = w.getBoundingClientRect();
                    return {code: w.dataset.widgetCode, taille: c.dataset.taille,
                            overflowX: Math.max(0, w.scrollWidth - w.clientWidth),
                            overflowY: Math.max(0, w.scrollHeight - w.clientHeight),
                            horsCarte: Math.max(0, Math.round(wr.right - r.right), Math.round(wr.bottom - r.bottom))};
                }).filter(Boolean);
                const timer = document.querySelector('.widget-timer');
                const horloge = document.querySelector('.widget-horloge');
                return {
                    cartes,
                    timer: timer ? {
                        card: rect(timer), entete: rect(timer.querySelector('.fb-entete')),
                        corps: rect(timer.querySelector('.fb-corps')),
                        termine: rect(timer.querySelector('.timer-termine')),
                        texte: rect(timer.querySelector('.timer-termine-texte')),
                        texteStyle: (() => { const el = timer.querySelector('.timer-termine-texte');
                            if (!el) return null; const s = getComputedStyle(el);
                            return {fs: s.fontSize, lh: s.lineHeight, display: s.display,
                                    maxH: s.maxHeight, h: s.height, box: s.boxSizing,
                                    dir: getComputedStyle(timer.querySelector('.timer-termine')).flexDirection};
                        })(),
                        pied: rect(timer.querySelector('.fb-pied')),
                        chevaucheEntete: (() => { const e = timer.querySelector('.fb-entete');
                            const t = timer.querySelector('.timer-termine');
                            if (!e || !t) return false;
                            const re = e.getBoundingClientRect(), rt = t.getBoundingClientRect();
                            return rt.top < re.bottom - 1 && rt.bottom > re.top + 1; })(),
                        debordeCorps: (() => { const c = timer.querySelector('.fb-corps');
                            const t = timer.querySelector('.timer-termine');
                            if (!c || !t) return false;
                            const rc = c.getBoundingClientRect(), rt = t.getBoundingClientRect();
                            return rt.top < rc.top - 1 || rt.bottom > rc.bottom + 1; })(),
                    } : null,
                    horloge: horloge ? {
                        card: rect(horloge), entete: rect(horloge.querySelector('.fb-entete')),
                        corps: rect(horloge.querySelector('.fb-corps')),
                        heure: rect(horloge.querySelector('.horloge-heure')),
                        chevaucheEntete: (() => { const e = horloge.querySelector('.fb-entete');
                            const h = horloge.querySelector('.horloge-heure');
                            if (!e || !h) return false;
                            const re = e.getBoundingClientRect(), rh = h.getBoundingClientRect();
                            return rh.top < re.bottom - 1 && rh.bottom > re.top + 1; })(),
                        debordeCorps: (() => { const c = horloge.querySelector('.fb-corps');
                            const h = horloge.querySelector('.horloge-heure');
                            if (!c || !h) return false;
                            const rc = c.getBoundingClientRect(), rh = h.getBoundingClientRect();
                            return rh.top < rc.top - 1 || rh.bottom > rc.bottom + 1; })(),
                    } : null,
                    missions: [...document.querySelectorAll('.widget-fabtrack-missions')].map(m => {
                        const corps = m.querySelector('.missions-corps');
                        const scroll = m.querySelector('.missions-liste-scroll');
                        return {
                            cls: m.className,
                            taille: m.closest('.dashboard-widget').dataset.taille,
                            card: rect(m), corps: rect(corps),
                            serviceDisplay: (() => { const c = m.querySelector('.service-cell');
                                return c ? getComputedStyle(c).display : null; })(),
                            detailVisible: (() => { const d = m.querySelector('.missions-detail');
                                return d ? getComputedStyle(d).display : null; })(),
                            corpsOverflow: getComputedStyle(corps).overflowY,
                            corpsScrollH: corps.scrollHeight, corpsClientH: corps.clientHeight,
                            scrollOverflow: scroll ? getComputedStyle(scroll).overflowY : null,
                            scrollH: scroll ? scroll.clientHeight : null,
                            scrollContentH: scroll ? (scroll.querySelector('.js-missions-piste') || scroll).scrollHeight : null,
                            texte: m.innerText.slice(0, 80).replace(/\\n/g, ' | '),
                        };
                    }),
                };
            }""")
            chemin = out_dir / f'{args.label}-{w}x{h}.png'
            page.screenshot(path=str(chemin))
            rapport[f'{w}x{h}'] = {'mesures': mesures, 'erreurs': erreurs}
            print(f'capture {chemin.name} : erreurs={len(erreurs)}')
            context.close()
        browser.close()
    server.shutdown()
    shutil.rmtree(tmpdir, ignore_errors=True)
    (out_dir / f'{args.label}-mesures.json').write_text(
        json.dumps(rapport, indent=2, ensure_ascii=False), encoding='utf-8')
    print('OK', len(rapport), 'captures')


if __name__ == '__main__':
    main()
