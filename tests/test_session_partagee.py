"""Session admin partagée entre les applications (administration locale).

Avec ``FABSUITE_SESSION_SECRET``, les applications signent un même cookie
commun : se connecter sur l'une ouvre les autres, une déconnexion les ferme
toutes, et une réinitialisation du compte admin révoque le cookie périmé sur
chaque application (version de session propre à chacune).

Sans la variable, rien ne change : chaque application garde son cookie.
"""

import json
import os
import re
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FABHOME = os.path.join(ROOT, "FabHome")
sys.path.insert(0, FABHOME)
try:
    import fabsuite_core.auth as auth  # noqa: E402
    from fabsuite_core.auth import admin_required, init_admin_auth  # noqa: E402
finally:
    try:
        sys.path.remove(FABHOME)
    except ValueError:
        pass

from datetime import datetime, timezone  # noqa: E402

from flask import Flask  # noqa: E402

ENV = "FABSUITE_SESSION_SECRET"
HOURS_ENV = "FABSUITE_SHARED_SESSION_HOURS"
SHARED = "secret-partage-suite-de-test-0123456789abcdef"
TEST_PASSWORD = "Test-Local-2026!"


def _make_app(tmpdir, app_name, base_secret=SHARED, must_change=False):
    app = Flask(__name__)
    app.secret_key = base_secret
    app.config["TESTING"] = True

    @app.route("/secret")
    @admin_required
    def secret():
        return "ok"

    @app.route("/parametres")
    @admin_required
    def parametres():
        return "reglages"

    @app.route("/ecrire", methods=["POST"])
    @admin_required
    def ecrire():
        return "ok"

    init_admin_auth(
        app,
        data_dir=tmpdir,
        app_name=app_name,
        admin_zone_paths=("/parametres",),
    )
    ok, message = app.extensions["fabsuite_auth"].reset_password(
        TEST_PASSWORD
    )
    if not ok:
        raise RuntimeError(message)
    path = os.path.join(tmpdir, "admin_auth.json")
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    data["must_change_password"] = must_change
    data["session_version"] = 0
    data.pop("password_changed_at", None)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    return app


