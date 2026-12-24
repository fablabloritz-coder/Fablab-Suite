"""Descriptions des cinq applications pour les tests de fumée navigateur."""

from dataclasses import dataclass, field, replace


@dataclass(frozen=True)
class AppSpec:
    key: str
    cwd: str
    public_pages: tuple[tuple[str, str | None], ...]
    admin_path: str
    admin_marker: str | None
    protected_path: str
    protected_payload: dict
    protected_body: str = "form"  # "form", "json" ou "csrf"
    anonymous_login_required: bool = False
    forced_path: str = "/admin/password"
    change_fields: tuple[str, str, str] = (
        "current_password",
        "new_password",
        "confirm_password",
    )
    after_change_path: str = "/"
    viewport: dict = field(
        default_factory=lambda: {"width": 1280, "height": 800}
    )


SPECS = {
    "fabhome": AppSpec(
        key="fabhome",
        cwd="FabHome",
        # L'accueil est le lanceur ; le tableau de bord configurable et
        # l'écran des raccourcis restent les pages d'administration.
        public_pages=(("/", "Loritz'Labs"), ("/tableau-de-bord", "FabHome")),
        admin_path="/raccourcis",
        admin_marker="Mes raccourcis",
        protected_path="/api/profiles",
        protected_payload={"name": "E2E"},
        protected_body="json",
    ),
    "fabtrack": AppSpec(
        key="fabtrack",
        cwd="Fabtrack",
        public_pages=(("/", "Nouvelle saisie"),),
        admin_path="/parametres",
        admin_marker="Paramètres",
        protected_path="/api/backup/create",
        protected_payload={},
    ),
    "pretgo": AppSpec(
        key="pretgo",
        cwd="PretGo",
        public_pages=(("/", "Tableau de bord"),),
        admin_path="/admin/reglages",
        admin_marker="Réglages",
        protected_path="/admin/reglages",
        protected_payload={"action": "e2e"},
        protected_body="csrf",
    ),
    "fabboard": AppSpec(
        key="fabboard",
        cwd="FabBoard",
        public_pages=(("/", "FabBoard"), ("/ecran/2", None)),
        admin_path="/parametres",
        admin_marker="Paramètres",
        protected_path="/api/slides",
        protected_payload={},
        protected_body="json",
        viewport={"width": 1920, "height": 1080},
    ),
    "fabinventory": AppSpec(
        key="fabinventory",
        cwd="FabInventory/FabInventory",
        # Outil interne : aucune page publique, tout renvoie vers la connexion.
        public_pages=(),
        anonymous_login_required=True,
        admin_path="/admin/",
        admin_marker="Dashboard",
        protected_path="/admin/settings",
        protected_payload={},
        forced_path="/admin/settings",
        change_fields=("old_password", "new_password", "confirm_password"),
        after_change_path="/admin/",
    ),
}

# Même parcours d'authentification que FabHome, mais la base temporaire reçoit
# quatre applications FabSuite reconnues : le launchpad a ainsi ses quatre
# illustrations de référence pour la régression visuelle.
SPECS["fabhome_visual"] = replace(SPECS["fabhome"], key="fabhome_visual")
