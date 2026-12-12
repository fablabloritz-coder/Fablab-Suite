"""Import de personnes avec différences choisies une par une.

Le fichier Pronote (CSV) ou la liste lue dans Pronote ne modifie jamais la base
directement. Un premier passage construit un aperçu : chaque différence est une
ligne, la valeur locale reste choisie par défaut et la valeur proposée est
montrée à côté. L'écriture n'a lieu qu'après validation des choix.
"""

from __future__ import annotations

import csv
import io
import json
import secrets
from dataclasses import dataclass, field as dataclass_field
from typing import Any, Iterable, Optional

from annuaire_sync import normalize_identity

KIND_MODIFICATION = "modification"
KIND_AJOUT = "ajout"
KIND_DEPART = "depart"
KIND_CONFLIT = "conflit"

CHOIX_GARDER = "garder"
CHOIX_PRENDRE = "prendre"

FIELD_LABELS = {
    "categorie": "Catégorie",
    "classe": "Classe",
    "email": "Email",
    "actif": "Statut",
}

CATEGORY_SYNONYMS = {
    "élève": "eleve",
    "elève": "eleve",
    "etudiant": "eleve",
    "étudiant": "eleve",
    "professeur": "enseignant",
    "prof": "enseignant",
}


class ImportVideError(ValueError):
    """Le fichier ne contient aucune personne exploitable."""


@dataclass
class ImportRecord:
    index: int
    nom: str
    prenom: str
    categorie: str = "eleve"
    classe: str = ""
    email: str = ""
    source_id: str = ""
    custom: dict[str, str] = dataclass_field(default_factory=dict)
    # Champs réellement fournis par la source. Une colonne absente ne doit
    # jamais être comparée à une valeur vide : ce serait une suppression
    # silencieuse avec « Tout prendre ».
    present: set[str] = dataclass_field(default_factory=set)

    def public(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "nom": self.nom,
            "prenom": self.prenom,
            "categorie": self.categorie,
            "classe": self.classe,
            "email": self.email,
            "source_id": self.source_id,
            "custom": dict(self.custom),
            "present": sorted(self.present),
        }

    @classmethod
    def from_public(cls, payload: dict[str, Any]) -> "ImportRecord":
        return cls(
            index=int(payload.get("index") or 0),
            nom=str(payload.get("nom") or ""),
            prenom=str(payload.get("prenom") or ""),
            categorie=str(payload.get("categorie") or "eleve"),
            classe=str(payload.get("classe") or ""),
            email=str(payload.get("email") or ""),
            source_id=str(payload.get("source_id") or ""),
            custom={
                str(key): str(value)
                for key, value in (payload.get("custom") or {}).items()
            },
            present={
                str(name) for name in (payload.get("present") or [])
            },
        )


@dataclass
class ImportRow:
    key: str
    kind: str
    nom: str
    prenom: str
    personne_id: Optional[int] = None
    record_index: Optional[int] = None
    field: str = ""
    label: str = ""
    current: str = ""
    proposed: str = ""
    custom_name: str = ""
    blocked: bool = False
    reason: str = ""
    loans: list[dict[str, str]] = dataclass_field(default_factory=list)
    reservations: list[dict[str, str]] = dataclass_field(default_factory=list)

    @property
    def take_by_default(self) -> bool:
        # Aucun ajout ni aucune modification ne part sans un choix explicite.
        return False


