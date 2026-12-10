"""FabHome — accès sécurisé : trois niveaux de chiffrement, sans domaine imposé.

Le niveau est enregistré dans ``tls_access.json`` (dossier de données FabHome) :
FabHome ne peut pas redémarrer les conteneurs, il affiche donc les commandes
exactes à coller. Le Caddyfile reste dans le dépôt, sous ``deploy/caddy/``.

Deux points vérifiés sur le terrain et traités ici :

- une adresse en IP ne porte pas de SNI. Caddy reçoit l'IP dans le certificat
  et la présente par défaut (``default_sni``), mais le panneau avertit : un nom
  (mDNS, par exemple ``servlefchr.local``) est plus robuste ;
- les ports 80 et 443 du niveau 3 sont souvent déjà pris. Ils ne sont publiés
  que par ``docker-compose.tls-acme.yml`` et se changent par variable.
"""

import errno
import ipaddress
import json
import os
import re
import socket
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

# Nom affiché, identifiant, variable Compose, décalage du port HTTPS, port HTTP.
# Les ports HTTPS du niveau 2 se suivent : base, base + 1, ... base + 4.
APP_URLS = (
    ('FabHome', 'fabhome', 'FABHOME', 0, '3001'),
    ('Fabtrack', 'fabtrack', 'FABTRACK', 1, '5555'),
    ('PretGo', 'pretgo', 'PRETGO', 2, '5000'),
    ('FabBoard', 'fabboard', 'FABBOARD', 3, '5580'),
    ('FabInventory', 'fabinventory', 'FABINVENTORY', 4, '5590'),
)

DEFAULT_BASE_PORT = 3443
DEFAULT_HTTP_PORT = 80
DEFAULT_HTTPS_PORT = 443
TRUSTED_PROXIES_DEFAULT = '10.83.0.0/16'
# Passerelles vues par les applications quand la requête arrive par Caddy :
# 10.83.0.1 quand les cinq apps partagent le réseau fabsuite (stable), et
# 10.83.1.1 à 10.83.5.1 quand chaque app a son propre projet Docker (bêta).
FIXED_PROXY_GATEWAY = '10.83.0.1'
FIXED_PROXY_GATEWAYS = ('10.83.0.1', '10.83.1.1', '10.83.2.1', '10.83.3.1',
                        '10.83.4.1', '10.83.5.1')

# Suffixes qui ne peuvent pas recevoir de certificat public : ACME exige un
# nom réellement joignable depuis Internet.
NON_PUBLIC_SUFFIXES = (
    '.local', '.lan', '.home', '.internal', '.localhost', '.test',
    '.invalid', '.example', '.localdomain',
)

PORT_STATES = {
    'libre': 'libre',
    'occupe': 'déjà utilisé',
    'inconnu': 'non vérifiable ici',
}

_HOST_RE = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,252})$')
_DOMAIN_RE = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251})\.[A-Za-z]{2,}$')
_EMAIL_RE = re.compile(r'^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,}$')


def _config_path():
    """Chemin lu à chaque appel : le dossier de données peut changer (tests)."""
    return os.path.join(os.environ.get('FABHOME_DATA', 'data'), CONFIG_FILENAME)


def _default_ports():
    return {
        'base': str(DEFAULT_BASE_PORT),
        'http': str(DEFAULT_HTTP_PORT),
        'https': str(DEFAULT_HTTPS_PORT),
    }


def read_config():
    """Configuration enregistrée ; valeurs par défaut si le fichier manque."""
    config = {'mode': DEFAULT_MODE, 'host': '', 'domain': '', 'email': '',
              'ports': _default_ports()}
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
    ports = data.get('ports')
    if isinstance(ports, dict):
        for key in ('base', 'http', 'https'):
            value = ports.get(key)
            if isinstance(value, str) and _parse_port(value) is not None:
                config['ports'][key] = value.strip()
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


def _is_ip(value):
    try:
        ipaddress.ip_address(str(value or '').strip())
    except ValueError:
        return False
    return True


def _is_public_domain(value):
    """Vrai pour un nom qu'une autorité publique peut signer."""
    if not value or _is_ip(value):
        return False
    return not value.lower().endswith(NON_PUBLIC_SUFFIXES)


