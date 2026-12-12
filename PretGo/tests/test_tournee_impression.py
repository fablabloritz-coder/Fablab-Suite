"""Tests de la feuille imprimable de la tournee (P45).

Le rendu papier est construit par ``tournee_impression`` : sections par zone,
pagination A4 en millimetres, numerotation. Ces tests verifient qu'aucune
salle ni aucun eleve ne disparait entre l'ecran et le papier, qu'une zone
n'est pas coupee quand elle tient sur une page, qu'une zone trop longue est
coupee entre deux lignes avec un en-tete « suite », et que le gabarit
echappe le HTML des noms.
"""

from __future__ import annotations

import datetime as dt
import os
import sys
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("TESTING", "1")

import tournee_impression as impression  # noqa: E402
from tournee_lib import Layout, RoomRule, Zone  # noqa: E402

DAY = dt.date(2026, 12, 8)
GENERATED_AT = dt.datetime(2026, 12, 8, 17, 30)


def eleve(nom, classe="506", materiel=None, professeur=None):
    return {
        "name": nom,
        "class": classe,
        "materiel": materiel or ["Calculatrice"],
        "status": "en_cours",
        **({"teacher": professeur} if professeur else {}),
    }


def arret(debut, fin, salle, eleves):
    return {"start": debut, "end": fin, "room": salle, "students": eleves}


def disposition():
    """Deux batiments, une zone de salles speciales, une zone par defaut."""
    return Layout(
        etablissement="Lycee Henri Loritz",
        zones={
            "lobeau": Zone(id="lobeau", nom="LOBEAU", ordre=1),
            "vallin": Zone(id="vallin", nom="VALLIN", ordre=2),
            "geom": Zone(id="geom", nom="GEOMETRES", ordre=3),
            "multimedia": Zone(id="multimedia", nom="MULTIMEDIA", ordre=4),
        },
        rules=[
            RoomRule(motif="L*", zone="lobeau"),
            RoomRule(motif="V*", zone="vallin"),
            RoomRule(motif="G*", zone="geom"),
            RoomRule(motif="M*", zone="multimedia"),
        ],
        default_zone="zz",
        default_name="Cas particuliers / ADMIN",
    )


def jeu_realiste():
    """Plus de cent salles, plusieurs zones, noms longs et cas particuliers."""
    stops = []
    heures = ["08:00", "09:00", "10:10", "11:05", "13:30", "14:25", "15:20", "16:15"]
    fins = ["08:55", "09:55", "11:05", "12:00", "14:25", "15:20", "16:15", "17:10"]
    salles = (
        [f"L{numero}" for numero in range(101, 141)]
        + [f"V{numero:03d}" for numero in range(1, 41)]
        + [f"G{numero}" for numero in range(101, 116)]
        + ["M001", "M002", "M003", "M004", "M005"]
        + ["FORUM", "MULTIMEDIA", "PSDS", "ADMINISTRATION", "VIE SCOLAIRE"]
    )
    for index, salle in enumerate(salles):
        heure = heures[index % len(heures)]
        fin = fins[index % len(fins)]
        eleves = [
            eleve(
                f"DUPONT-CHARBONNIER Marie-{index}",
                f"{500 + index % 10}",
                ["Calculatrice", "Cle USB"],
                "M. MARTIN-CHARPENTIER Jean-Baptiste",
            ),
            eleve(f"LEFEVRE Anne-Sophie {index}", f"{600 + index % 10}"),
        ]
        if index % 17 == 0:
            eleves.append(
                {
                    "name": "PERSONNEL Direction",
                    "class": "",
                    "personnel_label": "Personnel de direction",
                    "materiel": ["Badge"],
                    "status": "personnel",
                }
            )
        stops.append(arret(heure, fin, salle, eleves))
    # Entrees sans heure : la feuille doit rester lisible et ne rien perdre.
    stops.append(arret("", None, "Salle sans numero", [eleve("SANS HEURE Luc")]))
    stops.append({"room": "", "students": [eleve("SANS SALLE Paul")]})
    return {"stops": stops, "count": 190, "total": 190, "truncated": False}


