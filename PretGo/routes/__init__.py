"""
PretGo v1.10.2 — Enregistrement des blueprints.
"""

from database import get_setting
from utils import get_app_db, calcul_depassement_heures, TYPE_LONGUE_DUREE
from fabsuite_core.widgets import counter, item_list, chart, notification

# Source unique de la version : manifeste FabSuite et templates.
APP_VERSION = "1.33.3"


# ── Callbacks FabSuite widgets ──

def _widget_active_loans():
    """Widget counter : nombre de prêts en cours."""
    conn = get_app_db()
    # Les prêts longue durée sont consultés dans leur onglet : hors de ce compteur.
    row = conn.execute(
        "SELECT COUNT(*) as total FROM prets WHERE retour_confirme = 0 "
        "AND IFNULL(type_duree, '') != ?",
        (TYPE_LONGUE_DUREE,)
    ).fetchone()
    return counter(
        value=row['total'] if row else 0,
        label="Prêts en cours",
        unit="prêts"
    )


def _widget_overdue_loans():
    """Widget list : prêts en retard avec nom de l'emprunteur."""
    conn = get_app_db()
    prets = conn.execute('''
        SELECT p.id, p.date_emprunt, p.duree_pret_heures, p.duree_pret_jours,
               p.date_retour_prevue, p.descriptif_objets,
               pe.nom, pe.prenom
        FROM prets p
        JOIN personnes pe ON p.personne_id = pe.id
        WHERE p.retour_confirme = 0
    ''').fetchall()

    duree_defaut = float(get_setting('duree_alerte_defaut', '7'))
    unite_defaut = get_setting('duree_alerte_unite', 'jours')
    heure_fin = get_setting('heure_fin_journee', '17:45')

    items = []
    for p in prets:
        est_depasse, heures = calcul_depassement_heures(
            p['date_emprunt'], p['duree_pret_heures'], p['duree_pret_jours'],
            _duree_defaut=duree_defaut, _unite_defaut=unite_defaut,
            date_retour_prevue=p['date_retour_prevue'], _heure_fin=heure_fin
        )
        if est_depasse:
            jours = int(heures // 24)
            label = p['descriptif_objets'] or "Matériel"
            if len(label) > 50:
                label = label[:50] + "..."
            items.append({
                "label": f"{p['prenom']} {p['nom']} — {label}",
                "value": f"Retard : {jours}j" if jours >= 1 else f"Retard : {int(heures)}h",
                "status": "warning"
            })
    return item_list(items)


def _widget_equipment_status():
    """Widget chart : répartition des équipements par état."""
    conn = get_app_db()
    rows = conn.execute('''
        SELECT etat, COUNT(*) as total
        FROM inventaire WHERE actif = 1
        GROUP BY etat ORDER BY total DESC
    ''').fetchall()

    label_map = {
        'disponible': 'Disponible',
        'prete': 'Prêté',
        'en_panne': 'En panne',
        'reforme': 'Réformé',
        'en_reparation': 'En réparation',
        'hors_service': 'Hors service'
    }
    return chart(
        chart_type="pie",
        labels=[label_map.get(r['etat'], r['etat']) for r in rows],
        values=[r['total'] for r in rows]
    )


def _get_notifications():
    """Notifications : prêts en retard + alertes email en erreur."""
    conn = get_app_db()
    prets = conn.execute('''
        SELECT p.id, p.date_emprunt, p.duree_pret_heures, p.duree_pret_jours,
               p.date_retour_prevue, p.descriptif_objets,
               pe.nom, pe.prenom
        FROM prets p
        JOIN personnes pe ON p.personne_id = pe.id
        WHERE p.retour_confirme = 0
    ''').fetchall()

    duree_defaut = float(get_setting('duree_alerte_defaut', '7'))
    unite_defaut = get_setting('duree_alerte_unite', 'jours')
    heure_fin = get_setting('heure_fin_journee', '17:45')

    notifs = []
    for p in prets:
        est_depasse, heures = calcul_depassement_heures(
            p['date_emprunt'], p['duree_pret_heures'], p['duree_pret_jours'],
            _duree_defaut=duree_defaut, _unite_defaut=unite_defaut,
            date_retour_prevue=p['date_retour_prevue'], _heure_fin=heure_fin
        )
        if est_depasse:
            jours = int(heures // 24)
            notifs.append(notification(
                id=f"overdue-loan-{p['id']}",
                type="warning",
                title=f"Pret en retard : {p['prenom']} {p['nom']}",
                message=f"{p['descriptif_objets'] or 'Materiel'} — retard de {jours}j {int(heures % 24)}h",
                created_at=p['date_emprunt'],
                link=f"/pret/{p['id']}"
            ))
    
    # Ajouter alertes email en erreur
    email_active = get_setting('rappel_email_active', '0') == '1'
    if email_active:
        failed_emails = conn.execute('''
            SELECT DISTINCT pret_id, email, COUNT(*) as count
            FROM rappels_email_log
            WHERE status = 'failed'
            GROUP BY pret_id
            ORDER BY MAX(sent_at) DESC
            LIMIT 5
        ''').fetchall()
        
        for email_log in failed_emails:
            notifs.append(notification(
                id=f"email-failed-{email_log['pret_id']}",
                type="error",
                title=f"Erreur d'envoi email vers {email_log['email']}",
                message=f"{email_log['count']} tentative(s) échouée(s) pour prêt #{email_log['pret_id']}",
                created_at=None,
                link=f"/admin/historique-rappels"
            ))
    
    return notifs


def _check_health():
    """Health check : vérifie l'accès à la base de données."""
    conn = get_app_db()
    conn.execute("SELECT 1")
    return True


def register_blueprints(app):
    """Importe et enregistre tous les blueprints auprès de l'application Flask."""
    from routes.core import bp as core_bp
    from routes.password_reset import bp as password_reset_bp
    from routes.tournee import bp as tournee_bp
    from routes.api_pronote import bp as api_pronote_bp, warn_if_token_missing
    from routes.prets import bp as prets_bp
    from routes.reservations import bp as reservations_bp
    from routes.personnes import bp as personnes_bp
    from routes.annuaire import bp as annuaire_bp
    from routes.inventaire import bp as inventaire_bp
    from routes.admin import bp as admin_bp
    from routes.liste_rouge import bp as liste_rouge_bp
    from routes.api import bp as api_bp
    from routes.export import bp as export_bp
    from fabsuite_core.manifest import create_fabsuite_blueprint
    from fabsuite_core.profile import create_profile_blueprint
    from fabsuite_core.sso_mode import init_sso_mode

    app.register_blueprint(core_bp)
    app.register_blueprint(password_reset_bp)
    app.register_blueprint(tournee_bp)
    app.register_blueprint(api_pronote_bp)
    app.register_blueprint(prets_bp)
    app.register_blueprint(reservations_bp)
    app.register_blueprint(personnes_bp)
    app.register_blueprint(annuaire_bp)
    app.register_blueprint(inventaire_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(liste_rouge_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(export_bp)

    # Blueprint FabLab Suite (fabsuite_core)
    fabsuite_bp = create_fabsuite_blueprint(
        app_id="pretgo",
        name="PretGo",
        version=APP_VERSION,
        description="Gestion des prêts de matériel pour établissements",
        capabilities=["loans", "inventory", "notifications"],
        icon="bi-box-arrow-right",
        color="#0d6efd",
        widgets=[
            {"id": "active-loans", "label": "Prêts en cours",
             "description": "Nombre de prêts actuellement actifs",
             "type": "counter", "refresh_interval": 120,
             "fn": _widget_active_loans},
            {"id": "overdue-loans", "label": "Prêts en retard",
             "description": "Liste des prêts dépassant la date de retour prévue",
             "type": "list", "refresh_interval": 120,
             "fn": _widget_overdue_loans},
            {"id": "equipment-status", "label": "État du parc",
             "description": "Répartition des équipements par état",
             "type": "chart", "refresh_interval": 300,
             "fn": _widget_equipment_status},
        ],
        notifications_fn=_get_notifications,
        notification_types=["warning"],
        health_fn=_check_health,
    )
    app.register_blueprint(fabsuite_bp)

    # Sélecteur de profil commun (pièce 3 du plan SSO) : gabarit, CSS, JS et
    # changement de profil. Inerte tant que le gabarit n'est pas inclus.
    app.register_blueprint(create_profile_blueprint())

    # Mode SSO / local / secours : en mode SSO, la page de connexion locale est
    # redirigée vers /oidc/login. Enregistré avant `init_admin_auth()` pour
    # passer avant le contrôle CSRF sur un POST /admin/login.
    init_sso_mode(app)

    # Démarrage sans jeton autorisé : l'API inter-apps sera en 503, mais PretGo
    # continue de servir et le journal explique comment le jeton est géré.
    warn_if_token_missing(app)

    # Version exposée aux templates.
    app.jinja_env.globals["app_version"] = APP_VERSION