def _parse_port(value):
    """Entier de port, ou ``None`` si la valeur n'en est pas un."""
    text = str(value or '').strip()
    if not text.isdigit():
        return None
    port = int(text)
    if not 1 <= port <= 65535:
        return None
    return port


def _port_value(value, default):
    port = _parse_port(value)
    return default if port is None else port


def _port_from_form(form, name, default):
    """Port saisi ; ``default`` si le champ est absent ou vide."""
    raw = str(form.get(name) or '').strip()
    if not raw:
        return default
    return _parse_port(raw)


def tls_ports(config):
    """Ports HTTPS du niveau 2, dans l'ordre des applications."""
    base = _port_value(config['ports'].get('base'), DEFAULT_BASE_PORT)
    return {slug: base + offset for _label, slug, _var, offset, _http in APP_URLS}


def http_ports(config):
    """Ports 80 et 443 du niveau 3 (publiés seulement à ce niveau)."""
    return {
        'http': _port_value(config['ports'].get('http'), DEFAULT_HTTP_PORT),
        'https': _port_value(config['ports'].get('https'), DEFAULT_HTTPS_PORT),
    }


def _default_host():
    """Adresse utilisée pour ouvrir FabHome, sans le port."""
    host = (request.host or '').split(':')[0].strip()
    if host in ('', 'localhost', '127.0.0.1', '::1'):
        return ''
    return host


def env_lines(config):
    """Lignes à ajouter au fichier .env pour le niveau choisi."""
    mode = config['mode']
    lines = []
    if mode == 'interne':
        lines.append('TLS_HOST=%s' % (config['host'] or 'adresse-du-serveur'))
    elif mode == 'domaine':
        lines.append('TLS_DOMAIN=%s' % (config['domain'] or 'exemple.org'))
        lines.append('TLS_EMAIL=%s' % (config['email'] or 'admin@exemple.org'))
    else:
        return []
    if mode == 'interne':
        ports = tls_ports(config)
        if ports['fabhome'] != DEFAULT_BASE_PORT:
            for _label, slug, var, _offset, _http in APP_URLS:
                lines.append('TLS_PORT_%s=%d' % (var, ports[slug]))
    else:
        ports = http_ports(config)
        if ports['http'] != DEFAULT_HTTP_PORT:
            lines.append('TLS_HTTP_PORT=%d' % ports['http'])
        if ports['https'] != DEFAULT_HTTPS_PORT:
            lines.append('TLS_HTTPS_PORT=%d' % ports['https'])
    return lines


def commands(config):
    """Commandes shell exactes pour appliquer le niveau."""
    if config['mode'] == 'simple':
        return ['docker compose --profile tls down caddy']
    if config['mode'] == 'domaine':
        return [
            'docker compose -f docker-compose.yml -f docker-compose.tls-acme.yml '
            '--profile tls up -d caddy',
        ]
    return [
        'docker compose -f docker-compose.yml -f docker-compose.tls-interne.yml '
        '--profile tls up -d caddy',
    ]


def ca_commands():
    """Copie du certificat de l'autorité locale, hors du conteneur Caddy."""
    return [
        'docker compose --profile tls cp caddy:/data/caddy/pki/authorities/local/root.crt fabsuite-ca.crt',
    ]


def app_urls(config):
    """Adresse de chaque application pour le niveau choisi."""
    host = config['host'] or 'adresse-du-serveur'
    domain = config['domain'] or 'exemple.org'
    ports = tls_ports(config)
    rows = []
    for label, slug, _var, _offset, http_port in APP_URLS:
        if config['mode'] == 'interne':
            url = 'https://%s:%d' % (host, ports[slug])
        elif config['mode'] == 'domaine':
            url = 'https://%s.%s' % (slug, domain)
        else:
            url = 'http://%s:%s' % (host, http_port)
        rows.append({'name': label, 'url': url})
    return rows


def _trusted_proxy_networks():
    """Réseaux de TRUSTED_PROXIES tels que lus par FabHome au démarrage."""
    networks = []
    raw = str(os.environ.get('TRUSTED_PROXIES') or '')
    for entry in raw.replace(';', ',').split(','):
        entry = entry.strip()
        if not entry:
            continue
        try:
            networks.append(ipaddress.ip_network(entry, strict=False))
        except ValueError:
            continue
    return networks