class ModeleTest(unittest.TestCase):
    def modele(self, data, layout=None):
        return impression.construire_modele(
            data,
            layout if layout is not None else disposition(),
            day=DAY,
            day_start=dt.time(8, 0),
            day_end=dt.time(18, 0),
            full_day=True,
            generated_at=GENERATED_AT,
            tri_label="Disposition de mon etablissement",
        )

    def test_aucune_salle_ni_eleve_ne_disparait(self):
        data = jeu_realiste()
        modele = self.modele(data)
        attendus = sum(len(stop["students"]) for stop in data["stops"])
        lignes = [row for page in modele["pages"] for section in page["sections"] for row in section["rows"]]
        self.assertEqual(len(lignes), attendus)
        self.assertEqual(modele["nb_arrets"], len(data["stops"]))
        self.assertEqual(modele["nb_eleves"], attendus)
        salles_papier = {row["salle"] for row in lignes}
        for stop in data["stops"]:
            self.assertIn(stop.get("room") or impression.EMPTY_ROOM, salles_papier)

    def test_sections_par_zone_dans_l_ordre_de_premiere_visite(self):
        stops = [
            arret("10:10", "11:05", "V001", [eleve("VALLIN Un")]),
            arret("08:00", "08:55", "L101", [eleve("LOBEAU Un")]),
            arret("11:05", "12:00", "L102", [eleve("LOBEAU Deux")]),
            arret("13:30", "14:25", "FORUM", [eleve("FORUM Un")]),
            arret("09:00", "09:55", "V002", [eleve("VALLIN Deux")]),
        ]
        modele = self.modele({"stops": stops})
        sections = modele["sections"]
        self.assertEqual(
            [section["zone"] for section in sections],
            ["VALLIN", "LOBEAU", "Cas particuliers / ADMIN"],
        )
        lobeau = sections[1]["rows"]
        self.assertEqual([row["heure"] for row in lobeau], ["08:00–08:55", "11:05–12:00"])
        self.assertIn("2 arrêts · 2 élèves", sections[1]["recap"])

    def test_une_zone_qui_ne_tient_pas_commence_page_suivante(self):
        grande = [arret("08:00", "08:55", f"L{100 + i}", [eleve(f"E{i}")]) for i in range(28)]
        petite = [arret("09:00", "09:55", f"V{i:03d}", [eleve(f"V{i}")]) for i in range(5)]
        modele = self.modele({"stops": grande + petite})
        zones_page_1 = [section["zone"] for section in modele["pages"][0]["sections"]]
        zones_page_2 = [section["zone"] for section in modele["pages"][1]["sections"]]
        self.assertEqual(zones_page_1, ["LOBEAU"])
        self.assertEqual(zones_page_2, ["VALLIN"])
        self.assertFalse(modele["pages"][1]["sections"][0]["suite"])

    def test_grande_zone_coupee_entre_deux_lignes_avec_suite(self):
        stops = [arret("08:00", "08:55", f"L{100 + i}", [eleve(f"E{i}")]) for i in range(140)]
        modele = self.modele({"stops": stops})
        self.assertGreater(len(modele["pages"]), 2)
        suites = [
            section
            for page in modele["pages"]
            for section in page["sections"]
            if section["suite"]
        ]
        self.assertTrue(suites)
        vus = [
            row["eleve"]
            for page in modele["pages"]
            for section in page["sections"]
            for row in section["rows"]
        ]
        self.assertEqual(len(vus), 140)
        self.assertEqual(len(set(vus)), 140)

    def test_aucune_page_ne_depasse_sa_capacite(self):
        modele = self.modele(jeu_realiste())
        for page in modele["pages"]:
            self.assertLessEqual(page["used_mm"], page["capacity_mm"] + 0.01)
            self.assertTrue(page["sections"])

    def test_numerotation_des_pages(self):
        modele = self.modele(jeu_realiste())
        self.assertEqual(modele["nb_pages"], len(modele["pages"]))
        self.assertEqual([page["numero"] for page in modele["pages"]], list(range(1, modele["nb_pages"] + 1)))
        for page in modele["pages"]:
            self.assertEqual(page["total"], modele["nb_pages"])

    def test_sans_disposition_une_seule_section_chronologique(self):
        stops = [
            arret("08:00", "08:55", "L101", [eleve("A")]),
            arret("09:00", "09:55", "V001", [eleve("B")]),
        ]
        modele = impression.construire_modele(
            {"stops": stops},
            None,
            day=DAY,
            day_start=dt.time(8, 0),
            day_end=dt.time(18, 0),
            full_day=True,
            generated_at=GENERATED_AT,
            tri_label="Creneau, puis salle",
        )
        self.assertEqual(
            [section["zone"] for section in modele["sections"]],
            [impression.SECTION_SANS_ZONE],
        )
        self.assertEqual(
            [row["eleve"] for row in modele["sections"][0]["rows"]], ["A", "B"]
        )

    def test_entree_sans_heure_ni_salle(self):
        stops = [{"room": "", "students": [eleve("SANS HEURE Luc")]}]
        modele = self.modele({"stops": stops})
        row = modele["pages"][0]["sections"][0]["rows"][0]
        self.assertEqual(row["heure"], impression.EMPTY_TIME)
        self.assertEqual(row["salle"], impression.EMPTY_ROOM)
        self.assertEqual(row["professeur"], impression.EMPTY_TEACHER)
        self.assertEqual(row["classe"], "506")

    def test_personnes_sans_salle_restent_sur_le_papier_avec_la_raison(self):
        data = {
            "stops": [arret("10:10", "11:05", "L101", [eleve("DUPONT Marie")])],
            "sans_salle": [
                {
                    "name": "DORN Daniel",
                    "class": "",
                    "personnel_label": "Professeur",
                    "materiel": ["Calculatrice"],
                    "status": "personnel",
                    "sans_salle": True,
                    "sans_salle_raison": "aucun cours ni salle des professeurs connu",
                    "duplicate_note": "Doublon d'identifiant : #DORN fusionné.",
                }
            ],
        }
        modele = self.modele(data)
        sections = [
            section
            for section in modele["sections"]
            if section.get("type") == impression.SANS_SALLE_TYPE
        ]
        self.assertEqual(len(sections), 1)
        self.assertEqual(sections[0]["zone"], impression.SECTION_SANS_SALLE)
        row = sections[0]["rows"][0]
        self.assertEqual(row["personne"], "DORN Daniel")
        self.assertEqual(row["salle"], impression.EMPTY_ROOM)
        self.assertEqual(row["heure"], impression.EMPTY_TIME)
        self.assertIn("aucun cours ni salle des professeurs connu", row["motif"])
        self.assertIn(impression.EMPTY_ROOM, row["motif"])
        self.assertIn("#DORN", row["motif"])
        self.assertEqual(modele["nb_sans_salle"], 1)
        # Les compteurs d'arrets et d'eleves ne melangent jamais les adultes.
        self.assertEqual(modele["nb_eleves"], 1)
        personnes = [
            row.get("personne")
            for page in modele["pages"]
            for section in page["sections"]
            for row in section["rows"]
        ]
        self.assertIn("DORN Daniel", personnes)

    def test_etablissement_et_compteurs(self):
        modele = self.modele(jeu_realiste())
        self.assertEqual(modele["etablissement"], "Lycee Henri Loritz")
        self.assertEqual(modele["date"], "08/12/2026")
        self.assertEqual(modele["plage"], "08:00–18:00")
        self.assertEqual(modele["genere_le"], "08/12/2026 17:30")
        self.assertGreaterEqual(modele["nb_salles"], 100)

    def test_selection_partielle(self):
        data = jeu_realiste()
        data.update({"count": 12, "total": 150, "truncated": True})
        modele = self.modele(data)
        self.assertEqual(modele["partiel"], {"count": 12, "total": 150})

    def test_noms_longs_tiennent_sur_trois_lignes_maximum(self):
        professeur = "M. MARTIN-CHARPENTIER Jean-Baptiste"
        nom = "DUPONT-CHARBONNIER Marie-Charlotte"
        long = impression.estimer_lignes(professeur, impression.COLUMN_CHARS["professeur"])
        self.assertLessEqual(long, impression.MAX_CELL_LINES)
        self.assertLessEqual(
            impression.estimer_lignes(nom, impression.COLUMN_CHARS["eleve"]),
            impression.MAX_CELL_LINES,
        )
        # Une cellule vide ne fabrique pas de ligne supplementaire.
        self.assertEqual(impression.estimer_lignes("", 20), 1)

    def test_hauteur_de_ligne_suit_le_texte_le_plus_long(self):
        court = {
            "salle": "L101",
            "professeur": "M. DUPONT",
            "classe": "506",
            "eleve": "DUPONT Marie",
            "materiel": "Calculatrice",
        }
        long = dict(court, eleve="DUPONT-CHARBONNIER Marie-Charlotte-Elisabeth")
        self.assertGreater(
            impression.hauteur_ligne(long), impression.hauteur_ligne(court)
        )


