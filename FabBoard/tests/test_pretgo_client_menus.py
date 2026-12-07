"""Client PretGo : les menus restent bornés à la semaine en cours.

Aucune requête réseau : le transport est injecté. On vérifie que le client
n'envoie jamais de paramètre de semaine (donc jamais la semaine suivante) et
qu'il ne refait pas d'appel dans sa durée de cache.
"""

import os
import sys
import unittest
from datetime import date

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from fabsuite_core.pretgo_client import (  # noqa: E402
    STATE_FRESH,
    PretGoClient,
)

PAYLOAD = {
    "week_start": "2026-12-07",
    "week_end": "2026-12-13",
    "days": [],
    "source": "PageMenus",
}


class MenusClientTests(unittest.TestCase):
    def _client(self):
        calls = []

        def transport(url, headers, timeout):
            calls.append(url)
            return 200, PAYLOAD, ""

        client = PretGoClient(
            "http://pretgo.test:5000",
            "jeton-test",
            cache_ttl=60,
            transport=transport,
        )
        return client, calls

    def test_aucun_parametre_de_semaine_dans_l_appel(self):
        client, calls = self._client()

        result = client.get_menus()

        self.assertEqual(result.state, STATE_FRESH)
        self.assertEqual(
            calls, ["http://pretgo.test:5000/api/fabsuite/menus"]
        )
        self.assertNotIn("week", calls[0])
        self.assertNotIn("?", calls[0])

    def test_deux_appels_dans_le_cache_ne_font_qu_une_requete(self):
        client, calls = self._client()

        client.get_menus(today=date(2026, 12, 9))
        client.get_menus(today=date(2026, 12, 10))

        self.assertEqual(len(calls), 1)

    def test_le_passage_de_semaine_ne_sert_pas_le_cache_precedent(self):
        client, calls = self._client()

        client.get_menus(today=date(2026, 12, 13))  # dimanche soir
        client.get_menus(today=date(2026, 12, 14))  # lundi 00:00

        self.assertEqual(len(calls), 2)

    def test_une_erreur_de_semaine_ne_reutilise_pas_la_semaine_precedente(self):
        calls = []

        def transport(url, headers, timeout):
            calls.append(url)
            return 403, {"code": "menu_forbidden", "error": "refus"}, ""

        client = PretGoClient(
            "http://pretgo.test:5000",
            "jeton-test",
            cache_ttl=60,
            transport=transport,
        )
        client.get_menus(today=date(2026, 12, 13))
        client.get_menus(today=date(2026, 12, 14))

        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