def trusted_proxies_cover_gateway():
    """Vrai si TRUSTED_PROXIES est absent ou couvre les cinq passerelles.

    Absent, Compose applique son défaut /16, qui couvre ces passerelles. Une
    valeur présente qui en laisse une hors plage ne marche que dans un des
    deux déploiements (stable ou bêta) : elle est signalée. C'est le cas de
    l'ancien contournement (172.16.0.0/12,192.168.0.0/16).
    """
    raw = str(os.environ.get('TRUSTED_PROXIES') or '').strip()
    if not raw:
        return True
    reseaux = _trusted_proxy_networks()
    for texte in FIXED_PROXY_GATEWAYS:
        try:
            gateway = ipaddress.ip_address(texte)
        except ValueError:
            continue
        if not any(gateway in network for network in reseaux):
            return False
    return True


def warnings(config):
    """Avertissements affichés : cas qui marchent malgré tout, ou pas du tout."""
    items = []
    if config['mode'] != 'simple' and not trusted_proxies_cover_gateway():
        items.append(
            "TRUSTED_PROXIES=%s ne couvre pas %s (ni 10.83.1.1 à 10.83.5.1), "
            "l'adresse du proxy sur le réseau fixe : le cookie de session ne "
            "sortira pas en Secure. Sur un serveur Ubuntu, le fichier lu est "
            "fabsuite-ubuntu.env : retirez-y la ligne TRUSTED_PROXIES (le "
            "défaut %s s'applique) ou mettez-la à %s." % (
                os.environ.get('TRUSTED_PROXIES', ''), FIXED_PROXY_GATEWAY,
                TRUSTED_PROXIES_DEFAULT, TRUSTED_PROXIES_DEFAULT)
        )
    host = config['host']
    if config['mode'] == 'interne' and host:
        if _is_ip(host):
            items.append(
                "Adresse en IP : un navigateur n'envoie pas de nom pour une IP. "
                "Caddy met l'IP dans le certificat et la présente par défaut "
                "(default_sni), donc le site s'ouvre ; certains clients anciens "
                "refusent malgré tout. Pour un nom stable, utilisez un nom mDNS "
                "du serveur, par exemple servlefchr.local, puis relancez Caddy."
            )
        elif '.' not in host:
            items.append(
                "Nom court : « %s » n'a pas de point. Il doit être résolu par le "
                "réseau (mDNS, /etc/hosts ou DNS local), sinon le navigateur ne "
                "trouve pas le serveur." % host
            )
    return items


def _runs_in_container():
    """Vrai quand FabHome tourne dans un conteneur : il ne voit pas les ports de l'hôte."""
    if os.path.exists('/.dockerenv'):
        return True
    try:
        with open('/proc/1/cgroup', encoding='utf-8', errors='ignore') as handle:
            text = handle.read()
    except OSError:
        return False
    return 'docker' in text or 'kubepods' in text or 'containerd' in text


def port_state(port):
    """``libre``, ``occupe`` ou ``inconnu`` pour un port de l'hôte.

    Le test ouvre le port comme le fait Docker. Dans un conteneur, le résultat
    ne décrit que le conteneur : il est alors déclaré inconnu plutôt que faux.
    """
    if _runs_in_container():
        return 'inconnu'
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        # Sonde de disponibilite, pas un service : le socket est lie puis
        # ferme aussitot, sans listen ni donnee. Toutes les interfaces sont
        # voulues, parce que Docker publie le port sur 0.0.0.0 : viser une
        # seule adresse annoncerait « libre » un port deja pris ailleurs.
        # Regle CodeQL exclue dans .github/codeql/codeql-config.yml ;
        # tests/test_codeql_config.py refuse toute autre utilisation du motif.
        # codeql[py/bind-socket-all-network-interfaces]
        sock.bind(('', port))
    except OSError as exc:
        if exc.errno in (errno.EACCES, errno.EPERM):
            return 'inconnu'
        return 'occupe'
    finally:
        sock.close()
    return 'libre'


def port_check_commands():
    """Contrôle des ports à lancer sur le serveur, quand FabHome est isolé."""
    return [
        'python3 scripts/tls_ports_check.py',
        "sudo ss -ltnp | grep -E ':(80|443|3443)\\b'",
    ]