class GabaritTest(unittest.TestCase):
    """Rendu du vrai gabarit, sans Flask ni base de donnees."""

    @classmethod
    def setUpClass(cls):
        from jinja2 import Environment, FileSystemLoader, select_autoescape

        cls.env = Environment(
            loader=FileSystemLoader(str(APP_DIR / "templates")),
            autoescape=select_autoescape(["html", "xml"]),
        )
        cls.env.globals["url_for"] = (
            lambda endpoint, **values: "/static/" + str(values.get("filename", ""))
        )
        cls.template = cls.env.get_template("tournee_impression.html")

    def rendre(self, data, layout=None):
        modele = impression.construire_modele(
            data,
            layout if layout is not None else disposition(),
            day=DAY,
            day_start=dt.time(8, 0),
            day_end=dt.time(18, 0),
            full_day=True,
            generated_at=GENERATED_AT,
            tri_label="Disposition de mon etablissement",
        )
        return modele, self.template.render(modele=modele, error=None)

    def test_une_personne_sans_salle_seule_imprime_sa_section(self):
        data = {
            "stops": [],
            "sans_salle": [
                {
                    "name": "DORN Daniel",
                    "class": "",
                    "personnel_label": "Professeur",
                    "materiel": ["Badge"],
                    "status": "personnel",
                    "sans_salle": True,
                    "sans_salle_raison": "aucun emploi du temps de professeur",
                }
            ],
        }
        modele, html = self.rendre(data)
        self.assertTrue(modele["pages"])
        self.assertIn("Sans salle — à localiser", html)
        self.assertIn("DORN Daniel", html)
        self.assertIn("aucun emploi du temps de professeur", html)
        self.assertIn("Salle non précisée", html)

    def test_nom_sans_salle_est_echappe(self):
        data = {
            "stops": [],
            "sans_salle": [
                {
                    "name": "<script>alert('x')</script>",
                    "class": "",
                    "materiel": [],
                    "status": "personnel",
                    "sans_salle": True,
                    "sans_salle_raison": "<b>aucune salle</b>",
                }
            ],
        }
        _modele, html = self.rendre(data)
        self.assertNotIn("<script>alert", html)
        self.assertIn("&lt;script&gt;alert", html)
        self.assertNotIn("<b>aucune salle</b>", html)
        self.assertIn("&lt;b&gt;aucune salle", html)

    def test_entete_de_suite_et_pieds_de_page(self):
        modele, html = self.rendre(jeu_realiste())
        self.assertGreater(modele["nb_pages"], 1)
        self.assertEqual(html.count("Tournée (suite)"), modele["nb_pages"] - 1)
        for numero in range(1, modele["nb_pages"] + 1):
            self.assertIn(f"page {numero} / {modele['nb_pages']}", html)
        self.assertIn("Lycee Henri Loritz", html)
        self.assertIn("Tournée du 08/12/2026", html)
        self.assertIn("Heure de génération", html)
        self.assertIn("08/12/2026 17:30", html)

    def test_les_colonnes_sont_presentes_a_chaque_page(self):
        modele, html = self.rendre(jeu_realiste())
        blocs = sum(len(page["sections"]) for page in modele["pages"])
        self.assertEqual(html.count('<th scope="col">Heure</th>'), blocs)
        for entete in ("Heure", "Salle", "Professeur", "Classe", "Élève", "Matériel", "Fait"):
            self.assertIn(f">{entete}</th>", html)

    def test_echappement_des_noms(self):
        data = {
            "stops": [
                arret(
                    "08:00",
                    "08:55",
                    "L101 <b>x</b>",
                    [eleve("<script>alert('x')</script> DUPONT")],
                )
            ]
        }
        _modele, html = self.rendre(data)
        self.assertNotIn("<script>alert", html)
        self.assertIn("&lt;script&gt;alert", html)

    def test_aucun_bouton_ni_navigation(self):
        _modele, html = self.rendre(jeu_realiste())
        self.assertNotIn("<button", html.lower())
        self.assertNotIn("onclick=", html.lower())
        self.assertNotIn('class="btn', html)

    def test_une_ligne_a_cocher_par_arret(self):
        data = jeu_realiste()
        modele, html = self.rendre(data)
        lignes = sum(
            len(section["rows"])
            for page in modele["pages"]
            for section in page["sections"]
        )
        self.assertEqual(html.count('class="checkbox"'), lignes)

    def test_etat_vide(self):
        _modele, html = self.rendre({"stops": []})
        self.assertIn("Aucun élève à retrouver en cours sur cette journée.", html)
        self.assertNotIn('class="checkbox"', html)

    def test_erreur_pronote(self):
        modele = impression.construire_modele(
            None,
            None,
            day=DAY,
            day_start=dt.time(8, 0),
            day_end=dt.time(18, 0),
            full_day=True,
            generated_at=GENERATED_AT,
        )
        html = self.template.render(modele=modele, error="Pronote injoignable.")
        self.assertIn("Tournée indisponible.", html)
        self.assertIn("Pronote injoignable.", html)


