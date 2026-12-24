"""Contrat FabSuite : copies de `fabsuite_core` et manifestes des applications.

Chaque application embarque sa propre copie de `fabsuite_core`. Ces tests
verifient que les copies ne divergent pas et que chaque manifeste declare les
cles attendues avec la version du code.

Flask doit etre installe : `fabsuite_core/identity.py` et `profile.py`
l'importent au chargement, et le contrat charge ces modules reels.

Le fichier ne suit pas le motif `test_*.py` (comme FabHome/tests/contract_fabsuite.py) :
il s'execute explicitement avec
    python3 -m unittest discover -s tests -p 'contract_*.py' -v
"""
import ast
import hashlib
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APPS = ("Fabtrack", "FabBoard", "PretGo", "FabHome")
# FabInventory est un projet imbriqué : sa copie de `fabsuite_core` vit sous
# `FabInventory/FabInventory/`. Les cinq copies doivent rester identiques.
CORE_APPS = APPS + ("FabInventory/FabInventory",)
MANIFEST_ROUTES = (
    "/api/fabsuite/manifest",
    "/api/fabsuite/health",
    "/api/fabsuite/widget/<widget_id>",
    "/api/fabsuite/notifications",
)
REQUIRED_MANIFEST_ARGS = ("app_id", "name", "version", "description")


def core_files(app: str) -> dict[str, str]:
    """Empreintes des fichiers partages de fabsuite_core pour une application.

    Tous les fichiers comptent, pas seulement les modules Python : le
    selecteur de profil embarque aussi son gabarit, son CSS et son JS, qui
    doivent rester identiques dans les cinq copies.
    """
    core = ROOT / app / "fabsuite_core"
    digests = {}
    for path in sorted(core.rglob("*")):
        if not path.is_file():
            continue
        if "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        relatif = path.relative_to(core).as_posix()
        if relatif == "VERSION":
            digests[relatif] = path.read_text(encoding="utf-8").strip()
        else:
            digests[relatif] = hashlib.sha256(path.read_bytes()).hexdigest()
    return digests


def app_init_source(app: str) -> str:
    return (ROOT / app / "routes" / "__init__.py").read_text(encoding="utf-8")


def manifest_call(app: str) -> ast.Call:
    """Appel create_fabsuite_blueprint(...) dans l'application."""
    tree = ast.parse(app_init_source(app))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id == "create_fabsuite_blueprint":
                return node
    raise AssertionError(f"{app} : aucun appel à create_fabsuite_blueprint")


def app_version_constant(app: str) -> str | None:
    tree = ast.parse(app_init_source(app))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "APP_VERSION":
                    if isinstance(node.value, ast.Constant):
                        return str(node.value.value)
    return None


class FabsuiteCoreCopiesTests(unittest.TestCase):
    def test_les_copies_de_fabsuite_core_sont_identiques(self):
        reference_app = APPS[0]
        reference = core_files(reference_app)
        self.assertTrue(reference, f"{reference_app} : fabsuite_core introuvable")

        for app in CORE_APPS[1:]:
            with self.subTest(app=app):
                self.assertEqual(
                    core_files(app), reference,
                    f"{app}/fabsuite_core diverge de {reference_app}/fabsuite_core",
                )

    def test_endpoints_fabsuite_declares(self):
        manifest_source = (ROOT / APPS[0] / "fabsuite_core" / "manifest.py").read_text(encoding="utf-8")
        for route in MANIFEST_ROUTES:
            with self.subTest(route=route):
                self.assertIn(route, manifest_source)