def port_rows(config):
    """Ports publiés par le niveau choisi, avec leur état quand il est lisible."""
    rows = []
    if config['mode'] == 'interne':
        ports = tls_ports(config)
        for label, slug, _var, _offset, _http in APP_URLS:
            port = ports[slug]
            rows.append({'label': '%s (HTTPS)' % label, 'port': port,
                         'state': port_state(port)})
    elif config['mode'] == 'domaine':
        ports = http_ports(config)
        for key, label in (('http', 'HTTP (validation ACME)'),
                           ('https', 'HTTPS')):
            port = ports[key]
            rows.append({'label': label, 'port': port,
                         'state': port_state(port)})
    return rows


def _form_config(form, fallback):
    """Valeurs saisies, pour réafficher le formulaire après une erreur."""
    config = dict(fallback, ports=dict(fallback['ports']))
    mode = (form.get('mode') or '').strip()
    if mode in MODES:
        config['mode'] = mode
    for key in ('host', 'domain', 'email'):
        value = form.get(key)
        if isinstance(value, str):
            config[key] = value.strip()[:255]
    for key, field in (('base', 'port_base'), ('http', 'port_http'),
                       ('https', 'port_https')):
        value = form.get(field)
        if isinstance(value, str) and value.strip():
            config['ports'][key] = value.strip()[:10]
    return config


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
    if mode == 'domaine' and _is_ip((form.get('domain') or '').strip()):
        return None, ("Une adresse IP ne peut pas recevoir de certificat public : "
                      "aucune autorité n'en délivre. Utilisez le niveau 2 pour "
                      "une IP, ou un vrai nom de domaine au niveau 3.")
    if mode == 'domaine' and not domain:
        return None, 'Au niveau 3, indiquez le nom de domaine et votre courriel.'
    if mode == 'domaine' and not _is_public_domain(domain):
        return None, ("Au niveau 3, « %s » ne peut pas recevoir de certificat "
                      "public : une autorité des certificats n'en délivre que "
                      "pour un nom réellement joignable depuis Internet. "
                      "Utilisez le niveau 2 pour une IP ou un nom en .local, "
                      "ou un vrai domaine." % domain)
    if mode == 'domaine' and not email:
        return None, "Au niveau 3, indiquez un courriel pour l'autorité des certificats."

    # Champ absent ou vide : on garde le défaut, pour ne pas casser un envoi
    # partiel. Un champ rempli mais illisible est refusé.
    base = _port_from_form(form, 'port_base', DEFAULT_BASE_PORT)
    if base is None:
        return None, ("Le premier port du niveau 2 doit être un nombre entre 1 "
                      "et 65531 (cinq ports à la suite).")
    if base + len(APP_URLS) - 1 > 65535:
        return None, ("Le premier port du niveau 2 est trop haut : cinq ports se "
                      "suivent à partir de là.")
    http_port = _port_from_form(form, 'port_http', DEFAULT_HTTP_PORT)
    if http_port is None:
        return None, 'Le port HTTP du niveau 3 doit être un nombre entre 1 et 65535.'
    https_port = _port_from_form(form, 'port_https', DEFAULT_HTTPS_PORT)
    if https_port is None:
        return None, 'Le port HTTPS du niveau 3 doit être un nombre entre 1 et 65535.'
    if http_port == https_port:
        return None, 'Les ports HTTP et HTTPS du niveau 3 doivent être différents.'

    return {
        'mode': mode,
        'host': host,
        'domain': domain,
        'email': email,
        'ports': {
            'base': str(base),
            'http': str(http_port),
            'https': str(https_port),
        },
    }, ''


@bp.route('/acces-securise', methods=['GET', 'POST'])
@admin_required
def page():
    error = ''
    if request.method == 'POST':
        config, error = _save_from_form(request.form)
        if not error:
            write_config(config)
            return redirect(url_for('tls_access.page', ok='1'))
        # Erreur : réafficher ce qui a été saisi, pas l'ancien fichier.
        config = _form_config(request.form, read_config())
    else:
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
        warnings=warnings(config),
        port_rows=port_rows(config),
        port_states=PORT_STATES,
        port_check_commands=port_check_commands(),
        container_hint=_runs_in_container(),
        message=('Niveau enregistré. Les commandes ci-dessous appliquent le '
                 'changement.') if request.args.get('ok') else '',
        error=error,
    )
