#!/usr/bin/env python3
"""Verifie le drapeau Secure des cookies d'une application FabLab Suite.

Usage :
    python3 scripts/verifier_cookie_secure.py --url https://serveur:3443/ --insecure
    python3 scripts/verifier_cookie_secure.py --url https://serveur:3443/admin/login \\
        --url https://serveur:3444/admin/login --insecure

Codes de sortie :
    0  au moins un cookie vu, tous portent Secure ;
    1  au moins un cookie ne porte pas Secure ;
    3  aucun cookie visible (page sans session, verification impossible) ;
    2  erreur reseau ou argument.
"""

import argparse
import ssl
import sys
import urllib.error
import urllib.request


def cookies_secure(headers):
    """Liste (nom, secure) des Set-Cookie d'une reponse."""
    trouves = []
    for brut in headers.get_all("Set-Cookie") or []:
        morceaux = [m.strip() for m in brut.split(";")]
        nom = morceaux[0].split("=", 1)[0].strip()
        attributs = {m.lower() for m in morceaux[1:]}
        trouves.append((nom, "secure" in attributs))
    return trouves


def verifier(url, insecure, timeout):
    contexte = ssl._create_unverified_context() if insecure else None
    requete = urllib.request.Request(
        url, headers={"User-Agent": "fabsuite-cookie-check/1"}
    )
    with urllib.request.urlopen(requete, timeout=timeout, context=contexte) as reponse:
        return reponse.status, cookies_secure(reponse.headers)


def main(argv=None):
    parseur = argparse.ArgumentParser(
        description="Verifie que les cookies d'une page FabLab Suite portent Secure."
    )
    parseur.add_argument(
        "--url", action="append", required=True,
        help="URL a interroger (repetable). Exemple : https://serveur:3443/admin/login",
    )
    parseur.add_argument(
        "--insecure", action="store_true",
        help="Accepte le certificat interne de Caddy (ne verifie pas la chaine).",
    )
    parseur.add_argument("--timeout", type=float, default=10.0)
    args = parseur.parse_args(argv)

    vus = 0
    sans_secure = 0
    for url in args.url:
        try:
            statut, cookies = verifier(url, args.insecure, args.timeout)
        except (urllib.error.URLError, ssl.SSLError, TimeoutError) as erreur:
            print("[cookie] %s -> ERREUR: %s" % (url, erreur))
            return 2
        print("[cookie] %s -> HTTP %s" % (url, statut))
        if not cookies:
            print("[cookie]   aucun Set-Cookie (page sans session ?)")
            continue
        for nom, secure in cookies:
            vus += 1
            if not secure:
                sans_secure += 1
            print("[cookie]   %s secure=%s" % (nom, "oui" if secure else "non"))

    if vus == 0:
        print("[cookie] RESULTAT: aucun cookie vu, verification impossible.")
        return 3
    if sans_secure:
        print("[cookie] RESULTAT: %d cookie(s) sans Secure." % sans_secure)
        return 1
    print("[cookie] RESULTAT: %d cookie(s), tous Secure." % vus)
    return 0


if __name__ == "__main__":
    sys.exit(main())
