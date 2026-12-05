"""Generation des checklists FabInventory au format PDF, cote serveur.

Les pages HTML restent la reference pour l'impression navigateur. Ce module
produit le meme contenu en PDF A4, sans passer par le navigateur, pour les
exports des logiciels importants. Les polices Helvetica integrees au PDF ne
couvrent que l'Europe occidentale : les caracteres typographiques courants sont
remplaces et les autres sont rendus par ``?``.
"""

from __future__ import annotations

from fpdf import FPDF
from fpdf.fonts import FontFace

PAGE_MARGIN_MM = 10
TABLE_WIDTH_MM = 190

CATEGORY_LABELS = {
    "main": "Principal",
    "update": "Mise à jour",
    "plugin": "Plugin",
    "addon": "Add-on",
    "composant": "Composant",
    "doublon": "Doublon",
}

LICENSE_LABELS = {
    "": "-",
    "reseau": "Réseau",
    "fichier_local": "Fichier local",
    "numero_serie_contrat": "Numéro série / contrat",
    "mot_de_passe": "Mot de passe",
}

TRANSLATIONS = str.maketrans(
    {
        "\u2013": "-",
        "\u2014": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2026": "...",
        "\u0153": "oe",
        "\u0152": "OE",
        "\u20ac": "EUR",
        "\u2022": "-",
        "\u00a0": " ",
    }
)


def _text(value) -> str:
    """Texte compatible avec les polices PDF integrees (Latin-1)."""
    return (
        str(value or "")
        .translate(TRANSLATIONS)
        .encode("latin-1", "replace")
        .decode("latin-1")
    )


class _ChecklistPDF(FPDF):
    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Helvetica", size=7)
        self.set_text_color(90, 100, 115)
        self.cell(
            0,
            5,
            f"FabInventory - page {self.page_no()}/{{nb}}",
            align="C",
        )


def _render(
    *,
    title: str,
    subtitle: str,
    summary: str,
    headings: tuple[str, ...],
    widths: tuple[float, ...],
    rows: list[list[str]],
    orientation: str = "P",
) -> bytes:
    pdf = _ChecklistPDF(orientation=orientation, unit="mm", format="A4")
    pdf.set_margins(PAGE_MARGIN_MM, PAGE_MARGIN_MM, PAGE_MARGIN_MM)
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.set_compression(False)
    pdf.set_title(_text(title))
    pdf.set_creator("FabInventory")
    pdf.alias_nb_pages()
    pdf.add_page()

    pdf.set_text_color(22, 35, 59)
    pdf.set_font("Helvetica", "B", 16)
    pdf.multi_cell(0, 8, _text(title), new_x="LMARGIN", new_y="NEXT")

    pdf.set_text_color(92, 102, 120)
    pdf.set_font("Helvetica", size=9)
    pdf.multi_cell(0, 5, _text(subtitle), new_x="LMARGIN", new_y="NEXT")

    pdf.ln(1)
    pdf.set_text_color(23, 59, 122)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(0, 6, _text(summary), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    pdf.set_text_color(22, 35, 59)
    pdf.set_font("Helvetica", size=8)
    with pdf.table(
        col_widths=widths,
        text_align=("CENTER",) + ("LEFT",) * (len(headings) - 1),
        line_height=4.5,
        headings_style=FontFace(
            emphasis="BOLD",
            fill_color=(219, 231, 255),
            color=(15, 47, 102),
        ),
        borders_layout="ALL",
        repeat_headings=1,
        padding=1.5,
    ) as table:
        header = table.row()
        for heading in headings:
            header.cell(_text(heading))
        for row in rows:
            cells = table.row()
            for value in row:
                cells.cell(_text(value))

    return bytes(pdf.output())


def build_master_checklist_pdf(
    *,
    master_name: str,
    label: str,
    scan_date: str,
    generated_at: str,
    software_rows,
    title: str = "Checklist des logiciels importants",
    summary: str = None,
) -> bytes:
    """PDF d'une checklist de master, pour l'usage demande."""
    subtitle = master_name
    if label:
        subtitle += f" - {label}"
    if scan_date:
        subtitle += f"\nDernier scan : {scan_date}"
    subtitle += f"\nGénéré le {generated_at}"

    rows = [
        [
            "[ ]",
            row["software_name"],
            row["software_version"] or "-",
            row["software_editor"] or "-",
            row["software_source"] or "-",
            CATEGORY_LABELS.get(
                row["software_category"], row["software_category"] or "-"
            ),
            LICENSE_LABELS.get(
                row.get("license_type", ""), row.get("license_type", "") or "-"
            ),
            row["note"],
        ]
        for row in software_rows
    ]
    count = len(software_rows)
    if summary is None:
        summary = (
            f"{count} logiciel{'s' if count != 1 else ''} marqué"
            f"{'s' if count != 1 else ''} important"
            f"{'s' if count != 1 else ''}"
        )
    return _render(
        title=title,
        subtitle=subtitle,
        summary=summary,
        headings=(
            "Fait",
            "Logiciel",
            "Version",
            "Éditeur",
            "Source",
            "Catégorie",
            "Licence",
            "Note",
        ),
        widths=(9, 38, 17, 27, 18, 17, 30, 34),
        rows=rows,
    )


def build_parc_checklist_pdf(*, generated_at: str, importants) -> bytes:
    """PDF de la checklist des importants de tout le parc."""
    rows = [
        [
            "[ ]",
            row["software_name"],
            ", ".join(row["versions"]) or "-",
            str(len(row["masters"])),
            row["license_label"] if row["licensed"] else "-",
            "; ".join(row["notes"]),
        ]
        for row in importants
    ]
    count = len(importants)
    return _render(
        title="Checklist des logiciels importants du parc",
        subtitle=(
            "Dernier scan de chaque master inventorié"
            f"\nGénéré le {generated_at}"
        ),
        summary=f"{count} logiciel{'s' if count != 1 else ''} à vérifier",
        headings=("Fait", "Logiciel", "Versions", "Masters", "Licence", "Notes"),
        widths=(9, 55, 50, 18, 30, 28),
        rows=rows,
    )


def build_history_pdf(*, master_name: str, generated_at: str, query: str, rows) -> bytes:
    """PDF paysage de l'historique filtre d'un master."""
    subtitle = f"{master_name}\nGénéré le {generated_at}"
    if query:
        subtitle += f"\nRecherche : {query}"
    report_rows = [list(row) for row in rows]
    if not report_rows:
        report_rows = [["", "", "Aucune entrée pour ce filtre", "", "", ""]]
    count = len(rows)
    return _render(
        title="Historique du master",
        subtitle=subtitle,
        summary=f"{count} entrée{'s' if count != 1 else ''}",
        headings=("Horodatage", "Type", "Résumé", "Logiciel", "Détail", "Utilisateur"),
        widths=(32, 24, 58, 42, 99, 22),
        rows=report_rows,
        orientation="L",
    )
