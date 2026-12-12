"""Rapprochement de l'annuaire PretGo avec une source d'élèves.

PretGo reste la source de vérité locale. ``build_diff`` ne modifie rien : il
propose un diff. L'écriture n'a lieu que dans ``apply_selected``, appelée par
la route après validation explicite des lignes cochées.

Règles de rapprochement, dans cet ordre :

1. ``pronote_id`` identique (rattachement déjà validé) ;
2. nom + prénom normalisés (sans accents, casse ni ponctuation) avec date de
   naissance identique quand les deux côtés en ont une ;
3. nom + prénom uniques des deux côtés, sans date de naissance exploitable.

Un homonyme (plusieurs candidats locaux ou plusieurs élèves Pronote du même
nom) n'est jamais fusionné : il apparaît dans « à vérifier ».

Les personnes sans ``pronote_id`` et absentes de la source ne sont jamais
désactivées : elles peuvent avoir été saisies à la main (enseignants, agents,
visiteurs) et restent hors du périmètre de la synchro.
"""

from __future__ import annotations

import datetime as dt
import json
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

KIND_AJOUT = "ajout"
KIND_CLASSE = "classe"
KIND_LIEN = "lien"
KIND_REACTIVATION = "reactivation"
KIND_DESACTIVATION = "desactivation"
KIND_BLOQUEE = "bloquee"
KIND_CONFLIT = "conflit"

SELECTABLE_KINDS = (
    KIND_AJOUT,
    KIND_CLASSE,
    KIND_LIEN,
    KIND_REACTIVATION,
    KIND_DESACTIVATION,
)


class DiffIncompleteError(ValueError):
    """Le diff est refuse car la source Pronote n'a pas ete lue entierement."""


def normalize_identity(value: Any) -> str:
    """Forme comparable d'un nom : sans accent, casse ni ponctuation."""
    text = str(value or "").strip()
    decomposed = unicodedata.normalize("NFKD", text)
    without_accents = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )
    cleaned = without_accents.replace("'", " ").replace("’", " ")
    cleaned = cleaned.replace("-", " ").replace("_", " ")
    return " ".join(cleaned.casefold().split())


def clean_nom(value: Any) -> str:
    return " ".join(str(value or "").split()).upper()


def clean_prenom(value: Any) -> str:
    return " ".join(str(value or "").split()).title()


def _date_only(value: Any) -> str:
    """Date ISO ``AAAA-MM-JJ`` depuis une date, un datetime ou une chaîne."""
    if value in (None, ""):
        return ""
    if isinstance(value, dt.datetime):
        return value.date().isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    text = str(value).strip()
    if not text:
        return ""
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y"):
        try:
            return dt.datetime.strptime(text[:10], fmt).date().isoformat()
        except ValueError:
            continue
    return text[:10]


@dataclass(frozen=True)
class SourcePerson:
    """Élève proposé par une source (Pronote, CSV…), déjà normalisé."""

    source_id: str
    nom: str
    prenom: str
    classe: str = ""
    date_naissance: str = ""
    categorie: str = "eleve"

    @property
    def nom_propre(self) -> str:
        return clean_nom(self.nom)

    @property
    def prenom_propre(self) -> str:
        return clean_prenom(self.prenom)

    @property
    def nom_normalise(self) -> str:
        return normalize_identity(self.nom)

    @property
    def prenom_normalise(self) -> str:
        return normalize_identity(self.prenom)

    @property
    def date_iso(self) -> str:
        return _date_only(self.date_naissance)


@dataclass(frozen=True)
class DiffRow:
    key: str
    kind: str
    nom: str
    prenom: str
    classe: str = ""
    ancienne_classe: str = ""
    raison: str = ""
    personne_id: Optional[int] = None
    source_id: str = ""
    date_naissance: str = ""

    @property
    def selectionnable(self) -> bool:
        return self.kind in SELECTABLE_KINDS