def _pretgo_client_module():
    """Charge le client commun depuis une copie vendored, sans réseau."""
    path = ROOT / "FabBoard" / "fabsuite_core" / "pretgo_client.py"
    spec = importlib.util.spec_from_file_location("_fabsuite_pretgo_contract", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


PRETGO = _pretgo_client_module()


class PretGoClientContractTests(unittest.TestCase):
    """Le client commun doit distinguer frais, cache et indisponible."""

    TOURNEE = {
        "date": "2026-12-07",
        "at": "10:30",
        "sort_mode": "salle",
        "count": 2,
        "total": 4,
        "truncated": True,
        "stops": [],
        "mode": "instant",
        "tournee_minutes": 45,
        "pause_notice": {"active": False, "count": 0, "total": 4},
    }
    MENUS = {
        "week_start": "2026-12-07",
        "week_end": "2026-12-13",
        "days": [{"date": "2026-12-07", "meals": []}],
    }

    def setUp(self):
        self.now = 1000.0
        self.calls = []
        self.response = (200, self.TOURNEE, "")

        def transport(url, headers, timeout):
            self.calls.append((url, dict(headers), timeout))
            return self.response

        self.client = PRETGO.PretGoClient(
            "http://pretgo:5000/",
            "jeton-secret",
            timeout=2,
            cache_ttl=60,
            stale_ttl=3600,
            transport=transport,
            clock=lambda: self.now,
        )

    def test_tournee_envoie_le_jeton_et_ne_reessaie_pas(self):
        result = self.client.get_tournee(date="2026-12-07", tri="salle")

        self.assertEqual(result.state, PRETGO.STATE_FRESH)
        self.assertTrue(result.ok)
        self.assertEqual(len(self.calls), 1)
        url, headers, timeout = self.calls[0]
        self.assertEqual(
            url,
            "http://pretgo:5000/api/fabsuite/tournee?date=2026-12-07&tri=salle",
        )
        self.assertEqual(headers["Authorization"], "Bearer jeton-secret")
        self.assertEqual(timeout, 2)

    def test_tournee_instantane_par_defaut_et_duree_optionnelle(self):
        result = self.client.get_tournee(
            date="2026-12-07",
            duration=60,
            day_start="09:00",
            day_end="12:00",
        )

        self.assertTrue(result.ok)
        url = self.calls[0][0]
        self.assertIn("date=2026-12-07", url)
        self.assertIn("duree=60", url)
        self.assertIn("debut=09%3A00", url)
        self.assertIn("fin=12%3A00", url)
        # Aucun parametre de mode : c'est l'API qui decide du defaut instantane.
        self.assertNotIn("mode=", url)

    def test_tournee_avec_mode_inconnu_est_invalide(self):
        self.response = (200, {**self.TOURNEE, "mode": "planning"}, "")

        result = self.client.get_tournee(date="2026-12-07")

        self.assertEqual(result.state, PRETGO.STATE_UNAVAILABLE)
        self.assertEqual(result.code, "invalid_response")

    def test_cache_frais_evite_un_second_appel(self):
        first = self.client.get_tournee(date="2026-12-07")
        self.now += 30
        second = self.client.get_tournee(date="2026-12-07")

        self.assertEqual(len(self.calls), 1)
        self.assertEqual(first.state, PRETGO.STATE_FRESH)
        self.assertEqual(second.state, PRETGO.STATE_FRESH)
        self.assertTrue(second.from_cache)
        self.assertEqual(second.age_seconds, 30)
        self.assertEqual(second.data, first.data)

    def test_repli_sur_la_derniere_donnee_avec_son_age(self):
        self.client.get_tournee(date="2026-12-07")
        self.now += 120
        self.response = (None, None, "timed out")

        result = self.client.get_tournee(date="2026-12-07")

        self.assertEqual(result.state, PRETGO.STATE_CACHE)
        self.assertTrue(result.ok)
        self.assertTrue(result.from_cache)
        self.assertEqual(result.code, "timeout")
        self.assertEqual(result.age_seconds, 120)
        self.assertEqual(result.data["count"], 2)
        self.assertIn("Dernière donnée connue", result.warning)

    def test_indisponible_sans_cache(self):
        self.response = (None, None, "connexion refusée")

        result = self.client.get_tournee(date="2026-12-07")

        self.assertEqual(result.state, PRETGO.STATE_UNAVAILABLE)
        self.assertFalse(result.ok)
        self.assertIsNone(result.data)
        self.assertEqual(result.code, "unreachable")

    def test_jeton_refuse_est_explicite(self):
        self.response = (401, {"code": "unauthorized", "error": "jeton refusé"}, "HTTP 401")

        result = self.client.get_menus()

        self.assertEqual(result.state, PRETGO.STATE_UNAVAILABLE)
        self.assertEqual(result.code, "unauthorized")
        self.assertEqual(result.status, 401)

    def test_menu_interdit_est_explicite(self):
        self.response = (
            403,
            {"code": "menu_forbidden", "error": "Menus non autorisés pour ce compte."},
            "HTTP 403",
        )

        result = self.client.get_menus()

        self.assertEqual(result.state, PRETGO.STATE_UNAVAILABLE)
        self.assertEqual(result.code, "menu_forbidden")
        self.assertEqual(result.status, 403)
        self.assertIn("non autorisés", result.error)

    def test_menus_ne_demande_jamais_la_semaine_suivante(self):
        self.response = (200, self.MENUS, "")

        result = self.client.get_menus()

        self.assertEqual(result.state, PRETGO.STATE_FRESH)
        self.assertEqual(len(self.calls), 1)
        url = self.calls[0][0]
        self.assertEqual(url, "http://pretgo:5000/api/fabsuite/menus")
        self.assertNotIn("week", url)
        self.assertNotIn("next", url)

    def test_configuration_absente_ne_contacte_pas_le_reseau(self):
        client = PRETGO.PretGoClient("http://pretgo:5000", "", transport=self._fail)

        result = client.get_tournee(date="2026-12-07")

        self.assertEqual(result.state, PRETGO.STATE_UNAVAILABLE)
        self.assertEqual(result.code, "not_configured")

    def _fail(self, *args, **kwargs):  # pragma: no cover - ne doit pas être appelé
        raise AssertionError("le transport ne doit pas être appelé")

    def test_reponse_invalide_est_une_indisponibilite(self):
        self.response = (200, {"inattendu": True}, "")

        result = self.client.get_menus()

        self.assertEqual(result.state, PRETGO.STATE_UNAVAILABLE)
        self.assertEqual(result.code, "invalid_response")

    def test_la_sortie_ne_contient_jamais_le_jeton(self):
        self.response = (200, self.MENUS, "")
        self.client.get_menus()
        result = self.client.get_menus()

        self.assertNotIn("jeton-secret", str(result.to_dict()))


# Verrou SHA256 du socle de routes OIDC commun aux cinq applications.
OIDC_ROUTES_SHA256 = "db8d55e275f9d1e0578b62558ae0fb9c6d45a4ac566e46845b9f5cb3bb588850"

OIDC_API = (
    "configuration_depuis_env",
    "configuration_fournisseur",
    "url_autorisation",
    "url_deconnexion",
    "echanger_code",
    "verifier_id_token",
    "identite_depuis_revendications",
)


def oidc_module(app: str):
    """Charge la copie vendored du module OIDC d'une application, sans réseau."""
    path = ROOT / app / "fabsuite_core" / "oidc.py"
    spec = importlib.util.spec_from_file_location(f"_fabsuite_oidc_{app.lower()}", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class OidcModuleContractTests(unittest.TestCase):
    """Le module OIDC est présent, identique et importable dans chaque app."""

    def test_oidc_routes_present_et_verrouille_dans_les_cinq_copies(self):
        for app in CORE_APPS:
            with self.subTest(app=app):
                path = ROOT / app / "fabsuite_core" / "oidc_routes.py"
                self.assertTrue(path.is_file(), f"{app}/fabsuite_core/oidc_routes.py manquant")
                empreinte = hashlib.sha256(path.read_bytes()).hexdigest()
                self.assertEqual(
                    empreinte,
                    OIDC_ROUTES_SHA256,
                    f"{app}/fabsuite_core/oidc_routes.py diverge du verrou SHA256",
                )

    def test_oidc_present_dans_les_cinq_copies(self):
        reference = (ROOT / APPS[0] / "fabsuite_core" / "oidc.py").read_bytes()
        for app in CORE_APPS:
            with self.subTest(app=app):
                path = ROOT / app / "fabsuite_core" / "oidc.py"
                self.assertTrue(path.is_file(), f"{app}/fabsuite_core/oidc.py manquant")
                self.assertEqual(
                    path.read_bytes(), reference,
                    f"{app}/fabsuite_core/oidc.py diverge de {APPS[0]}",
                )

    def test_oidc_importable_et_inerte_dans_chaque_app(self):
        for app in CORE_APPS:
            with self.subTest(app=app):
                module = oidc_module(app)
                for nom in OIDC_API:
                    self.assertTrue(callable(getattr(module, nom, None)), f"{app} : {nom} absent")

                # Sans activation, ou avec une configuration incomplète : None.
                self.assertIsNone(module.configuration_depuis_env({}))
                self.assertIsNone(
                    module.configuration_depuis_env({"FABSUITE_OIDC_ENABLED": "1"})
                )

                config = module.configuration_depuis_env({
                    "FABSUITE_OIDC_ENABLED": "1",
                    "FABSUITE_OIDC_ISSUER": "https://auth.example/realms/test",
                    "FABSUITE_OIDC_CLIENT_ID": "fabsuite",
                    "FABSUITE_OIDC_REDIRECT_URL": "https://app.example/oidc/callback",
                })
                self.assertIsNotNone(config)
                self.assertEqual(config.issuer, "https://auth.example/realms/test")
                self.assertEqual(module.identite_depuis_revendications({}, config), None)


class AdminAuthWiringTests(unittest.TestCase):
    def test_chaque_application_initiale_le_compte_admin_commun(self):
        for app in APPS:
            with self.subTest(app=app):
                source = (ROOT / app / "app.py").read_text(encoding="utf-8")
                self.assertIn("init_admin_auth(", source)
                self.assertIn(f"app_name='{app.lower()}'", source)


class ManifestDeclarationTests(unittest.TestCase):
    def test_cles_obligatoires_du_manifeste(self):
        for app in APPS:
            with self.subTest(app=app):
                call = manifest_call(app)
                keywords = {kw.arg for kw in call.keywords if kw.arg}
                for required in REQUIRED_MANIFEST_ARGS:
                    self.assertIn(required, keywords, f"{app} : argument {required} manquant")

    def test_version_du_manifeste_suit_app_version(self):
        for app in APPS:
            with self.subTest(app=app):
                call = manifest_call(app)
                version_kw = next(kw for kw in call.keywords if kw.arg == "version")
                expected = app_version_constant(app)
                self.assertIsNotNone(expected, f"{app} : APP_VERSION introuvable")

                if isinstance(version_kw.value, ast.Constant):
                    self.assertEqual(version_kw.value.value, expected)
                else:
                    self.assertIsInstance(version_kw.value, ast.Name)
                    self.assertEqual(version_kw.value.id, "APP_VERSION")

    def test_app_id_unique_et_stable(self):
        app_ids = {}
        for app in APPS:
            call = manifest_call(app)
            app_id_kw = next(kw for kw in call.keywords if kw.arg == "app_id")
            self.assertIsInstance(app_id_kw.value, ast.Constant, f"{app} : app_id non littéral")
            app_ids[app] = app_id_kw.value.value

        self.assertEqual(len(set(app_ids.values())), len(app_ids), f"app_id dupliqué : {app_ids}")


IDENTITY_API = (
    "current_identity",
    "is_authenticated",
    "require_authenticated",
    "identity_from_session",
    "initiales",
    "Identity",
)

PROFILE_API = (
    "create_profile_blueprint",
    "construire_profil",
    "url_avatar",
    "nom_fichier_avatar",
    "couleur_pastille",
    "sso_disponible",
)


def identity_module(app: str):
    """Charge la copie vendored du socle d'identité, sans requête ni réseau."""
    path = ROOT / app / "fabsuite_core" / "identity.py"
    spec = importlib.util.spec_from_file_location(
        f"_fabsuite_identity_{app.lower()}", path
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class IdentityModuleContractTests(unittest.TestCase):
    """Le socle d'identité est present, identique et inerte dans chaque app."""

    def test_identity_present_dans_les_cinq_copies(self):
        reference = (ROOT / APPS[0] / "fabsuite_core" / "identity.py").read_bytes()
        for app in CORE_APPS:
            with self.subTest(app=app):
                path = ROOT / app / "fabsuite_core" / "identity.py"
                self.assertTrue(path.is_file(), f"{app}/fabsuite_core/identity.py manquant")
                self.assertEqual(
                    path.read_bytes(), reference,
                    f"{app}/fabsuite_core/identity.py diverge de {APPS[0]}",
                )

    def test_identity_importable_et_inerte_dans_chaque_app(self):
        for app in CORE_APPS:
            with self.subTest(app=app):
                module = identity_module(app)
                for nom in IDENTITY_API:
                    self.assertTrue(callable(getattr(module, nom, None)), f"{app} : {nom} absent")

                anonyme = module.identity_from_session({})
                self.assertEqual(anonyme.source, module.SOURCE_ANONYMOUS)
                self.assertFalse(anonyme.est_authentifie)
                self.assertFalse(module.current_identity().est_authentifie)

                local = module.identity_from_session(
                    {"admin_logged_in": True, "admin_username": "Alice Fablab"}
                )
                self.assertEqual(local.source, module.SOURCE_LOCAL)
                self.assertEqual(local.initiales, "AF")


def profile_module(app: str):
    """Charge la copie vendored du selecteur de profil, sans requete.

    ``profile`` importe ``.identity`` : la copie est chargee comme un paquet
    temporaire pour garder l'import relatif intact.
    """
    core = ROOT / app / "fabsuite_core"
    nom = f"_fabsuite_profile_{app.lower()}"
    spec = importlib.util.spec_from_file_location(
        nom, core / "profile.py", submodule_search_locations=[str(core)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[nom] = module
    spec.loader.exec_module(module)
    return module


class ProfileModuleContractTests(unittest.TestCase):
    """Le selecteur de profil est present, identique et inerte partout."""

    def test_profile_present_dans_les_cinq_copies(self):
        reference = (ROOT / APPS[0] / "fabsuite_core" / "profile.py").read_bytes()
        for app in CORE_APPS:
            with self.subTest(app=app):
                path = ROOT / app / "fabsuite_core" / "profile.py"
                self.assertTrue(path.is_file(), f"{app}/fabsuite_core/profile.py manquant")
                self.assertEqual(
                    path.read_bytes(), reference,
                    f"{app}/fabsuite_core/profile.py diverge de {APPS[0]}",
                )

    def test_gabarit_et_assets_presents_dans_chaque_copie(self):
        for app in CORE_APPS:
            with self.subTest(app=app):
                core = ROOT / app / "fabsuite_core"
                for relatif in (
                    "templates/fabsuite_profil/selecteur.html",
                    "static/profil.css",
                    "static/profil.js",
                ):
                    self.assertTrue((core / relatif).is_file(), f"{app} : {relatif} manquant")

    def test_profile_importable_et_inerte_dans_chaque_app(self):
        for app in CORE_APPS:
            with self.subTest(app=app):
                module = profile_module(app)
                for nom in PROFILE_API:
                    self.assertTrue(callable(getattr(module, nom, None)), f"{app} : {nom} absent")
                self.assertFalse(module.sso_disponible())
                self.assertEqual(module.nom_fichier_avatar("admin"), "admin")
                self.assertEqual(
                    module.couleur_pastille("admin"),
                    module.couleur_pastille("admin"),
                )


def annuaire_champs_module(app: str):
    """Charge la copie vendored du module des champs lies a l'Annuaire."""
    core = ROOT / app / "fabsuite_core"
    nom = f"_fabsuite_annuaire_champs_{app.lower().replace('/', '_')}"
    spec = importlib.util.spec_from_file_location(
        nom, core / "annuaire_champs.py", submodule_search_locations=[str(core)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[nom] = module
    spec.loader.exec_module(module)
    return module


class AnnuaireChampsContractTests(unittest.TestCase):
    """Champs lies a l'Annuaire : meme module, memes defauts, repli sur."""

    def test_module_et_defauts_identiques_dans_les_cinq_copies(self):
        for nom_fichier in ("annuaire_champs.py", "annuaire_champs.json"):
            reference = (ROOT / APPS[0] / "fabsuite_core" / nom_fichier).read_bytes()
            for app in CORE_APPS:
                with self.subTest(app=app, fichier=nom_fichier):
                    chemin = ROOT / app / "fabsuite_core" / nom_fichier
                    self.assertTrue(chemin.is_file(), f"{app} : {nom_fichier} manquant")
                    self.assertEqual(
                        chemin.read_bytes(), reference,
                        f"{app}/fabsuite_core/{nom_fichier} diverge de {APPS[0]}",
                    )

    def test_valeurs_par_defaut_declarees_une_seule_fois(self):
        for app in CORE_APPS:
            with self.subTest(app=app):
                module = annuaire_champs_module(app)
                regles = {r["cle"]: r for r in module.charger_defaults()}
                self.assertEqual(regles["fabtrack.referents"]["source"], {
                    "mode": "types", "valeurs": ["enseignant"]})
                self.assertTrue(regles["fabtrack.referents"]["choix_multiple"])
                self.assertFalse(regles["fabtrack.referents"]["texte_libre"])
                self.assertEqual(
                    regles["fabtrack.preparateur_supplementaire"]["source"],
                    {"mode": "tout", "valeurs": []})
                self.assertEqual(regles["pretgo.emprunteur"]["source"],
                                 {"mode": "tout", "valeurs": []})
                self.assertFalse(regles["pretgo.emprunteur"]["choix_multiple"])
                self.assertEqual(regles["pretgo.comptoir_personne"]["source"],
                                 {"mode": "profils", "valeurs": ["administrateur"]})
                self.assertEqual(
                    regles["pretgo.liste_rouge.personne"]["source"],
                    {"mode": "tout", "valeurs": []})
                self.assertFalse(
                    regles["pretgo.liste_rouge.personne"]["choix_multiple"])
                self.assertFalse(
                    regles["pretgo.liste_rouge.personne"]["texte_libre"])
                self.assertFalse(
                    regles["fabtrack.preparateur_principal"]["modifiable"])
                self.assertFalse(regles["fabtrack.je_suis"]["modifiable"])

    def test_repli_si_fabhome_absent(self):
        module = annuaire_champs_module(APPS[0])
        module.reinitialiser_cache()
        regles = module.regles_champs_lies(env={})
        self.assertEqual(
            regles["fabtrack.preparateur_supplementaire"]["source"],
            {"mode": "tout", "valeurs": []})
        regle = module.regle_champ(
            "champ.inconnu", env={}, transport=lambda *a: self.fail("appel reseau"))
        self.assertEqual(regle["source"], {"mode": "tout", "valeurs": []})

    def test_lit_la_regle_fabhome_et_retombe_sur_les_defauts_si_erreur(self):
        module = annuaire_champs_module(APPS[0])
        env = {"FABHOME_URL": "http://fabhome.local:3101",
               "PRETGO_API_TOKEN": "jeton-test"}
        vus = {}

        def transport_ok(url, headers, timeout):
            vus["url"] = url
            vus["headers"] = headers
            return 200, {"version": 1, "champs": [{
                "cle": "fabtrack.preparateur_supplementaire",
                "app": "fabtrack",
                "libelle": "Preparateur supplementaire",
                "source": {"mode": "types", "valeurs": ["enseignant"]},
                "choix_multiple": True,
                "texte_libre": False,
            }]}, ""

        module.reinitialiser_cache()
        regles = module.regles_champs_lies(
            env=env, transport=transport_ok, forcer=True)
        self.assertEqual(vus["url"],
                         "http://fabhome.local:3101/api/annuaire/champs-lies")
        self.assertEqual(vus["headers"]["X-FabSuite-Token"], "jeton-test")
        self.assertEqual(regles["fabtrack.preparateur_supplementaire"]["source"],
                         {"mode": "types", "valeurs": ["enseignant"]})
        # Les champs non renvoyes par FabHome gardent leur defaut.
        self.assertEqual(regles["pretgo.emprunteur"]["source"],
                         {"mode": "tout", "valeurs": []})

        def transport_ko(url, headers, timeout):
            return 503, None, "HTTP 503"

        module.reinitialiser_cache()
        secours = module.regle_champ(
            "fabtrack.preparateur_supplementaire", env=env,
            transport=transport_ko, forcer=True)
        self.assertEqual(secours["source"], {"mode": "tout", "valeurs": []})

        # Une erreur sans jeton ne lance aucun appel.
        module.reinitialiser_cache()
        sans_jeton = module.regle_champ(
            "fabtrack.preparateur_supplementaire",
            env={"FABHOME_URL": "http://fabhome.local:3101"},
            transport=lambda *a: self.fail("appel reseau sans jeton"),
            forcer=True)
        self.assertEqual(sans_jeton["source"], {"mode": "tout", "valeurs": []})

    def test_filtrage_par_type_par_profil_et_choix_multiple(self):
        module = annuaire_champs_module(APPS[0])
        humains = [
            {"id": "1", "nom": "Eleve", "type_code": "eleve",
             "profil_code": ""},
            {"id": "2", "nom": "Enseignant", "type_code": "enseignant",
             "profil_code": "enseignant"},
            {"id": "3", "nom": "Personnel", "type_code": "personnel",
             "profil_code": "administrateur"},
            {"id": "4", "nom": "Preparateur", "type_code": "preparateur",
             "profil_code": "comptoir_atelier"},
        ]
        tout = {"source": {"mode": "tout", "valeurs": []}}
        self.assertEqual(len(module.filtrer_humains(tout, humains)), 4)

        type_enseignant = {"source": {"mode": "types",
                                      "valeurs": ["Enseignant"]}}
        self.assertEqual(
            [h["id"] for h in module.filtrer_humains(type_enseignant, humains)],
            ["2"])

        # Choix multiple de types : eleve + personnel.
        types_multiples = {"source": {"mode": "types",
                                      "valeurs": ["eleve", "personnel"]}}
        self.assertEqual(
            [h["id"] for h in module.filtrer_humains(types_multiples, humains)],
            ["1", "3"])

        # Profil : administrateur.
        profil_admin = {"source": {"mode": "profils",
                                   "valeurs": ["administrateur"]}}
        self.assertEqual(
            [h["id"] for h in module.filtrer_humains(profil_admin, humains)],
            ["3"])

        # Choix multiple de profils.
        profils_multiples = {"source": {"mode": "profils",
                                        "valeurs": ["administrateur", "comptoir_atelier"]}}
        self.assertEqual(
            [h["id"] for h in module.filtrer_humains(profils_multiples, humains)],
            ["3", "4"])

        # Liste de valeurs vide ou mode inconnu : rien ne passe pour types/profils.
        self.assertEqual(module.filtrer_humains(
            {"source": {"mode": "types", "valeurs": []}}, humains), [])

    def test_resume_regle_lisible_et_validation(self):
        module = annuaire_champs_module(APPS[0])
        regle = {"source": {"mode": "types", "valeurs": ["enseignant"]},
                 "choix_multiple": True, "texte_libre": False}
        self.assertEqual(
            module.resume_regle(regle, {"enseignant": "Enseignant"}),
            "Type : Enseignant · Choix multiple · Texte libre : non")
        self.assertIn("Tout l'Annuaire", module.resume_regle(
            {"source": {"mode": "tout", "valeurs": []},
             "choix_multiple": False, "texte_libre": False}))
        self.assertIsNone(module.normaliser_regle({
            "cle": "x.y", "app": "x",
            "source": {"mode": "types", "valeurs": []}}))
        self.assertIsNone(module.normaliser_regle({
            "cle": "x.y", "app": "x",
            "source": {"mode": "inconnu", "valeurs": ["a"]}}))


if __name__ == "__main__":
    unittest.main()
