"""Tests des noms courants Annuaire pour les widgets FabBoard (FB-2)."""

import os
import sys
import unittest
from unittest import mock
from pathlib import Path

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import annuaire_noms  # noqa: E402

ENV = {"FABHOME_URL": "http://fabhome.test:3101", "PRETGO_API_TOKEN": "jeton-test"}


class AnnuaireNomsTests(unittest.TestCase):
    def setUp(self):
        annuaire_noms.reinitialiser_cache()

    def _payload(self, prenom="Marie", nom="Dupont"):
        return {
            "humains": [
                {"id": "h-0001", "nom": nom, "prenom": prenom, "statut": "actif"},
            ]
        }

    def test_lit_l_annuaire_met_en_cache_et_suit_un_renommage(self):
        reponses = [self._payload(), self._payload(prenom="Marie", nom="Martin")]
        appels = []

        def transport(url, headers, timeout):
            appels.append((url, headers, timeout))
            return reponses[min(len(appels) - 1, len(reponses) - 1)]

        with mock.patch.dict(os.environ, ENV, clear=False):
            noms = annuaire_noms.noms_courants(transport=transport, timeout=1)
            self.assertEqual(noms, {"h-0001": "Marie Dupont"})
            self.assertTrue(appels[0][0].endswith("/api/annuaire/humains"))
            self.assertEqual(appels[0][1]["X-FabSuite-Token"], "jeton-test")
            # Deuxième lecture : cache, aucun nouvel appel.
            self.assertEqual(
                annuaire_noms.noms_courants(transport=transport, timeout=1),
                {"h-0001": "Marie Dupont"},
            )
            self.assertEqual(len(appels), 1)
            # Renommage dans l'Annuaire : visible après expiration/forçage.
            self.assertEqual(
                annuaire_noms.noms_courants(
                    forcer=True, transport=transport, timeout=1
                ),
                {"h-0001": "Marie Martin"},
            )
            self.assertEqual(len(appels), 2)

    def test_indisponible_ou_sans_jeton_retourne_vide_sans_lever(self):
        with mock.patch.dict(os.environ, ENV, clear=False):
            def transport(url, headers, timeout):
                raise RuntimeError("réseau coupé")

            self.assertEqual(
                annuaire_noms.noms_courants(transport=transport, timeout=1), {}
            )
        with mock.patch.dict(
            os.environ,
            {"FABHOME_URL": "http://fabhome.test:3101", "PRETGO_API_TOKEN": ""},
            clear=False,
        ):
            def transport_interdit(url, headers, timeout):
                raise AssertionError("aucun appel sans jeton")

            self.assertEqual(
                annuaire_noms.noms_courants(
                    forcer=True, transport=transport_interdit, timeout=1
                ),
                {},
            )

    def test_payload_invalide_retourne_vide(self):
        with mock.patch.dict(os.environ, ENV, clear=False):
            self.assertEqual(
                annuaire_noms.noms_courants(
                    transport=lambda url, headers, timeout: {"humains": "invalide"}
                ),
                {},
            )

    def test_enrichit_consommations_et_tournee_sans_modifier_la_source(self):
        noms = {"h-2953": "Benjamin HIRTZ", "h-0002": "Paul MARTIN"}
        lignes = [
            {
                "id": 1,
                "preparateur_annuaire_id": "h-2953",
                "preparateur_nom": "HIRTZ Benjamin",
                "referent_fiche_id": "h-0002",
                "referent_nom": "MARTIN Paul",
            }
        ]
        enrichies = annuaire_noms.enrichir_consommations(lignes, noms=noms)
        self.assertEqual(enrichies[0]["preparateur_nom_courant"], "Benjamin HIRTZ")
        self.assertEqual(enrichies[0]["referent_nom_courant"], "Paul MARTIN")
        self.assertEqual(enrichies[0]["preparateur_nom"], "HIRTZ Benjamin")
        self.assertNotIn("preparateur_nom_courant", lignes[0])

        tournee = {
            "stops": [
                {
                    "room": "L120",
                    "students": [
                        {
                            "name": "MARTIN Paul",
                            "class": "506",
                            "fiche_id": "h-0002",
                        },
                        {"name": "SANS FICHE", "class": "506"},
                    ],
                }
            ]
        }
        enrichie = annuaire_noms.enrichir_tournee(tournee, noms=noms)
        eleves = enrichie["stops"][0]["students"]
        self.assertEqual(eleves[0]["nom_courant"], "Paul MARTIN")
        self.assertEqual(eleves[0]["name"], "MARTIN Paul")
        self.assertEqual(eleves[1]["nom_courant"], "")
        self.assertEqual(eleves[1]["name"], "SANS FICHE")
        self.assertNotIn("nom_courant", tournee["stops"][0]["students"][0])

    def test_repli_vide_garde_le_nom_d_origine_dans_les_gabarits(self):
        lignes = annuaire_noms.enrichir_consommations(
            [{"preparateur_fiche_id": "h-0001", "preparateur_nom": "Ancien Nom"}],
            noms={},
        )
        self.assertEqual(lignes[0]["preparateur_nom_courant"], "")
        self.assertEqual(lignes[0]["preparateur_nom"], "Ancien Nom")
        tournee = annuaire_noms.enrichir_tournee(
            {"stops": [{"students": [{"name": "Ancien Nom", "fiche_id": "h-1"}]}]},
            noms={},
        )
        self.assertEqual(tournee["stops"][0]["students"][0]["nom_courant"], "")
        widgets = Path(_APP_DIR) / "templates" / "widgets"
        activites = (widgets / "activites.html").read_text(encoding="utf-8")
        conso = (widgets / "fabtrack_conso.html").read_text(encoding="utf-8")
        tournee_html = (widgets / "pretgo_tournee.html").read_text(encoding="utf-8")
        self.assertIn(
            "item.preparateur_nom_courant || item.preparateur_nom || item.nom_preparateur",
            activites,
        )
        self.assertIn(
            "item.preparateur_nom_courant || item.preparateur_nom || item.nom_preparateur",
            conso,
        )
        self.assertIn(
            "student.nom_courant || student.name || 'Élève'", tournee_html
        )


if __name__ == "__main__":
    unittest.main()
