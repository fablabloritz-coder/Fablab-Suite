"""Contrôle du document vivant des règles de rapprochement de l'Annuaire.

Vérifie que `docs/ANNUAIRE-REGLES-RAPPROCHEMENT.md` existe, qu'il est référencé
depuis le README, que les sections attendues sont présentes et que chaque règle
`### R<n>` porte une date valide et les champs obligatoires.

    python3 -m unittest tests.test_annuaire_regles_doc -v
"""
import datetime
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "ANNUAIRE-REGLES-RAPPROCHEMENT.md"
README = ROOT / "README.md"

TITRE_REGLE = re.compile(r"^### (R\d+)\b.*$")
DATE_REGLE = re.compile(r"^- \*\*Date\*\* : (\d{4}-\d{2}-\d{2})\b", re.MULTILINE)
CHAMPS_OBLIGATOIRES = ("Date", "Règle", "Raison", "Exemples", "Comportement")


def decouper_regles(texte):
    """Retourne les blocs de règles `### R<n>` avec leur identifiant."""
    regles = []
    courante = None
    for ligne in texte.splitlines():
        titre = TITRE_REGLE.match(ligne)
        if titre:
            if courante:
                regles.append(courante)
            courante = {"id": titre.group(1), "lignes": [ligne]}
        elif ligne.startswith("## ") or ligne.startswith("### "):
            if courante:
                regles.append(courante)
                courante = None
        elif courante is not None:
            courante["lignes"].append(ligne)
    if courante:
        regles.append(courante)
    return regles


def valeur_champ(regle, nom):
    motif = re.compile(
        r"^- \*\*" + re.escape(nom) + r"\*\* : (.+)$", re.MULTILINE
    )
    trouve = motif.search("\n".join(regle["lignes"]))
    return trouve.group(1).strip() if trouve else ""


def date_valide(texte):
    try:
        datetime.date.fromisoformat(texte)
    except ValueError:
        return False
    return True


def regles_sans_date(texte):
    """Identifiants des règles sans date ISO valide (même motif que le contrôle)."""
    manquantes = []
    for regle in decouper_regles(texte):
        trouve = DATE_REGLE.search("\n".join(regle["lignes"]))
        if not trouve or not date_valide(trouve.group(1)):
            manquantes.append(regle["id"])
    return manquantes


class AnnuaireReglesDocumentTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.texte = DOC.read_text(encoding="utf-8")

    def test_document_existe(self):
        self.assertTrue(DOC.is_file(), f"Document absent : {DOC}")

    def test_document_reference_depuis_readme(self):
        readme = README.read_text(encoding="utf-8")
        self.assertIn("docs/ANNUAIRE-REGLES-RAPPROCHEMENT.md", readme)

    def test_sections_attendues(self):
        for section in (
            "## 1. Normalisation et identité",
            "## 2. Fiches, archives et comptes spéciaux",
            "## 3. Connexion, comptes et droits",
            "## 4. Import et données",
            "## Cas en attente de décision",
            "## Comment tenir à jour",
        ):
            self.assertIn(section, self.texte)

    def test_au_moins_dix_regles_datees(self):
        regles = decouper_regles(self.texte)
        self.assertGreaterEqual(len(regles), 10)
        self.assertEqual(regles_sans_date(self.texte), [])

    def test_chaque_regle_a_une_date_et_les_champs_obligatoires(self):
        regles = decouper_regles(self.texte)
        self.assertTrue(regles)
        for regle in regles:
            with self.subTest(regle=regle["id"]):
                date = valeur_champ(regle, "Date")
                self.assertRegex(date, r"^\d{4}-\d{2}-\d{2}\b")
                self.assertTrue(
                    date_valide(date[:10]),
                    f"{regle['id']} : date invalide {date!r}",
                )
                for champ in CHAMPS_OBLIGATOIRES:
                    if champ == "Date":
                        continue
                    self.assertTrue(
                        valeur_champ(regle, champ),
                        f"{regle['id']} : champ {champ} manquant ou vide",
                    )

    def test_les_regles_2026_12_23_sont_presentes(self):
        dates_23 = [
            regle["id"] for regle in decouper_regles(self.texte)
            if valeur_champ(regle, "Date").startswith("2026-12-23")
        ]
        self.assertGreaterEqual(len(dates_23), 6)

    def test_une_regle_sans_date_est_detectee(self):
        texte = (
            "## Règles\n\n"
            "### R1 — Règle datée\n"
            "- **Date** : 2026-12-23\n"
            "- **Règle** : exemple.\n\n"
            "### R2 — Règle sans date\n"
            "- **Règle** : exemple.\n"
        )
        self.assertEqual(regles_sans_date(texte), ["R2"])

    def test_date_impossible_detectee(self):
        texte = (
            "### R1 — Date impossible\n"
            "- **Date** : 2026-99-99\n"
        )
        self.assertEqual(regles_sans_date(texte), ["R1"])


if __name__ == "__main__":
    unittest.main()