class SharedSessionTests(unittest.TestCase):
    def setUp(self):
        self._tmp_a = tempfile.TemporaryDirectory()
        self._tmp_b = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp_a.cleanup)
        self.addCleanup(self._tmp_b.cleanup)
        self.patch = patch.dict(os.environ, {ENV: SHARED, HOURS_ENV: ""})
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.a = _make_app(self._tmp_a.name, "appatest")
        self.b = _make_app(self._tmp_b.name, "appbtest")

    # ── Utilitaires ────────────────────────────────────────────────────────

    def _login(self, app, password=TEST_PASSWORD):
        client = app.test_client()
        response = client.post(
            "/admin/login", data={"username": "admin", "password": password}
        )
        self.assertEqual(response.status_code, 302)
        return client

    def _shared_value(self, client):
        cookie = client.get_cookie(auth.shared_session_cookie_name())
        self.assertIsNotNone(cookie, "le cookie commun doit être posé")
        return cookie.value

    def _send(self, app, value, path="/secret"):
        client = app.test_client()
        client.set_cookie(auth.shared_session_cookie_name(), value)
        return client, client.get(path)

    def _payload(self, client):
        return auth.decode_shared_session(self._shared_value(client))

    def _mint(self, payload):
        return auth.encode_shared_session(payload)

    def _bump(self, tmpdir, when=None):
        path = os.path.join(tmpdir, "admin_auth.json")
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        data["session_version"] = int(data.get("session_version", 0)) + 1
        # Comme le vrai reset (AdminAuth.reset_password, suite_admin) : la
        # date du changement de mot de passe accompagne la nouvelle version.
        stamp = datetime.fromtimestamp(
            time.time() if when is None else when, tz=timezone.utc
        ).isoformat(timespec="microseconds")
        data["password_changed_at"] = stamp
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    def _deleted(self, response):
        for header in response.headers.getlist("Set-Cookie"):
            if header.startswith(auth.shared_session_cookie_name()):
                return "=;" in header or "Max-Age=0" in header
        return False

    # ── Partage ────────────────────────────────────────────────────────────

    def test_le_meme_nom_de_cookie_pour_les_deux_applications(self):
        self.assertTrue(auth.shared_session_cookie_name())
        self.assertEqual(
            self.a.config["SESSION_COOKIE_NAME"],
            "fabsuite_appatest_session",
        )
        self.assertEqual(
            self.b.config["SESSION_COOKIE_NAME"],
            "fabsuite_appbtest_session",
        )

    def test_connexion_sur_a_ouvre_b_sans_mot_de_passe(self):
        client_a = self._login(self.a)
        payload = self._payload(client_a)
        self.assertEqual(payload["u"], "admin")
        self.assertEqual(payload["v"], {"appatest": 0})

        _client_b, response = self._send(self.b, self._shared_value(client_a))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, b"ok")

    def test_b_lie_sa_propre_version_dans_le_cookie(self):
        client_a = self._login(self.a)
        client_b, response = self._send(self.b, self._shared_value(client_a))
        self.assertEqual(response.status_code, 200)
        payload = self._payload(client_b)
        self.assertEqual(payload["v"], {"appatest": 0, "appbtest": 0})

    def test_deconnexion_sur_a_ferme_b(self):
        client_a = self._login(self.a)
        valeur = self._shared_value(client_a)
        client_b, avant = self._send(self.b, valeur)
        self.assertEqual(avant.status_code, 200)

        sortie = client_a.get("/admin/logout")
        self.assertEqual(sortie.status_code, 302)
        self.assertTrue(self._deleted(sortie))
        # Le navigateur a supprimé le cookie commun pour tout l'hôte.
        self.assertIsNone(client_a.get_cookie(auth.shared_session_cookie_name()))

        client_b.delete_cookie(auth.shared_session_cookie_name())
        apres = client_b.get("/secret")
        self.assertEqual(apres.status_code, 302)
        with client_b.session_transaction() as local:
            self.assertNotIn("admin_logged_in", local)

    def test_deconnexion_json_supprime_le_cookie_et_ferme_b(self):
        client_a = self._login(self.a)
        valeur = self._shared_value(client_a)
        client_b, avant = self._send(self.b, valeur)
        self.assertEqual(avant.status_code, 200)

        sortie = client_a.get(
            "/admin/logout?next=/secret",
            headers={"Accept": "application/json"},
        )

        self.assertEqual(sortie.status_code, 200)
        self.assertTrue(sortie.get_json()["ok"])
        self.assertTrue(self._deleted(sortie))
        self.assertIsNone(client_a.get_cookie(auth.shared_session_cookie_name()))

        client_b.delete_cookie(auth.shared_session_cookie_name())
        apres = client_b.get("/secret")
        self.assertEqual(apres.status_code, 302)
        with client_a.session_transaction() as local:
            self.assertNotIn("admin_logged_in", local)

    def test_copie_du_cookie_reste_valide_jusqu_a_expiration(self):
        """Une copie volée survit à la déconnexion : d'où la durée limitée.

        La déconnexion supprime le cookie du navigateur ; un attaquant qui en
        garde une copie reste connecté jusqu'à l'expiration absolue. Le reset
        du compte admin (version de session) est la révocation immédiate.
        """
        client_a = self._login(self.a)
        copie = self._shared_value(client_a)
        client_a.get("/admin/logout")

        _client_b, response = self._send(self.b, copie)
        self.assertEqual(response.status_code, 200)

    def test_cookie_absent_ferme_une_session_locale_marquee(self):
        client = self.b.test_client()
        own = self.b.secret_key
        probe = Flask("probe")
        probe.secret_key = own
        serializer = probe.session_interface.get_signing_serializer(probe)
        value = serializer.dumps(
            {
                "admin_logged_in": True,
                "fabsuite_shared_admin": True,
                "admin_username": "admin",
            }
        )
        client.set_cookie("fabsuite_appbtest_session", value)
        response = client.get("/secret")
        self.assertEqual(response.status_code, 302)
        with client.session_transaction() as local:
            self.assertNotIn("admin_logged_in", local)

    # ── Révocation ─────────────────────────────────────────────────────────

    def test_reset_de_b_revoque_le_cookie_partage(self):
        client_a = self._login(self.a)
        client_b, avant = self._send(self.b, self._shared_value(client_a))
        self.assertEqual(avant.status_code, 200)

        self._bump(self._tmp_b.name)

        client_b2, apres = self._send(self.b, self._shared_value(client_a))
        self.assertEqual(apres.status_code, 302)
        self.assertIn("/admin/login", apres.headers["Location"])
        self.assertTrue(self._deleted(apres))
        with client_b2.session_transaction() as local:
            self.assertNotIn("admin_logged_in", local)

    def test_reset_avant_la_connexion_ouverte_par_le_cookie_partage(self):
        """Un reset des cinq apps suivi d'une connexion en ouvre une autre.

        Le cookie porte l'identité admin et sa date d'émission : une application
        sans version dans le cookie est liée si son dernier changement de mot
        de passe est antérieur à cette émission.
        """
        self._bump(self._tmp_b.name, when=time.time() - 60)
        client_a = self._login(self.a)
        client_b, response = self._send(self.b, self._shared_value(client_a))
        self.assertEqual(response.status_code, 200)
        payload = self._payload(client_b)
        self.assertEqual(payload["v"], {"appatest": 0, "appbtest": 1})

    def test_reset_apres_la_connexion_refuse_le_cookie_partage(self):
        """Une application réinitialisée après la connexion refuse le cookie."""
        client_a = self._login(self.a)
        self._bump(self._tmp_b.name, when=time.time() + 60)
        client_b, response = self._send(self.b, self._shared_value(client_a))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])
        self.assertTrue(self._deleted(response))

    def test_reset_sans_date_connue_refuse_le_cookie_partage(self):
        """Sans horodatage exploitable, le refus reste la règle sûre."""
        path = os.path.join(self._tmp_b.name, "admin_auth.json")
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        data["session_version"] = 1
        data.pop("password_changed_at", None)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        client_a = self._login(self.a)
        _client_b, response = self._send(self.b, self._shared_value(client_a))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])

    def test_nouvelle_connexion_apres_reset_ouvre_les_deux(self):
        self._bump(self._tmp_b.name, when=time.time() - 60)
        client_a = self._login(self.a)
        client_b, response = self._send(self.b, self._shared_value(client_a))
        self.assertEqual(response.status_code, 200)

        # Un second reset de b, postérieur à la connexion, révoque le cookie.
        self._bump(self._tmp_b.name, when=time.time() + 60)
        client_b2, response = self._send(self.b, self._shared_value(client_b))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])

        client_b_login = self._login(self.b)
        # b a sa propre session ; le cookie qu'il pose contient sa version.
        client_b3, response = self._send(
            self.b, self._shared_value(client_b_login)
        )
        self.assertEqual(response.status_code, 200)

    def test_date_du_changement_de_mot_de_passe_lue_en_secondes_et_microsecondes(self):
        with tempfile.TemporaryDirectory() as dossier:
            store = auth.AdminAuth(dossier)
            store.reset_password("mot-de-passe-test")
            with open(store.path, encoding="utf-8") as handle:
                data = json.load(handle)
            self.assertRegex(
                data["password_changed_at"], r"\.\d{6}\+00:00$"
            )
            self.assertGreater(store.credential_changed_at(), 0)
            # Ancien fichier sans microsecondes ni fuseau : lu en UTC.
            data["password_changed_at"] = "2026-12-16T10:00:00"
            with open(store.path, "w", encoding="utf-8") as handle:
                json.dump(data, handle)
            self.assertEqual(
                store.credential_changed_at(),
                datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc).timestamp(),
            )
            # Valeur illisible : 0, le cookie est alors refusé (fail-closed).
            data["password_changed_at"] = "pas-une-date"
            with open(store.path, "w", encoding="utf-8") as handle:
                json.dump(data, handle)
            self.assertEqual(store.credential_changed_at(), 0.0)

    def test_cookie_partage_retire_garde_le_jeton_csrf_pour_la_connexion(self):
        """Session partagée fermée : l'écriture demande la connexion, pas un 403 CSRF."""
        self.a.config["TESTING"] = False
        try:
            client = self.a.test_client()
            page = client.get("/admin/login").get_data(as_text=True)
            jeton_connexion = re.search(
                r'name="_csrf_token" value="([^"]+)"', page
            ).group(1)
            response = client.post(
                "/admin/login",
                data={
                    "username": "admin",
                    "password": TEST_PASSWORD,
                    "_csrf_token": jeton_connexion,
                },
            )
            self.assertEqual(response.status_code, 302)
            with client.session_transaction() as local:
                token = local.get("_csrf_token")
                if not token:
                    local["_csrf_token"] = "jeton-de-page"
                    token = "jeton-de-page"
            # Une autre application a supprimé le cookie commun du navigateur.
            client.delete_cookie(auth.shared_session_cookie_name())
            refus = client.post("/ecrire", headers={"X-CSRF-Token": token})
            self.assertEqual(refus.status_code, 302)
            self.assertIn("/admin/login", refus.headers["Location"])
            with client.session_transaction() as local:
                self.assertNotIn("admin_logged_in", local)
                self.assertEqual(local.get("_csrf_token"), token)
            # La protection CSRF reste stricte : un mauvais jeton est refusé.
            mauvais = client.post(
                "/ecrire", headers={"X-CSRF-Token": "autre-jeton"}
            )
            self.assertEqual(mauvais.status_code, 403)
        finally:
            self.a.config["TESTING"] = True

    # ── Signature et périmètre du secret ───────────────────────────────────

    def test_cookie_signature_par_une_autre_cle_refuse(self):
        client_a = self._login(self.a)
        valeur = self._shared_value(client_a)
        autre = tempfile.TemporaryDirectory()
        self.addCleanup(autre.cleanup)
        with patch.dict(os.environ, {ENV: "un-autre-secret-de-suite-0123456789"}):
            app_c = _make_app(autre.name, "appatest")
            _client, response = self._send(app_c, valeur)
        self.assertEqual(response.status_code, 302)

    def test_cookie_falsifie_refuse(self):
        client_a = self._login(self.a)
        encoded, signature = self._shared_value(client_a).rsplit(".", 1)
        # Un caractère du contenu change : la signature ne correspond plus.
        milieu = len(encoded) // 2
        remplacement = "A" if encoded[milieu] != "A" else "B"
        falsifie = encoded[:milieu] + remplacement + encoded[milieu + 1:] + "." + signature
        _client, response = self._send(self.b, falsifie)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])

    def test_deux_secrets_donnent_deux_noms_de_cookie(self):
        premier = auth.shared_session_cookie_name()
        with patch.dict(os.environ, {ENV: "secret-beta-0123456789abcdef"}):
            second = auth.shared_session_cookie_name()
        self.assertNotEqual(premier, second)

    # ── Durée de vie ───────────────────────────────────────────────────────

    def test_duree_par_defaut_24_heures(self):
        self.assertEqual(auth.SHARED_SESSION_DEFAULT_HOURS, 24)
        self.assertEqual(auth._shared_max_age_seconds(), 24 * 3600)

    def test_cookie_trop_ancien_refuse(self):
        client_a = self._login(self.a)
        payload = self._payload(client_a)
        payload["iat"] = time.time() - 25 * 3600
        payload["l"] = time.time()
        _client, response = self._send(self.b, self._mint(payload))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])

    def test_cookie_inactif_refuse(self):
        client_a = self._login(self.a)
        payload = self._payload(client_a)
        payload["l"] = time.time() - 25 * 3600
        _client, response = self._send(self.b, self._mint(payload))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])

    def test_activite_ravive_le_cookie(self):
        client_a = self._login(self.a)
        payload = self._payload(client_a)
        payload["l"] = time.time() - 30 * 60
        client_b, response = self._send(self.b, self._mint(payload))
        self.assertEqual(response.status_code, 200)
        rafraichi = auth.decode_shared_session(self._shared_value(client_b))
        self.assertGreater(rafraichi["l"], time.time() - 60)

    # ── Changement de mot de passe obligatoire ─────────────────────────────

    def test_changement_force_du_fichier_local_s_applique(self):
        """Le fichier de l'application impose le changement, pas le cookie."""
        autre = tempfile.TemporaryDirectory()
        self.addCleanup(autre.cleanup)
        app_c = _make_app(autre.name, "appctest", must_change=True)
        client_a = self._login(self.a)
        _client_c, response = self._send(
            app_c, self._shared_value(client_a), path="/secret"
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/password", response.headers["Location"])

    def test_changement_de_mot_de_passe_ne_force_pas_les_autres(self):
        """Une application dont le mot de passe est choisi ne le redemande pas."""
        client_a = self._login(self.a)
        # Agent simule : le changement porte la nouvelle version de l'app A.
        # Le parcours complet des cinq apps a ses propres tests.
        succes = {
            "ok": True,
            "results": [{"app": "appatest", "session_version": 1}],
            "failed": [],
            "error": "",
        }
        with patch(
            "fabsuite_core.auth.suite_password.change_admin_password",
            return_value=succes,
        ):
            change = client_a.post(
            "/admin/password",
            data={
                "current_password": TEST_PASSWORD,
                "new_password": "nouveaupass",
                "confirm_password": "nouveaupass",
            },
            )
        self.assertEqual(change.status_code, 200)
        payload = self._payload(client_a)
        self.assertEqual(payload["v"]["appatest"], 1)

        _client_b, response = self._send(
            self.b, self._shared_value(client_a), path="/secret"
        )
        self.assertEqual(response.status_code, 200)

    def test_session_partagee_ouvre_les_reglages_puis_se_reverrouille(self):
        client_a = self._login(self.a)
        client_b, response = self._send(
            self.b, self._shared_value(client_a), path="/parametres"
        )
        # Une seule identification suffit : la session partagée ouvre les
        # réglages de b pendant la fenêtre de 30 minutes.
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, b"reglages")

        # Passé le délai, les réglages redemandent le mot de passe : la
        # session locale et le cookie commun vieillissent ensemble.
        with client_b.session_transaction() as local:
            local["admin_unlocked_at"] = time.time() - 31 * 60
        payload = self._payload(client_b)
        payload["iat"] = time.time() - 31 * 60
        payload["a"] = time.time() - 31 * 60
        client_b.set_cookie(
            auth.shared_session_cookie_name(), self._mint(payload)
        )
        verrou = client_b.get("/parametres")
        self.assertEqual(verrou.status_code, 302)
        self.assertIn("/admin/unlock", verrou.headers["Location"])
        ouverture = client_b.post(
            "/admin/unlock", data={"password": TEST_PASSWORD, "next": "/parametres"}
        )
        self.assertEqual(ouverture.status_code, 302)
        self.assertEqual(client_b.get("/parametres").status_code, 200)

    def test_confirmation_admin_survit_a_la_session_locale_reconstruite(self):
        """Le cookie commun porte le déverrouillage admin, borné à 30 min.

        Une session locale perdue (cookie écrasé ou nettoyé) est reconstruite
        depuis le cookie commun. Sans l'horodatage ``a``, le déverrouillage
        retombait sur l'heure de connexion : après 30 min, le mot de passe
        était redemandé à chaque écriture malgré la confirmation.
        """
        maintenant = time.time()
        client_a = self._login(self.a)
        payload = self._payload(client_a)
        self.assertIn("a", payload)
        self.assertGreater(payload["a"], maintenant - 5)

        # Connexion ancienne (31 min), session locale de B absente : le
        # déverrouillage est expiré et la demande revient.
        ancien = dict(payload)
        ancien["iat"] = maintenant - 31 * 60
        ancien["a"] = maintenant - 31 * 60
        ancien["l"] = maintenant
        client_b, verrou = self._send(
            self.b, self._mint(ancien), path="/parametres"
        )
        self.assertEqual(verrou.status_code, 302)
        self.assertIn("/admin/unlock", verrou.headers["Location"])

        # Le mot de passe ressaisi sur B ouvre la fenêtre ; le cookie commun
        # publie ce nouveau déverrouillage sans changer l'heure de connexion.
        ouverture = client_b.post(
            "/admin/unlock", data={"password": TEST_PASSWORD, "next": "/parametres"}
        )
        self.assertEqual(ouverture.status_code, 302)
        partage = self._payload(client_b)
        self.assertAlmostEqual(partage["iat"], ancien["iat"])
        self.assertGreater(partage["a"], maintenant - 5)

        # Session locale effacée : seul le cookie commun reste. La page des
        # réglages s'ouvre quand même pendant la fenêtre.
        client_b2 = self.b.test_client()
        client_b2.set_cookie(
            auth.shared_session_cookie_name(), self._shared_value(client_b)
        )
        page = client_b2.get("/parametres")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.data, b"reglages")
        with client_b2.session_transaction() as local:
            self.assertGreater(
                local.get("admin_unlocked_at") or 0, maintenant - 5
            )

        # Passé 30 min depuis le déverrouillage, la demande revient même avec
        # le cookie commun : la fenêtre n'est pas rallongée.
        expire = dict(partage)
        expire["a"] = maintenant - 31 * 60
        expire["iat"] = maintenant - 31 * 60
        expire["l"] = maintenant
        _client_b3, verrou2 = self._send(
            self.b, self._mint(expire), path="/parametres"
        )
        self.assertEqual(verrou2.status_code, 302)
        self.assertIn("/admin/unlock", verrou2.headers["Location"])

    def test_cookie_ne_porte_aucun_mot_de_passe_ni_hash(self):
        client_a = self._login(self.a)
        valeur = self._shared_value(client_a)
        self.assertNotIn("1234", valeur)
        self.assertNotIn("scrypt", valeur)
        payload = auth.decode_shared_session(valeur)
        self.assertEqual(set(payload), {"u", "v", "iat", "l", "n", "a"})

    # ── Mode inactif et SSO ────────────────────────────────────────────────

    def test_sans_secret_rien_ne_change(self):
        with patch.dict(os.environ, {ENV: ""}):
            client = self.a.test_client()
            response = client.post(
                "/admin/login", data={"username": "admin", "password": TEST_PASSWORD}
            )
            self.assertEqual(response.status_code, 302)
            entetes = response.headers.getlist("Set-Cookie")
            self.assertFalse(
                [
                    header
                    for header in entetes
                    if header.startswith(auth.SHARED_SESSION_COOKIE_PREFIX)
                ]
            )
            self.assertFalse(auth.shared_session_enabled())
            self.assertEqual(auth.shared_session_cookie_name(), "")

    def test_session_sso_non_marquee_ne_pose_aucun_cookie(self):
        client = self.a.test_client()
        with client.session_transaction() as local:
            local["admin_logged_in"] = True
            local["oidc_sub"] = "utilisateur-1"
        response = client.get("/secret")
        self.assertEqual(response.status_code, 200)
        noms = [header.split("=")[0] for header in response.headers.getlist("Set-Cookie")]
        self.assertNotIn(auth.shared_session_cookie_name(), noms)
        with client.session_transaction() as local:
            self.assertTrue(local["admin_logged_in"])

    def test_mode_sso_ignore_le_cookie_commun(self):
        """FabDesk actif : le cookie commun n'ouvre rien et ne ferme rien."""
        client_a = self._login(self.a)
        valeur = self._shared_value(client_a)
        with patch.dict(os.environ, {"FABSUITE_OIDC_ENABLED": "1"}):
            client_b, response = self._send(self.b, valeur)
            self.assertEqual(response.status_code, 302)
            self.assertIn("/admin/login", response.headers["Location"])
            with client_b.session_transaction() as local:
                self.assertNotIn("admin_logged_in", local)

            sso = self.b.test_client()
            with sso.session_transaction() as local:
                local["admin_logged_in"] = True
                local["oidc_sub"] = "utilisateur-1"
            page = sso.get("/secret")
            self.assertEqual(page.status_code, 200)
            with sso.session_transaction() as local:
                self.assertEqual(local["oidc_sub"], "utilisateur-1")

    def test_domaine_public_repris_pour_le_cookie(self):
        """Niveau 3 : le cookie couvre les cinq noms du domaine."""
        with patch.dict(os.environ, {"FABSUITE_DOMAINE": "exemple.org"}):
            client = self.a.test_client()
            response = client.post(
                "/admin/login", data={"username": "admin", "password": TEST_PASSWORD}
            )
        entetes = [
            header
            for header in response.headers.getlist("Set-Cookie")
            if header.startswith(auth.shared_session_cookie_name())
        ]
        self.assertTrue(entetes)
        self.assertIn("Domain=exemple.org", entetes[0])

    def test_cookie_secure_quand_https(self):
        with patch.dict(os.environ, {"COOKIE_SECURE": "1"}):
            client = self.a.test_client()
            response = client.post(
                "/admin/login", data={"username": "admin", "password": TEST_PASSWORD}
            )
        entetes = [
            header
            for header in response.headers.getlist("Set-Cookie")
            if header.startswith(auth.shared_session_cookie_name())
        ]
        self.assertTrue(entetes)
        self.assertIn("Secure", entetes[0])
        self.assertIn("HttpOnly", entetes[0])
        self.assertIn("SameSite=Lax", entetes[0])


if __name__ == "__main__":
    unittest.main()
