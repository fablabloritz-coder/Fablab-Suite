"""Captures Playwright du chantier « style bêta » FabBoard (2027-01-01).

Lance une copie de l'application (arbre avant ou après) sur une base SQLite
temporaire, avec des données réalistes interceptées côté navigateur, puis
capture chaque slide du mur en 1920×1080.

Usage :
    python capture.py --app-root /chemin/racine --label avant --out-dir ../..
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from datetime import date, timedelta
from pathlib import Path

from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright

os.environ.setdefault('FABSUITE_PRONOTE_ENABLED', '1')
os.environ.setdefault('FABSUITE_MENU_SEMAINE_ENABLED', '1')

TODAY = date(2027, 1, 1)


def iso(jours):
    return (TODAY + timedelta(days=jours)).isoformat()


MISSIONS = [
    {'id': 101, 'titre': 'Faire panneau GAZ pour Gymnase', 'description': 'En profiter pour former Ben à VCarve.',
     'statut': 'a_faire', 'priorite': 1, 'epingle': 1, 'date_echeance': iso(2),
     'categorie_nom': 'Usinage', 'service_id': 1, 'service_nom': 'CMIL', 'service_couleur': '#4d9fd6',
     'derniere_etape_texte': 'Aucune étape enregistrée pour l’instant.', 'derniere_etape_auteur_nom': '',
     'derniere_etape_at': '', 'nb_etapes': 0},
    {'id': 102, 'titre': 'Rangement Cagibi', 'description': 'Voir pour ranger ou mettre dans le garage les outils.',
     'statut': 'a_faire', 'priorite': 0, 'epingle': 0, 'date_echeance': iso(9),
     'categorie_nom': 'Maintenance', 'service_id': 0, 'service_nom': '', 'service_couleur': '',
     'derniere_etape_texte': 'Tri des étagères du fond.', 'derniere_etape_auteur_nom': 'Steven Lefrancois',
     'derniere_etape_at': iso(-1), 'nb_etapes': 2},
    {'id': 103, 'titre': 'G2 - PC n°7 : trouver le fichier acad.exe (autodesk)', 'description': '',
     'statut': 'en_cours', 'priorite': 0, 'epingle': 0, 'date_echeance': iso(-2),
     'categorie_nom': 'Maintenance', 'service_id': 0, 'service_nom': '', 'service_couleur': '',
     'derniere_etape_texte': 'Copie du disque en cours.', 'derniere_etape_auteur_nom': 'Marc Galère',
     'derniere_etape_at': iso(-2), 'nb_etapes': 3},
    {'id': 104, 'titre': 'Ajouter tâche planifiée shutdown PC Laser', 'description': 'Éteindre à 19 h du lundi au vendredi.',
     'statut': 'a_faire', 'priorite': 0, 'epingle': 0, 'date_echeance': iso(14),
     'categorie_nom': 'Maintenance', 'service_id': 2, 'service_nom': 'Rectorat', 'service_couleur': '#d67f4d',
     'derniere_etape_texte': 'Script préparé.', 'derniere_etape_auteur_nom': 'Steven Lefrancois',
     'derniere_etape_at': iso(-4), 'nb_etapes': 1},
    {'id': 105, 'titre': 'Master DNMADE (Atelier donc)', 'description': 'Ajouter la bibliothèque de texture (Rhino 3D) et Blender kit.',
     'statut': 'a_faire', 'priorite': 0, 'epingle': 0, 'date_echeance': iso(21),
     'categorie_nom': 'Pédagogie', 'service_id': 3, 'service_nom': 'Mairie', 'service_couleur': '#7c9f5c',
     'derniere_etape_texte': '', 'derniere_etape_auteur_nom': '', 'derniere_etape_at': '', 'nb_etapes': 0},
    {'id': 106, 'titre': 'Voir le PC de Dominique', 'description': 'PC visiblement très lent.',
     'statut': 'en_cours', 'priorite': 1, 'epingle': 0, 'date_echeance': iso(0),
     'categorie_nom': 'Maintenance', 'service_id': 0, 'service_nom': '', 'service_couleur': '',
     'derniere_etape_texte': 'Diagnostic disque effectué.', 'derniere_etape_auteur_nom': 'Marc Galère',
     'derniere_etape_at': iso(0), 'nb_etapes': 4},
    {'id': 107, 'titre': 'Faire l’impression 3D de marc (voir mail)', 'description': 'Trois pièces PLA.',
     'statut': 'a_faire', 'priorite': 0, 'epingle': 0, 'date_echeance': iso(5),
     'categorie_nom': 'Impression 3D', 'service_id': 1, 'service_nom': 'CMIL', 'service_couleur': '#4d9fd6',
     'derniere_etape_texte': 'Fichiers reçus.', 'derniere_etape_auteur_nom': 'Steven Lefrancois',
     'derniere_etape_at': iso(-1), 'nb_etapes': 1},
    {'id': 108, 'titre': 'Refaire master géomètre', 'description': '',
     'statut': 'en_cours', 'priorite': 0, 'epingle': 0, 'date_echeance': iso(12),
     'categorie_nom': 'Organisation', 'service_id': 0, 'service_nom': '', 'service_couleur': '',
     'derniere_etape_texte': 'Modèle repris sous Inkscape.', 'derniere_etape_auteur_nom': 'Ada Lovelace',
     'derniere_etape_at': iso(-3), 'nb_etapes': 2},
    {'id': 109, 'titre': 'Mettre les drivers de Snappy sur FOG', 'description': 'Image de poste pour la salle info.',
     'statut': 'a_faire', 'priorite': 2, 'epingle': 0, 'date_echeance': iso(-1),
     'categorie_nom': 'Maintenance', 'service_id': 4, 'service_nom': 'Services Techniques',
     'service_couleur': '#9c6fb8',
     'derniere_etape_texte': 'Demande faite par mail à Romain.', 'derniere_etape_auteur_nom': 'Steven Lefrancois',
     'derniere_etape_at': iso(-2), 'nb_etapes': 1},
]

ACTIVITES = [
    {'type_activite_nom': 'Impression 3D', 'projet_nom': 'Bras de support', 'preparateur_nom_courant': 'Steven L.',
     'date_saisie': iso(0) + ' 10:15:00', 'poids_grammes': 142, 'materiau_nom': 'PLA', 'machine_nom': 'Prusa MK4'},
    {'type_activite_nom': 'Découpe laser', 'projet_nom': 'Panneau GAZ', 'preparateur_nom_courant': 'Ben',
     'date_saisie': iso(0) + ' 09:40:00', 'surface_m2': 1.25, 'materiau_nom': 'Contreplaqué', 'machine_nom': 'Trotec'},
    {'type_activite_nom': 'Impression papier', 'projet_nom': 'Affiche FabLab', 'preparateur_nom_courant': 'Ada',
     'date_saisie': iso(-1) + ' 16:20:00', 'nb_feuilles': 24, 'materiau_nom': 'A3 120 g'},
    {'type_activite_nom': 'Atelier bois', 'projet_nom': 'Établi', 'preparateur_nom_courant': 'Marc G.',
     'date_saisie': iso(-2) + ' 14:05:00', 'surface_m2': 3.1},
]

STATS = {
    'total_interventions': 128,
    'by_type': [
        {'nom': 'Impression 3D', 'count': 62},
        {'nom': 'Découpe laser', 'count': 31},
        {'nom': 'Impression papier', 'count': 21},
        {'nom': 'Atelier bois', 'count': 14},
    ],
}

MACHINES = [
    {'nom': 'Prusa MK4', 'statut': 'En cours', 'actif': 1},
    {'nom': 'Trotec Speedy', 'statut': 'Disponible', 'actif': 1},
    {'nom': 'Bambu X1C', 'statut': 'En panne', 'actif': 1},
    {'nom': 'Fraiseuse CNC', 'statut': 'Disponible', 'actif': 1},
]

IMPRIMANTES = [
    {'nom': 'Prusa MK4', 'statut': 'En cours', 'progress': 64},
    {'nom': 'Bambu X1C', 'statut': 'En pause', 'progress': 38},
    {'nom': 'Prusa Mini', 'statut': 'Prêt'},
]

DEPASSEMENTS = [
    {'type': 'Impression 3D', 'valeur': 142, 'seuil': 100, 'unite': 'g', 'ratio': 1.42,
     'date_saisie': iso(0), 'projet': 'Bras de support'},
    {'type': 'Découpe laser', 'valeur': 1.25, 'seuil': 1.0, 'unite': 'm²', 'ratio': 1.25,
     'date_saisie': iso(-1), 'projet': 'Panneau GAZ'},
    {'type': 'Impression papier', 'valeur': 24, 'seuil': 20, 'unite': 'feuilles', 'ratio': 1.2,
     'date_saisie': iso(-2), 'projet': 'Affiche FabLab'},
]

DASHBOARD = {
    'activites': ACTIVITES,
    'compteurs': {'interventions_total': 128, 'impression_3d_grammes': 4260, 'decoupe_m2': 18.4,
                  'papier_feuilles': 312},
    'fabtrack_stats': STATS,
    'imprimantes': IMPRIMANTES,
    'machines': MACHINES,
    'missions': MISSIONS,
    'depassements': DEPASSEMENTS,
    'fabtrack_url': 'http://127.0.0.1:5555',
    'fabtrack_error': '',
    'timestamp': '2027-01-01T10:00:00',
}

METEO = {'success': True, 'data': {'ville': 'Nancy', 'temperature': 5, 'description': 'Partiellement nuageux',
                                    'humidity': 79, 'wind_speed': 36, 'weather_code': 2, 'pays': 'France'}}

MENUS = {
    'success': True,
    'state': 'ok',
    'fetched_at': '2027-01-01T09:30:00',
    'data': {
        'week_start': '2026-12-28',
        'week_end': '2027-01-01',
        'today': '2027-01-01',
        'days': [
            {'date': iso(d), 'meals': [{'kind': 'midi', 'dishes': [
                {'category': 'Entrée', 'items': [{'name': 'Carottes râpées', 'allergens': []}]},
                {'category': 'Plat', 'items': [{'name': 'Poulet rôti, pommes de terre', 'allergens': []}]},
                {'category': 'Dessert', 'items': [{'name': 'Compote de pommes', 'allergens': []}]},
            ]}]}
            for d in (-4, -3, -2, -1, 0)
        ],
    },
}

PETITE_LAYOUT_CONFIG = json.dumps({'cols': [0.18, 0.273, 0.273, 0.274], 'rows': [0.33, 0.67]})

SLIDES_DEF = [
    ('mural-clair', 'mural_pundus', [
        ('fabtrack_missions', {'filtre_dependances': 'toutes', 'rotation': False, 'defilement': False, 'theme': 'clair'}),
        ('horloge', {'theme': 'clair'}),
        ('meteo', {'theme': 'clair', 'ville': 'Nancy, FR'}),
        ('fabtrack_dependances', {'theme': 'clair'}),
    ]),
    ('mural-sombre', 'mural_pundus', [
        ('fabtrack_missions', {'filtre_dependances': 'toutes', 'rotation': False, 'defilement': False, 'theme': 'sombre'}),
        ('horloge', {'theme': 'sombre'}),
        ('meteo', {'theme': 'sombre', 'ville': 'Nancy, FR'}),
        ('fabtrack_dependances', {'theme': 'sombre'}),
    ]),
    ('plein-clair', 'small', [
        ('fabtrack_missions', {'filtre_dependances': 'toutes', 'rotation': False, 'defilement': False, 'theme': 'clair'}),
    ]),
    ('plein-sombre', 'small', [
        ('fabtrack_missions', {'filtre_dependances': 'toutes', 'rotation': False, 'defilement': False, 'theme': 'sombre'}),
    ]),
    ('grille1-clair', 'grid_3x3', [
        ('horloge', {'theme': 'clair'}), ('compteurs', {'theme': 'clair'}),
        ('activites', {'theme': 'clair'}), ('fabtrack_stats', {'theme': 'clair'}),
        ('fabtrack_conso', {'theme': 'clair'}), ('fabtrack_machines', {'theme': 'clair'}),
        ('fabtrack_depassements', {'theme': 'clair'}), ('imprimantes', {'theme': 'clair'}),
        ('meteo', {'theme': 'clair', 'ville': 'Nancy, FR'}),
    ]),
    ('grille1-sombre', 'grid_3x3', [
        ('horloge', {'theme': 'sombre'}), ('compteurs', {'theme': 'sombre'}),
        ('activites', {'theme': 'sombre'}), ('fabtrack_stats', {'theme': 'sombre'}),
        ('fabtrack_conso', {'theme': 'sombre'}), ('fabtrack_machines', {'theme': 'sombre'}),
        ('fabtrack_depassements', {'theme': 'sombre'}), ('imprimantes', {'theme': 'sombre'}),
        ('meteo', {'theme': 'sombre', 'ville': 'Nancy, FR'}),
    ]),
    ('grille2-clair', 'grid_3x3', [
        ('fabtrack_missions', {'filtre_dependances': 'toutes', 'rotation': False, 'defilement': False, 'theme': 'clair'}),
        ('fabtrack_dependances', {'theme': 'clair'}),
        ('pretgo_menus', {'theme': 'clair', 'service': 'les_deux'}),
        ('timer', {'theme': 'clair', 'date_cible': '2027-02-15', 'heure_cible': '18:00'}),
        ('texte_libre', {'theme': 'clair', 'intitule': 'Mot du FabLab',
                         'contenu': 'Portes ouvertes samedi 10 h — venez avec vos idées !'}),
        ('image', {'theme': 'clair', 'image_url': '/static/img/combo_fabboard.png', 'titre_image': 'FabLab Loritz'}),
        ('gif', {'theme': 'clair', 'gif_type': 'local', 'gif_url': '/static/img/combo_fabboard.png'}),
        ('video', {'theme': 'clair'}),
        ('webpage', {'theme': 'clair', 'page_url': None}),
    ]),
    ('grille2-sombre', 'grid_3x3', [
        ('fabtrack_missions', {'filtre_dependances': 'toutes', 'rotation': False, 'defilement': False, 'theme': 'sombre'}),
        ('fabtrack_dependances', {'theme': 'sombre'}),
        ('pretgo_menus', {'theme': 'sombre', 'service': 'les_deux'}),
        ('timer', {'theme': 'sombre', 'date_cible': '2027-02-15', 'heure_cible': '18:00'}),
        ('texte_libre', {'theme': 'sombre', 'intitule': 'Mot du FabLab',
                         'contenu': 'Portes ouvertes samedi 10 h — venez avec vos idées !'}),
        ('image', {'theme': 'sombre', 'image_url': '/static/img/combo_fabboard.png', 'titre_image': 'FabLab Loritz'}),
        ('gif', {'theme': 'sombre', 'gif_type': 'local', 'gif_url': '/static/img/combo_fabboard.png'}),
        ('video', {'theme': 'sombre'}),
        ('webpage', {'theme': 'sombre', 'page_url': None}),
    ]),
    ('accents-clair', 'grid_3x3', [
        ('fabtrack_missions', {'filtre_dependances': 'toutes', 'rotation': False, 'defilement': False,
                               'theme': 'clair', 'fond': 'production'}),
        ('compteurs', {'theme': 'clair', 'fond': 'planning'}),
        ('activites', {'theme': 'clair', 'fond': 'parc'}),
        ('fabtrack_stats', {'theme': 'clair', 'fond': 'accueil'}),
        ('fabtrack_conso', {'theme': 'clair', 'fond': 'rouge'}),
        ('fabtrack_machines', {'theme': 'clair', 'fond': 'rose'}),
        ('fabtrack_depassements', {'theme': 'clair', 'fond': 'violet'}),
        ('imprimantes', {'theme': 'clair', 'fond': 'orange'}),
        ('fabtrack_dependances', {'theme': 'clair', 'fond': 'brun'}),
    ]),
    ('accents-sombre', 'grid_3x3', [
        ('fabtrack_missions', {'filtre_dependances': 'toutes', 'rotation': False, 'defilement': False,
                               'theme': 'sombre', 'fond': 'production'}),
        ('compteurs', {'theme': 'sombre', 'fond': 'planning'}),
        ('activites', {'theme': 'sombre', 'fond': 'parc'}),
        ('fabtrack_stats', {'theme': 'sombre', 'fond': 'accueil'}),
        ('fabtrack_conso', {'theme': 'sombre', 'fond': 'rouge'}),
        ('fabtrack_machines', {'theme': 'sombre', 'fond': 'rose'}),
        ('fabtrack_depassements', {'theme': 'sombre', 'fond': 'violet'}),
        ('imprimantes', {'theme': 'sombre', 'fond': 'orange'}),
        ('fabtrack_dependances', {'theme': 'sombre', 'fond': 'brun'}),
    ]),
    ('ardoise-clair', 'grid_4x1', [
        ('fabtrack_missions', {'filtre_dependances': 'toutes', 'rotation': False, 'defilement': False,
                               'theme': 'clair', 'fond': 'ardoise'}),
        ('compteurs', {'theme': 'clair', 'fond': 'ardoise'}),
        ('fabtrack_dependances', {'theme': 'clair', 'fond': 'ardoise'}),
        ('meteo', {'theme': 'clair', 'ville': 'Nancy, FR', 'fond': 'ardoise'}),
    ]),
    ('ardoise-sombre', 'grid_4x1', [
        ('fabtrack_missions', {'filtre_dependances': 'toutes', 'rotation': False, 'defilement': False,
                               'theme': 'sombre', 'fond': 'ardoise'}),
        ('compteurs', {'theme': 'sombre', 'fond': 'ardoise'}),
        ('fabtrack_dependances', {'theme': 'sombre', 'fond': 'ardoise'}),
        ('meteo', {'theme': 'sombre', 'ville': 'Nancy, FR', 'fond': 'ardoise'}),
    ]),
    ('petite-clair', 'grid_4x2', [
        ('fabtrack_missions', {'filtre_dependances': 'toutes', 'rotation': False, 'defilement': False, 'theme': 'clair'}),
        ('compteurs', {'theme': 'clair'}),
        ('horloge', {'theme': 'clair'}),
        ('meteo', {'theme': 'clair', 'ville': 'Nancy, FR'}),
        ('fabtrack_stats', {'theme': 'clair'}),
        ('fabtrack_dependances', {'theme': 'clair'}),
        ('activites', {'theme': 'clair'}),
        ('imprimantes', {'theme': 'clair'}),
    ]),
    ('petite-sombre', 'grid_4x2', [
        ('fabtrack_missions', {'filtre_dependances': 'toutes', 'rotation': False, 'defilement': False, 'theme': 'sombre'}),
        ('compteurs', {'theme': 'sombre'}),
        ('horloge', {'theme': 'sombre'}),
        ('meteo', {'theme': 'sombre', 'ville': 'Nancy, FR'}),
        ('fabtrack_stats', {'theme': 'sombre'}),
        ('fabtrack_dependances', {'theme': 'sombre'}),
        ('activites', {'theme': 'sombre'}),
        ('imprimantes', {'theme': 'sombre'}),
    ]),
]


def seed_slides(port):
    import models
    conn = models.get_db()
    try:
        conn.execute('DELETE FROM slide_widgets')
        conn.execute('DELETE FROM slides')
        widgets = {r['code']: r['id'] for r in conn.execute('SELECT id, code FROM widgets_disponibles')}
        layouts = {r['code']: r['id'] for r in conn.execute('SELECT id, code FROM layouts')}
        for ordre, (nom, layout_code, widgets_def) in enumerate(SLIDES_DEF, start=1):
            config_layout = PETITE_LAYOUT_CONFIG if nom.startswith('petite-') else '{}'
            conn.execute(
                'INSERT INTO slides (nom, layout_id, ordre, temps_affichage, actif, layout_config_json, ecran) '
                'VALUES (?, ?, ?, 600, 1, ?, 1)',
                (nom, layouts[layout_code], ordre, config_layout),
            )
            slide_id = conn.execute('SELECT last_insert_rowid() AS id').fetchone()['id']
            for position, (code, config) in enumerate(widgets_def):
                config = dict(config)
                if code == 'webpage' and config.get('page_url') is None:
                    config['page_url'] = f'http://127.0.0.1:{port}/api/fabsuite/health'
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
    parser.add_argument('--port', type=int, default=5591)
    parser.add_argument('--only', default='')
    parser.add_argument('--skin', default='', choices=('', 'pundus', 'classique'))
    args = parser.parse_args()

    out_dir = Path(args.out_dir).resolve()
    app_root = Path(args.app_root).resolve()
    app_dir = app_root / 'FabBoard'
    sys.path.insert(0, str(app_dir))
    os.chdir(app_dir)
    tmpdir = tempfile.mkdtemp(prefix='fabboard-capture-')
    import models
    models.DB_PATH = str(Path(tmpdir) / 'fabboard.db')
    models.init_db()
    models.migrate_db()
    seed_slides(args.port)

    import app as app_module
    server = make_server('127.0.0.1', args.port, app_module.app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.3)

    client = app_module.app.test_client()
    slides = client.get('/api/display/slides?ecran=1').get_json()['data']
    by_name = {s['nom']: s for s in slides}
    print('slides:', list(by_name))

    out_dir.mkdir(parents=True, exist_ok=True)
    selected = [s[0] for s in SLIDES_DEF]
    if args.only:
        selected = [n for n in selected if n in args.only.split(',')]

    def fixture_for(url):
        path = url.split('127.0.0.1')[1]
        path = '/' + path.split('/', 1)[1] if '/' in path else path
        path = path.split('?')[0]
        if path == '/api/dashboard/data':
            return DASHBOARD
        if path == '/api/fabtrack/consommations':
            return {'success': True, 'data': ACTIVITES, 'periode_label': 'Année scolaire 2026-2027'}
        if path == '/api/fabtrack/summary':
            return {'success': True, 'summary': STATS, 'periode_label': 'Année scolaire 2026-2027'}
        if path == '/api/meteo':
            return METEO
        if path == '/api/pretgo/menus':
            return MENUS
        return None

    rapport = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for name in selected:
            # Thème global complet : clair pour les slides *-clair, sombre pour
            # les slides *-sombre (le skin Pundus suit data-fb-theme).
            models.update_theme(mode='dark' if name.endswith('-sombre') else 'light',
                                style=args.skin or None)
            slide_payload = {'success': True, 'data': [by_name[name]], 'planning_actif': False, 'repli_utilise': False}
            context = browser.new_context(viewport={'width': 1920, 'height': 1080}, device_scale_factor=1)
            erreurs = []

            def handler(route, request, slide_payload=slide_payload):
                url = request.url
                path = url.split('?', 1)[0]
                if '/api/display/slides' in path:
                    route.fulfill(status=200, content_type='application/json', body=json.dumps(slide_payload))
                    return
                if '/api/' in path:
                    data = fixture_for(url)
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
            # Mesures de débordement dans la carte et dans la zone de compteurs.
            mesures = page.evaluate("""() => {
                const cartes = [...document.querySelectorAll('.dashboard-widget')].map(c => {
                    const w = c.querySelector(':scope > .widget');
                    if (!w) return null;
                    const r = c.getBoundingClientRect();
                    const wr = w.getBoundingClientRect();
                    return {
                        code: w.dataset.widgetCode || w.className,
                        taille: c.dataset.taille || '',
                        overflowX: Math.max(0, w.scrollWidth - w.clientWidth),
                        overflowY: Math.max(0, w.scrollHeight - w.clientHeight),
                        horsCarte: Math.max(0, Math.round(wr.right - r.right), Math.round(wr.bottom - r.bottom)),
                    };
                }).filter(Boolean);
                const zones = [...document.querySelectorAll('.missions-compteurs-zone, .missions-resume')].map(z => ({
                    cls: z.className,
                    overflowX: Math.max(0, z.scrollWidth - z.clientWidth),
                    largeur: Math.round(z.getBoundingClientRect().width),
                    droite: Math.round(z.getBoundingClientRect().right),
                    parentDroite: Math.round((z.closest('.widget') || z.parentElement).getBoundingClientRect().right),
                }));
                return { skin: document.body.dataset.fbSkin || '', theme: document.body.dataset.fbTheme || '', cartes, zones };
            }""")
            chemin = out_dir / f'{args.label}-{name}.png'
            page.screenshot(path=str(chemin))
            rapport[name] = {'mesures': mesures, 'erreurs': erreurs}
            print(f'capture {chemin.name} : {len(mesures["cartes"])} cartes, erreurs={len(erreurs)}')
            for c in mesures['cartes']:
                if c['overflowX'] > 2 or c['overflowY'] > 2 or c['horsCarte'] > 2:
                    print('  DEPASSEMENT', c)
            for z in mesures['zones']:
                if z['overflowX'] > 2 or z['droite'] > z['parentDroite'] + 2:
                    print('  ZONE DEPASSEMENT', z)
            context.close()
        browser.close()
    server.shutdown()
    shutil.rmtree(tmpdir, ignore_errors=True)
    (out_dir / f'{args.label}-mesures.json').write_text(json.dumps(rapport, indent=2, ensure_ascii=False), encoding='utf-8')
    print('OK', len(rapport), 'captures')


if __name__ == '__main__':
    main()