@dataclass
class Diff:
    rows: list[DiffRow] = field(default_factory=list)
    # Nombre de personnes actives déjà rattachées à Pronote : sert au garde-fou
    # de volume quand le compte ne voit qu'une partie des classes.
    linked_actifs: int = 0

    def of_kind(self, kind: str) -> list[DiffRow]:
        return [row for row in self.rows if row.kind == kind]

    @property
    def ajouts(self) -> list[DiffRow]:
        return self.of_kind(KIND_AJOUT)

    @property
    def classes(self) -> list[DiffRow]:
        return self.of_kind(KIND_CLASSE)

    @property
    def liens(self) -> list[DiffRow]:
        return self.of_kind(KIND_LIEN)

    @property
    def reactivations(self) -> list[DiffRow]:
        return self.of_kind(KIND_REACTIVATION)

    @property
    def desactivations(self) -> list[DiffRow]:
        return self.of_kind(KIND_DESACTIVATION)

    @property
    def bloquees(self) -> list[DiffRow]:
        return self.of_kind(KIND_BLOQUEE)

    @property
    def conflits(self) -> list[DiffRow]:
        return self.of_kind(KIND_CONFLIT)

    @property
    def counts(self) -> dict[str, int]:
        return {
            "ajouts": len(self.ajouts),
            "classes": len(self.classes),
            "liens": len(self.liens),
            "reactivations": len(self.reactivations),
            "desactivations": len(self.desactivations),
            "bloques": len(self.bloquees),
            "conflits": len(self.conflits),
        }

    @property
    def volume_alerte(self) -> bool:
        """Trop de départs d'un coup : droits partiels ou liste incomplète."""
        return len(self.desactivations) > max(5, self.linked_actifs // 3)

    def selectable(self) -> dict[str, DiffRow]:
        return {row.key: row for row in self.rows if row.selectionnable}


def _format_when(value: str) -> str:
    """« 2026-12-12 10:00:00 » ou « 2026-12-12T10:00 » → « 12/12/2026 à 10:00 »."""
    text = str(value or "").strip().replace("T", " ")
    try:
        parsed = dt.datetime.strptime(text[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        try:
            parsed = dt.datetime.strptime(text[:16], "%Y-%m-%d %H:%M")
        except ValueError:
            return text or "date inconnue"
    if parsed.hour == 0 and parsed.minute == 0:
        return parsed.strftime("%d/%m/%Y")
    return parsed.strftime("%d/%m/%Y à %H:%M")


def blocking_reason(conn: Any, personne_id: int, now: Optional[dt.datetime] = None) -> str:
    """Motif de blocage d'un départ, en clair, ou chaîne vide.

    Un prêt non rendu **ou** une réservation à venir (demandée/confirmée dont
    la fin n'est pas passée) empêchent la désactivation.
    """
    now = now or dt.datetime.now()
    now_text = now.strftime("%Y-%m-%d %H:%M:%S")
    prets = conn.execute(
        """SELECT COUNT(*) AS total, MIN(descriptif_objets) AS objet
           FROM prets WHERE personne_id = ? AND retour_confirme = 0""",
        (personne_id,),
    ).fetchone()
    reservation = conn.execute(
        """SELECT date_reservation, date_fin_reservation
           FROM reservations
           WHERE personne_id = ?
             AND statut IN ('demande', 'confirmee')
             AND datetime(REPLACE(COALESCE(NULLIF(date_fin_reservation, ''),
                                          date_reservation), 'T', ' ')) >= ?
           ORDER BY date_reservation ASC LIMIT 1""",
        (personne_id, now_text),
    ).fetchone()

    motifs: list[str] = []
    total = int(prets["total"] or 0) if prets else 0
    if total:
        objet = (prets["objet"] or "").strip()
        suffixe = f" : {objet[:60]}" if objet else ""
        motifs.append(f"{total} prêt(s) non rendu(s){suffixe}")
    if reservation:
        fin = reservation["date_fin_reservation"] or reservation["date_reservation"]
        motifs.append(f"réservation à venir le {_format_when(fin)}")
    return " et ".join(motifs)


def build_diff(
    conn: Any,
    source: Iterable[SourcePerson],
    *,
    now: Optional[dt.datetime] = None,
) -> Diff:
    """Construit le diff proposé sans rien écrire en base."""
    echecs = list(getattr(source, "echecs", []) or [])
    if echecs:
        details = ", ".join(
            str(getattr(echec, "classe", echec)) for echec in echecs
        )
        raise DiffIncompleteError(
            "Diff refusé : la lecture Pronote est incomplète pour "
            f"{details}. Aucune désactivation ne peut être calculée sur une "
            "lecture partielle."
        )
    now = now or dt.datetime.now()
    source_list = list(source)
    local = conn.execute(
        """SELECT id, nom, prenom, classe, actif, pronote_id, date_naissance
           FROM personnes"""
    ).fetchall()

    by_pronote: dict[str, Any] = {}
    by_name: dict[tuple[str, str], list[Any]] = defaultdict(list)
    for row in local:
        pronote_id = str(row["pronote_id"] or "").strip()
        if pronote_id:
            by_pronote.setdefault(pronote_id, row)
        by_name[(normalize_identity(row["nom"]), normalize_identity(row["prenom"]))].append(row)

    source_by_name: dict[tuple[str, str], list[SourcePerson]] = defaultdict(list)
    for student in source_list:
        source_by_name[(student.nom_normalise, student.prenom_normalise)].append(student)

    diff = Diff(
        linked_actifs=sum(
            1
            for row in local
            if str(row["pronote_id"] or "").strip() and int(row["actif"] or 0)
        )
    )
    matched_ids: set[int] = set()
    # Candidats locaux impliqués dans un conflit : jamais désactivés dans le
    # même diff, sinon un homonyme ou un identifiant changé ferait disparaître
    # la personne en attendant la vérification manuelle.
    protected_ids: set[int] = set()

    for student in source_list:
        name_key = (student.nom_normalise, student.prenom_normalise)
        match = by_pronote.get(student.source_id.strip()) if student.source_id else None
        if match is None:
            candidates = by_name.get(name_key, [])
            sources_du_nom = source_by_name.get(name_key, [])
            if len(candidates) > 1:
                protected_ids.update(int(candidate["id"]) for candidate in candidates)
                diff.rows.append(
                    DiffRow(
                        key=f"conflit:{student.source_id}",
                        kind=KIND_CONFLIT,
                        nom=student.nom_propre,
                        prenom=student.prenom_propre,
                        classe=student.classe,
                        raison=(
                            f"{len(candidates)} personnes locales portent ce nom : "
                            "rattachement manuel nécessaire."
                        ),
                        source_id=student.source_id,
                    )
                )
                continue
            if len(sources_du_nom) > 1:
                protected_ids.update(int(candidate["id"]) for candidate in candidates)
                diff.rows.append(
                    DiffRow(
                        key=f"conflit:{student.source_id}",
                        kind=KIND_CONFLIT,
                        nom=student.nom_propre,
                        prenom=student.prenom_propre,
                        classe=student.classe,
                        raison=(
                            f"{len(sources_du_nom)} élèves Pronote portent ce nom : "
                            "aucun rapprochement automatique."
                        ),
                        source_id=student.source_id,
                    )
                )
                continue
            if len(candidates) == 1:
                candidate = candidates[0]
                identifiant_local = str(candidate["pronote_id"] or "").strip()
                if identifiant_local and identifiant_local != student.source_id:
                    protected_ids.add(int(candidate["id"]))
                    diff.rows.append(
                        DiffRow(
                            key=f"conflit:{student.source_id}",
                            kind=KIND_CONFLIT,
                            nom=student.nom_propre,
                            prenom=student.prenom_propre,
                            classe=student.classe,
                            raison=(
                                "Identifiant Pronote différent de celui déjà "
                                "enregistré : vérification manuelle nécessaire."
                            ),
                            source_id=student.source_id,
                        )
                    )
                    continue
                candidate_dob = _date_only(candidate["date_naissance"])
                if candidate_dob and student.date_iso and candidate_dob != student.date_iso:
                    protected_ids.add(int(candidate["id"]))
                    diff.rows.append(
                        DiffRow(
                            key=f"conflit:{student.source_id}",
                            kind=KIND_CONFLIT,
                            nom=student.nom_propre,
                            prenom=student.prenom_propre,
                            classe=student.classe,
                            raison=(
                                "Même nom mais date de naissance différente : "
                                "personne non rapprochée."
                            ),
                            source_id=student.source_id,
                        )
                    )
                    continue
                match = candidate

        if match is not None:
            matched_ids.add(int(match["id"]))
            personne_id = int(match["id"])
            classe_locale = (match["classe"] or "").strip()
            classe_source = (student.classe or "").strip()
            if not int(match["actif"] or 0):
                diff.rows.append(
                    DiffRow(
                        key=f"on:{personne_id}",
                        kind=KIND_REACTIVATION,
                        nom=clean_nom(match["nom"]),
                        prenom=clean_prenom(match["prenom"]),
                        classe=classe_source,
                        ancienne_classe=classe_locale,
                        raison="Réapparue dans Pronote : réactivation sans doublon.",
                        personne_id=personne_id,
                        source_id=student.source_id,
                    )
                )
            elif classe_locale != classe_source:
                diff.rows.append(
                    DiffRow(
                        key=f"class:{personne_id}",
                        kind=KIND_CLASSE,
                        nom=clean_nom(match["nom"]),
                        prenom=clean_prenom(match["prenom"]),
                        classe=classe_source,
                        ancienne_classe=classe_locale,
                        raison="Seule la classe locale change.",
                        personne_id=personne_id,
                        source_id=student.source_id,
                    )
                )
            elif not str(match["pronote_id"] or "").strip():
                diff.rows.append(
                    DiffRow(
                        key=f"lien:{personne_id}",
                        kind=KIND_LIEN,
                        nom=clean_nom(match["nom"]),
                        prenom=clean_prenom(match["prenom"]),
                        classe=classe_source,
                        ancienne_classe=classe_locale,
                        raison="Rattachement Pronote, aucune donnée visible modifiée.",
                        personne_id=personne_id,
                        source_id=student.source_id,
                    )
                )
            continue

        diff.rows.append(
            DiffRow(
                key=f"add:{student.source_id}",
                kind=KIND_AJOUT,
                nom=student.nom_propre,
                prenom=student.prenom_propre,
                classe=(student.classe or "").strip(),
                raison="Présent dans Pronote, absent de PretGo.",
                source_id=student.source_id,
                date_naissance=student.date_iso,
            )
        )

    source_ids = {student.source_id.strip() for student in source_list if student.source_id}
    for row in local:
        pronote_id = str(row["pronote_id"] or "").strip()
        if not pronote_id or not int(row["actif"] or 0):
            continue
        if int(row["id"]) in matched_ids or int(row["id"]) in protected_ids or pronote_id in source_ids:
            continue
        raison = blocking_reason(conn, int(row["id"]), now=now)
        kind = KIND_BLOQUEE if raison else KIND_DESACTIVATION
        diff.rows.append(
            DiffRow(
                key=(f"off:{row['id']}" if not raison else f"bloque:{row['id']}"),
                kind=kind,
                nom=clean_nom(row["nom"]),
                prenom=clean_prenom(row["prenom"]),
                classe=(row["classe"] or "").strip(),
                raison=raison or "Absent de Pronote : désactivation proposée, jamais de suppression.",
                personne_id=int(row["id"]),
            )
        )

    return diff


def _insert_journal(
    conn: Any,
    counts: dict[str, int],
    detail: list[dict[str, Any]],
) -> None:
    conn.execute(
        """INSERT INTO annuaire_sync_log
           (ajouts, classes, liens, reactivations, desactivations, bloques, detail_json)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            counts.get("ajouts", 0),
            counts.get("classes", 0),
            counts.get("liens", 0),
            counts.get("reactivations", 0),
            counts.get("desactivations", 0),
            counts.get("bloques", 0),
            json.dumps(detail[:300], ensure_ascii=False),
        ),
    )


@dataclass
class ApplyResult:
    counts: dict[str, int] = field(
        default_factory=lambda: {
            "ajouts": 0,
            "classes": 0,
            "liens": 0,
            "reactivations": 0,
            "desactivations": 0,
            "bloques": 0,
        }
    )
    detail: list[dict[str, Any]] = field(default_factory=list)
    ignores: int = 0

    @property
    def total(self) -> int:
        return sum(self.counts.values())


def apply_selected(
    conn: Any,
    diff: Diff,
    selected_keys: Iterable[str],
    *,
    now: Optional[dt.datetime] = None,
) -> ApplyResult:
    """Applique uniquement les lignes sélectionnées du diff fourni.

    Le diff doit avoir été recalculé juste avant : chaque ligne est revérifiée
    contre la base au moment de l'écriture. Un départ devenu bloqué entre-temps
    est compté comme bloqué, jamais désactivé.
    """
    now = now or dt.datetime.now()
    rows = diff.selectable()
    selected = list(selected_keys)
    result = ApplyResult()

    for key in selected:
        row = rows.get(key)
        if row is None:
            result.ignores += 1
            continue

        if row.kind == KIND_AJOUT:
            exists = conn.execute(
                "SELECT id FROM personnes WHERE pronote_id = ? AND pronote_id != ''",
                (row.source_id,),
            ).fetchone()
            if exists:
                result.ignores += 1
                continue
            cursor = conn.execute(
                """INSERT INTO personnes
                   (nom, prenom, categorie, classe, email, actif, pronote_id,
                    date_naissance, nom_normalise, prenom_normalise)
                   VALUES (?, ?, ?, ?, '', 1, ?, ?, ?, ?)""",
                (
                    row.nom,
                    row.prenom,
                    "eleve",
                    row.classe,
                    row.source_id,
                    row.date_naissance,
                    normalize_identity(row.nom),
                    normalize_identity(row.prenom),
                ),
            )
            result.detail.append(
                {
                    "type": KIND_AJOUT,
                    "personne_id": cursor.lastrowid,
                    "nom": row.nom,
                    "prenom": row.prenom,
                    "classe": row.classe,
                }
            )
            result.counts["ajouts"] += 1
            continue

        if row.kind in (KIND_CLASSE, KIND_LIEN):
            personne = conn.execute(
                "SELECT id, classe, actif, pronote_id FROM personnes WHERE id = ?",
                (row.personne_id,),
            ).fetchone()
            if personne is None or not int(personne["actif"] or 0):
                result.ignores += 1
                continue
            source_id = row.source_id or ""
            deja_pris = conn.execute(
                "SELECT id FROM personnes WHERE pronote_id = ? AND id != ?",
                (source_id, row.personne_id),
            ).fetchone()
            if source_id and deja_pris is None:
                # Un identifiant déjà présent n'est jamais remplacé par simple
                # homonymie : seul un rattachement vide accepte l'identifiant.
                conn.execute(
                    """UPDATE personnes SET pronote_id = ?,
                       nom_normalise = CASE WHEN nom_normalise = '' THEN ? ELSE nom_normalise END,
                       prenom_normalise = CASE WHEN prenom_normalise = '' THEN ? ELSE prenom_normalise END
                       WHERE id = ? AND (pronote_id IS NULL OR pronote_id = '')""",
                    (
                        source_id,
                        normalize_identity(row.nom),
                        normalize_identity(row.prenom),
                        row.personne_id,
                    ),
                )
            if row.kind == KIND_CLASSE and (personne["classe"] or "").strip() != row.classe:
                conn.execute(
                    "UPDATE personnes SET classe = ? WHERE id = ?",
                    (row.classe, row.personne_id),
                )
                result.counts["classes"] += 1
                result.detail.append(
                    {
                        "type": KIND_CLASSE,
                        "personne_id": row.personne_id,
                        "nom": row.nom,
                        "prenom": row.prenom,
                        "ancienne_classe": personne["classe"] or "",
                        "classe": row.classe,
                    }
                )
            else:
                result.counts["liens"] += 1
                result.detail.append(
                    {
                        "type": KIND_LIEN,
                        "personne_id": row.personne_id,
                        "nom": row.nom,
                        "prenom": row.prenom,
                    }
                )
            continue

        if row.kind == KIND_REACTIVATION:
            conn.execute(
                """UPDATE personnes SET actif = 1, classe = ?,
                   pronote_id = CASE WHEN pronote_id IS NULL OR pronote_id = '' THEN ? ELSE pronote_id END
                   WHERE id = ?""",
                (row.classe, row.source_id or "", row.personne_id),
            )
            result.counts["reactivations"] += 1
            result.detail.append(
                {
                    "type": KIND_REACTIVATION,
                    "personne_id": row.personne_id,
                    "nom": row.nom,
                    "prenom": row.prenom,
                    "classe": row.classe,
                }
            )
            continue

        if row.kind == KIND_DESACTIVATION:
            raison = blocking_reason(conn, int(row.personne_id), now=now)
            if raison:
                result.counts["bloques"] += 1
                result.detail.append(
                    {
                        "type": KIND_BLOQUEE,
                        "personne_id": row.personne_id,
                        "nom": row.nom,
                        "prenom": row.prenom,
                        "raison": raison,
                    }
                )
                continue
            conn.execute("UPDATE personnes SET actif = 0 WHERE id = ?", (row.personne_id,))
            result.counts["desactivations"] += 1
            result.detail.append(
                {
                    "type": KIND_DESACTIVATION,
                    "personne_id": row.personne_id,
                    "nom": row.nom,
                    "prenom": row.prenom,
                    "classe": row.classe,
                }
            )

    if result.total or result.detail:
        _insert_journal(conn, result.counts, result.detail)
    return result
