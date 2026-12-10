#!/usr/bin/env python3
"""Contrôle des ports publiés par Caddy (accès HTTPS optionnel).

À lancer sur le serveur, là où tourne Docker :

    python3 scripts/tls_ports_check.py            # 80, 443 et 3443 à 3447
    python3 scripts/tls_ports_check.py 8443 8444  # ports choisis

Sortie : une ligne par port, en français, puis la marche à suivre si un port
est déjà pris. Code de sortie 0 si tout est libre, 1 si un port est occupé,
2 en cas d'argument illisible.
"""

import errno
import socket
import sys

DEFAULT_PORTS = (80, 443, 3443, 3444, 3445, 3446, 3447)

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


def port_state(port):
    """``libre``, ``occupe`` ou ``inconnu`` (droits insuffisants)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(('', port))
    except OSError as exc:
        if exc.errno in (errno.EACCES, errno.EPERM):
            return 'inconnu'
        return 'occupe'
    finally:
        sock.close()
    return 'libre'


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
    busy = []
    for port in ports:
        state = port_state(port)
        label = {'libre': 'libre', 'occupe': 'occupé',
                 'inconnu': 'non vérifiable (droits)'}[state]
        print('  %-24s %5d' % (label, port))
        if state == 'occupe':
            busy.append(port)
    if busy:
        print('')
        print('Port(s) déjà utilisé(s) : %s.' % ', '.join(str(p) for p in busy))
        print(HINT)
        return 1
    print('Tous les ports contrôlés sont libres.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