@dataclass
class ImportDiff:
    records: list[ImportRecord] = dataclass_field(default_factory=list)
    rows: list[ImportRow] = dataclass_field(default_factory=list)
    identical_fields: int = 0
    active_eleves: int = 0

    @property
    def modifications(self) -> list[ImportRow]:
        return [row for row in self.rows if row.kind == KIND_MODIFICATION]

    @property
    def ajouts(self) -> list[ImportRow]:
        return [row for row in self.rows if row.kind == KIND_AJOUT]

    @property
    def departs(self) -> list[ImportRow]:
        return [row for row in self.rows if row.kind == KIND_DEPART]

    @property
    def bloques(self) -> list[ImportRow]:
        return [row for row in self.departs if row.blocked]

    @property
    def conflits(self) -> list[ImportRow]:
        return [row for row in self.rows if row.kind == KIND_CONFLIT]

    @property
    def volume_alerte(self) -> bool:
        return len(self.departs) > max(5, self.active_eleves // 3)

    @property
    def has_difference(self) -> bool:
        return bool(self.rows)

    @property
    def counts(self) -> dict[str, int]:
        return {
            "modifications": len(self.modifications),
            "ajouts": len(self.ajouts),
            "departs": len(self.departs),
            "bloques": len(self.bloques),
            "conflits": len(self.conflits),
            "identiques": self.identical_fields,
        }

def parse_csv(
    content: str,
    *,
    custom_fields: Iterable[dict[str, Any]] = (),
    categories: Iterable[dict[str, Any]] = (),
) -> list[ImportRecord]:
    """Lit le CSV Pronote retravaillé, sans écrire en base."""
    text = str(content or "")
    first_line = text.split("\n")[0]
    if ";" in first_line:
        delimiter = ";"
    elif "\t" in first_line:
        delimiter = "\t"
    else:
        delimiter = ","

    cats_by_key = {str(c["cle"]): str(c["cle"]) for c in categories}
    cats_by_label = {
        str(c["libelle"]).casefold(): str(c["cle"]) for c in categories
    }
    fields = list(custom_fields)

    records: list[ImportRecord] = []
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    headers = {str(name).strip().casefold() for name in (reader.fieldnames or [])}

    def present(*names: str) -> bool:
        return any(name.casefold() in headers for name in names)

    for line_no, line in enumerate(reader, start=2):
        nom = (
            line.get("nom") or line.get("Nom") or ""
        ).strip().upper()
        prenom = (
            line.get("prenom")
            or line.get("Prenom")
            or line.get("Prénom")
            or line.get("prénom")
            or ""
        ).strip().title()
        if not nom or not prenom or nom.startswith("#"):
            continue
        categorie = (
            line.get("categorie")
            or line.get("Categorie")
            or line.get("Catégorie")
            or line.get("catégorie")
            or ""
        ).strip().casefold()
        if categorie in cats_by_key:
            categorie = cats_by_key[categorie]
        elif categorie in cats_by_label:
            categorie = cats_by_label[categorie]
        elif categorie in CATEGORY_SYNONYMS:
            categorie = CATEGORY_SYNONYMS[categorie]
        elif not categorie:
            categorie = "non_enseignant"

        classe = (line.get("classe") or line.get("Classe") or "").strip()
        email = (
            line.get("email")
            or line.get("Email")
            or line.get("e-mail")
            or line.get("E-mail")
            or line.get("courriel")
            or line.get("Courriel")
            or ""
        ).strip().lower()

        custom: dict[str, str] = {}
        present_fields: set[str] = set()
        if present("categorie", "catégorie"):
            present_fields.add("categorie")
        if present("classe"):
            present_fields.add("classe")
        if present("email", "e-mail", "courriel"):
            present_fields.add("email")
        for champ in fields:
            name = str(champ.get("nom_champ") or "")
            if present(f"custom_{name}"):
                present_fields.add(name)
            value = str(line.get(f"custom_{name}") or "").strip()
            if champ.get("type_champ") == "case_a_cocher":
                value = (
                    "oui"
                    if value.casefold() in ("1", "true", "vrai", "oui", "yes", "x")
                    else ""
                )
            custom[name] = value

        records.append(
            ImportRecord(
                index=line_no,
                nom=nom,
                prenom=prenom,
                categorie=categorie,
                classe=classe,
                email=email,
                custom=custom,
                present=present_fields,
            )
        )

    if not records:
        raise ImportVideError(
            "Aucune personne n'a été lue dans le fichier. Vérifiez les colonnes "
            "nom et prénom, puis réessayez. Rien n'a été appliqué."
        )
    return records


def records_from_pronote(eleves: Iterable[Any]) -> list[ImportRecord]:
    """Convertit la lecture Pronote en lignes d'import comparables."""
    records: list[ImportRecord] = []
    for index, eleve in enumerate(eleves, start=1):
        nom = str(getattr(eleve, "nom", "") or "").strip().upper()
        prenom = str(getattr(eleve, "prenom", "") or "").strip().title()
        if not nom or not prenom:
            continue
        records.append(
            ImportRecord(
                index=index,
                nom=nom,
                prenom=prenom,
                categorie=str(getattr(eleve, "categorie", "eleve") or "eleve"),
                classe=str(getattr(eleve, "classe", "") or "").strip(),
                source_id=str(getattr(eleve, "source_id", "") or "").strip(),
                present={"categorie", "classe"},
            )
        )
    if not records:
        raise ImportVideError(
            "Pronote n'a renvoyé aucun élève exploitable. Vérifiez les droits "
            "du compte et les classes visibles. Rien n'a été appliqué."
        )
    return records


def _custom_values(conn: Any) -> dict[int, dict[str, str]]:
    rows = conn.execute(
        """SELECT v.entite_id, c.nom_champ, v.valeur
           FROM valeurs_champs_personnalises v
           JOIN champs_personnalises c ON c.id = v.champ_id
           WHERE c.entite = 'personne'"""
    ).fetchall()
    values: dict[int, dict[str, str]] = {}
    for row in rows:
        values.setdefault(int(row["entite_id"]), {})[
            str(row["nom_champ"])
        ] = str(row["valeur"] or "")
    return values


def _blocking(conn: Any, personne_id: int) -> dict[str, Any]:
    loans = conn.execute(
        """SELECT descriptif_objets, date_emprunt, date_retour_prevue
           FROM prets
           WHERE personne_id = ? AND retour_confirme = 0
           ORDER BY date_emprunt""",
        (personne_id,),
    ).fetchall()
    reservations = conn.execute(
        """SELECT date_reservation, date_fin_reservation, statut
           FROM reservations
           WHERE personne_id = ?
             AND statut IN ('demande', 'confirmee')
             AND datetime(REPLACE(COALESCE(NULLIF(date_fin_reservation, ''),
                                          date_reservation), 'T', ' '))
                 >= datetime('now', 'localtime')
           ORDER BY date_reservation""",
        (personne_id,),
    ).fetchall()
    loan_rows = [
        {
            "objet": str(row["descriptif_objets"] or "Objet non précisé"),
            "date": str(row["date_emprunt"] or ""),
            "retour": str(row["date_retour_prevue"] or ""),
        }
        for row in loans
    ]
    reservation_rows = [
        {
            "date": str(row["date_reservation"] or ""),
            "fin": str(row["date_fin_reservation"] or ""),
            "statut": str(row["statut"] or ""),
        }
        for row in reservations
    ]
    reasons: list[str] = []
    if loan_rows:
        count = len(loan_rows)
        reasons.append(f"{count} prêt(s) non rendu(s)")
    if reservation_rows:
        count = len(reservation_rows)
        reasons.append(f"{count} réservation(s) à venir")
    return {
        "blocked": bool(reasons),
        "reason": " et ".join(reasons),
        "loans": loan_rows,
        "reservations": reservation_rows,
    }


def build_import_diff(
    conn: Any,
    records: Iterable[ImportRecord],
    *,
    custom_fields: Iterable[dict[str, Any]] = (),
) -> ImportDiff:
    """Construit toutes les différences, sans modifier la base."""
    source = list(records)
    fields = list(custom_fields)
    local = conn.execute(
        """SELECT id, nom, prenom, categorie, classe, email, actif, pronote_id
           FROM personnes"""
    ).fetchall()
    custom_values = _custom_values(conn)

    by_source: dict[str, Any] = {}
    by_email: dict[str, list[Any]] = {}
    by_name: dict[tuple[str, str], list[Any]] = {}
    for row in local:
        source_id = str(row["pronote_id"] or "").strip()
        if source_id:
            by_source[source_id] = row
        email = str(row["email"] or "").strip().casefold()
        if email:
            by_email.setdefault(email, []).append(row)
        key = (
            normalize_identity(row["nom"]),
            normalize_identity(row["prenom"]),
        )
        by_name.setdefault(key, []).append(row)

    diff = ImportDiff(records=source)
    diff.active_eleves = sum(
        1
        for row in local
        if int(row["actif"] or 0) and str(row["categorie"] or "") == "eleve"
    )
    matched: set[int] = set()
    ambiguous_ids: set[int] = set()
    conflit_keys: set[str] = set()
    source_counts: dict[tuple[str, str, str], int] = {}
    for record in source:
        identity = (
            normalize_identity(record.nom),
            normalize_identity(record.prenom),
            record.categorie,
        )
        source_counts[identity] = source_counts.get(identity, 0) + 1

    def add_field(
        personne: Any,
        rec: ImportRecord,
        name: str,
        label: str,
        current: str,
        proposed: str,
        *,
        custom_name: str = "",
    ) -> None:
        if (current or "").strip() == (proposed or "").strip():
            diff.identical_fields += 1
            return
        diff.rows.append(
            ImportRow(
                key=f"{int(personne['id'])}:{custom_name or name}",
                kind=KIND_MODIFICATION,
                nom=str(personne["nom"] or ""),
                prenom=str(personne["prenom"] or ""),
                personne_id=int(personne["id"]),
                field=name,
                label=label,
                current=current,
                proposed=proposed,
                custom_name=custom_name,
            )
        )

    def add_conflit(
        rec: ImportRecord, count: int, *, source_duplicate: bool = False
    ) -> None:
        key = f"conflit:{rec.index}"
        if key in conflit_keys:
            return
        conflit_keys.add(key)
        if source_duplicate:
            reason = (
                f"{count} lignes du fichier portent ce nom et cette catégorie. "
                "Aucune valeur n'est appliquée automatiquement."
            )
        else:
            reason = (
                f"{count} fiches locales portent ce nom. "
                "Aucune ne sera désactivée automatiquement."
            )
        diff.rows.append(
            ImportRow(
                key=key,
                kind=KIND_CONFLIT,
                nom=rec.nom,
                prenom=rec.prenom,
                label="Homonymes",
                proposed="Rapprochement manuel",
                blocked=True,
                reason=reason,
            )
        )

    for rec in source:
        identity = (
            normalize_identity(rec.nom),
            normalize_identity(rec.prenom),
            rec.categorie,
        )
        if source_counts.get(identity, 0) > 1:
            name_key = (identity[0], identity[1])
            ambiguous_ids.update(
                int(row["id"]) for row in by_name.get(name_key, [])
            )
            add_conflit(rec, source_counts[identity], source_duplicate=True)
            continue

        match = by_source.get(rec.source_id) if rec.source_id else None
        if match is None and rec.email:
            candidates = by_email.get(rec.email.casefold(), [])
            if len(candidates) == 1:
                match = candidates[0]
            elif len(candidates) > 1:
                ambiguous_ids.update(int(row["id"]) for row in candidates)
                add_conflit(rec, len(candidates))
                continue
        if match is None:
            key = (
                normalize_identity(rec.nom),
                normalize_identity(rec.prenom),
            )
            candidates = by_name.get(key, [])
            same_category = [
                row
                for row in candidates
                if str(row["categorie"] or "") == rec.categorie
            ]
            active = [row for row in candidates if int(row["actif"] or 0)]
            if len(same_category) == 1:
                match = same_category[0]
            elif len(active) == 1:
                match = active[0]
            elif len(candidates) > 1:
                ambiguous_ids.update(int(row["id"]) for row in candidates)
                add_conflit(rec, len(candidates))
                continue

        if match is None:
            diff.rows.append(
                ImportRow(
                    key=f"add:{rec.index}",
                    kind=KIND_AJOUT,
                    nom=rec.nom,
                    prenom=rec.prenom,
                    record_index=rec.index,
                    proposed=rec.classe or rec.categorie or "Nouvelle personne",
                    label="Nouvelle personne",
                )
            )
            continue

        personne_id = int(match["id"])
        matched.add(personne_id)
        if not int(match["actif"] or 0):
            add_field(
                match,
                rec,
                "actif",
                FIELD_LABELS["actif"],
                "Inactif",
                "Actif",
            )
        if "categorie" in rec.present:
            add_field(
                match,
                rec,
                "categorie",
                FIELD_LABELS["categorie"],
                str(match["categorie"] or ""),
                rec.categorie,
            )
        if "classe" in rec.present:
            add_field(
                match,
                rec,
                "classe",
                FIELD_LABELS["classe"],
                str(match["classe"] or ""),
                rec.classe,
            )
        if "email" in rec.present:
            add_field(
                match,
                rec,
                "email",
                FIELD_LABELS["email"],
                str(match["email"] or ""),
                rec.email,
            )
        current_custom = custom_values.get(personne_id, {})
        for champ in fields:
            name = str(champ.get("nom_champ") or "")
            if name not in rec.present:
                continue
            add_field(
                match,
                rec,
                name,
                str(champ.get("label") or name),
                str(current_custom.get(name) or ""),
                str(rec.custom.get(name) or ""),
                custom_name=name,
            )

    for row in local:
        if not int(row["actif"] or 0):
            continue
        if str(row["categorie"] or "") != "eleve":
            continue
        personne_id = int(row["id"])
        if personne_id in matched or personne_id in ambiguous_ids:
            continue
        info = _blocking(conn, personne_id)
        diff.rows.append(
            ImportRow(
                key=f"off:{personne_id}",
                kind=KIND_DEPART,
                nom=str(row["nom"] or ""),
                prenom=str(row["prenom"] or ""),
                personne_id=personne_id,
                field="actif",
                label=FIELD_LABELS["actif"],
                current="Actif",
                proposed="Inactif",
                blocked=bool(info["blocked"]),
                reason=str(info["reason"] or ""),
                loans=list(info["loans"]),
                reservations=list(info["reservations"]),
            )
        )

    return diff


@dataclass
class ImportResult:
    additions: int = 0
    modifications: int = 0
    deactivations: int = 0
    blocked: int = 0
    unchanged: int = 0
    log_id: int = 0
    detail: list[dict[str, Any]] = dataclass_field(default_factory=list)

    @property
    def total(self) -> int:
        return self.additions + self.modifications + self.deactivations


def _set_custom(conn: Any, personne_id: int, name: str, value: str) -> None:
    champ = conn.execute(
        "SELECT id FROM champs_personnalises WHERE entite = 'personne' "
        "AND nom_champ = ?",
        (name,),
    ).fetchone()
    if champ is None:
        return
    conn.execute(
        "DELETE FROM valeurs_champs_personnalises WHERE champ_id = ? AND entite_id = ?",
        (champ["id"], personne_id),
    )
    if value:
        conn.execute(
            "INSERT INTO valeurs_champs_personnalises (champ_id, entite_id, valeur) "
            "VALUES (?, ?, ?)",
            (champ["id"], personne_id, value),
        )


def apply_import(
    conn: Any,
    diff: ImportDiff,
    choices: dict[str, bool],
    *,
    source: str = "fichier Pronote",
) -> ImportResult:
    """Applique seulement les lignes dont le choix vaut « prendre »."""
    records = {record.index: record for record in diff.records}
    result = ImportResult()
    for row in diff.rows:
        if not choices.get(row.key):
            result.unchanged += 1
            continue
        if row.blocked:
            result.blocked += 1
            continue

        if row.kind == KIND_AJOUT:
            record = records.get(int(row.record_index or 0))
            if record is None:
                result.unchanged += 1
                continue
            cursor = conn.execute(
                """INSERT INTO personnes
                   (nom, prenom, categorie, classe, email, actif,
                    pronote_id, nom_normalise, prenom_normalise)
                   VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?)""",
                (
                    record.nom,
                    record.prenom,
                    record.categorie,
                    record.classe,
                    record.email,
                    record.source_id,
                    normalize_identity(record.nom),
                    normalize_identity(record.prenom),
                ),
            )
            personne_id = int(cursor.lastrowid)
            for name, value in record.custom.items():
                _set_custom(conn, personne_id, name, value)
            result.additions += 1
            result.detail.append(
                {
                    "type": KIND_AJOUT,
                    "personne_id": personne_id,
                    "nom": record.nom,
                    "prenom": record.prenom,
                    "classe": record.classe,
                }
            )
            continue

        if row.kind == KIND_MODIFICATION:
            if row.field == "actif":
                conn.execute(
                    "UPDATE personnes SET actif = 1 WHERE id = ?",
                    (row.personne_id,),
                )
            elif row.custom_name:
                _set_custom(conn, int(row.personne_id), row.custom_name, row.proposed)
            elif row.field in ("categorie", "classe", "email"):
                conn.execute(
                    f"UPDATE personnes SET {row.field} = ? WHERE id = ?",
                    (row.proposed, row.personne_id),
                )
            else:
                result.unchanged += 1
                continue
            result.modifications += 1
            result.detail.append(
                {
                    "type": KIND_MODIFICATION,
                    "personne_id": row.personne_id,
                    "nom": row.nom,
                    "prenom": row.prenom,
                    "champ": row.custom_name or row.field,
                    "label": row.label,
                    "avant": row.current,
                    "apres": row.proposed,
                }
            )
            continue

        if row.kind == KIND_DEPART:
            info = _blocking(conn, int(row.personne_id))
            if info["blocked"]:
                result.blocked += 1
                result.detail.append(
                    {
                        "type": "bloque",
                        "personne_id": row.personne_id,
                        "nom": row.nom,
                        "prenom": row.prenom,
                        "raison": info["reason"],
                    }
                )
                continue
            conn.execute(
                "UPDATE personnes SET actif = 0 WHERE id = ?",
                (row.personne_id,),
            )
            result.deactivations += 1
            result.detail.append(
                {
                    "type": KIND_DEPART,
                    "personne_id": row.personne_id,
                    "nom": row.nom,
                    "prenom": row.prenom,
                }
            )

    cursor = conn.execute(
        """INSERT INTO personnes_import_log
           (source, ajouts, modifications, desactivations, bloques, detail_json)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (
            source,
            result.additions,
            result.modifications,
            result.deactivations,
            result.blocked,
            json.dumps(result.detail, ensure_ascii=False),
        ),
    )
    result.log_id = int(cursor.lastrowid)
    return result


def save_draft(conn: Any, source: str, records: Iterable[ImportRecord]) -> str:
    """Garde les lignes lues le temps de la validation."""
    token = secrets.token_urlsafe(24)
    conn.execute(
        "DELETE FROM personnes_import_drafts "
        "WHERE created_at < datetime('now', '-1 day')"
    )
    conn.execute(
        "INSERT INTO personnes_import_drafts (token, source, payload_json) "
        "VALUES (?, ?, ?)",
        (
            token,
            source,
            json.dumps(
                {"records": [record.public() for record in records]},
                ensure_ascii=False,
            ),
        ),
    )
    return token


def load_draft(conn: Any, token: str) -> Optional[tuple[str, list[ImportRecord]]]:
    row = conn.execute(
        """SELECT source, payload_json FROM personnes_import_drafts
           WHERE token = ? AND created_at >= datetime('now', '-1 day')""",
        (str(token or ""),),
    ).fetchone()
    if row is None:
        return None
    try:
        payload = json.loads(row["payload_json"] or "{}")
    except (TypeError, ValueError):
        return None
    records = [
        ImportRecord.from_public(item)
        for item in payload.get("records", [])
        if isinstance(item, dict)
    ]
    return str(row["source"] or ""), records


def delete_draft(conn: Any, token: str) -> None:
    conn.execute(
        "DELETE FROM personnes_import_drafts WHERE token = ?", (str(token or ""),)
    )


def read_log(conn: Any, limit: int = 10) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT * FROM personnes_import_log
           ORDER BY applied_at DESC, id DESC LIMIT ?""",
        (limit,),
    ).fetchall()
    entries: list[dict[str, Any]] = []
    for row in rows:
        try:
            detail = json.loads(row["detail_json"] or "[]")
        except (TypeError, ValueError):
            detail = []
        entries.append({"ligne": row, "detail": detail})
    return entries


def read_log_entry(conn: Any, log_id: int) -> Optional[dict[str, Any]]:
    row = conn.execute(
        "SELECT * FROM personnes_import_log WHERE id = ?", (log_id,)
    ).fetchone()
    if row is None:
        return None
    try:
        detail = json.loads(row["detail_json"] or "[]")
    except (TypeError, ValueError):
        detail = []
    return {"ligne": row, "detail": detail}
