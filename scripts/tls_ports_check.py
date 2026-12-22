#!/usr/bin/env python3
"""Contrôle des ports publiés par Caddy (accès HTTPS optionnel).

À lancer sur le serveur, là où tourne Docker :

    python3 scripts/tls_ports_check.py            # 80, 443 et 3443 à 3447
    python3 scripts/tls_ports_check.py 8443 8444  # ports choisis

Sortie : une ligne par port, en français, puis la marche à suivre.
Codes de sortie :
    0  tous les ports sont libres ;
    1  au moins un port est occupé (action nécessaire) ;
    2  argument illisible ;
    3  contrôle incomplet : au moins un port n'a pas pu être vérifié faute de
       droits. Un port non vérifiable n'est jamais annoncé libre.
"""

import errno
import socket
import sys
from pathlib import Path

_RACINE = Path(__file__).resolve().parent.parent
if str(_RACINE) not in sys.path:
    sys.path.insert(0, str(_RACINE))
import fabsuite_modes as modes  # noqa: E402

DEFAULT_PORTS = (
    80,
    443,
    *(app["tls_port"] for app in modes.APPS),
)

# /proc/net/tcp et tcp6 sont lisibles sans droits et listent tous les sockets
# TCP de la machine, y compris ceux qu'un bind non privilégié ne peut pas
# tester (ports 80 et 443). Un port qui y figure est déjà lié.
PROC_NET_FILES = ('/proc/net/tcp', '/proc/net/tcp6')

HINT = """\
Un port occupé empêche Caddy de démarrer (message Docker « failed to bind host
port »). Deux solutions :
  - libérer le port : arrêter le service qui l'utilise ;
  - le décaler par variable dans .env, par exemple
      TLS_HTTP_PORT=18080  TLS_HTTPS_PORT=18443
      TLS_PORT_FABHOME=13443 … TLS_PORT_FABINVENTORY=13447
    puis relancer la commande du niveau choisi.
Détail : docs/ACCES_TLS.md
"""

RIGHTS_HINT = """\
Un port non vérifiable ne peut pas être prouvé libre : le script ne le dira
jamais. Les droits manquants portent sur les ports inférieurs à 1024.

Pour identifier le processus sans saisir de mot de passe, autorisez seulement
`ss` et `lsof` dans un fichier sudoers (votre_utilisateur à adapter) :

    votre_utilisateur ALL=(root) NOPASSWD: /usr/bin/ss -ltn, /usr/bin/ss -ltnp, /usr/bin/lsof -nP -iTCP -sTCP:LISTEN

    sudo visudo -cf /etc/sudoers.d/fabsuite-ports
    sudo -n ss -ltnp

Détail : docs/ACCES_TLS.md
"""

LABELS = {
    'libre': 'libre',
    'occupe': 'occupé',
    'inconnu': 'non vérifiable (droits)',
}


def bound_ports(proc_net_files=PROC_NET_FILES):
    """Ports TCP déjà liés sur cette machine, lus dans /proc/net/tcp*.

    Aucun droit particulier n'est nécessaire. Un fichier absent ou illisible
    est ignoré : le bind reste alors la seule preuve.
    """
    ports = set()
    for path in proc_net_files:
        try:
            with open(path, encoding='ascii', errors='ignore') as handle:
                next(handle, None)  # ligne d'en-tête
                for line in handle:
                    fields = line.split()
                    if len(fields) < 2 or ':' not in fields[1]:
                        continue
                    port_hex = fields[1].rsplit(':', 1)[1]
                    try:
                        ports.add(int(port_hex, 16))
                    except ValueError:
                        continue
        except OSError:
            continue
    return ports


def bind_state(port):
    """``libre``, ``occupe`` ou ``inconnu`` (droits insuffisants)."""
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


def port_state(port, bound=None):
    """État d'un port, avec les ports déjà liés comme première preuve."""
    if bound is None:
        bound = bound_ports()
    if port in bound:
        return 'occupe'
    return bind_state(port)


def parse_ports(argv):
    if not argv:
        return list(DEFAULT_PORTS)
    ports = []
    for value in argv:
        if not value.isdigit() or not 1 <= int(value) <= 65535:
            print('Port illisible : %s' % value, file=sys.stderr)
            return None
        ports.append(int(value))
    return ports


def main(argv):
    ports = parse_ports(argv)
    if ports is None:
        return 2
    print('Contrôle des ports sur cette machine :')
    bound = bound_ports()
    busy = []
    unknown = []
    for port in ports:
        state = port_state(port, bound)
        print('  %-26s %5d' % (LABELS[state], port))
        if state == 'occupe':
            busy.append(port)
        elif state == 'inconnu':
            unknown.append(port)
    if busy:
        print('')
        print('Port(s) déjà utilisé(s) : %s.' % ', '.join(str(p) for p in busy))
        print(HINT)
    if unknown:
        print('')
        print('Contrôle incomplet : port(s) %s non vérifiable(s) faute de '
              'droits.' % ', '.join(str(p) for p in unknown))
        print(RIGHTS_HINT)
    if busy:
        return 1
    if unknown:
        return 3
    print('Tous les ports contrôlés sont libres.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
