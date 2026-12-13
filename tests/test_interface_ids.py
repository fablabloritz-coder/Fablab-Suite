"""Les identifiants lus par `app.js` existent dans `web/index.html`.

Le faux DOM des pilotes cree un element a la demande : une faute de frappe
entre le HTML et le JavaScript ne se voit donc pas dans les tests de parcours.
Ce test compare les `getElementById("...")` statiques du script aux `id="..."`
du balisage. Les identifiants construits a l'execution ou volontairement
absents sont dans la liste blanche ci-dessous.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HTML = ROOT / "web" / "index.html"
JS = ROOT / "web" / "js" / "app.js"

# Identifiants crees par `healthRender*` ou retires du mode simple : le script
# les teste deja avec `if (el)`, leur absence est normale.
DYNAMIQUES = {
    "healthConfig-FABSUITE_DOMAINE",
    "healthConfig-FABSUITE_NOTIFY_EMAIL",
    "healthConfig-FABSUITE_NOTIFY_WEBHOOK_URL",
    "healthConfigDomaineApercu",
    "healthConfigDomaineBloc",
    "healthConfigDomaineErreur",
    "healthConfigModeNote",
    "healthConfigOidcFields",
    "healthConfigTlsCustom",
    "healthNotifyFormat",
    "healthNotifyFormatHint",
    "healthNotifyMention",
    "healthNotifyMentionEnabled",
    "healthNotifyPrefix",
    "healthNotifyPreview",
    "healthNotifyPreviewBtn",
    "healthNotifySavedState",
    "healthNotifySuffix",
    "healthNotifyTest",
    "healthNotifyTestResult",
    "healthTlsCertPath",
    "healthTlsImportResult",
    "healthTlsKeyPath",
    "simpleUpdate",
}


class IdentifiantsHtmlJsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = HTML.read_text(encoding="utf-8")
        cls.js = JS.read_text(encoding="utf-8")

    def test_chaque_id_statique_existe(self):
        ids = set(re.findall(r'\bid="([^"]+)"', self.html))
        references = set(
            re.findall(
                r'getElementById\(\s*["\']([^"\']+)["\']\s*\)', self.js
            )
        )
        manquants = sorted(references - ids - DYNAMIQUES)
        self.assertEqual(
            manquants,
            [],
            "getElementById sans element dans web/index.html : "
            + ", ".join(manquants),
        )

    def test_le_choix_sso_utilise_le_bon_identifiant(self):
        self.assertIn('id="simpleSsoRadio"', self.html)
        self.assertNotIn('getElementById("simpleAuthSso")', self.js)
        self.assertIn('getElementById("simpleSsoRadio")', self.js)


if __name__ == "__main__":
    unittest.main()
