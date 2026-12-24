"""PretGo — Blueprint : admin"""
from flask import Blueprint, Response, flash, jsonify, redirect, render_template, request, send_file, session, url_for, current_app
from database import init_db, reset_db, get_setting, set_setting, DATA_DIR, DOCUMENTS_DIR, BACKUP_DIR
from utils import get_app_db, admin_required, calculer_annee_scolaire, liberer_materiels_pret, retard_pret, UPLOAD_FOLDER, effectuer_backup, envoyer_rappels_alertes_email, generer_preview_email, tester_connexion_smtp, valider_email, obtenir_statistiques_rappels_email, numero_tentative_pret, csv_response, lister_prets_pour_rappel_mail, envoyer_email_reference_manuel, TYPE_LONGUE_DUREE
from fabsuite_core.auth import change_current_password
from pronote_config import (
    PRONOTE_DISABLED_MESSAGE,
    PronoteConfigError,
    build_test_config,
    describe_sources,
    pronote_enabled,
    save_config as save_pronote_config,
)
from pronote_connection_test import check_connection
from datetime import datetime, timedelta
import csv
import io
import logging
import os
import random
import re
import unicodedata
import zipfile
import urllib.request
import urllib.error
import urllib.parse

_audit = logging.getLogger('pretgo.audit')
REMINDER_MODE_CHOICES = {'overdue_only', 'overdue_and_24h', 'upcoming_24h_only'}


def _normalize_rappel_email_mode(raw_value):
    value = (raw_value or '').strip()
    return value if value in REMINDER_MODE_CHOICES else 'overdue_and_24h'

bp = Blueprint('admin', __name__)


@bp.route('/admin/reglages/test-zebra-url', methods=['POST'])
@admin_required
def admin_test_zebra_url():
    """Teste une URL Zebra HTTP et propose un endpoint API probable."""
    payload = request.get_json(silent=True) or {}
    raw_url = (payload.get('url') or '').strip()
    if not raw_url:
        return jsonify({'success': False, 'error': 'Veuillez saisir une URL Zebra.'}), 400

    normalized = raw_url if '://' in raw_url else f'http://{raw_url}'
    normalized = normalized.rstrip('/')

    parsed = urllib.parse.urlparse(normalized)
    if not parsed.scheme or not parsed.netloc:
        return jsonify({'success': False, 'error': 'URL invalide.'}), 400

    base = f'{parsed.scheme}://{parsed.netloc}'

    candidates = [normalized]
    for suffix in ('print-code.php', 'zpl', 'api/zpl', 'print', 'api/print', 'send', 'api/send', 'zpl.html'):
        candidate = f'{base}/{suffix}'
        if candidate not in candidates:
            candidates.append(candidate)

    results = []

    for url in candidates[:10]:
        status = None
        content_type = ''
        preview = ''
        api_candidate = False
        is_web_z_print = url.lower().endswith('/print-code.php')

        try:
            if is_web_z_print:
                data = urllib.parse.urlencode({'qtt': 1, 'code': 'PRETGO-TEST'}).encode('utf-8')
                req = urllib.request.Request(url, data=data, method='POST')
                req.add_header('Content-Type', 'application/x-www-form-urlencoded; charset=utf-8')
            else:
                req = urllib.request.Request(url, data=b'PRETGO_ZPL_PROBE', method='POST')
                req.add_header('Content-Type', 'text/plain; charset=utf-8')

            with urllib.request.urlopen(req, timeout=4) as resp:
                status = getattr(resp, 'status', None) or resp.getcode()
                content_type = (resp.headers.get('Content-Type', '') or '').lower()
                preview = resp.read(220).decode('utf-8', errors='replace').strip().replace('\n', ' ')

        except urllib.error.HTTPError as e:
            status = e.code
            content_type = (e.headers.get('Content-Type', '') if e.headers else '').lower()
            try:
                preview = e.read(220).decode('utf-8', errors='replace').strip().replace('\n', ' ')
            except Exception:
                preview = str(e)
        except Exception as e:
            preview = str(e)

        preview_lower = (preview or '').lower()
        html_like = 'text/html' in (content_type or '') or '<!doctype html' in preview_lower or '<html' in preview_lower

        if status is not None:
            if is_web_z_print:
                api_candidate = 200 <= status < 300
            else:
                api_candidate = (200 <= status < 300 or status in (400, 401, 403, 405, 415)) and (not html_like)

        results.append({
            'url': url,
            'status': status,
            'content_type': content_type,
            'preview': preview[:160],
            'api_candidate': api_candidate,
            'mode': 'web-z-print' if is_web_z_print else 'zpl-http'
        })

    best = next((r for r in results if r['api_candidate'] and r['mode'] == 'web-z-print'), None)
    if not best:
        best = next((r for r in results if r['api_candidate']), None)
    if best:
        mode_msg = ' (mode Web-Z-Print)' if best.get('mode') == 'web-z-print' else ''
        return jsonify({
            'success': True,
            'message': f"Endpoint détecté{mode_msg} : {best['url']}",
            'suggested_url': best['url'],
            'results': results
        })

    return jsonify({
        'success': False,
        'error': 'Aucun endpoint API Zebra probable détecté automatiquement.',
        'results': results
    }), 404

@bp.route('/admin')
@admin_required
def admin_dashboard():
    conn = get_app_db()
    stats = {
        'personnes': conn.execute('SELECT COUNT(*) FROM personnes WHERE actif = 1').fetchone()[0],
        # Les prêts longue durée ont leur propre onglet : hors de ce compteur.
        'prets_actifs': conn.execute(
            "SELECT COUNT(*) FROM prets WHERE retour_confirme = 0 AND IFNULL(type_duree, '') != ?",
            (TYPE_LONGUE_DUREE,)
        ).fetchone()[0],
        'prets_total': conn.execute('SELECT COUNT(*) FROM prets').fetchone()[0],
        'categories': conn.execute('SELECT COUNT(*) FROM categories_materiel').fetchone()[0],
        'inventaire': conn.execute('SELECT COUNT(*) FROM inventaire WHERE actif = 1').fetchone()[0],
    }
    duree_defaut = get_setting('duree_alerte_defaut', '7')
    unite_defaut = get_setting('duree_alerte_unite', 'jours')
    return render_template('admin_dashboard.html', stats=stats,
                           duree_defaut=duree_defaut, unite_defaut=unite_defaut)



@bp.route('/admin/rentree')
@admin_required
def admin_rentree():
    """Assistant de rentrée scolaire : vérifier les prêts, importer la nouvelle liste."""
    conn = get_app_db()
    annee_courante = calculer_annee_scolaire()

    # Prêts non rendus
    prets_non_rendus = conn.execute('''
        SELECT p.*, pe.nom, pe.prenom, pe.classe, pe.categorie,
               p.classe_snapshot, p.annee_scolaire
        FROM prets p
        JOIN personnes pe ON p.personne_id = pe.id
        WHERE p.retour_confirme = 0
        ORDER BY p.date_emprunt ASC
    ''').fetchall()

    # Statistiques
    stats = {
        'personnes_actives': conn.execute('SELECT COUNT(*) FROM personnes WHERE actif = 1').fetchone()[0],
        'personnes_inactives': conn.execute('SELECT COUNT(*) FROM personnes WHERE actif = 0').fetchone()[0],
        'prets_non_rendus': len(prets_non_rendus),
        'prets_total_annee': conn.execute(
            'SELECT COUNT(*) FROM prets WHERE annee_scolaire = ?', (annee_courante,)
        ).fetchone()[0],
    }

    # Années scolaires présentes dans la base
    annees = conn.execute(
        "SELECT DISTINCT annee_scolaire FROM prets WHERE annee_scolaire != '' ORDER BY annee_scolaire DESC"
    ).fetchall()
    annees_disponibles = [r['annee_scolaire'] for r in annees]

    return render_template('admin_rentree.html',
                           annee_courante=annee_courante,
                           prets_non_rendus=prets_non_rendus,
                           stats=stats,
                           annees_disponibles=annees_disponibles)



@bp.route('/admin/rentree/retour-groupe', methods=['POST'])
@admin_required
def rentree_retour_groupe():
    """Retourner en masse tous les prêts sélectionnés (assistant rentrée)."""
    pret_ids = request.form.getlist('pret_ids')
    if not pret_ids:
        flash('Aucun prêt sélectionné.', 'warning')
        return redirect(url_for('admin.admin_rentree'))

    conn = get_app_db()
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    retournes = 0
    for pid in pret_ids:
        try:
            pid_int = int(pid)
            # Marquer le prêt comme retourné
            conn.execute(
                'UPDATE prets SET retour_confirme = 1, date_retour = ? WHERE id = ? AND retour_confirme = 0',
                (now, pid_int)
            )
            liberer_materiels_pret(conn, pid_int)
            retournes += 1
        except (ValueError, TypeError):
            pass

    conn.commit()
    flash(f'{retournes} prêt(s) marqué(s) comme retourné(s).', 'success')
    return redirect(url_for('admin.admin_rentree'))



