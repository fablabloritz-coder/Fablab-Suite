"""Enregistrement des blueprints Fabtrack + configuration FabSuite."""

from datetime import datetime, timedelta
from models import get_db
from fabsuite_core.manifest import create_fabsuite_blueprint
from fabsuite_core.profile import create_profile_blueprint
from fabsuite_core.access_policy import create_access_blueprint
from fabsuite_core.sso_mode import init_sso_mode
from fabsuite_core import widgets
import logging

logger = logging.getLogger(__name__)

    # Source unique de la version : manifeste FabSuite, bannière et pied de page.
APP_VERSION = "2.33.0"


def register_blueprints(app):
    """Enregistre tous les blueprints sur l'app Flask."""
    from routes.pages import bp as pages_bp
    from routes.api_reference import bp as ref_bp
    from routes.api_consommations import bp as conso_bp
    from routes.api_admin import bp as admin_bp
    from routes.api_stock import bp as stock_bp
    from routes.api_missions import bp as missions_bp
    from routes.correspondance_annuaire import bp as correspondance_bp

    app.register_blueprint(pages_bp)
    app.register_blueprint(ref_bp)
    app.register_blueprint(conso_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(stock_bp)
    app.register_blueprint(missions_bp)
    app.register_blueprint(correspondance_bp)

    # Filtres et helpers Jinja pour le module stock
    app.jinja_env.filters['fmt_qte'] = _fmt_qte
    from stock_logic import (STATUS_META, classify_stock_status,
                             estimated_boards, estimated_spools,
                             is_stock_alert, unit_label)
    app.jinja_env.globals.update(
        stock_status=classify_stock_status,
        stock_alert=is_stock_alert,
        stock_status_meta=STATUS_META,
        unit_label=unit_label,
        estimated_boards=estimated_boards,
        estimated_spools=estimated_spools,
    )

    # ── FabSuite blueprint via fabsuite_core ──
    fabsuite_bp = create_fabsuite_blueprint(
        app_id='fabtrack',
        name='Fabtrack',
        version=APP_VERSION,
        description='Suivi des consommations machines et matériaux du FabLab',
        capabilities=['stats', 'machines', 'consumptions', 'stock', 'tasks'],
        widgets=[
            {
                'id': 'monthly-consumptions',
                'label': 'Consommations du mois',
                'description': 'Nombre total de consommations enregistrées ce mois-ci',
                'type': 'counter',
                'refresh_interval': 300,
                'fn': _widget_monthly_consumptions,
            },
            {
                'id': 'machine-status',
                'label': 'État des machines',
                'description': 'Disponibilité des machines du FabLab',
                'type': 'status',
                'refresh_interval': 60,
                'fn': _widget_machine_status,
            },
            {
                'id': 'top-machines',
                'label': 'Top machines du mois',
                'description': 'Machines les plus utilisées ce mois-ci',
                'type': 'chart',
                'refresh_interval': 600,
                'fn': _widget_top_machines,
            },
            {
                'id': 'recent-activity',
                'label': 'Activité récente',
                'description': 'Dernières consommations enregistrées',
                'type': 'list',
                'refresh_interval': 120,
                'fn': _widget_recent_activity,
            },
            {
                'id': 'stock-low',
                'label': 'Stock faible',
                'description': 'Articles sous le seuil de réapprovisionnement',
                'type': 'list',
                'refresh_interval': 300,
                'fn': _widget_stock_low,
            },
            {
                'id': 'stock-summary',
                'label': 'Résumé stock',
                'description': 'Nombre de références en stock',
                'type': 'counter',
                'refresh_interval': 300,
                'fn': _widget_stock_summary,
            },
            {
                'id': 'pending-tasks',
                'label': 'Missions en cours',
                'description': 'Nombre de missions non terminées',
                'type': 'counter',
                'refresh_interval': 120,
                'fn': _widget_pending_tasks,
            },
            {
                'id': 'missions-board',
                'label': 'Tableau missions',
                'description': 'Aperçu des missions actives par statut',
                'type': 'table',
                'refresh_interval': 120,
                'fn': _widget_missions_board,
            },
        ],
        notifications_fn=_get_notifications,
        health_fn=_health_check,
        icon='bi-printer',
        color='#0E7C5A',
    )
    app.register_blueprint(fabsuite_bp)

    # Sélecteur de profil commun (pièce 3 du plan SSO) : gabarit, CSS, JS et
    # changement de profil. Inerte tant que le gabarit n'est pas inclus.
    app.register_blueprint(create_profile_blueprint())

    # Politique d'accès commune : page de réglages /acces-admin, API et
    # confirmation ponctuelle du mot de passe admin.
    app.register_blueprint(create_access_blueprint())

    # Mode SSO / local / secours : en mode SSO, la page de connexion locale est
    # redirigée vers /oidc/login. Enregistré avant `init_admin_auth()` pour
    # passer avant le contrôle CSRF sur un POST /admin/login.
    init_sso_mode(app)

    # Version exposée aux templates (pied de page).
    app.jinja_env.globals['app_version'] = APP_VERSION

    # Utilisateur actif : la personne connectée (compte Keycloak ou compte
    # local) est exposée aux gabarits. Un compte relié à une fiche de
    # l'Annuaire impose son préparateur ; sinon l'interface affiche le bandeau
    # et garde le choix manuel provisoire.
    @app.context_processor
    def _injecter_utilisateur_actif():
        try:
            import utilisateur_actif
            contexte = utilisateur_actif.contexte_utilisateur_actif()
        except Exception:
            logger.exception("Contexte utilisateur actif indisponible")
            contexte = {}
        if isinstance(contexte, dict):
            try:
                import annuaire_personnes
                contexte["personnes"] = annuaire_personnes.presentations_choix(
                    annuaire_personnes.choix_personnes()
                )
                contexte["annuaire_indisponible"] = not (
                    annuaire_personnes.annuaire_disponible()
                )
                # Liste du contrôle « + ajouter un préparateur » : tout
                # l'Annuaire actif hors comptes génériques (élèves,
                # enseignants, personnels, préparateurs). Injectée seulement
                # sur la saisie et les missions pour ne pas alourdir les
                # autres pages.
                from flask import has_request_context, request
                if (has_request_context()
                        and request.endpoint in (
                            "pages.index", "missions.missions_index"
                        )):
                    contexte["personnes_supplementaires"] = (
                        annuaire_personnes.presentations_choix(
                            annuaire_personnes.choix_personnes_supplementaires()
                        )
                    )
                if (has_request_context()
                        and request.endpoint in (
                            "pages.index", "pages.historique", "pages.statistiques"
                        )):
                    contexte.update(annuaire_personnes.contexte_referents())
            except Exception:
                logger.exception("Liste des personnes de l'Annuaire indisponible")
                contexte["personnes"] = []
                contexte["personnes_supplementaires"] = []
                contexte["annuaire_indisponible"] = True
                contexte.setdefault("personnes_referents", [])
                contexte.setdefault("regle_referents", {
                    "choix_multiple": True, "texte_libre": False,
                })
            try:
                import poste_personne
                comptoir = poste_personne.contexte_comptoir()
                if comptoir:
                    contexte["comptoir"] = comptoir
            except Exception:
                logger.exception("Contexte du poste de comptoir indisponible")
        return {"active_user_context": contexte}


# ── Widget callbacks ──

def _widget_monthly_consumptions():
    db = get_db()
    try:
        now = datetime.now()
        debut_mois = now.strftime('%Y-%m-01 00:00:00')
        row = db.execute(
            "SELECT COUNT(*) as total FROM consommations WHERE date_saisie >= ?",
            (debut_mois,)
        ).fetchone()
        return widgets.counter(row['total'] if row else 0, "Consommations ce mois", "interventions")
    finally:
        db.close()


def _widget_machine_status():
    db = get_db()
    try:
        machines = db.execute(
            "SELECT nom, statut FROM machines WHERE actif = 1 ORDER BY nom"
        ).fetchall()
        status_map = {
            'disponible': 'ok',
            'en_reparation': 'warning',
            'hors_service': 'error'
        }
        return widgets.status_list([
            {"label": m['nom'], "status": status_map.get(m['statut'], 'ok')}
            for m in machines
        ])
    finally:
        db.close()


def _widget_top_machines():
    db = get_db()
    try:
        now = datetime.now()
        debut_mois = now.strftime('%Y-%m-01 00:00:00')
        rows = db.execute("""
            SELECT nom_machine, COUNT(*) as total
            FROM consommations
            WHERE date_saisie >= ?
            GROUP BY nom_machine
            ORDER BY total DESC
            LIMIT 5
        """, (debut_mois,)).fetchall()
        return widgets.chart(
            "bar",
            [r['nom_machine'] for r in rows],
            [r['total'] for r in rows]
        )
    finally:
        db.close()


def _widget_recent_activity():
    db = get_db()
    try:
        rows = db.execute("""
            SELECT nom_type_activite, nom_machine, nom_preparateur, date_saisie
            FROM consommations
            ORDER BY date_saisie DESC
            LIMIT 10
        """).fetchall()
        return widgets.item_list([
            {
                "label": f"{r['nom_type_activite']} — {r['nom_machine']}",
                "value": r['nom_preparateur'],
                "status": "ok"
            }
            for r in rows
        ])
    finally:
        db.close()


def _widget_stock_low():
    """Articles en alerte de stock (seuil atteint, vide ou déficit)."""
    from stock_logic import STATUS_META, classify_stock_status, unit_label
    db = get_db()
    try:
        rows = db.execute('''
            SELECT a.id, a.nom, a.quantite_actuelle, a.quantite_minimum, a.unite
            FROM stock_articles a
            WHERE a.actif = 1
        ''').fetchall()
        alertes = []
        for r in rows:
            statut = classify_stock_status(
                r['quantite_actuelle'], r['quantite_minimum'])
            if statut == 'ok':
                continue
            meta = STATUS_META[statut]
            mini = (f"{_fmt_qte(r['quantite_minimum'])} "
                    if r['quantite_minimum'] is not None else '— ')
            alertes.append((
                0 if statut == 'deficit' else (1 if statut == 'vide' else 2),
                r['id'],
                {
                    'label': f"{r['nom']} — {meta['symbol']} {meta['label']}",
                    'value': (f"{_fmt_qte(r['quantite_actuelle'])} / "
                              f"{mini}{unit_label(r['unite'])}"),
                    'status': meta['widget'],
                },
            ))
        alertes.sort(key=lambda item: (item[0], item[1]))
        return widgets.item_list([item[2] for item in alertes[:10]])
    finally:
        db.close()


def _widget_stock_summary():
    """Nombre de références actives en stock."""
    db = get_db()
    try:
        row = db.execute(
            'SELECT COUNT(*) AS cnt FROM stock_articles WHERE actif = 1'
        ).fetchone()
        return widgets.counter(row['cnt'] if row else 0, "Références en stock", "articles")
    finally:
        db.close()


def _widget_pending_tasks():
    """Nombre de missions non terminées."""
    db = get_db()
    try:
        row = db.execute(
            "SELECT COUNT(*) AS cnt FROM missions WHERE statut != 'termine'"
        ).fetchone()
        return widgets.counter(row['cnt'] if row else 0, "Missions en cours", "missions")
    finally:
        db.close()


def _widget_missions_board():
    """Aperçu des missions actives par statut."""
    db = get_db()
    try:
        rows = db.execute("""
            SELECT titre, statut, priorite, date_echeance
            FROM missions
            WHERE statut != 'termine'
            ORDER BY priorite DESC, date_echeance ASC
            LIMIT 10
        """).fetchall()
        statut_labels = {'a_faire': 'À faire', 'en_cours': 'En cours', 'termine': 'Terminé'}
        prio_labels = {0: 'Normale', 1: 'Haute', 2: 'Urgente'}
        return widgets.table(
            headers=['Mission', 'Statut', 'Priorité', 'Échéance'],
            rows=[
                [
                    r['titre'],
                    statut_labels.get(r['statut'], r['statut']),
                    prio_labels.get(r['priorite'], str(r['priorite'])),
                    r['date_echeance'] or '—',
                ]
                for r in rows
            ]
        )
    finally:
        db.close()


def _fmt_qte(val):
    """Formate une quantité (entier si pas de décimale)."""
    if val is None:
        return '0'
    if val == int(val):
        return str(int(val))
    return f"{val:.2f}".rstrip('0').rstrip('.')


# ── Notifications ──

def _get_notifications():
    db = get_db()
    try:
        machines = db.execute(
            "SELECT id, nom, statut, notes, raison_reparation, date_reparation "
            "FROM machines WHERE actif = 1 AND statut != 'disponible'"
        ).fetchall()
        notifs = []
        for m in machines:
            ntype = "error" if m['statut'] == 'hors_service' else "warning"
            title = f"{'Hors service' if m['statut'] == 'hors_service' else 'En réparation'} : {m['nom']}"
            message = m['raison_reparation'] or m['notes'] or ""
            notifs.append(widgets.notification(
                id=f"machine-{m['id']}-{m['statut']}",
                type=ntype,
                title=title,
                message=message,
                link="/etat-machines",
                created_at=m['date_reparation'] or datetime.now().isoformat(),
            ))

        # Articles de stock en alerte (seuil atteint, vide ou déficit)
        try:
            from stock_logic import STATUS_META, classify_stock_status, unit_label
            stock_rows = db.execute('''
                SELECT id, nom, quantite_actuelle, quantite_minimum, unite
                FROM stock_articles
                WHERE actif = 1
            ''').fetchall()
            stock_alertes = []
            for a in stock_rows:
                statut = classify_stock_status(
                    a['quantite_actuelle'], a['quantite_minimum'])
                if statut == 'ok':
                    continue
                stock_alertes.append((
                    0 if statut == 'deficit' else (
                        1 if statut == 'vide' else 2),
                    a['id'], statut, a))
            stock_alertes.sort(key=lambda item: (item[0], item[1]))
            for _, _, statut, a in stock_alertes[:10]:
                meta = STATUS_META[statut]
                unit = unit_label(a['unite'])
                qte = _fmt_qte(a['quantite_actuelle'])
                if a['quantite_minimum'] is not None:
                    mini = f"{_fmt_qte(a['quantite_minimum'])} {unit}"
                else:
                    mini = 'aucun seuil'
                titres = {
                    'deficit': 'Stock en déficit',
                    'vide': 'Stock vide',
                    'faible': 'Stock faible',
                }
                notifs.append(widgets.notification(
                    id=f"stock-low-{a['id']}",
                    type=meta['widget'],
                    title=f"{titres.get(statut, 'Stock faible')} — {a['nom']}",
                    message=f"Stock : {qte} {unit} (min : {mini})",
                    link="/stock/articles",
                    created_at=datetime.now().isoformat(),
                ))
        except Exception as e:
            logger.warning(f"Stock notifications check failed: {e}")

        # Saisies au-dessus du seuil de leur categorie (7 derniers jours)
        try:
            from models import (get_seuils_alerte_historique,
                                seuil_depuis_historique)
            from surface_checks import (COLONNES_QUANTITE,
                                        SEUIL_SURFACE_UNITAIRE_M2,
                                        depasse_seuil, normaliser_unite,
                                        valeur_saisie)

            depuis = (datetime.now() - timedelta(days=7)).strftime('%Y-%m-%d')
            historique = get_seuils_alerte_historique(db)
            lignes = db.execute(
                '''SELECT c.id, c.date_saisie, c.type_activite_id,
                          c.poids_grammes, c.surface_m2, c.nb_feuilles,
                          c.projet_nom,
                          COALESCE(t.nom, c.nom_type_activite, '') AS type_nom,
                          COALESCE(t.unite_defaut, '') AS unite_defaut
                   FROM consommations c
                   LEFT JOIN types_activite t ON t.id = c.type_activite_id
                   WHERE c.date_saisie >= ?
                   ORDER BY c.date_saisie DESC
                   LIMIT 500''',
                (depuis,),
            ).fetchall()

            depasses = []
            for ligne in lignes:
                unite = normaliser_unite(ligne['unite_defaut'])
                if unite not in COLONNES_QUANTITE:
                    continue
                seuil = seuil_depuis_historique(
                    historique.get(ligne['type_activite_id']), ligne['date_saisie'])
                if seuil is None and unite == 'm²':
                    seuil = SEUIL_SURFACE_UNITAIRE_M2
                valeur = valeur_saisie(
                    unite, ligne['poids_grammes'], ligne['surface_m2'],
                    ligne['nb_feuilles'])
                if depasse_seuil(valeur, seuil):
                    depasses.append((valeur / float(seuil), ligne, valeur, seuil, unite))
            depasses.sort(key=lambda d: d[0], reverse=True)

            for _, ligne, valeur, seuil, unite in depasses[:3]:
                projet = f" · {ligne['projet_nom']}" if ligne['projet_nom'] else ''
                notifs.append(widgets.notification(
                    id=f"seuil-depasse-{ligne['id']}",
                    type="warning",
                    title=f"Dépassement de seuil — {ligne['type_nom']}",
                    message=f"{valeur:g} {unite} (seuil {seuil:g} {unite}){projet}",
                    link="/statistiques",
                    created_at=ligne['date_saisie'],
                ))
        except Exception as e:
            logger.warning(f"Seuils notifications check failed: {e}")

        # Missions en retard
        try:
            today = datetime.now().strftime('%Y-%m-%d')
            # Résumé global des missions ouvertes
            row_open = db.execute('''
                SELECT COUNT(*) AS cnt
                FROM missions
                WHERE statut != 'termine'
            ''').fetchone()
            open_count = int(row_open['cnt']) if row_open else 0
            if open_count > 0:
                notifs.append(widgets.notification(
                    id="missions-open-count",
                    type="info",
                    title=f"Missions ouvertes : {open_count}",
                    message="Des missions sont encore à traiter dans le tableau Fabtrack",
                    link="/missions/",
                    created_at=datetime.now().isoformat(),
                ))

            # Missions à échéance aujourd'hui
            missions_today = db.execute('''
                SELECT id, titre, priorite
                FROM missions
                WHERE statut != 'termine'
                  AND date_echeance = ?
                ORDER BY priorite DESC, id ASC
                LIMIT 10
            ''', (today,)).fetchall()
            prio_labels = {0: 'Normale', 1: 'Haute', 2: 'Urgente'}
            for m in missions_today:
                notifs.append(widgets.notification(
                    id=f"mission-due-today-{m['id']}",
                    type="warning" if m['priorite'] >= 1 else "info",
                    title=f"Échéance aujourd'hui — {m['titre']}",
                    message=f"Priorité : {prio_labels.get(m['priorite'], '?')}",
                    link="/missions/",
                    created_at=datetime.now().isoformat(),
                ))

            missions_retard = db.execute('''
                SELECT id, titre, date_echeance, priorite
                FROM missions
                WHERE statut != 'termine'
                  AND date_echeance IS NOT NULL
                  AND date_echeance < ?
                ORDER BY date_echeance ASC
                LIMIT 10
            ''', (today,)).fetchall()
            for m in missions_retard:
                ntype = "error" if m['priorite'] >= 2 else "warning"
                notifs.append(widgets.notification(
                    id=f"mission-overdue-{m['id']}",
                    type=ntype,
                    title=f"Mission en retard — {m['titre']}",
                    message=f"Échéance dépassée : {m['date_echeance']} (priorité : {prio_labels.get(m['priorite'], '?')})",
                    link="/missions/",
                    created_at=m['date_echeance'],
                ))
        except Exception as e:
            logger.warning(f"Missions notifications check failed: {e}")

        return notifs
    finally:
        db.close()


# ── Health check ──

def _health_check():
    try:
        db = get_db()
        db.execute("SELECT 1")
        db.close()
        return {"status": "ok"}
    except Exception:
        return {"status": "error"}