class PaginationPhysiqueTest(unittest.TestCase):
    """La page calculee doit tenir sur une feuille A4, marges comprises."""

    def modele(self, data, layout=None):
        return impression.construire_modele(
            data,
            layout if layout is not None else disposition(),
            day=DAY,
            day_start=dt.time(8, 0),
            day_end=dt.time(18, 0),
            full_day=True,
            generated_at=GENERATED_AT,
            tri_label="Disposition de mon etablissement",
        )

    @staticmethod
    def marge_zone_mm():
        """Marge basse de `.zone`, lue dans la vraie feuille de style."""
        import re

        css = (APP_DIR / "static" / "css" / "tournee-impression.css").read_text(encoding="utf-8")
        trouve = re.search(r"\.zone\s*\{[^}]*margin:\s*[^;]*?([\d.]+)mm\s*;", css)
        assert trouve, "marge basse de .zone introuvable dans la feuille de style"
        return float(trouve.group(1))

    def hauteur_sections(self, page):
        """Somme reelle des sections d'une page, marges de `.zone` comprises."""
        total = 0.0
        for index, section in enumerate(page["sections"]):
            if index:
                total += self.marge_zone_mm()
            total += impression.SECTION_TITLE_MM + impression.TABLE_HEAD_MM
            total += sum(row["hauteur_mm"] for row in section["rows"])
        return total

    def hauteur_feuille(self, page):
        """Hauteur reelle d'une page : en-tete, sections, marges, pied."""
        total = impression.HEADER_FIRST_MM if page["premiere"] else impression.HEADER_CONTINUED_MM
        total += impression.FOOTER_MM + impression.PAGE_SAFETY_MM
        return total + self.hauteur_sections(page)

    def test_chaque_page_tient_sur_une_feuille_a4(self):
        for data in (jeu_realiste(), {"stops": []}):
            modele = self.modele(data)
            for page in modele["pages"]:
                self.assertLessEqual(
                    self.hauteur_feuille(page),
                    impression.CONTENT_HEIGHT_MM + 0.01,
                    f"page {page['numero']} plus haute qu'une feuille A4",
                )
                # La pagination doit compter les memes millimetres que le CSS :
                # sans cela une page pleine produit deux feuilles pour une
                # seule page numerotee.
                self.assertAlmostEqual(
                    page["used_mm"],
                    self.hauteur_sections(page),
                    places=1,
                    msg=f"page {page['numero']} : hauteur comptee differente du CSS",
                )

    def test_marges_entre_sections_comptees(self):
        """Sans la marge de `.zone`, dix zones courtes deborderaient la page."""
        # 60 arrets courts sur cinq zones : plusieurs sections partagent une
        # page et chaque zone qui suit la premiere paie 4 mm de marge basse.
        prefixes = ["L", "V", "G", "M", "FORUM"]
        stops = []
        for prefixe in prefixes:
            for numero in range(12):
                salle = prefixe if prefixe == "FORUM" else f"{prefixe}{100 + numero}"
                stops.append(arret("08:00", "08:55", salle, [eleve(f"{prefixe}{numero}")]))
        modele = self.modele({"stops": stops})
        self.assertEqual(len(modele["sections"]), 5)
        self.assertTrue(any(len(page["sections"]) > 1 for page in modele["pages"]))
        for page in modele["pages"]:
            self.assertLessEqual(self.hauteur_feuille(page), impression.CONTENT_HEIGHT_MM + 0.01)
            self.assertGreaterEqual(len(page["sections"]), 1)

    def test_zone_entiere_qui_tient_en_page_de_suite_n_est_pas_coupee(self):
        lobeau = [arret("08:00", "08:55", f"L{101 + i}", [eleve(f"L{i}")]) for i in range(30)]
        vallin = [arret("09:00", "09:55", f"V{i + 1:03d}", [eleve(f"V{i}")]) for i in range(30)]
        modele = self.modele({"stops": lobeau + vallin})
        coupees = [
            section["zone"]
            for page in modele["pages"]
            for section in page["sections"]
            if section["suite"]
        ]
        self.assertEqual(coupees, [], "aucune zone coupee si elle tient sur une page")
        vues = [
            row["eleve"]
            for page in modele["pages"]
            for section in page["sections"]
            for row in section["rows"]
        ]
        self.assertEqual(len(vues), 60)

    def test_arret_sans_eleve_reste_sur_le_papier(self):
        stops = [
            arret("08:00", "08:55", "L101", [eleve("AVEU")]),
            {"start": "09:00", "end": "09:55", "room": "PSDS", "students": []},
        ]
        modele = self.modele({"stops": stops})
        lignes = [row for page in modele["pages"] for section in page["sections"] for row in section["rows"]]
        self.assertEqual(len(lignes), 2)
        self.assertIn(impression.EMPTY_STOP, [row["eleve"] for row in lignes])
        self.assertEqual(modele["nb_arrets"], 2)

    def test_deux_zones_homonymes_ne_sont_pas_fusionnees(self):
        layout = Layout(
            etablissement="Lycee Henri Loritz",
            zones={
                "a": Zone(id="a", nom="ANNEXE", ordre=1),
                "b": Zone(id="b", nom="ANNEXE", ordre=2),
            },
            rules=[RoomRule(motif="A*", zone="a"), RoomRule(motif="B*", zone="b")],
            default_zone="zz",
            default_name="Cas particuliers / ADMIN",
        )
        stops = [
            arret("08:00", "08:55", "A101", [eleve("A Un")]),
            arret("08:00", "08:55", "B101", [eleve("B Un")]),
        ]
        modele = self.modele({"stops": stops}, layout)
        self.assertEqual([section["zone"] for section in modele["sections"]], ["ANNEXE", "ANNEXE"])

    def test_ordre_affiche_dit_le_regroupement(self):
        modele = self.modele(jeu_realiste())
        self.assertIn("Disposition de mon etablissement", modele["tri"])
        self.assertIn("regroupé par zone", modele["tri"])


if __name__ == "__main__":
    unittest.main()