@bp.route('/admin/reglages', methods=['GET', 'POST'])
@admin_required
def admin_reglages():
    if request.method == 'POST':
        action = request.form.get('action', '')

        if action == 'duree_alerte':
            duree = request.form.get('duree_alerte_defaut', '7').strip()
            unite = request.form.get('duree_alerte_unite', 'jours')
            try:
                val = float(duree)
                if val > 0:
                    set_setting('duree_alerte_defaut', duree)
                    set_setting('duree_alerte_unite', unite)
                    label = 'heure(s)' if unite == 'heures' else 'jour(s)'
                    flash(f'Durée d\'alerte par défaut : {duree} {label}.', 'success')
                else:
                    flash('Veuillez entrer une valeur positive.', 'danger')
            except ValueError:
                flash('Veuillez entrer une valeur numérique valide.', 'danger')

        elif action == 'pronote_config':
            if not pronote_enabled():
                flash(PRONOTE_DISABLED_MESSAGE, 'info')
                return redirect(url_for('admin.admin_reglages'))
            # Le mot de passe n'est jamais reaffiche, journalise ni renvoye :
            # un champ vide conserve celui deja stocke en base.
            try:
                save_pronote_config(
                    url=request.form.get('pronote_url', ''),
                    username=request.form.get('pronote_username', ''),
                    password=request.form.get('pronote_password', ''),
                    space=request.form.get('pronote_space', 'viescolaire'),
                    account_pin=request.form.get('pronote_account_pin', ''),
                    device_name=request.form.get('pronote_device_name', ''),
                )
            except PronoteConfigError as exc:
                flash(str(exc), 'danger')
            else:
                # Une erreur Pronote en cache ne doit pas survivre a la
                # correction de la configuration.
                from menus_service import clear_cache as clear_menus_cache
                from tournee_service import clear_cache as clear_tournee_cache

                clear_tournee_cache()
                clear_menus_cache()
                flash(
                    'Connexion Pronote enregistrée dans la base PretGo. '
                    'Le mot de passe ne sera plus jamais réaffiché.',
                    'success',
                )

        elif action == 'changer_mdp':
            ancien = request.form.get('ancien_mdp', '')
            nouveau = request.form.get('nouveau_mdp', '')
            confirm = request.form.get('confirm_mdp', '')

            if nouveau != confirm:
                flash('Les deux mots de passe ne correspondent pas.', 'danger')
            else:
                ok, message = change_current_password(ancien, nouveau)
                if ok:
                    session.pop('must_change_password', None)
                    flash('Mot de passe modifié.', 'success')
                else:
                    flash(message, 'danger')

        elif action == 'impression':
            set_setting('impression_zebra_active', '1' if request.form.get('impression_zebra_active') else '0')
            set_setting('impression_zebra_methode', request.form.get('impression_zebra_methode', 'serial'))
            set_setting('impression_port', request.form.get('impression_port', 'COM3').strip())
            set_setting('impression_baud', request.form.get('impression_baud', '38400'))
            set_setting('impression_tearoff', request.form.get('impression_tearoff', '018').strip())
            set_setting('impression_zebra_url', request.form.get('impression_zebra_url', '').strip())
            set_setting('impression_zpl_template', request.form.get('impression_zpl_template', '').strip())
            set_setting('impression_etiquette_largeur', request.form.get('impression_etiquette_largeur', '51'))
            set_setting('impression_etiquette_hauteur', request.form.get('impression_etiquette_hauteur', '25'))
            set_setting('impression_colonnes', request.form.get('impression_colonnes', '4'))
            set_setting('impression_lignes', request.form.get('impression_lignes', '11'))
            set_setting('impression_police', request.form.get('impression_police', 'Arial'))
            set_setting('impression_taille_barcode', request.form.get('impression_taille_barcode', '60'))
            set_setting('impression_taille_texte', request.form.get('impression_taille_texte', '8'))
            set_setting('impression_taille_sous_texte', request.form.get('impression_taille_sous_texte', '6'))
            set_setting('impression_texte_libre', request.form.get('impression_texte_libre', '').strip())
            flash('Paramètres d\'impression enregistrés.', 'success')

        elif action == 'nom_etablissement':
            nom_etab = request.form.get('nom_etablissement', '').strip()
            set_setting('nom_etablissement', nom_etab)
            flash('Nom de l\'établissement enregistré.', 'success')

        elif action == 'mode_scanner':
            mode = request.form.get('mode_scanner', 'les_deux')
            if mode in ('webcam', 'douchette', 'les_deux'):
                set_setting('mode_scanner', mode)
                labels = {'webcam': 'Webcam uniquement', 'douchette': 'Douchette USB uniquement', 'les_deux': 'Webcam + Douchette'}
                flash(f'Mode de scan : {labels[mode]}.', 'success')
            else:
                flash('Mode de scanner invalide.', 'danger')

        elif action == 'heure_fin_journee':
            heure = request.form.get('heure_fin_journee', '17:45').strip()
            # Valider le format HH:MM
            if re.match(r'^\d{1,2}:\d{2}$', heure):
                h, m = heure.split(':')
                if 0 <= int(h) <= 23 and 0 <= int(m) <= 59:
                    set_setting('heure_fin_journee', heure)
                    flash(f'Heure de fin de journée : {heure.replace(":", "h")}.', 'success')
                else:
                    flash('Heure invalide.', 'danger')
            else:
                flash('Format d\'heure invalide (attendu HH:MM).', 'danger')

        elif action == 'reservation_policy':
            buffer_raw = request.form.get('reservation_buffer_hours', '24').strip()
            lock_raw = request.form.get('reservation_lock_window_hours', '48').strip()
            try:
                buffer_val = float(buffer_raw)
                lock_val = float(lock_raw)
                if buffer_val < 0 or lock_val < 0:
                    flash('Les valeurs de réservation doivent être positives.', 'danger')
                else:
                    set_setting('reservation_buffer_hours', str(buffer_val))
                    set_setting('reservation_lock_window_hours', str(lock_val))
                    flash('Politique de réservation hybride enregistrée.', 'success')
            except ValueError:
                flash('Valeurs invalides pour la politique de réservation.', 'danger')

        elif action == 'scanner_prefixe_suffixe':
            prefixe = request.form.get('scanner_prefixe', '').strip()
            suffixe = request.form.get('scanner_suffixe', '').strip()
            set_setting('scanner_prefixe', prefixe)
            set_setting('scanner_suffixe', suffixe)
            msg = 'Préfixe/suffixe de douchette enregistrés.'
            if prefixe:
                msg += f' Préfixe : « {prefixe} »'
            if suffixe:
                msg += f' Suffixe : « {suffixe} »'
            flash(msg, 'success')

        elif action == 'scanner_validation_douchette':
            auto_validate = '1' if request.form.get('scanner_douchette_auto_validate') == '1' else '0'
            set_setting('scanner_douchette_auto_validate', auto_validate)
            if auto_validate == '1':
                flash('Douchette: validation automatique activée (Entrée/Tabulation).', 'success')
            else:
                flash('Douchette: validation automatique désactivée.', 'success')

        elif action == 'theme_reset':
            # Réinitialiser le thème aux valeurs par défaut
            set_setting('theme_couleur_primaire', '#1a73e8')
            set_setting('theme_couleur_navbar', '#1a56db')
            set_setting('theme_nom_application', 'PretGo')
            set_setting('theme_logo', '')
            set_setting('theme_mode_sombre', '0')
            flash('Thème réinitialisé aux valeurs par défaut.', 'success')

        elif action == 'theme':
            couleur_primaire = request.form.get('theme_couleur_primaire', '#1a73e8').strip()
            couleur_navbar = request.form.get('theme_couleur_navbar', '#1a56db').strip()
            # Valider le format des couleurs (prévenir injection CSS)
            import re as _re
            _color_re = _re.compile(r'^#[0-9a-fA-F]{6}$')
            if not _color_re.match(couleur_primaire):
                couleur_primaire = '#1a73e8'
            if not _color_re.match(couleur_navbar):
                couleur_navbar = '#1a56db'
            mode_sombre = '1' if request.form.get('theme_mode_sombre') else '0'
            set_setting('theme_couleur_primaire', couleur_primaire)
            set_setting('theme_couleur_navbar', couleur_navbar)
            set_setting('theme_mode_sombre', mode_sombre)

            flash('Thème personnalisé enregistré.', 'success')

        elif action == 'backup_auto':
            set_setting('backup_auto_active', '1' if request.form.get('backup_auto_active') else '0')
            set_setting('backup_auto_frequence', request.form.get('backup_auto_frequence', 'quotidien'))
            nombre_max = request.form.get('backup_auto_nombre_max', '5').strip()
            try:
                nombre_max = str(max(1, int(nombre_max)))
            except (ValueError, TypeError):
                nombre_max = '5'
            set_setting('backup_auto_nombre_max', nombre_max)
            chemin = request.form.get('backup_auto_chemin', '').strip()
            set_setting('backup_auto_chemin', chemin)
            flash('Paramètres de sauvegarde automatique enregistrés.', 'success')

        elif action == 'backup_auto_maintenant':
            chemin = get_setting('backup_auto_chemin', '').strip() or None
            success, message, _ = effectuer_backup(chemin)
            if success:
                set_setting('backup_auto_derniere', datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
                set_setting('backup_auto_erreur', '')
                flash(f'Sauvegarde effectuée avec succès ! {message}', 'success')
            else:
                set_setting('backup_auto_erreur', f'{datetime.now().strftime("%Y-%m-%d %H:%M:%S")} — {message}')
                flash(f'Erreur lors de la sauvegarde : {message}', 'danger')

        elif action == 'email_rappels_settings':
            set_setting('rappel_email_active', '1' if request.form.get('rappel_email_active') else '0')
            set_setting('rappel_email_smtp_host', request.form.get('rappel_email_smtp_host', '').strip())
            set_setting('rappel_email_smtp_port', request.form.get('rappel_email_smtp_port', '587').strip() or '587')
            set_setting('rappel_email_smtp_user', request.form.get('rappel_email_smtp_user', '').strip())
            # Ne jamais écraser le mot de passe si le champ est vide
            smtp_password = request.form.get('rappel_email_smtp_password', '')
            if smtp_password:
                set_setting('rappel_email_smtp_password', smtp_password)
            use_tls = bool(request.form.get('rappel_email_use_tls'))
            use_ssl = bool(request.form.get('rappel_email_use_ssl'))
            if use_tls and use_ssl:
                # Protocoles incompatibles: on conserve SSL/TLS direct.
                use_tls = False
                flash('STARTTLS et SSL/TLS direct sont incompatibles. SSL/TLS direct a été conservé.', 'warning')
            set_setting('rappel_email_use_tls', '1' if use_tls else '0')
            set_setting('rappel_email_use_ssl', '1' if use_ssl else '0')
            set_setting('rappel_email_html_active', '1' if request.form.get('rappel_email_html_active') else '0')
            set_setting('rappel_email_reference_active', '1' if request.form.get('rappel_email_reference_active') else '0')
            set_setting('rappel_email_from', request.form.get('rappel_email_from', '').strip())
            set_setting('rappel_email_reply_to', request.form.get('rappel_email_reply_to', '').strip())
            set_setting('rappel_email_reference_email', request.form.get('rappel_email_reference_email', '').strip())
            set_setting('rappel_email_subject', request.form.get('rappel_email_subject', '').strip() or '[PretGo] Rappel de retour de matériel')
            set_setting('rappel_email_template', request.form.get('rappel_email_template', '').strip() or '')
            set_setting('rappel_email_template_retour_24h', request.form.get('rappel_email_template_retour_24h', '').strip() or '')
            rappel_email_mode = _normalize_rappel_email_mode(request.form.get('rappel_email_mode'))
            set_setting('rappel_email_mode', rappel_email_mode)
            set_setting('rappel_email_inclure_retour_24h', '1' if rappel_email_mode != 'overdue_only' else '0')

            # Signature image optionnelle (sécurité: formats limités + taille max)
            signature_rel = get_setting('rappel_email_signature_image', '') or ''
            signature_abs = os.path.join(DATA_DIR, signature_rel) if signature_rel else ''
            if request.form.get('rappel_email_signature_remove'):
                try:
                    if signature_abs and os.path.exists(signature_abs):
                        os.remove(signature_abs)
                except Exception:
                    pass
                set_setting('rappel_email_signature_image', '')
                flash('Signature email supprimée.', 'success')

            signature_file = request.files.get('rappel_email_signature_file')
            if signature_file and (signature_file.filename or '').strip():
                ext = os.path.splitext(signature_file.filename.lower())[1]
                allowed_ext = {'.png', '.jpg', '.jpeg', '.webp'}
                if ext not in allowed_ext:
                    flash('Signature refusée: format autorisé = png, jpg, jpeg, webp.', 'danger')
                else:
                    raw = signature_file.read()
                    max_size = 15 * 1024
                    if not raw:
                        flash('Signature refusée: fichier vide.', 'danger')
                    elif len(raw) > max_size:
                        flash('Signature refusée: taille maximale 15 Ko.', 'danger')
                    else:
                        sig_dir = os.path.join(DATA_DIR, 'email_signatures')
                        os.makedirs(sig_dir, exist_ok=True)
                        # Nettoyer les anciens fichiers de signature pour éviter les doublons
                        for old_ext in ('.png', '.jpg', '.jpeg', '.webp'):
                            old_path = os.path.join(sig_dir, f'rappel_signature{old_ext}')
                            if os.path.exists(old_path):
                                try:
                                    os.remove(old_path)
                                except Exception:
                                    pass

                        filename = f'rappel_signature{ext}'
                        save_path = os.path.join(sig_dir, filename)
                        with open(save_path, 'wb') as f:
                            f.write(raw)

                        set_setting('rappel_email_signature_image', f'email_signatures/{filename}')
                        flash('Signature email enregistrée (inline, taille légère).', 'success')

            cooldown = request.form.get('rappel_email_cooldown_heures', '24').strip()
            try:
                cooldown_val = float(cooldown)
                if cooldown_val < 0:
                    cooldown_val = 0
                set_setting('rappel_email_cooldown_heures', str(cooldown_val))
                flash('Paramètres email des rappels enregistrés.', 'success')
            except ValueError:
                flash('Cooldown invalide. Valeur numérique attendue.', 'danger')

        elif action == 'reservation_rappel_settings':
            set_setting(
                'reservation_rappel_active',
                '1' if request.form.get('reservation_rappel_active') else '0',
            )
            set_setting(
                'reservation_rappel_subject',
                request.form.get('reservation_rappel_subject', '').strip()
                or '[PretGo] Rappel de votre réservation',
            )
            set_setting(
                'reservation_rappel_template',
                request.form.get('reservation_rappel_template', '').strip() or '',
            )
            flash('Rappel de réservation enregistré.', 'success')

        elif action == 'email_rappels_send_now':
            conn = get_app_db()
            rappel_email_mode = _normalize_rappel_email_mode(get_setting('rappel_email_mode', 'overdue_and_24h', conn=conn))
            stats = envoyer_rappels_alertes_email(conn, mode=rappel_email_mode)
            conn.commit()
            if stats.get('error'):
                flash(stats['error'], 'danger')
            else:
                flash(
                    f"Rappels envoyés: {stats['envoyes']} | retards: {stats.get('total_retards', 0)} | "
                    f"retours <24h: {stats.get('total_retours_24h', 0)} | échecs: {stats['echecs']} | "
                    f"sans email: {stats['ignores_sans_email']} | cooldown: {stats['ignores_cooldown']} | "
                    f"monitoring: {'ok' if stats.get('reference_notified') else 'off/ko'}",
                    'success' if stats['echecs'] == 0 else 'warning'
                )

        elif action == 'email_reference_send_now':
            conn = get_app_db()
            rappel_email_mode = _normalize_rappel_email_mode(get_setting('rappel_email_mode', 'overdue_and_24h', conn=conn))
            result = envoyer_email_reference_manuel(conn, mode=rappel_email_mode)
            flash(result.get('message') or 'Action exécutée.', 'success' if result.get('success') else 'danger')

        elif action == 'email_scheduler_settings':
            from scheduler import email_scheduler
            set_setting('rappel_email_scheduler_enabled', '1' if request.form.get('rappel_email_scheduler_enabled') else '0')
            set_setting('rappel_email_scheduler_heure', request.form.get('rappel_email_scheduler_heure', '09').strip() or '09')
            set_setting('rappel_email_scheduler_minute', request.form.get('rappel_email_scheduler_minute', '00').strip() or '00')
            set_setting('rappel_email_scheduler_jours', request.form.get('rappel_email_scheduler_jours', 'mon,tue,wed,thu,fri').strip() or 'mon,tue,wed,thu,fri')
            scheduler_mode = _normalize_rappel_email_mode(request.form.get('rappel_email_scheduler_mode'))
            set_setting('rappel_email_scheduler_mode', scheduler_mode)
            flash('Scheduler des rappels email enregistré. Redémarrage automatique.', 'success')
            # Redémarrer le scheduler pour prendre en compte les changements
            email_scheduler.restart(current_app)

        elif action == 'email_max_tentatives_settings':
            max_tentatives = request.form.get('rappel_email_max_tentatives', '3').strip() or '3'
            try:
                int(max_tentatives)  # Vérifier que c'est un nombre valide
                set_setting('rappel_email_max_tentatives', max_tentatives)
                flash('Limite de tentatives enregistrée.', 'success')
            except ValueError:
                flash('Erreur : la limite doit être un nombre entier.', 'danger')

        return redirect(url_for('admin.admin_reglages'))

    duree_defaut = get_setting('duree_alerte_defaut', '7')
    unite_defaut = get_setting('duree_alerte_unite', 'jours')
    legacy_zpl = '^XA^CI27^FO15,20^BY2^BCN,80,N^FD{numero_inventaire}^FS^FO25,130^A0,50,28^FD{numero_inventaire}^FS^XZ'
    previous_default_zpl = '^XA^CI27^FO20,15^BY2^BCN,65,N,N,N^FD{numero_inventaire}^FS^FO20,90^A0N,26,24^FD{numero_inventaire}^FS^FO20,120^A0N,20,18^FD{type} {marque} {modele}^FS^FO20,145^A0N,16,16^FD{texte_libre}^FS^XZ'
    zpl_default = '^XA^CI27^FO20,15^BY2^BCN,{barcode_height},N,N,N^FD{numero_inventaire}^FS^FO20,{y_num}^A0N,{text_height},{text_width}^FD{numero_inventaire}^FS^FO20,{y_sub}^A0N,{sub_height},{sub_width}^FD{type} {marque} {modele}^FS^FO20,{y_free}^A0N,{free_height},{free_width}^FD{texte_libre}^FS^XZ'
    zpl_template = get_setting('impression_zpl_template', zpl_default)
    if zpl_template in (legacy_zpl, previous_default_zpl):
        zpl_template = zpl_default
    return render_template('admin_reglages.html',
                           duree_defaut=duree_defaut, unite_defaut=unite_defaut,
                           nom_etablissement=get_setting('nom_etablissement', ''),
                           imp_zebra_active=get_setting('impression_zebra_active', '0'),
                           imp_zebra_methode=get_setting('impression_zebra_methode', 'serial'),
                           imp_port=get_setting('impression_port', 'COM3'),
                           imp_baud=get_setting('impression_baud', '38400'),
                           imp_tearoff=get_setting('impression_tearoff', '018'),
                           imp_zebra_url=get_setting('impression_zebra_url', 'http://localhost:9100'),
                           imp_zpl_template=zpl_template,
                           imp_largeur=get_setting('impression_etiquette_largeur', '51'),
                           imp_hauteur=get_setting('impression_etiquette_hauteur', '25'),
                           imp_colonnes=get_setting('impression_colonnes', '4'),
                           imp_lignes=get_setting('impression_lignes', '11'),
                           imp_police=get_setting('impression_police', 'Arial'),
                           imp_taille_barcode=get_setting('impression_taille_barcode', '60'),
                           imp_taille_texte=get_setting('impression_taille_texte', '8'),
                           imp_taille_sous_texte=get_setting('impression_taille_sous_texte', '6'),
                           imp_texte_libre=get_setting('impression_texte_libre', ''),
                           mode_scanner=get_setting('mode_scanner', 'les_deux'),
                           heure_fin_journee=get_setting('heure_fin_journee', '17:45'),
                           reservation_buffer_hours=get_setting('reservation_buffer_hours', '24'),
                           reservation_lock_window_hours=get_setting('reservation_lock_window_hours', '48'),
                           scanner_prefixe=get_setting('scanner_prefixe', ''),
                           scanner_suffixe=get_setting('scanner_suffixe', ''),
                           scanner_douchette_auto_validate=get_setting('scanner_douchette_auto_validate', '1'),
                           theme_couleur_primaire=get_setting('theme_couleur_primaire', '#1a73e8'),
                           theme_couleur_navbar=get_setting('theme_couleur_navbar', '#1a56db'),
                           theme_logo=get_setting('theme_logo', ''),
                           theme_nom_application=get_setting('theme_nom_application', 'PretGo'),
                           theme_mode_sombre=get_setting('theme_mode_sombre', '0'),
                           backup_auto_active=get_setting('backup_auto_active', '0'),
                           backup_auto_frequence=get_setting('backup_auto_frequence', 'quotidien'),
                           backup_auto_nombre_max=get_setting('backup_auto_nombre_max', '5'),
                           backup_auto_chemin=get_setting('backup_auto_chemin', ''),
                           backup_auto_derniere=get_setting('backup_auto_derniere', ''),
                           backup_auto_erreur=get_setting('backup_auto_erreur', ''),
                           rappel_email_active=get_setting('rappel_email_active', '0'),
                           rappel_email_smtp_host=get_setting('rappel_email_smtp_host', ''),
                           rappel_email_smtp_port=get_setting('rappel_email_smtp_port', '587'),
                           rappel_email_smtp_user=get_setting('rappel_email_smtp_user', ''),
                           rappel_email_use_tls=get_setting('rappel_email_use_tls', '1'),
                           rappel_email_use_ssl=get_setting('rappel_email_use_ssl', '0'),
                           rappel_email_html_active=get_setting('rappel_email_html_active', '1'),
                           rappel_email_reference_active=get_setting('rappel_email_reference_active', '0'),
                           rappel_email_reference_email=get_setting('rappel_email_reference_email', ''),
                           rappel_email_from=get_setting('rappel_email_from', ''),
                           rappel_email_reply_to=get_setting('rappel_email_reply_to', ''),
                           rappel_email_subject=get_setting('rappel_email_subject', '[PretGo] Rappel de retour de matériel'),
                           rappel_email_cooldown_heures=get_setting('rappel_email_cooldown_heures', '24'),
                           rappel_email_template=get_setting('rappel_email_template', ''),
                           rappel_email_template_retour_24h=get_setting('rappel_email_template_retour_24h', ''),
                           rappel_email_signature_image=get_setting('rappel_email_signature_image', ''),
                           rappel_email_mode=_normalize_rappel_email_mode(get_setting('rappel_email_mode', 'overdue_and_24h')),
                           rappel_email_scheduler_mode=_normalize_rappel_email_mode(get_setting('rappel_email_scheduler_mode', 'overdue_and_24h')),
                           rappel_email_inclure_retour_24h=get_setting('rappel_email_inclure_retour_24h', '1'),
                           reservation_rappel_active=get_setting('reservation_rappel_active', '0'),
                           reservation_rappel_subject=get_setting('reservation_rappel_subject', '[PretGo] Rappel de votre réservation'),
                           reservation_rappel_template=get_setting('reservation_rappel_template', ''),
                           rappel_email_scheduler_enabled=get_setting('rappel_email_scheduler_enabled', '0'),
                           rappel_email_scheduler_heure=get_setting('rappel_email_scheduler_heure', '09'),
                           rappel_email_scheduler_minute=get_setting('rappel_email_scheduler_minute', '00'),
                           rappel_email_scheduler_jours=get_setting('rappel_email_scheduler_jours', 'mon,tue,wed,thu,fri'),
                           rappel_email_max_tentatives=get_setting('rappel_email_max_tentatives', '3'),
                           pronote=describe_sources() if pronote_enabled() else None)


@bp.route('/admin/reglages/pronote/test', methods=['POST'])
@admin_required
def admin_pronote_test():
    """Teste la connexion Pronote sans rien enregistrer (lecture seule)."""
    if not pronote_enabled():
        response = jsonify(
            {
                'ok': False,
                'code': 'feature_disabled',
                'message': PRONOTE_DISABLED_MESSAGE,
            }
        )
        response.status_code = 503
        response.headers['Cache-Control'] = 'no-store, private'
        response.headers['Pragma'] = 'no-cache'
        return response
    try:
        config = build_test_config(
            url=request.form.get('pronote_url', ''),
            username=request.form.get('pronote_username', ''),
            password=request.form.get('pronote_password', ''),
            space=request.form.get('pronote_space', 'viescolaire'),
            account_pin=request.form.get('pronote_account_pin', ''),
            device_name=request.form.get('pronote_device_name', ''),
        )
    except PronoteConfigError as exc:
        response = jsonify({'ok': False, 'code': exc.code, 'message': str(exc)})
        response.status_code = 400
    else:
        response = jsonify(check_connection(config))
    response.headers['Cache-Control'] = 'no-store, private'
    response.headers['Pragma'] = 'no-cache'
    return response


def _relancer_rappel_pret(conn, pret_id, rappel_mode):
    """Envoie un rappel à la demande pour un prêt, avec les garde-fous habituels.

    La sélection, le cooldown, le plafond de tentatives et le journal passent
    par la même fonction que le scheduler : aucune porte dérobée au spam.
    """
    try:
        pret_id = int(str(pret_id).strip())
    except (TypeError, ValueError):
        flash('Prêt invalide.', 'danger')
        return

    candidats = lister_prets_pour_rappel_mail(conn, pret_ids=[pret_id], mode=rappel_mode)
    if not candidats:
        flash(
            "Ce prêt n'est pas dans la fenêtre de rappel (retard ou retour < 24 h).",
            'warning',
        )
        return

    candidat = candidats[0]
    if not candidat['email_ok']:
        flash("Aucun email valide pour cette personne : rappel non envoyé.", 'warning')
        return

    stats = envoyer_rappels_alertes_email(conn, pret_ids=[pret_id], mode=rappel_mode)
    conn.commit()
    if stats.get('error'):
        flash(stats['error'], 'danger')
    elif stats.get('envoyes'):
        _audit.info(
            'RAPPEL_MANUEL pret=%s personne=%s email=%s type=%s',
            pret_id, candidat['personne_id'], candidat['email'], candidat['reminder_kind'],
        )
        flash('Rappel envoyé manuellement.', 'success')
    elif stats.get('echecs'):
        flash("Échec de l'envoi du rappel : consultez l'historique.", 'danger')
    elif stats.get('bloques'):
        flash(
            f"Plafond de tentatives atteint ({candidat['tentative_total']}) : rappel bloqué.",
            'warning',
        )
    elif stats.get('ignores_cooldown'):
        flash(
            'Rappel déjà envoyé récemment : nouvel envoi possible dans '
            f"{candidat['cooldown_restant_h']:.1f} h.",
            'warning',
        )
    else:
        flash('Rappel non envoyé.', 'warning')


@bp.route('/admin/rappel-mail', methods=['GET', 'POST'])
@admin_required
def admin_rappel_mail():
    """Page dédiée aux rappels mail (sélection destinataires + historique)."""
    conn = get_app_db()

    if request.method == 'POST':
        action = request.form.get('action', '').strip()
        send_one_pret_id = request.form.get('send_one_pret_id', '').strip()

        if send_one_pret_id:
            rappel_email_mode = _normalize_rappel_email_mode(
                get_setting('rappel_email_mode', 'overdue_and_24h', conn=conn)
            )
            _relancer_rappel_pret(conn, send_one_pret_id, rappel_email_mode)
            return redirect(url_for('admin.admin_rappel_mail'))

        if action == 'save_options':
            rappel_email_mode = _normalize_rappel_email_mode(request.form.get('rappel_email_mode'))
            set_setting('rappel_email_mode', rappel_email_mode)
            set_setting('rappel_email_inclure_retour_24h', '1' if rappel_email_mode != 'overdue_only' else '0')
            flash('Options de rappel mail enregistrées.', 'success')

        elif action in ('send_selected', 'send_all'):
            rappel_email_mode = _normalize_rappel_email_mode(get_setting('rappel_email_mode', 'overdue_and_24h', conn=conn))
            pret_ids = None
            if action == 'send_selected':
                selected_ids = []
                for raw in request.form.getlist('pret_ids'):
                    try:
                        selected_ids.append(int(raw))
                    except (TypeError, ValueError):
                        continue
                if not selected_ids:
                    flash('Aucun prêt sélectionné pour l\'envoi.', 'warning')
                    return redirect(url_for('admin.admin_rappel_mail'))
                pret_ids = selected_ids

            stats = envoyer_rappels_alertes_email(
                conn,
                pret_ids=pret_ids,
                mode=rappel_email_mode
            )
            conn.commit()
            if stats.get('error'):
                flash(stats['error'], 'danger')
            else:
                flash(
                    f"Rappels envoyés: {stats['envoyes']} | retards: {stats.get('total_retards', 0)} | "
                    f"retours <24h: {stats.get('total_retours_24h', 0)} | échecs: {stats['echecs']} | "
                    f"sans email: {stats['ignores_sans_email']} | cooldown: {stats['ignores_cooldown']} | bloqués: {stats.get('bloques', 0)} | "
                    f"monitoring: {'ok' if stats.get('reference_notified') else 'off/ko'}",
                    'success' if stats['echecs'] == 0 else 'warning'
                )

        return redirect(url_for('admin.admin_rappel_mail'))

    rappel_email_mode = _normalize_rappel_email_mode(get_setting('rappel_email_mode', 'overdue_and_24h', conn=conn))
    rappel_email_scheduler_mode = _normalize_rappel_email_mode(get_setting('rappel_email_scheduler_mode', 'overdue_and_24h', conn=conn))
    inclure_retour_24h = get_setting('rappel_email_inclure_retour_24h', '1', conn=conn) == '1'
    candidats = lister_prets_pour_rappel_mail(conn, mode=rappel_email_mode)
    stats = obtenir_statistiques_rappels_email(conn)

    try:
        log_columns = conn.execute("PRAGMA table_info(rappels_email_log)").fetchall()
        has_reminder_kind = any(col['name'] == 'reminder_kind' for col in log_columns)
    except Exception:
        has_reminder_kind = False

    if has_reminder_kind:
        logs = conn.execute('''
            SELECT r.id, r.pret_id, r.personne_id, r.email, r.sent_at, r.status,
                   r.error_message, r.depassement_heures, r.reminder_kind,
                   p.nom, p.prenom
            FROM rappels_email_log r
            LEFT JOIN personnes p ON r.personne_id = p.id
            ORDER BY r.sent_at DESC
            LIMIT 25
        ''').fetchall()
    else:
        logs = conn.execute('''
            SELECT r.id, r.pret_id, r.personne_id, r.email, r.sent_at, r.status,
                   r.error_message, r.depassement_heures,
                   'overdue' AS reminder_kind,
                   p.nom, p.prenom
            FROM rappels_email_log r
            LEFT JOIN personnes p ON r.personne_id = p.id
            ORDER BY r.sent_at DESC
            LIMIT 25
        ''').fetchall()

    return render_template(
        'admin_rappel_mail.html',
        candidats=candidats,
        logs=logs,
        stats=stats,
        rappel_email_mode=rappel_email_mode,
        rappel_email_scheduler_mode=rappel_email_scheduler_mode,
        inclure_retour_24h=inclure_retour_24h,
    )



@bp.route('/admin/reset-db', methods=['POST'])
@admin_required
def admin_reset_db():
    confirmation = request.form.get('confirmation', '')
    if confirmation == 'REINITIALISER':
        reset_db()
        _audit.info('RESET_DB depuis %s', request.remote_addr)
        session.pop('admin_logged_in', None)
        flash('Base de données réinitialisée avec succès. Toutes les données ont été supprimées.', 'success')
        return redirect(url_for('core.index'))
    else:
        flash('La confirmation est incorrecte. Tapez REINITIALISER en majuscules.', 'danger')
        return redirect(url_for('admin.admin_reglages'))


@bp.route('/admin/reset-db-partiel', methods=['POST'])
@admin_required
def admin_reset_db_partiel():
    """Réinitialisation sélective de certaines données métier."""
    selected = set(request.form.getlist('targets'))
    confirmation = request.form.get('confirmation_partielle', '').strip()

    labels = {
        'materiel': 'Matériel',
        'personnes': 'Personnes',
        'prets': 'Prêts / Historique',
        'reservations': 'Réservations',
        'cat_materiel': 'Catégories matériel',
        'cat_personnes': 'Catégories personnes',
        'lieux': 'Lieux',
        'champs_materiel': 'Champs personnalisés matériel',
        'champs_personnes': 'Champs personnalisés personnes',
    }

    selected = {s for s in selected if s in labels}
    if not selected:
        flash('Sélectionnez au moins un élément à réinitialiser.', 'warning')
        return redirect(url_for('admin.admin_reglages'))

    if confirmation != 'REINITIALISER_SELECTION':
        flash('Confirmation invalide. Tapez REINITIALISER_SELECTION.', 'danger')
        return redirect(url_for('admin.admin_reglages'))

    conn = get_app_db()

    # Garde-fous de cohérence
    if 'personnes' in selected and 'prets' not in selected and 'reservations' not in selected:
        nb_prets = conn.execute(
            'SELECT COUNT(*) FROM prets WHERE personne_id IS NOT NULL'
        ).fetchone()[0]
        nb_res = conn.execute(
            'SELECT COUNT(*) FROM reservations WHERE personne_id IS NOT NULL'
        ).fetchone()[0]
        if nb_prets > 0 or nb_res > 0:
            flash('Impossible de réinitialiser "Personnes" sans "Prêts / Historique" et "Réservations" : l\'historique des prêts/réservations référence encore des personnes.', 'danger')
            return redirect(url_for('admin.admin_reglages'))

    if 'personnes' in selected and ('prets' not in selected or 'reservations' not in selected):
        if 'prets' not in selected:
            nb_prets = conn.execute('SELECT COUNT(*) FROM prets WHERE personne_id IS NOT NULL').fetchone()[0]
            if nb_prets > 0:
                flash('Impossible de réinitialiser "Personnes" sans "Prêts / Historique" : l\'historique des prêts référence encore des personnes.', 'danger')
                return redirect(url_for('admin.admin_reglages'))
        if 'reservations' not in selected:
            nb_res = conn.execute('SELECT COUNT(*) FROM reservations WHERE personne_id IS NOT NULL').fetchone()[0]
            if nb_res > 0:
                flash('Impossible de réinitialiser "Personnes" sans "Réservations" : des réservations référencent encore des personnes.', 'danger')
                return redirect(url_for('admin.admin_reglages'))

    if 'materiel' in selected and 'prets' not in selected:
        nb_prets_legacy = conn.execute(
            'SELECT COUNT(*) FROM prets WHERE materiel_id IS NOT NULL AND retour_confirme = 0'
        ).fetchone()[0]
        nb_prets_multi = conn.execute('''
            SELECT COUNT(*)
            FROM pret_materiels pm
            JOIN prets p ON p.id = pm.pret_id
            WHERE pm.materiel_id IS NOT NULL AND p.retour_confirme = 0
        ''').fetchone()[0]
        if nb_prets_legacy + nb_prets_multi > 0:
            flash('Impossible de réinitialiser "Matériel" sans "Prêts / Historique" : des prêts actifs sont liés à du matériel.', 'danger')
            return redirect(url_for('admin.admin_reglages'))

    if 'cat_materiel' in selected and 'materiel' not in selected:
        nb_mat = conn.execute('SELECT COUNT(*) FROM inventaire WHERE actif = 1').fetchone()[0]
        if nb_mat > 0:
            flash('Impossible de réinitialiser "Catégories matériel" sans "Matériel" tant que des matériels existent.', 'danger')
            return redirect(url_for('admin.admin_reglages'))

    if 'cat_personnes' in selected and 'personnes' not in selected:
        nb_pers = conn.execute('SELECT COUNT(*) FROM personnes WHERE actif = 1').fetchone()[0]
        if nb_pers > 0:
            flash('Impossible de réinitialiser "Catégories personnes" sans "Personnes" tant que des personnes existent.', 'danger')
            return redirect(url_for('admin.admin_reglages'))

    try:
        # 1) Prêts / historique
        if 'prets' in selected:
            conn.execute('DELETE FROM pret_materiels')
            conn.execute('DELETE FROM prets')
            conn.execute("UPDATE inventaire SET etat = 'disponible' WHERE actif = 1")
            # Déconnecter les réservations qui pointaient vers ces prêts
            conn.execute('UPDATE reservations SET pret_id = NULL WHERE pret_id IS NOT NULL')

        # 1b) Réservations
        if 'reservations' in selected:
            conn.execute('DELETE FROM reservations')

        # 2) Personnes
        if 'personnes' in selected:
            conn.execute('DELETE FROM valeurs_champs_personnalises WHERE champ_id IN (SELECT id FROM champs_personnalises WHERE entite = ?)', ('personne',))
            conn.execute('DELETE FROM personnes')

        # 3) Matériel
        if 'materiel' in selected:
            if 'prets' not in selected:
                # Conserver l'historique tout en détachant les références matériel
                conn.execute('UPDATE prets SET materiel_id = NULL WHERE retour_confirme = 1')
                conn.execute('''
                    UPDATE pret_materiels
                    SET materiel_id = NULL
                    WHERE pret_id IN (SELECT id FROM prets WHERE retour_confirme = 1)
                ''')
            if 'reservations' not in selected:
                # Détacher les réservations des matériels supprimés
                conn.execute('UPDATE reservations SET materiel_id = NULL WHERE materiel_id IS NOT NULL')

            conn.execute('DELETE FROM valeurs_champs_personnalises WHERE champ_id IN (SELECT id FROM champs_personnalises WHERE entite = ?)', ('materiel',))
            conn.execute('DELETE FROM inventaire')

        # 4) Catégories matériel
        if 'cat_materiel' in selected:
            conn.execute('DELETE FROM categories_materiel')
            categories_defaut = [
                ('Informatique', 'PC'), ('Audio/Vidéo', 'AV'), ('Sport', 'SPT'),
                ('Livres', 'LIV'), ('Outils', 'OUT'), ('Fournitures', 'FRN'),
                ('Réseau', 'NET'), ('Autre', 'DIV')
            ]
            for nom, prefixe in categories_defaut:
                conn.execute('INSERT INTO categories_materiel (nom, prefixe_inventaire) VALUES (?, ?)', (nom, prefixe))

        # 5) Catégories personnes
        if 'cat_personnes' in selected:
            conn.execute('DELETE FROM categories_personnes')
            categories_personnes_defaut = [
                ('eleve', 'Élève', 'bi-mortarboard', '#e8f0fe', '#1a73e8', 1),
                ('enseignant', 'Enseignant', 'bi-person-workspace', '#e6f4ea', '#0d904f', 2),
                ('agent', 'Agent', 'bi-person-badge', '#fef7e0', '#ea8600', 3),
                ('non_enseignant', 'Non enseignant', 'bi-person', '#f1f3f4', '#5f6368', 4),
            ]
            for row in categories_personnes_defaut:
                conn.execute(
                    '''INSERT INTO categories_personnes (cle, libelle, icone, couleur_bg, couleur_text, ordre)
                       VALUES (?, ?, ?, ?, ?, ?)''',
                    row
                )

        # 6) Lieux
        if 'lieux' in selected:
            if 'prets' not in selected:
                conn.execute('UPDATE prets SET lieu_id = NULL')
            conn.execute('DELETE FROM lieux')
            for nom_lieu in ['Salle informatique', 'CDI', 'Salle de réunion', 'Bureau administratif', 'Atelier', 'Gymnase']:
                conn.execute('INSERT INTO lieux (nom) VALUES (?)', (nom_lieu,))

        # 7) Champs personnalisés
        if 'champs_materiel' in selected:
            conn.execute("DELETE FROM champs_personnalises WHERE entite = 'materiel'")
        if 'champs_personnes' in selected:
            conn.execute("DELETE FROM champs_personnalises WHERE entite = 'personne'")

        conn.commit()

        resume = ', '.join(labels[k] for k in labels if k in selected)
        _audit.info('RESET_DB_PARTIEL (%s) depuis %s', ','.join(sorted(selected)), request.remote_addr)
        flash(f'Réinitialisation sélective effectuée : {resume}.', 'success')
    except Exception as e:
        conn.rollback()
        flash(f'Erreur lors de la réinitialisation sélective : {str(e)}', 'danger')

    return redirect(url_for('admin.admin_reglages'))



@bp.route('/admin/generer-demo', methods=['POST'])
@admin_required
def admin_generer_demo():
    """Génère des données de démonstration dynamiques, adaptées aux catégories configurées."""
    conn = get_app_db()

    # ══════════════════════════════════════════════════════════
    #  1. LECTURE DYNAMIQUE DES CATÉGORIES EXISTANTES
    # ══════════════════════════════════════════════════════════

    # ── Catégories de personnes ──
    cats_personnes = conn.execute(
        'SELECT cle, libelle FROM categories_personnes WHERE actif = 1 ORDER BY ordre'
    ).fetchall()
    cats_personnes_cles = [c['cle'] for c in cats_personnes]

    # ── Catégories de matériel (avec préfixes) ──
    cats_materiel = conn.execute(
        'SELECT id, nom, prefixe_inventaire FROM categories_materiel ORDER BY nom'
    ).fetchall()

    if not cats_personnes_cles:
        flash("Aucune catégorie de personnes active. Créez-en au moins une avant de générer la démo.", 'warning')
        return redirect(url_for('admin.admin_dashboard'))
    if not cats_materiel:
        flash("Aucune catégorie de matériel. Créez-en au moins une avant de générer la démo.", 'warning')
        return redirect(url_for('admin.admin_dashboard'))

    # ══════════════════════════════════════════════════════════
    #  2. PERSONNES DE DÉMONSTRATION (dynamique)
    # ══════════════════════════════════════════════════════════

    # Banque de noms réutilisable
    noms_banque = [
        ('Martin', 'Lucas'), ('Dubois', 'Emma'), ('Bernard', 'Léo'),
        ('Petit', 'Chloé'), ('Robert', 'Nathan'), ('Richard', 'Jade'),
        ('Moreau', 'Hugo'), ('Simon', 'Manon'), ('Laurent', 'Thomas'),
        ('Leroy', 'Camille'), ('Roux', 'Enzo'), ('David', 'Léa'),
        ('Bertrand', 'Mathis'), ('Morel', 'Sarah'), ('Dupont', 'Marie'),
        ('Lefebvre', 'Pierre'), ('Garcia', 'Sophie'), ('Fournier', 'Jean'),
        ('Girard', 'François'), ('Bonnet', 'Catherine'), ('Mercier', 'Julie'),
        ('Boyer', 'Antoine'), ('Blanc', 'Clara'), ('Guérin', 'Maxime'),
        ('Faure', 'Alice'), ('Rousseau', 'Arthur'), ('Fontaine', 'Inès'),
        ('Chevalier', 'Raphaël'), ('Robin', 'Louise'), ('Masson', 'Gabriel'),
    ]
    classes_demo = [
        '2nde 1', '2nde 3', '2nde 5', '1ère STI2D', '1ère G1', '1ère G2',
        'Tle S1', 'Tle S2', 'Tle STMG', 'Tle L', 'BTS SIO 1', 'BTS SIO 2',
    ]

    # Données spécifiques par clé de catégorie connue (avec classe ou non)
    cats_avec_classe = {'eleve', 'etudiant', 'stagiaire', 'apprenti'}

    # Répartition : première catégorie = 50 %, les autres se partagent le reste
    nb_total_personnes = min(len(noms_banque), 24)
    nb_par_cat = {}
    if len(cats_personnes_cles) == 1:
        nb_par_cat[cats_personnes_cles[0]] = nb_total_personnes
    else:
        nb_premiere = max(4, nb_total_personnes // 2)
        reste = nb_total_personnes - nb_premiere
        nb_par_cat[cats_personnes_cles[0]] = nb_premiere
        nb_autres = max(1, len(cats_personnes_cles) - 1)
        par_autre = max(2, reste // nb_autres)
        for cle in cats_personnes_cles[1:]:
            nb_par_cat[cle] = par_autre

    idx_nom = 0
    personnes_ids = []
    for cle in cats_personnes_cles:
        nb = nb_par_cat.get(cle, 2)
        a_classe = cle in cats_avec_classe
        for i in range(nb):
            if idx_nom >= len(noms_banque):
                break
            nom, prenom = noms_banque[idx_nom]
            classe = random.choice(classes_demo) if a_classe else ''
            # Email fictif pour ~60 % des personnes (plus réaliste)
            if random.random() < 0.6:
                domaines = ['ecole.fr', 'lycee-exemple.fr', 'college-demo.net', 'etablissement.edu']
                email_base = f'{prenom.lower()}.{nom.lower()}'.replace('é', 'e').replace('è', 'e').replace('ë', 'e').replace('ê', 'e').replace('à', 'a').replace('ç', 'c').replace('ï', 'i').replace('î', 'i').replace('ô', 'o').replace('ü', 'u').replace('û', 'u')
                email = f'{email_base}@{random.choice(domaines)}'
            else:
                email = ''
            try:
                cursor = conn.execute(
                    'INSERT INTO personnes (nom, prenom, categorie, classe, email, actif) VALUES (?, ?, ?, ?, ?, 1)',
                    (nom, prenom, cle, classe, email)
                )
                personnes_ids.append(cursor.lastrowid)
            except Exception:
                personnes_ids.append(None)
            idx_nom += 1

    # Quelques personnes inactives (simulation rentrée / départs)
    personnes_inactives = [
        ('ANCIEN', 'Paul', cats_personnes_cles[0], '3A', ''),
        ('PARTIE', 'Lucie', cats_personnes_cles[0], '2nde 3', ''),
    ]
    for nom, prenom, cat, classe, email in personnes_inactives:
        try:
            conn.execute(
                'INSERT INTO personnes (nom, prenom, categorie, classe, email, actif) VALUES (?, ?, ?, ?, ?, 0)',
                (nom, prenom, cat, classe, email)
            )
        except Exception:
            pass

    # ══════════════════════════════════════════════════════════
    #  2b. LIEUX DE DÉMONSTRATION
    # ══════════════════════════════════════════════════════════
    lieux_demo = ['Salle 101', 'Salle 202', 'CDI', 'Atelier', 'Gymnase', 'Salle des profs']
    for lieu_nom in lieux_demo:
        try:
            conn.execute('INSERT INTO lieux (nom, actif) VALUES (?, 1)', (lieu_nom,))
        except Exception:
            pass  # déjà existant

    # ══════════════════════════════════════════════════════════
    #  3. MATÉRIELS DE DÉMONSTRATION (dynamique)
    # ══════════════════════════════════════════════════════════

    # Banque d'exemples de matériels par nom de catégorie connu
    exemples_materiels = {
        'informatique': [
            ('Dell', 'Latitude 5530', 'Windows 11'),
            ('Dell', 'Latitude 3520', 'Windows 10'),
            ('HP', 'ProBook 450 G9', 'Windows 11'),
            ('Lenovo', 'ThinkPad T14', 'Linux Ubuntu'),
            ('Apple', 'iPad 10e gen', 'iPadOS 17'),
            ('Samsung', 'Galaxy Tab S9', 'Android 14'),
        ],
        'audio/vidéo': [
            ('Epson', 'EB-992F', ''),
            ('BenQ', 'MH560', ''),
            ('Jabra', 'Evolve2 75', ''),
            ('Logitech', 'C920 HD Pro', ''),
        ],
        'réseau': [
            ('Cisco', 'Catalyst 2960', 'IOS 15'),
            ('TP-Link', 'Archer AX73', ''),
        ],
        'sport': [
            ('Decathlon', 'Chronomètre W500', ''),
            ('Garmin', 'Forerunner 55', ''),
        ],
        'livres': [
            ('Hachette', 'Manuel Maths Tle', ''),
            ('Nathan', 'Physique-Chimie 1ère', ''),
        ],
        'outils': [
            ('Fluke', 'T6-600', ''),
            ('Bosch', 'GSR 18V-28', ''),
        ],
        'fournitures': [
            ('Brother', 'HL-L2350DW', ''),
            ('Canon', 'PIXMA TS3350', ''),
        ],
    }

    # Exemples génériques pour catégories inconnues
    exemples_generiques = [
        ('Modèle A', 'Standard', ''),
        ('Modèle B', 'Premium', ''),
        ('Modèle C', 'Basique', ''),
    ]

    materiels_ids = []
    materiels_info = []  # (id, type_mat, marque, modele) pour les descriptifs de prêts

    for cat in cats_materiel:
        nom_cat = cat['nom']
        prefixe = (cat['prefixe_inventaire'] or 'INV').upper()

        # Trouver le prochain numéro d'inventaire pour ce préfixe (réutilise les gaps)
        from utils import get_next_inventory_number

        # Choisir les exemples adaptés à cette catégorie
        nom_lower = nom_cat.lower().strip()
        exemples = exemples_materiels.get(nom_lower, exemples_generiques)

        # Générer 2 à 4 matériels par catégorie (proportionnel)
        nb_items = min(len(exemples), max(2, 6 if nom_lower == 'informatique' else 3))
        items_choisis = exemples[:nb_items]

        sn_counter = 1
        for marque, modele, os_val in items_choisis:
            numero_inv = get_next_inventory_number(conn, prefixe)
            numero_serie = f'SN-{prefixe}-{sn_counter:03d}'
            try:
                cursor = conn.execute(
                    'INSERT INTO inventaire (type_materiel, marque, modele, numero_serie, '
                    'numero_inventaire, systeme_exploitation, etat, actif) '
                    'VALUES (?, ?, ?, ?, ?, ?, ?, 1)',
                    (nom_cat, marque, modele, numero_serie, numero_inv, os_val, 'disponible')
                )
                mid = cursor.lastrowid
                materiels_ids.append(mid)
                materiels_info.append((mid, nom_cat, marque, modele))
            except Exception:
                materiels_ids.append(None)
            sn_counter += 1

    # ══════════════════════════════════════════════════════════
    #  4. PRÊTS DE DÉMONSTRATION (dynamique)
    # ══════════════════════════════════════════════════════════

    valid_personnes = [pid for pid in personnes_ids if pid is not None]
    valid_materiels = [(mid, t, m, mo) for mid, t, m, mo in materiels_info if mid is not None]

    now = datetime.now()
    notes_prets = [
        'Projet SNT', 'TP en salle', 'Stage en entreprise', 'Présentation orale',
        'Journée portes ouvertes', 'Formation à distance', 'Examens',
        'Cours de rattrapage', 'Atelier pratique', 'Semaine de projet',
        'TP réseau', 'Sortie scolaire', 'Intervention extérieure', '',
    ]

    # Pré-charger les classes des personnes pour les snapshots
    classes_personnes = {}
    for pid in valid_personnes:
        row = conn.execute('SELECT classe FROM personnes WHERE id = ?', (pid,)).fetchone()
        classes_personnes[pid] = row['classe'] if row else ''

    if valid_personnes and valid_materiels:
        # ── Lieux existants pour affectation aléatoire ──
        lieux_ids = [row['id'] for row in conn.execute(
            'SELECT id FROM lieux WHERE actif = 1'
        ).fetchall()]

        def random_lieu():
            """Retourne un lieu_id aléatoire ou None (30 % sans lieu)."""
            if lieux_ids and random.random() < 0.7:
                return random.choice(lieux_ids)
            return None

        # Prêts en cours (environ 30 % des matériels)
        nb_prets_en_cours = max(2, len(valid_materiels) // 3)
        indices_mat = list(range(len(valid_materiels)))
        random.shuffle(indices_mat)

        for i in range(min(nb_prets_en_cours, len(indices_mat), len(valid_personnes))):
            mid, type_mat, marque, modele = valid_materiels[indices_mat[i]]
            pid = valid_personnes[i % len(valid_personnes)]
            descriptif = f'{marque} {modele}'
            jours_ago = random.randint(0, 10)
            duree = random.choice([1, 3, 5, 7, 14])
            note = random.choice(notes_prets)
            date_emprunt_dt = now - timedelta(days=jours_ago)
            date_emprunt = date_emprunt_dt.strftime('%Y-%m-%d %H:%M:%S')
            date_retour_prevue = (date_emprunt_dt + timedelta(days=duree)).strftime('%Y-%m-%d 23:59:00')
            classe_snap = classes_personnes.get(pid, '')
            annee_scol = calculer_annee_scolaire(date_emprunt_dt)
            lieu = random_lieu()

            cursor = conn.execute(
                'INSERT INTO prets (personne_id, descriptif_objets, date_emprunt, '
                'retour_confirme, duree_pret_jours, materiel_id, notes, lieu_id, '
                'classe_snapshot, annee_scolaire, date_retour_prevue, type_duree) '
                'VALUES (?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?)',
                (pid, descriptif, date_emprunt, duree, mid, note, lieu,
                 classe_snap, annee_scol, date_retour_prevue, 'jours')
            )
            pret_id = cursor.lastrowid
            # Créer l'entrée pret_materiels correspondante
            conn.execute(
                'INSERT INTO pret_materiels (pret_id, materiel_id, description) VALUES (?, ?, ?)',
                (pret_id, mid, descriptif)
            )
            conn.execute("UPDATE inventaire SET etat = 'prete' WHERE id = ?", (mid,))

        # Prêts retournés (historique, sur les matériels restants)
        indices_retournes = indices_mat[nb_prets_en_cours:]
        nb_prets_retournes = min(len(indices_retournes), max(3, len(valid_materiels) // 2))

        for i in range(nb_prets_retournes):
            mid, type_mat, marque, modele = valid_materiels[indices_retournes[i]]
            pid = valid_personnes[(nb_prets_en_cours + i) % len(valid_personnes)]
            descriptif = f'{marque} {modele}'
            jours_ago = random.randint(10, 60)
            duree = random.choice([3, 7, 14, 30])
            retour_jours_ago = max(1, jours_ago - random.randint(1, duree))
            note = random.choice(notes_prets)
            date_emprunt_dt = now - timedelta(days=jours_ago)
            date_emprunt = date_emprunt_dt.strftime('%Y-%m-%d %H:%M:%S')
            date_retour = (now - timedelta(days=retour_jours_ago)).strftime('%Y-%m-%d %H:%M:%S')
            date_retour_prevue = (date_emprunt_dt + timedelta(days=duree)).strftime('%Y-%m-%d 23:59:00')
            classe_snap = classes_personnes.get(pid, '')
            annee_scol = calculer_annee_scolaire(date_emprunt_dt)
            lieu = random_lieu()

            cursor = conn.execute(
                'INSERT INTO prets (personne_id, descriptif_objets, date_emprunt, '
                'date_retour, retour_confirme, duree_pret_jours, materiel_id, notes, lieu_id, '
                'classe_snapshot, annee_scolaire, date_retour_prevue, type_duree) '
                'VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?)',
                (pid, descriptif, date_emprunt, date_retour, duree, mid, note, lieu,
                 classe_snap, annee_scol, date_retour_prevue, 'jours')
            )
            pret_id = cursor.lastrowid
            conn.execute(
                'INSERT INTO pret_materiels (pret_id, materiel_id, description) VALUES (?, ?, ?)',
                (pret_id, mid, descriptif)
            )

        # ── Historique enrichi : plusieurs prêts passés sur certains équipements ──
        indices_historique = random.sample(
            list(range(len(valid_materiels))),
            k=min(max(3, len(valid_materiels) * 2 // 5), len(valid_materiels))
        )
        for idx in indices_historique:
            mid, type_mat, marque, modele = valid_materiels[idx]
            descriptif = f'{marque} {modele}'
            nb_anciens = random.randint(2, 4)
            base_jours = 60

            for j in range(nb_anciens):
                pid = random.choice(valid_personnes)
                jours_debut = base_jours + random.randint(5, 30)
                duree = random.choice([1, 3, 5, 7, 14])
                jours_retour = max(base_jours, jours_debut - duree)
                note = random.choice(notes_prets)
                date_emprunt_dt = now - timedelta(days=jours_debut)
                date_emprunt = date_emprunt_dt.strftime('%Y-%m-%d %H:%M:%S')
                date_retour = (now - timedelta(days=jours_retour)).strftime('%Y-%m-%d %H:%M:%S')
                date_retour_prevue = (date_emprunt_dt + timedelta(days=duree)).strftime('%Y-%m-%d 23:59:00')
                classe_snap = classes_personnes.get(pid, '')
                annee_scol = calculer_annee_scolaire(date_emprunt_dt)
                lieu = random_lieu()

                cursor = conn.execute(
                    'INSERT INTO prets (personne_id, descriptif_objets, date_emprunt, '
                    'date_retour, retour_confirme, duree_pret_jours, materiel_id, notes, lieu_id, '
                    'classe_snapshot, annee_scolaire, date_retour_prevue, type_duree) '
                    'VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?)',
                    (pid, descriptif, date_emprunt, date_retour, duree, mid, note, lieu,
                     classe_snap, annee_scol, date_retour_prevue, 'jours')
                )
                pret_id = cursor.lastrowid
                conn.execute(
                    'INSERT INTO pret_materiels (pret_id, materiel_id, description) VALUES (?, ?, ?)',
                    (pret_id, mid, descriptif)
                )
                base_jours = jours_debut + random.randint(5, 20)

        # ── Quelques prêts multi-matériels pour la démo ──
        if len(valid_materiels) >= 3 and len(valid_personnes) >= 2:
            accessoires = ['Câble HDMI', 'Souris sans fil', 'Chargeur', 'Sacoche', 'Adaptateur USB-C', 'Rallonge']
            for _ in range(min(3, len(valid_personnes) // 4 + 1)):
                pid = random.choice(valid_personnes)
                nb_items = random.randint(2, 4)
                items_desc = random.sample(accessoires, min(nb_items - 1, len(accessoires)))
                # Premier item = un matériel de l'inventaire (libre)
                libre = conn.execute(
                    "SELECT id, marque, modele FROM inventaire WHERE etat = 'disponible' AND actif = 1 LIMIT 1"
                ).fetchone()
                if libre:
                    desc_principal = f"{libre['marque']} {libre['modele']}"
                    all_desc = [desc_principal] + items_desc
                    descriptif_combine = ' + '.join(all_desc)
                    jours_ago_multi = random.randint(0, 5)
                    date_emprunt_dt = now - timedelta(days=jours_ago_multi)
                    date_emprunt = date_emprunt_dt.strftime('%Y-%m-%d %H:%M:%S')
                    duree_multi = random.choice([3, 7, 14])
                    date_retour_prevue = (date_emprunt_dt + timedelta(days=duree_multi)).strftime('%Y-%m-%d 23:59:00')
                    classe_snap = classes_personnes.get(pid, '')
                    annee_scol = calculer_annee_scolaire(date_emprunt_dt)
                    lieu = random_lieu()

                    cursor = conn.execute(
                        'INSERT INTO prets (personne_id, descriptif_objets, date_emprunt, '
                        'retour_confirme, duree_pret_jours, notes, lieu_id, '
                        'classe_snapshot, annee_scolaire, date_retour_prevue, type_duree) '
                        'VALUES (?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?)',
                        (pid, descriptif_combine, date_emprunt, duree_multi,
                         random.choice(notes_prets), lieu,
                         classe_snap, annee_scol, date_retour_prevue, 'jours')
                    )
                    pret_id = cursor.lastrowid
                    # Premier item lié à l'inventaire
                    conn.execute(
                        'INSERT INTO pret_materiels (pret_id, materiel_id, description) VALUES (?, ?, ?)',
                        (pret_id, libre['id'], desc_principal)
                    )
                    conn.execute("UPDATE inventaire SET etat = 'prete' WHERE id = ?", (libre['id'],))
                    # Items supplémentaires (texte libre)
                    for desc in items_desc:
                        conn.execute(
                            'INSERT INTO pret_materiels (pret_id, materiel_id, description) VALUES (?, NULL, ?)',
                            (pret_id, desc)
                        )

    conn.commit()

    nb_pers = len([p for p in personnes_ids if p is not None])
    nb_mat = len([m for m in materiels_ids if m is not None])
    nb_lieux = conn.execute('SELECT COUNT(*) FROM lieux WHERE actif = 1').fetchone()[0]
    _audit.info('DEMO_GENERATED depuis %s', request.remote_addr)
    flash(f'Base de démonstration générée : {nb_pers} personnes, {nb_mat} matériels, '
          f'{nb_lieux} lieux et des prêts de test.', 'success')
    return redirect(url_for('admin.admin_dashboard'))



@bp.route('/admin/sauvegarder')
@admin_required
def admin_sauvegarder():
    """Exporter toute la base + uploads dans un fichier .pretgo (zip)."""
    success, message, zip_path = effectuer_backup()
    if not success or not zip_path:
        flash(f'Erreur lors de la sauvegarde : {message}', 'danger')
        return redirect(url_for('admin.admin_reglages'))
    filename = os.path.basename(zip_path)
    return send_file(zip_path, as_attachment=True, download_name=filename,
                     mimetype='application/zip')



@bp.route('/admin/restaurer', methods=['POST'])
@admin_required
def admin_restaurer():
    """Restaurer depuis un fichier .pretgo."""
    if 'fichier_pretgo' not in request.files:
        flash('Aucun fichier sélectionné.', 'danger')
        return redirect(url_for('admin.admin_reglages'))

    fichier = request.files['fichier_pretgo']
    if not fichier.filename.lower().endswith('.pretgo'):
        flash('Veuillez sélectionner un fichier .pretgo valide.', 'danger')
        return redirect(url_for('admin.admin_reglages'))

    try:
        # Sauvegarder dans un temp
        temp_path = os.path.join(BACKUP_DIR, 'restauration_temp.zip')
        fichier.save(temp_path)

        with zipfile.ZipFile(temp_path, 'r') as zf:
            names = zf.namelist()
            if 'gestion_prets.db' not in names:
                flash('Fichier .pretgo invalide (base de données manquante).', 'danger')
                os.remove(temp_path)
                return redirect(url_for('admin.admin_reglages'))

            # Restaurer la base
            zf.extract('gestion_prets.db', DATA_DIR)

            # Restaurer les images
            os.makedirs(UPLOAD_FOLDER, exist_ok=True)
            for name in names:
                if name.startswith('uploads/materiel/'):
                    fname = name.split('/')[-1]
                    if fname:
                        with zf.open(name) as src, open(os.path.join(UPLOAD_FOLDER, fname), 'wb') as dst:
                            dst.write(src.read())
                elif name.startswith('documents/'):
                    fname = name.split('/')[-1]
                    if fname:
                        with zf.open(name) as src, open(os.path.join(DOCUMENTS_DIR, fname), 'wb') as dst:
                            dst.write(src.read())
            # Correspondance Annuaire FabHome : restaurer, ou retirer les
            # anciens fichiers locaux si l'archive n'en contient pas.
            from correspondance_annuaire import restaurer_fichiers_depuis_archive
            restaurer_fichiers_depuis_archive(zf, DATA_DIR)
        os.remove(temp_path)
        # Réinitialiser les migrations (s'assurer que les nouvelles colonnes existent)
        init_db()
        _audit.info('RESTORE_DB depuis %s', request.remote_addr)
        session.clear()
        flash('Base restaurée avec succès ! Veuillez vous reconnecter.', 'success')
        return redirect(url_for('fabsuite_admin.login'))

    except Exception as e:
        flash(f'Erreur lors de la restauration : {str(e)}', 'danger')
        return redirect(url_for('admin.admin_reglages'))



@bp.route('/statistiques')
@admin_required
def statistiques():
    """Tableau de bord statistique avec graphiques et export."""
    conn = get_app_db()

    # ── Stats générales ──
    total_prets = conn.execute('SELECT COUNT(*) FROM prets').fetchone()[0]
    prets_actifs = conn.execute(
        "SELECT COUNT(*) FROM prets WHERE retour_confirme = 0 AND IFNULL(type_duree, '') != ?",
        (TYPE_LONGUE_DUREE,)
    ).fetchone()[0]
    prets_retournes = conn.execute('SELECT COUNT(*) FROM prets WHERE retour_confirme = 1').fetchone()[0]
    total_personnes = conn.execute('SELECT COUNT(*) FROM personnes WHERE actif = 1').fetchone()[0]
    total_materiel = conn.execute('SELECT COUNT(*) FROM inventaire WHERE actif = 1').fetchone()[0]

    # ── Prêts par mois (12 derniers mois) ──
    prets_par_mois = conn.execute('''
        SELECT strftime('%Y-%m', date_emprunt) AS mois, COUNT(*) AS nb
        FROM prets
        WHERE date_emprunt >= date('now', '-12 months')
        GROUP BY mois
        ORDER BY mois
    ''').fetchall()

    # ── Top 10 matériels les plus empruntés ──
    top_materiels = conn.execute('''
        SELECT pm.description, COUNT(*) AS nb
        FROM pret_materiels pm
        JOIN prets p ON pm.pret_id = p.id
        GROUP BY pm.description
        ORDER BY nb DESC
        LIMIT 10
    ''').fetchall()

    # ── Répartition par catégorie de personne ──
    prets_par_categorie = conn.execute('''
        SELECT pe.categorie, COUNT(*) AS nb
        FROM prets p
        JOIN personnes pe ON p.personne_id = pe.id
        GROUP BY pe.categorie
        ORDER BY nb DESC
    ''').fetchall()

    # ── Top 10 emprunteurs ──
    top_emprunteurs = conn.execute('''
        SELECT pe.nom, pe.prenom, pe.categorie, COUNT(*) AS nb
        FROM prets p
        JOIN personnes pe ON p.personne_id = pe.id
        GROUP BY p.personne_id
        ORDER BY nb DESC
        LIMIT 10
    ''').fetchall()

    # ── Durée moyenne des prêts (en heures) ──
    duree_moyenne = conn.execute('''
        SELECT AVG(
            CAST((julianday(date_retour) - julianday(date_emprunt)) * 24 AS REAL)
        ) AS duree_moy_h
        FROM prets
        WHERE retour_confirme = 1 AND date_retour IS NOT NULL
    ''').fetchone()
    duree_moy_heures = round(duree_moyenne['duree_moy_h'] or 0, 1)

    # ── Taux de retour à l'heure ──
    prets_retournes_list = conn.execute('''
        SELECT date_emprunt, date_retour, duree_pret_heures, duree_pret_jours,
               date_retour_prevue, type_duree
        FROM prets WHERE retour_confirme = 1 AND date_retour IS NOT NULL
    ''').fetchall()
    retours_a_lheure = 0
    for p in prets_retournes_list:
        depasse, _ = retard_pret(p)
        if not depasse:
            retours_a_lheure += 1
    taux_ponctualite = round((retours_a_lheure / len(prets_retournes_list) * 100) if prets_retournes_list else 0, 1)

    # ── État du parc matériel ──
    etats_materiel = conn.execute('''
        SELECT etat, COUNT(*) AS nb FROM inventaire WHERE actif = 1 GROUP BY etat
    ''').fetchall()

    # ── Prêts par jour de la semaine ──
    prets_par_jour = conn.execute('''
        SELECT CAST(strftime('%w', date_emprunt) AS INTEGER) AS jour, COUNT(*) AS nb
        FROM prets
        GROUP BY jour
        ORDER BY jour
    ''').fetchall()


    # Préparer les données JSON pour Chart.js
    jours_semaine = ['Dimanche', 'Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi', 'Samedi']

    return render_template('statistiques.html',
                           total_prets=total_prets,
                           prets_actifs=prets_actifs,
                           prets_retournes=prets_retournes,
                           total_personnes=total_personnes,
                           total_materiel=total_materiel,
                           prets_par_mois=[dict(r) for r in prets_par_mois],
                           top_materiels=[dict(r) for r in top_materiels],
                           prets_par_categorie=[dict(r) for r in prets_par_categorie],
                           top_emprunteurs=[dict(r) for r in top_emprunteurs],
                           duree_moy_heures=duree_moy_heures,
                           taux_ponctualite=taux_ponctualite,
                           etats_materiel=[dict(r) for r in etats_materiel],
                           prets_par_jour=[dict(r) for r in prets_par_jour],
                           jours_semaine=jours_semaine)



@bp.route('/statistiques/export')
@admin_required
def export_statistiques():
    """Export CSV des données de prêts."""
    conn = get_app_db()
    prets = conn.execute('''
        SELECT p.id, pe.nom, pe.prenom, pe.categorie, pe.classe,
               p.descriptif_objets, p.date_emprunt, p.date_retour,
               p.retour_confirme, p.notes, p.type_duree,
               p.duree_pret_jours, p.duree_pret_heures,
               l.nom AS lieu
        FROM prets p
        JOIN personnes pe ON p.personne_id = pe.id
        LEFT JOIN lieux l ON p.lieu_id = l.id
        ORDER BY p.date_emprunt DESC
    ''').fetchall()

    # Récupérer la durée d'alerte par défaut pour l'afficher dans le CSV
    duree_defaut = get_setting('duree_alerte_defaut', '7')
    unite_defaut = get_setting('duree_alerte_unite', 'jours')

    output = io.StringIO()
    writer = csv.writer(output, delimiter=';')
    writer.writerow(['ID', 'Nom', 'Prénom', 'Catégorie', 'Classe',
                     'Objets', 'Date emprunt', 'Date retour',
                     'Retourné', 'Notes', 'Type durée', 'Jours', 'Heures', 'Lieu'])
    for p in prets:
        # Afficher la durée réelle au lieu de "défaut"
        type_duree = p['type_duree']
        if not type_duree or type_duree == 'aucune':
            type_duree = f'Défaut ({duree_defaut} {unite_defaut})'
        elif type_duree == 'fin_journee':
            heure_fin = get_setting('heure_fin_journee', '17:45')
            type_duree = f'Fin de journée ({heure_fin})'
        elif type_duree == 'heures':
            type_duree = f'{p["duree_pret_heures"] or ""} heure(s)'
        elif type_duree == 'jours':
            type_duree = f'{p["duree_pret_jours"] or ""} jour(s)'
        elif type_duree == 'longue_duree':
            type_duree = 'Longue durée (sans date de fin)'

        writer.writerow([
            p['id'], p['nom'], p['prenom'], p['categorie'], p['classe'],
            p['descriptif_objets'], p['date_emprunt'], p['date_retour'] or '',
            'Oui' if p['retour_confirme'] else 'Non', p['notes'],
            type_duree, p['duree_pret_jours'] or '', p['duree_pret_heures'] or '',
            p['lieu'] or ''
        ])

    output.seek(0)
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment; filename=pretgo_export_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv'}
    )



@bp.route('/admin/champs-personnalises')
@admin_required
def champs_personnalises():
    """Gestion des champs personnalisés pour personnes et matériel."""
    conn = get_app_db()
    champs_personnes = conn.execute(
        'SELECT * FROM champs_personnalises WHERE entite = ? ORDER BY ordre, id',
        ('personne',)
    ).fetchall()
    champs_materiel = conn.execute(
        'SELECT * FROM champs_personnalises WHERE entite = ? ORDER BY ordre, id',
        ('materiel',)
    ).fetchall()
    return render_template('champs_personnalises.html',
                           champs_personnes=champs_personnes,
                           champs_materiel=champs_materiel)



@bp.route('/admin/champs-personnalises/ajouter', methods=['POST'])
@admin_required
def ajouter_champ_personnalise():
    """Ajouter un champ personnalisé."""
    entite = request.form.get('entite', 'personne')
    label = request.form.get('label', '').strip()
    type_champ = request.form.get('type_champ', 'texte')
    options = request.form.get('options', '').strip()
    obligatoire = 1 if request.form.get('obligatoire') else 0

    if not label:
        flash('Le libellé du champ est obligatoire.', 'danger')
        return redirect(url_for('admin.champs_personnalises'))

    # Générer un nom de champ normalisé
    nom_champ = re.sub(r'[^a-z0-9_]', '_', label.lower().strip())
    nom_champ = re.sub(r'_+', '_', nom_champ).strip('_')

    # Normaliser les accents
    nom_champ = unicodedata.normalize('NFKD', nom_champ).encode('ascii', 'ignore').decode('ascii')

    conn = get_app_db()
    # Trouver le prochain ordre
    max_ordre = conn.execute(
        'SELECT MAX(ordre) FROM champs_personnalises WHERE entite = ?', (entite,)
    ).fetchone()[0] or 0

    conn.execute(
        '''INSERT INTO champs_personnalises (entite, nom_champ, label, type_champ, options, obligatoire, ordre)
           VALUES (?, ?, ?, ?, ?, ?, ?)''',
        (entite, nom_champ, label, type_champ, options, obligatoire, max_ordre + 1)
    )
    conn.commit()

    type_label = 'personne' if entite == 'personne' else 'matériel'
    flash(f'Champ « {label} » ajouté pour les fiches {type_label}.', 'success')
    return redirect(url_for('admin.champs_personnalises'))



@bp.route('/admin/champs-personnalises/supprimer/<int:champ_id>', methods=['POST'])
@admin_required
def supprimer_champ_personnalise(champ_id):
    """Supprimer un champ personnalisé et ses valeurs."""
    conn = get_app_db()
    champ = conn.execute('SELECT label, entite FROM champs_personnalises WHERE id = ?', (champ_id,)).fetchone()
    if champ:
        conn.execute('DELETE FROM valeurs_champs_personnalises WHERE champ_id = ?', (champ_id,))
        conn.execute('DELETE FROM champs_personnalises WHERE id = ?', (champ_id,))
        conn.commit()
        flash(f'Champ « {champ["label"]} » supprimé.', 'success')
    return redirect(url_for('admin.champs_personnalises'))



@bp.route('/admin/champs-personnalises/modifier/<int:champ_id>', methods=['POST'])
@admin_required
def modifier_champ_personnalise(champ_id):
    """Modifier un champ personnalisé."""
    label = request.form.get('label', '').strip()
    type_champ = request.form.get('type_champ', 'texte')
    options = request.form.get('options', '').strip()
    obligatoire = 1 if request.form.get('obligatoire') else 0

    if not label:
        flash('Le libellé est obligatoire.', 'danger')
        return redirect(url_for('admin.champs_personnalises'))

    conn = get_app_db()
    conn.execute(
        '''UPDATE champs_personnalises
           SET label = ?, type_champ = ?, options = ?, obligatoire = ?
           WHERE id = ?''',
        (label, type_champ, options, obligatoire, champ_id)
    )
    conn.commit()
    flash(f'Champ « {label} » modifié.', 'success')
    return redirect(url_for('admin.champs_personnalises'))



@bp.route('/admin/champs-personnalises/ordre', methods=['POST'])
@admin_required
def reordonner_champs():
    """Réordonner les champs via AJAX."""
    data = request.get_json(silent=True) or {}
    if not data or 'ordre' not in data:
        return jsonify({'error': 'Données manquantes'}), 400

    conn = get_app_db()
    for i, champ_id in enumerate(data['ordre']):
        conn.execute('UPDATE champs_personnalises SET ordre = ? WHERE id = ?', (i, champ_id))
    conn.commit()
    return jsonify({'success': True})


# ============================================================
# ÉTAPE 2 — Aperçu et test email
# ============================================================

@bp.route('/api/admin/email-preview', methods=['GET'])
@admin_required
def api_email_preview():
    """Génère un aperçu de l'email de rappel.
    
    GET /api/admin/email-preview → {subject, body, from}
    """
    conn = get_app_db()
    reminder_kind = (request.args.get('kind', 'overdue') or 'overdue').strip()
    if reminder_kind not in ('overdue', 'upcoming_24h'):
        reminder_kind = 'overdue'
    preview = generer_preview_email(conn, reminder_kind=reminder_kind)
    return jsonify(preview)


@bp.route('/api/admin/email-actions', methods=['POST'])
@admin_required
def api_email_actions():
    """Actions email : test SMTP, sauvegarder template, etc.
    
    POST /api/admin/email-actions?action=test_smtp
    POST /api/admin/email-actions?action=save_template
    """
    action = request.args.get('action', '').strip()
    
    if action == 'test_smtp':
        conn = get_app_db()
        result = tester_connexion_smtp(conn)
        return jsonify(result)
    
    elif action == 'save_template':
        data = request.get_json(silent=True) or {}
        template = data.get('template', '').strip()
        if not template:
            return jsonify({'success': False, 'message': 'Template vide'}), 400
        
        set_setting('rappel_email_template', template)
        return jsonify({'success': True, 'message': 'Template d\'email enregistré'})
    
    else:
        return jsonify({'success': False, 'message': 'Action inconnue'}), 400


# ============================================================
# ÉTAPE 2b — Historique rappels email + Export
# ============================================================

@bp.route('/admin/historique-rappels', methods=['GET'])
@admin_required
def historique_rappels():
    """Affiche l'historique des rappels email envoyés."""
    conn = get_app_db()
    
    # Statistiques globales
    stats = obtenir_statistiques_rappels_email(conn)
    
    # Filtrage par page
    page = request.args.get('page', 1, type=int)
    filtre_statut = request.args.get('statut', 'tous').strip()
    filtre_personne = request.args.get('personne', '').strip()
    par_page = 50
    
    # Requête paginée
    query = 'SELECT * FROM rappels_email_log WHERE 1=1'
    count_query = 'SELECT COUNT(*) FROM rappels_email_log WHERE 1=1'
    params = []
    
    if filtre_statut != 'tous':
        query += ' AND status = ?'
        count_query += ' AND status = ?'
        params.append(filtre_statut)
    
    if filtre_personne:
        query += ' AND (email LIKE ? OR personne_id IN (SELECT id FROM personnes WHERE nom LIKE ? OR prenom LIKE ?))'
        count_query += ' AND (email LIKE ? OR personne_id IN (SELECT id FROM personnes WHERE nom LIKE ? OR prenom LIKE ?))'
        like_term = f'%{filtre_personne}%'
        params.extend([like_term, like_term, like_term])
    
    # Compter total
    total = conn.execute(count_query, params).fetchone()[0]
    total_pages = max(1, (total + par_page - 1) // par_page)
    page = max(1, min(page, total_pages))
    offset = (page - 1) * par_page
    
    # Récupérer les données
    query += ' ORDER BY sent_at DESC LIMIT ? OFFSET ?'
    logs = conn.execute(query, params + [par_page, offset]).fetchall()
    
    # Enrichir avec noms des personnes et compteur tentatives
    max_tentatives = max(1, int(get_setting('rappel_email_max_tentatives', '3') or '3'))
    logs_enrichis = []
    for log in logs:
        if log['personne_id']:
            pers = conn.execute('SELECT nom, prenom FROM personnes WHERE id = ?', 
                              (log['personne_id'],)).fetchone()
            nom = f"{pers['prenom']} {pers['nom']}" if pers else '(supprimée)'
        else:
            nom = '(inconnue)'
        
        # Numero de la tentative au moment de l'envoi (les lignes bloquees
        # n'en portent pas : elles ne sont pas des tentatives reelles).
        tentative_numero = None
        if log['status'] in ('sent', 'failed'):
            tentative_numero = min(
                numero_tentative_pret(conn, log['pret_id'], log['id']),
                max_tentatives,
            )
        tentative_total = max_tentatives
        
        logs_enrichis.append({
            'id': log['id'],
            'pret_id': log['pret_id'],
            'personne_id': log['personne_id'],
            'nom_personne': nom,
            'email': log['email'],
            'sent_at': log['sent_at'],
            'status': log['status'],
            'error_message': log['error_message'],
            'depassement_heures': log['depassement_heures'],
            'tentative_numero': tentative_numero,
            'tentative_total': tentative_total,
        })
    
    return render_template('admin_historique_rappels.html',
                           logs=logs_enrichis,
                           stats=stats,
                           total=total,
                           total_pages=total_pages,
                           page=page,
                           filtre_statut=filtre_statut,
                           filtre_personne=filtre_personne)


@bp.route('/api/admin/rappels-export', methods=['GET'])
@admin_required
def api_rappels_export():
    """Exporte l'historique des rappels en CSV."""
    conn = get_app_db()
    
    filtre_statut = request.args.get('statut', 'tous').strip()
    
    query = '''
        SELECT r.id, r.pret_id, r.personne_id, r.email, 
               p.nom, p.prenom,
               r.sent_at, r.status, r.error_message, r.depassement_heures
        FROM rappels_email_log r
        LEFT JOIN personnes p ON r.personne_id = p.id
        WHERE 1=1
    '''
    params = []
    
    if filtre_statut != 'tous':
        query += ' AND r.status = ?'
        params.append(filtre_statut)
    
    query += ' ORDER BY r.sent_at DESC'
    logs = conn.execute(query, params).fetchall()
    
    # Générer CSV
    output = io.StringIO()
    writer = csv.writer(output, delimiter=';', quoting=csv.QUOTE_MINIMAL)
    
    # Headers
    writer.writerow([
        'ID Rappel', 'ID Prêt', 'Nom', 'Prénom', 'Email', 
        'Date d\'envoi', 'Statut', 'Message d\'erreur', 'Dépassement (h)'
    ])
    
    # Données
    for log in logs:
        writer.writerow([
            log['id'],
            log['pret_id'],
            log['nom'] or '',
            log['prenom'] or '',
            log['email'],
            log['sent_at'] or '',
            log['status'],
            log['error_message'] or '',
            log['depassement_heures'] or '',
        ])
    
    return csv_response(output, 'rappels_email')
