"""FabHome — accès sécurisé : trois niveaux de chiffrement, sans domaine imposé.

Le niveau est enregistré dans ``tls_access.json`` (dossier de données FabHome) :
FabHome ne peut pas redémarrer les conteneurs, il affiche donc les commandes
exactes à coller. Le Caddyfile reste dans le dépôt, sous ``deploy/caddy/``.
"""

import json
import os
import re
import tempfile

from flask import Blueprint, redirect, render_template, request, url_for

import models
from fabsuite_core.auth import admin_required
from routes import get_current_profile_id
from routes.launcher import _theme, _theme_preference

bp = Blueprint('tls_access', __name__)

CONFIG_FILENAME = 'tls_access.json'

MODES = ('simple', 'interne', 'domaine')
DEFAULT_MODE = 'simple'
MODE_LABELS = {
    'simple': 'Simple (HTTP, réseau local)',
    'interne': 'Chiffré sans domaine (certificat interne)',
    'domaine': 'Domaine + certificat public (ACME)',
}

# URL publiques de chaque application, dans l'ordre affiché.
APP_URLS = (
    ('FabHome', 'fabhome', '3443', '3001', ''),
    ('Fabtrack', 'fabtrack', '3444', '5555', ''),
    ('PretGo', 'pretgo', '3445', '5000', ''),
    ('FabBoard', 'fabboard', '3446', '5580', ''),
    ('FabInventory', 'fabinventory', '3447', '5590', ''),
)

_HOST_RE = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,252})$')
_DOMAIN_RE = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251})\.[A-Za-z]{2,}$')
_EMAIL_RE = re.compile(r'^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,}$')


def _config_path():
    """Chemin lu à chaque appel : le dossier de données peut changer (tests)."""
    return os.path.join(os.environ.get('FABHOME_DATA', 'data'), CONFIG_FILENAME)


def read_config():
    """Configuration enregistrée ; valeurs par défaut si le fichier manque."""
    config = {'mode': DEFAULT_MODE, 'host': '', 'domain': '', 'email': ''}
    try:
        with open(_config_path(), encoding='utf-8') as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return config
    if not isinstance(data, dict):
        return config
    mode = str(data.get('mode') or DEFAULT_MODE)
    if mode in MODES:
        config['mode'] = mode
    for key in ('host', 'domain', 'email'):
        value = data.get(key)
        if isinstance(value, str):
            config[key] = value.strip()[:255]
    return config


def write_config(config):
    """Écrit la configuration de façon atomique, lisible par le propriétaire seul."""
    directory = os.path.dirname(_config_path()) or '.'
    os.makedirs(directory, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix='.tls_access-', suffix='.tmp', dir=directory)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(config, handle, ensure_ascii=False, indent=2)
            handle.write('\n')
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
        os.replace(tmp_path, _config_path())
    except BaseException:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise


def _clean_host(value):
    """Adresse ou IP du serveur, sans schéma, sans port, sans espace."""
    value = (value or '').strip()
    if not value:
        return ''
    if not _HOST_RE.match(value) or '..' in value:
        return None
    return value


def _clean_domain(value):
    value = (value or '').strip().lower()
    if not value:
        return ''
    if not _DOMAIN_RE.match(value) or '..' in value:
        return None
    return value


def _clean_email(value):
    value = (value or '').strip()
    if not value:
        return ''
    if not _EMAIL_RE.match(value):
        return None
    return value


def _default_host():
    """Adresse utilisée pour ouvrir FabHome, sans le port."""
    host = (request.host or '').split(':')[0].strip()
    if host in ('', 'localhost', '127.0.0.1', '::1'):
        return ''
    return host


def env_lines(config):
    """Lignes à ajouter au fichier .env pour le niveau choisi."""
    mode = config['mode']
    if mode == 'interne':
        return [
            'TLS_HOST=%s' % (config['host'] or 'adresse-du-serveur'),
            'TRUSTED_PROXIES=172.16.0.0/12',
        ]
    if mode == 'domaine':
        return [
            'TLS_DOMAIN=%s' % (config['domain'] or 'exemple.org'),
            'TLS_EMAIL=%s' % (config['email'] or 'admin@exemple.org'),
            'TLS_CADDYFILE=Caddyfile.acme',
            'TRUSTED_PROXIES=172.16.0.0/12',
        ]
    return []


def commands(config):
    """Commandes shell exactes pour appliquer le niveau."""
    if config['mode'] == 'simple':
        return ['docker compose --profile tls down caddy']
    return ['docker compose --profile tls up -d caddy']


def ca_commands():
    """Copie du certificat de l'autorité locale, hors du conteneur Caddy."""
    return [
        'docker compose --profile tls cp caddy:/data/caddy/pki/authorities/local/root.crt fabsuite-ca.crt',
    ]


def app_urls(config):
    """Adresse de chaque application pour le niveau choisi."""
    host = config['host'] or 'adresse-du-serveur'
    domain = config['domain'] or 'exemple.org'
    rows = []
    for label, slug, tls_port, http_port, _suffix in APP_URLS:
        if config['mode'] == 'interne':
            url = 'https://%s:%s' % (host, tls_port)
        elif config['mode'] == 'domaine':
            url = 'https://%s.%s' % (slug, domain)
        else:
            url = 'http://%s:%s' % (host, http_port)
        rows.append({'name': label, 'url': url})
    return rows


def _save_from_form(form):
    mode = (form.get('mode') or '').strip()
    if mode not in MODES:
        return None, 'Niveau inconnu : choisissez Simple, Chiffré sans domaine ou Domaine.'
    host = _clean_host(form.get('host'))
    if host is None:
        return None, ("L'adresse du serveur ne doit contenir que des lettres, des "
                      "chiffres, des points et des tirets, sans port.")
    domain = _clean_domain(form.get('domain'))
    if domain is None:
        return None, ("Le nom de domaine doit ressembler à exemple.org, sans "
                      "http:// ni chemin.")
    email = _clean_email(form.get('email'))
    if email is None:
        return None, 'Le courriel doit ressembler à admin@exemple.org.'
    if mode == 'interne' and not host:
        return None, ("Au niveau 2, indiquez l'adresse ou l'IP du serveur : "
                      "c'est le nom porté par le certificat interne.")
    if mode == 'domaine' and not domain:
        return None, 'Au niveau 3, indiquez le nom de domaine et votre courriel.'
    if mode == 'domaine' and not email:
        return None, "Au niveau 3, indiquez un courriel pour l'autorité des certificats."
    return {'mode': mode, 'host': host, 'domain': domain, 'email': email}, ''


@bp.route('/acces-securise', methods=['GET', 'POST'])
@admin_required
def page():
    error = ''
    if request.method == 'POST':
        config, error = _save_from_form(request.form)
        if not error:
            write_config(config)
            return redirect(url_for('tls_access.page', ok='1'))

    config = read_config()
    if config['mode'] == 'simple' and not config['host']:
        config = dict(config, host=_default_host())
    settings = models.get_settings(get_current_profile_id())
    return render_template(
        'tls_access.html',
        theme=_theme(settings),
        theme_preference=_theme_preference(settings),
        modes=MODES,
        mode_labels=MODE_LABELS,
        config=config,
        env_lines=env_lines(config),
        commands=commands(config),
        ca_commands=ca_commands(),
        app_urls=app_urls(config),
        message=('Niveau enregistré. Les commandes ci-dessous appliquent le '
                 'changement.') if request.args.get('ok') else '',
        error=error,
    )
