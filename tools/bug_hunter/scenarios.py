"""Scénarios du chasseur : gestes du lycée, balayage des pages, singe.

Chaque scénario reçoit le chasseur (`Hunter`) déjà branché sur une application
et une base neuve. Il ne corrige rien : il ajoute des constats.
"""

from __future__ import annotations

import json
import random
import re
from datetime import datetime, timedelta

from core import Hunter, SPECS

HEURE_FIN = "17:45"


# ── outils de préparation ────────────────────────────────────
def _maintenant() -> datetime:
    return datetime.now().replace(microsecond=0)


def _horodatage(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def _jour(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d")


def _personne(h: Hunter, nom: str, prenom: str, classe: str = "990 DNM3",
              categorie: str = "eleve") -> int:
    conn = h.db(ecriture=True)
    try:
        identifiant = conn.execute(
            "INSERT INTO personnes (nom, prenom, classe, categorie, actif) "
            "VALUES (?, ?, ?, ?, 1)",
            (nom, prenom, classe, categorie),
        ).lastrowid
        conn.commit()
        return identifiant
    finally:
        conn.close()


def _materiel(h: Hunter, numero: str, type_materiel: str = "Tablette",
              marque: str = "Wacom", modele: str = "Intuos Pro PTH-860") -> int:
    conn = h.db(ecriture=True)
    try:
        identifiant = conn.execute(
            "INSERT INTO inventaire (numero_inventaire, type_materiel, marque, "
            "modele, etat, actif) VALUES (?, ?, ?, ?, 'disponible', 1)",
            (numero, type_materiel, marque, modele),
        ).lastrowid
        conn.commit()
        return identifiant
    finally:
        conn.close()


def _pret(h: Hunter, personne_id: int, objets: list[tuple[int, str]],
          date_emprunt: datetime, duree_jours: int | None = None,
          duree_heures: float | None = None,
          date_retour_prevue: str | None = None,
          type_duree: str = "jours") -> int:
    conn = h.db(ecriture=True)
    try:
        identifiant = conn.execute(
            "INSERT INTO prets (personne_id, descriptif_objets, date_emprunt, "
            "duree_pret_jours, duree_pret_heures, date_retour_prevue, "
            "type_duree, retour_confirme) VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
            (
                personne_id,
                " + ".join(description for _, description in objets),
                _horodatage(date_emprunt),
                duree_jours,
                duree_heures,
                date_retour_prevue,
                type_duree,
            ),
        ).lastrowid
        for materiel_id, description in objets:
            conn.execute(
                "INSERT INTO pret_materiels (pret_id, materiel_id, description) "
                "VALUES (?, ?, ?)",
                (identifiant, materiel_id, description),
            )
            conn.execute(
                "UPDATE inventaire SET etat = 'prete' WHERE id = ?",
                (materiel_id,),
            )
        conn.commit()
        return identifiant
    finally:
        conn.close()


def _ligne(h: Hunter, texte: str) -> str:
    """Fragment HTML de la ligne du tableau qui contient ce texte."""
    html = h.page.content()
    for morceau in html.split("<tr"):
        if texte in morceau:
            return morceau.split("</tr>")[0]
    return ""


def _carte(h: Hunter, texte: str) -> str:
    html = h.page.content()
    for morceau in html.split("pret-card"):
        if texte in morceau:
            return morceau.split("</div>\n</div>")[0]
    return ""


def _retard_attendu(date_emprunt: str, duree_jours, duree_heures,
                    date_retour_prevue: str | None) -> float:
    """Retard en heures, calculé à part du code de l'application."""
    depart = datetime.strptime(date_emprunt, "%Y-%m-%d %H:%M:%S")
    if date_retour_prevue:
        echeance = datetime.strptime(date_retour_prevue, "%Y-%m-%d").replace(
            hour=17, minute=45)
    elif duree_heures is not None:
        echeance = depart + timedelta(hours=float(duree_heures))
    elif duree_jours is not None:
        echeance = depart + timedelta(days=float(duree_jours))
    else:
        echeance = depart + timedelta(days=7)
    return max(0.0, (_maintenant() - echeance).total_seconds() / 3600)


def _libelle_retard(heures: float) -> str:
    if heures < 1:
        return f"{max(1, round(heures * 60))}min"
    if heures < 24:
        return f"{int(heures)}h"
    return f"{int(heures // 24)}j"


# ── scénarios PretGo ─────────────────────────────────────────
def pret_rendu_a_lheure(h: Hunter) -> None:
    """Prêter un objet à un élève, le rendre à l'heure, vérifier les écrans."""
    personne = _personne(h, "Desvalois", "Edwina")
    materiel = _materiel(h, "TAB-00002")

    h.etape("Nouveau prêt", "Ouvrir /nouveau-pret",
            "Chercher « Desvalois »", "Choisir l'élève",
            "Saisir TAB-00002", "Choisir 7 jours",
            "Cliquer « Enregistrer le prêt »", "Cliquer « Je m'y engage »")
    h.goto("/nouveau-pret")
    h.page.fill("#personne-search", "Desvalois")
    try:
        h.page.wait_for_selector(
            "#autocomplete-results .autocomplete-item", timeout=5000)
        h.page.locator("#autocomplete-results .autocomplete-item").first.click()
    except Exception:
        h.page.evaluate(
            "id => { document.getElementById('personne_id').value = id; }",
            str(personne))
    champ = h.page.locator('input[name="linked_items_description[]"]').first
    champ.fill("TAB-00002")
    try:
        h.page.wait_for_selector(
            ".item-suggestions .autocomplete-item", timeout=4000)
        h.page.locator(".item-suggestions .autocomplete-item").first.click()
    except Exception:
        h.page.evaluate(
            "id => { document.querySelector('.item-materiel-id').value = id; }",
            str(materiel))
    h.page.locator("#duree_type_jours").check()
    h.page.fill('input[name="duree_jours"]', "7")
    h.page.locator("#btn-valider-pret").click()
    try:
        h.page.wait_for_selector("#modalEngagement.show", timeout=5000)
        h.page.locator("#btn-confirmer-pret").click()
        h.page.wait_for_load_state("domcontentloaded")
    except Exception:
        h.add("bloquant", "Le prêt ne s'enregistre pas",
              "Le prêt est créé et l'accueil s'affiche.",
              "La modale d'engagement ne s'ouvre pas ou la validation échoue.",
              fichier="templates/nouveau_pret.html")
        return

    h.exiger(h.attendre_texte("Prêt enregistré"), "genant",
             "Message de succès absent après un prêt",
             "Un message confirme l'enregistrement du prêt.",
             "Aucun message de succès visible sur l'accueil.",
             fichier="routes/prets.py")

    total = h.valeur("SELECT COUNT(*) FROM prets")
    h.exiger(total == 1, "bloquant", "Le prêt n'est pas en base",
             "Un prêt enregistré en base.",
             f"{total} prêt(s) en base après la validation.",
             fichier="routes/prets.py")
    etat = h.valeur("SELECT etat FROM inventaire WHERE id = ?", (materiel,))
    h.exiger(etat == "prete", "bloquant",
             "L'objet prêté reste disponible dans l'inventaire",
             "L'objet passe à l'état « prêté ».",
             f"État en base : {etat}.",
             fichier="routes/prets.py")

    h.etape("Accueil après prêt", "Ouvrir /", "Lire la ligne du prêt")
    h.goto("/")
    ligne = _ligne(h, "Desvalois")
    h.exiger("TAB-00002" in ligne, "genant",
             "L'objet prêté n'apparaît pas sur l'accueil",
             "La ligne du prêt affiche l'objet.",
             "Objet absent de la ligne d'accueil.",
             fichier="templates/index.html")
    h.exiger("badge-urgent" not in ligne, "genant",
             "Pastille rouge sur un prêt qui vient d'être créé",
             "Aucune pastille rouge : le prêt n'est pas en retard.",
             "La ligne porte une pastille rouge.",
             fichier="templates/index.html")

    h.etape("Historique après prêt", "Ouvrir /historique")
    h.goto("/historique")
    h.exiger("Desvalois" in h.page.content(), "genant",
             "Le prêt en cours manque à l'historique",
             "L'historique liste le prêt.",
             "Le prêt n'apparaît pas dans l'historique.",
             fichier="routes/core.py")

    h.etape("Retour à l'heure", "Ouvrir /retour",
            "Cliquer « Confirmer le retour »",
            "Cliquer « Oui, valider le retour »")
    h.goto("/retour")
    carte = h.page.locator(".pret-card", has_text="Desvalois").first
    try:
        carte.locator("button", has_text="Confirmer le retour").click()
        carte.locator("button", has_text="Oui, valider le retour").click()
        h.page.wait_for_load_state("domcontentloaded")
    except Exception:
        h.add("bloquant", "Le retour ne se valide pas",
              "Le retour clôt le prêt.",
              "Le bouton de confirmation du retour ne répond pas.",
              fichier="templates/retour.html")
        return

    clos = h.valeur("SELECT retour_confirme FROM prets WHERE id = 1")
    h.exiger(clos == 1, "bloquant", "Le retour ne clôt pas le prêt",
             "Le prêt passe à « retour confirmé ».",
             f"retour_confirme = {clos}.",
             fichier="routes/prets.py")
    etat = h.valeur("SELECT etat FROM inventaire WHERE id = ?", (materiel,))
    h.exiger(etat == "disponible", "bloquant",
             "L'objet rendu reste marqué prêté",
             "L'objet redevient disponible.",
             f"État en base : {etat}.",
             fichier="routes/prets.py")

    h.etape("Accueil après retour", "Ouvrir /", "Vérifier la liste des prêts")
    h.goto("/")
    restants = h.valeur("SELECT COUNT(*) FROM prets WHERE retour_confirme = 0")
    h.exiger(restants == 0 and "Aucun prêt en cours" in h.page.content(),
             "genant",
             "Le prêt rendu reste dans les prêts en cours",
             "Le prêt rendu quitte la liste des prêts en cours.",
             f"{restants} prêt(s) encore ouverts sur l'accueil.",
             fichier="routes/core.py")


def brouillon(h: Hunter) -> None:
    """Revenir en arrière au milieu d'une saisie : la valeur doit rester."""
    h.etape("Retour arrière pendant une saisie", "Ouvrir /nouveau-pret",
            "Saisir TAB-00099 dans l'objet", "Quitter vers l'accueil",
            "Revenir en arrière")
    h.goto("/nouveau-pret")
    champ = h.page.locator('input[name="linked_items_description[]"]').first
    champ.fill("TAB-00099")
    h.goto("/")
    h.page.go_back()
    h.page.wait_for_load_state("domcontentloaded")
    h.page.wait_for_timeout(900)
    valeurs = h.page.locator('input[name="linked_items_description[]"]')
    garde = bool(valeurs.count()) and "TAB-00099" in valeurs.first.input_value()
    h.exiger(garde, "genant",
             "La saisie est perdue au retour arrière",
             "La valeur saisie revient dans le formulaire.",
             "Le champ objet est vide au retour.",
             fichier="fabsuite_core/auth.py",
             correctif="Restaurer le brouillon de saisie au chargement.")


def retards(h: Hunter) -> None:
    """Prêt en retard de quelques heures, de plusieurs jours, et ancien non échu."""
    personne = _personne(h, "Desvalois", "Edwina")
    maintenant = _maintenant()
    m1 = _materiel(h, "TAB-00060")
    m2 = _materiel(h, "TAB-00061")
    m3 = _materiel(h, "TAB-00062")
    _pret(h, personne, [(m1, "Tablette TAB-00060")],
          maintenant - timedelta(hours=10), duree_heures=4,
          type_duree="heures")
    _pret(h, personne, [(m2, "Tablette TAB-00061")],
          maintenant - timedelta(days=10), duree_jours=3)
    _pret(h, personne, [(m3, "Tablette TAB-00062")],
          maintenant - timedelta(days=17),
          date_retour_prevue=_jour(maintenant + timedelta(days=1)),
          type_duree="date_precise")

    h.etape("Accueil, trois prêts", "Ouvrir /",
            "Lire la colonne « Durée » des trois prêts")
    h.goto("/")
    for numero, attendu in (
        ("TAB-00060", _libelle_retard(_retard_attendu(
            _horodatage(maintenant - timedelta(hours=10)), None, 4, None))),
        ("TAB-00061", _libelle_retard(_retard_attendu(
            _horodatage(maintenant - timedelta(days=10)), 3, None, None))),
    ):
        ligne = _ligne(h, numero)
        h.exiger(attendu in ligne, "genant",
                 f"Retard affiché faux pour {numero}",
                 f"La pastille affiche « {attendu} » (retard réel).",
                 "La pastille n'affiche pas le retard attendu.",
                 fichier="templates/index.html")
        h.exiger("badge-urgent" in ligne, "genant",
                 f"Pastille non rouge pour un prêt en retard ({numero})",
                 "Un prêt dépassé porte une pastille rouge.",
                 "La pastille n'est pas rouge.",
                 fichier="templates/index.html")

    ligne = _ligne(h, "TAB-00062")
    h.exiger("badge-urgent" not in ligne, "bloquant",
             "Pastille rouge sur un prêt ancien mais non échu",
             "Aucune pastille rouge : le prêt n'est pas dépassé.",
             "La ligne porte une pastille rouge.",
             fichier="templates/index.html",
             correctif="Calculer le retard sur l'échéance, pas sur l'ancienneté.")

    h.etape("Alertes", "Ouvrir /alertes", "Lire la liste")
    h.goto("/alertes")
    contenu = h.page.content()
    h.exiger("TAB-00062" not in contenu, "genant",
             "Un prêt non dépassé apparaît dans les alertes",
             "Seuls les prêts dépassés sont listés.",
             "TAB-00062 (non dépassé) figure dans les alertes.",
             fichier="routes/core.py")

    h.etape("Tournée du jour", "Ouvrir /tournee")
    h.goto("/tournee")
    h.note_limite(
        "La tournée du jour ne liste que les arrêts Pronote : sans connexion "
        "Pronote configurée, elle ne montre aucun prêt et ne peut pas être "
        "vérifiée sur un retard.")


def coherence_alertes(h: Hunter) -> None:
    """Un prêt sans échéance ne doit pas être annoncé en retard."""
    personne = _personne(h, "SansEcheance", "Test")
    materiel = _materiel(h, "TAB-00100")
    _pret(h, personne, [(materiel, "Tablette TAB-00100")],
          _maintenant() - timedelta(days=40), type_duree="aucune")

    h.etape("Accueil (/) puis alertes (/alertes)", "Ouvrir /",
            "Vérifier qu'aucune pastille rouge ne le signale",
            "Ouvrir /alertes")
    h.goto("/")
    ligne = _ligne(h, "TAB-00100")
    h.exiger("badge-urgent" not in ligne, "genant",
             "Pastille rouge sur un prêt sans échéance",
             "Un prêt sans date de retour n'est pas en retard.",
             "La ligne d'accueil porte une pastille rouge.",
             fichier="templates/index.html")
    h.goto("/alertes")
    contenu = h.page.content()
    # Depuis le correctif B1 (1.33.9), un prêt sans échéance peut rester
    # visible dans /alertes, mais jamais avec la mention « dépassement ».
    # Seule cette mention est un bug : la présence de la ligne, non.
    en_depassement = "TAB-00100" in contenu and (
        "dépassement" in _carte(h, "TAB-00100")
    )
    h.exiger(not en_depassement, "bloquant",
             "Prêt sans échéance annoncé en retard sur /alertes",
             "L'accueil, les retours et les alertes disent la même chose : "
             "aucune mention « dépassement » pour un prêt sans échéance.",
             "TAB-00100 (type « aucune ») figure en dépassement dans /alertes "
             "alors que l'accueil ne le signale pas.",
             fichier="routes/core.py")


def prolongation(h: Hunter) -> None:
    """Prolonger le jour de l'échéance, puis un jour après."""
    h.connexion_admin()
    personne = _personne(h, "Desvalois", "Edwina")
    maintenant = _maintenant()
    m1 = _materiel(h, "TAB-00010")
    m2 = _materiel(h, "TAB-00011")
    du_jour = _pret(h, personne, [(m1, "Tablette TAB-00010")],
                    maintenant - timedelta(days=7),
                    date_retour_prevue=_jour(maintenant),
                    type_duree="date_precise")
    depasse = _pret(h, personne, [(m2, "Tablette TAB-00011")],
                    maintenant - timedelta(days=8),
                    date_retour_prevue=_jour(maintenant - timedelta(days=1)),
                    type_duree="date_precise")

    h.etape("Prolonger le jour de l'échéance", f"Ouvrir /pret/{du_jour}",
            "Cliquer « +1 jour »")
    h.goto(f"/pret/{du_jour}")
    h.page.locator("button", has_text="+1 jour").first.click()
    h.page.wait_for_load_state("domcontentloaded")
    h.exiger(h.attendre_texte("Prêt prolongé"), "genant",
             "Message de prolongation absent",
             "Un message confirme la nouvelle échéance.",
             "Aucun message de prolongation.",
             fichier="routes/prets.py")
    nouvelle = h.valeur(
        "SELECT date_retour_prevue FROM prets WHERE id = ?", (du_jour,))
    attendue = _jour(maintenant + timedelta(days=1))
    h.exiger(nouvelle == attendue, "bloquant",
             "La prolongation ne change pas l'échéance",
             f"Nouvelle échéance : {attendue}.",
             f"Échéance en base : {nouvelle}.",
             fichier="routes/prets.py")

    h.etape("Accueil après prolongation", "Ouvrir /",
            "Vérifier la pastille du prêt prolongé")
    h.goto("/")
    ligne = _ligne(h, "TAB-00010")
    h.exiger("badge-urgent" not in ligne, "genant",
             "Pastille rouge après une prolongation",
             "Le prêt prolongé n'est plus en retard.",
             "La ligne reste rouge après prolongation.",
             fichier="templates/index.html")

    h.etape("Prolonger un prêt déjà dépassé", f"Ouvrir /pret/{depasse}",
            "Cliquer « +1 jour »")
    h.goto(f"/pret/{depasse}")
    h.page.locator("button", has_text="+1 jour").first.click()
    h.page.wait_for_load_state("domcontentloaded")
    h.goto("/")
    ligne = _ligne(h, "TAB-00011")
    h.exiger("badge-urgent" not in ligne, "genant",
             "Le prêt prolongé reste en retard",
             "Après prolongation, le prêt sort du retard.",
             "La pastille rouge reste affichée.",
             fichier="templates/index.html")


def retour_partiel(h: Hunter) -> None:
    """Retour partiel d'un prêt de deux objets."""
    personne = _personne(h, "Desvalois", "Edwina")
    m1 = _materiel(h, "TAB-00020")
    m2 = _materiel(h, "TAB-00021")
    pret = _pret(h, personne,
                 [(m1, "Tablette TAB-00020"), (m2, "Tablette TAB-00021")],
                 _maintenant() - timedelta(days=2), duree_jours=7)

    h.etape("Retour partiel", f"Ouvrir /pret/{pret}",
            "Cliquer « Rendre cet objet » sur le premier objet")
    h.goto(f"/pret/{pret}")
    bouton = h.page.locator("button", has_text="Rendre cet objet").first
    try:
        bouton.click()
        h.page.wait_for_load_state("domcontentloaded")
    except Exception:
        h.add("bloquant", "Le retour d'un seul objet ne fonctionne pas",
              "Le premier objet est marqué rendu.",
              "Le bouton « Rendre cet objet » ne répond pas.",
              fichier="templates/detail_pret.html")
        return

    rendus = h.valeur(
        "SELECT COUNT(*) FROM pret_materiels WHERE pret_id = ? "
        "AND retour_confirme = 1", (pret,))
    h.exiger(rendus == 1, "bloquant",
             "Le retour partiel ne marque pas l'objet rendu",
             "Un objet sur deux est marqué rendu.",
             f"{rendus} objet(s) marqué(s) rendu(s).",
             fichier="routes/prets.py")
    etat1 = h.valeur("SELECT etat FROM inventaire WHERE id = ?", (m1,))
    etat2 = h.valeur("SELECT etat FROM inventaire WHERE id = ?", (m2,))
    h.exiger(etat1 == "disponible", "bloquant",
             "L'objet rendu reste indisponible",
             "L'objet rendu redevient disponible.",
             f"État de l'objet rendu : {etat1}.",
             fichier="routes/prets.py")
    h.exiger(etat2 == "prete", "bloquant",
             "L'objet non rendu redevient disponible",
             "L'objet encore prêté reste à l'état « prêté ».",
             f"État de l'objet restant : {etat2}.",
             fichier="routes/prets.py")
    clos = h.valeur("SELECT retour_confirme FROM prets WHERE id = ?", (pret,))
    h.exiger(clos == 0, "bloquant",
             "Le prêt est clôturé après un retour partiel",
             "Le prêt reste ouvert tant qu'un objet est prêté.",
             f"retour_confirme = {clos}.",
             fichier="routes/prets.py")

    h.etape("Page des retours après retour partiel", "Ouvrir /retour")
    h.goto("/retour")
    h.exiger("Retour partiel" in h.page.content(), "genant",
             "Le retour partiel n'est pas signalé",
             "La carte indique « Retour partiel : 1/2 rendus ».",
             "Aucune mention du retour partiel.",
             fichier="templates/retour.html")


def liste_rouge(h: Hunter) -> None:
    """Prêt à une personne en liste rouge : le prêt doit être bloqué."""
    personne = _personne(h, "Martin", "Lucas")
    _materiel(h, "TAB-00030")
    h.connexion_admin()

    h.etape("Liste rouge", "Ouvrir /admin/liste-rouge",
            "Chercher « Martin »", "Saisir un motif", "Ajouter")
    h.goto("/admin/liste-rouge")
    h.page.fill("#lr-search", "Martin")
    try:
        h.page.wait_for_selector("#lr-results .autocomplete-item", timeout=5000)
        h.page.locator("#lr-results .autocomplete-item").first.click()
    except Exception:
        h.page.evaluate(
            "id => { document.getElementById('lr-personne-id').value = id; }",
            str(personne))
    h.page.fill("#lr-raison", "Matériel non rendu")
    h.page.locator("form:has(#lr-raison) button[type='submit']").first.click()
    h.page.wait_for_load_state("domcontentloaded")
    h.exiger(h.attendre_texte("liste rouge"), "genant",
             "L'ajout en liste rouge ne confirme rien",
             "Un message confirme l'ajout.",
             "Aucun message après l'ajout.",
             fichier="routes/liste_rouge.py")

    h.etape("Prêt à une personne en liste rouge", "Ouvrir /nouveau-pret",
            "Choisir Martin", "Saisir TAB-00030",
            "Cliquer « Enregistrer le prêt »")
    h.goto("/nouveau-pret")
    h.page.fill("#personne-search", "Martin")
    try:
        h.page.wait_for_selector(
            "#autocomplete-results .autocomplete-item", timeout=5000)
        h.page.locator("#autocomplete-results .autocomplete-item").first.click()
    except Exception:
        h.page.evaluate(
            "id => { document.getElementById('personne_id').value = id; }",
            str(personne))
    alerte = h.page.locator("#liste-rouge-alerte")
    visible = alerte.count() and alerte.is_visible()
    h.exiger(bool(visible), "bloquant",
             "Aucun avertissement pour une personne en liste rouge",
             "Un bandeau rouge prévient que l'emprunteur est en liste rouge.",
             "Le bandeau de liste rouge ne s'affiche pas.",
             fichier="templates/nouveau_pret.html")

    h.page.locator('input[name="linked_items_description[]"]').first.fill(
        "TAB-00030")
    h.page.locator("#btn-valider-pret").click()
    h.page.wait_for_timeout(600)
    if h.page.locator("#modalEngagement.show").count():
        h.page.locator("#btn-confirmer-pret").click()
        h.page.wait_for_load_state("domcontentloaded")
    crees = h.valeur(
        "SELECT COUNT(*) FROM prets WHERE personne_id = ?", (personne,))
    h.exiger(crees == 0, "bloquant",
             "Un prêt est créé pour une personne en liste rouge",
             "Le prêt est refusé sans mot de passe administrateur.",
             f"{crees} prêt(s) créé(s) sans mot de passe.",
             fichier="routes/prets.py",
             correctif="Refuser la création tant que le mot de passe admin "
                       "n'est pas saisi.")


def import_pronote(h: Hunter) -> None:
    """Import Pronote puis changement de classe : rien ne doit être écrasé."""
    h.connexion_admin()
    contenu = (
        "nom,prenom,categorie,classe,email\n"
        "Dupont,Alice,eleve,990 DNM3,alice.dupont@example.org\n"
    )

    def importer() -> None:
        h.goto("/personnes/importer")
        h.page.set_input_files(
            "#fichier_csv",
            files=[{
                "name": "pronote.csv",
                "mimeType": "text/csv",
                "buffer": contenu.encode("utf-8"),
            }],
        )
        h.page.locator("#mode_sync").check()
        h.page.wait_for_timeout(300)
        h.page.locator("#btnImport").click()
        h.page.wait_for_load_state("domcontentloaded")

    h.etape("Import Pronote", "Ouvrir /personnes/importer",
            "Choisir un CSV", "Cocher « Synchroniser »", "Importer")
    importer()
    personne = h.valeur(
        "SELECT id FROM personnes WHERE nom = 'DUPONT' AND prenom = 'Alice'")
    h.exiger(personne is not None, "bloquant",
             "L'import Pronote ne crée pas la personne",
             "La personne du CSV est créée.",
             "Aucune personne « Dupont Alice » en base après l'import.",
             fichier="routes/personnes.py")
    if personne is None:
        return
    classe = h.valeur("SELECT classe FROM personnes WHERE id = ?", (personne,))
    h.exiger(classe == "990 DNM3", "genant",
             "La classe importée n'est pas enregistrée",
             "La classe du CSV est enregistrée.",
             f"Classe en base : {classe}.",
             fichier="routes/personnes.py")

    h.etape("Changement de classe", f"Ouvrir /personnes/modifier/{personne}",
            "Remplacer la classe par 991 DNM4", "Enregistrer")
    h.goto(f"/personnes/modifier/{personne}")
    h.page.fill('input[name="classe"]', "991 DNM4")
    h.page.locator("form button[type='submit']").first.click()
    h.page.wait_for_load_state("domcontentloaded")
    classe = h.valeur("SELECT classe FROM personnes WHERE id = ?", (personne,))
    h.exiger(classe == "991 DNM4", "genant",
             "Le changement de classe ne s'enregistre pas",
             "La classe devient 991 DNM4.",
             f"Classe en base : {classe}.",
             fichier="routes/personnes.py")

    h.etape("Personnes (/personnes) après réimport Pronote",
            "Relancer le même import Pronote",
            "Vérifier la classe de Dupont Alice")
    importer()
    classe = h.valeur("SELECT classe FROM personnes WHERE id = ?", (personne,))
    h.exiger(classe == "991 DNM4", "genant",
             "Un import Pronote écrase une classe changée à la main",
             "La classe modifiée à la main est conservée.",
             f"Classe après réimport : {classe}.",
             fichier="routes/personnes.py",
             correctif="Ne pas écraser une valeur modifiée manuellement.")


def administration(h: Hunter) -> None:
    """Créer une catégorie, changer l'heure de fin de journée, imprimer une étiquette."""
    h.connexion_admin(deverrouiller="/admin/reglages")

    h.etape("Créer une catégorie", "Ouvrir /categories-personnes",
            "Saisir « Test chasseur »", "Valider")
    h.goto("/categories-personnes")
    h.page.fill('input[name="libelle"]', "Test chasseur")
    h.page.locator("form:has(input[name='libelle']) button[type='submit']").first.click()
    h.page.wait_for_load_state("domcontentloaded")
    existe = h.valeur(
        "SELECT COUNT(*) FROM categories_personnes WHERE libelle = ?",
        ("Test chasseur",))
    h.exiger(existe == 1, "genant",
             "La catégorie créée n'est pas enregistrée",
             "La catégorie apparaît en base et à l'écran.",
             f"{existe} catégorie(s) « Test chasseur » en base.",
             fichier="routes/personnes.py")

    h.etape("Changer l'heure de fin de journée", "Ouvrir /admin/reglages",
            "Mettre 16:30", "Enregistrer")
    h.goto("/admin/reglages")
    champ = h.page.locator('input[name="heure_fin_journee"]').first
    champ.fill("16:30")
    h.page.locator(
        "form:has(input[name='heure_fin_journee']) button[type='submit']"
    ).first.click()
    h.page.wait_for_load_state("domcontentloaded")
    valeur = h.valeur(
        "SELECT valeur FROM parametres WHERE cle = 'heure_fin_journee'")
    h.exiger(valeur == "16:30", "genant",
             "L'heure de fin de journée n'est pas enregistrée",
             "Le réglage vaut 16:30.",
             f"Réglage en base : {valeur}.",
             fichier="routes/admin.py")

    personne = _personne(h, "Desvalois", "Edwina")
    materiel = _materiel(h, "TAB-00040")
    _pret(h, personne, [(materiel, "Tablette TAB-00040")],
          _maintenant() - timedelta(days=1),
          date_retour_prevue=_jour(_maintenant() + timedelta(days=2)),
          type_duree="date_precise")
    h.etape("Échéance après changement d'heure", "Ouvrir /",
            "Lire la colonne « Retour prévu »")
    h.goto("/")
    ligne = _ligne(h, "TAB-00040")
    h.exiger("16:30" in ligne, "genant",
             "L'heure de fin de journée n'est pas appliquée à l'échéance",
             "Le retour prévu affiche 16:30.",
             "Le retour prévu n'affiche pas la nouvelle heure.",
             fichier="utils.py")

    h.etape("Étiquettes", "Ouvrir /etiquettes?q=TAB-00040",
            "Vérifier la présence du matériel")
    h.goto("/etiquettes?q=TAB-00040")
    h.exiger("TAB-00040" in h.page.content(), "genant",
             "Le matériel n'apparaît pas dans les étiquettes",
             "La recherche d'étiquette trouve le matériel.",
             "Aucun résultat pour TAB-00040.",
             fichier="routes/inventaire.py")


def tri_accueil(h: Hunter) -> None:
    """Trier l'accueil par date d'emprunt : le plus ancien doit passer devant."""
    personne = _personne(h, "Tri", "Test")
    recent = _materiel(h, "TAB-00090")
    ancien = _materiel(h, "TAB-00091")
    _pret(h, personne, [(recent, "Tablette TAB-00090")],
          _maintenant() - timedelta(days=2), duree_jours=30)
    _pret(h, personne, [(ancien, "Tablette TAB-00091")],
          _maintenant() - timedelta(days=22), duree_jours=30)

    h.etape("Tri de l'accueil", "Ouvrir /",
            "Cliquer l'en-tête « Date d'emprunt »", "Lire l'ordre des lignes")
    h.goto("/")
    h.page.locator("th", has_text="Date d'emprunt").first.click()
    h.page.wait_for_timeout(400)
    html = h.page.content()
    position_ancien = html.find("TAB-00091")
    position_recent = html.find("TAB-00090")
    h.exiger(0 <= position_ancien < position_recent, "genant",
             "Le tri par date d'emprunt ne met pas le plus ancien en premier",
             "Après un clic, le prêt du 22 jours passe avant celui de 2 jours.",
             "L'ordre des lignes ne suit pas la date d'emprunt.",
             fichier="static/js/app.js",
             correctif="Trier sur la date réelle (AAAA-MM-JJ), pas sur le "
                       "texte JJ/MM/AAAA.")


def retour_masse(h: Hunter) -> None:
    """Retour en masse de deux prêts : tout doit être clôturé et libéré."""
    personne = _personne(h, "Masse", "Test")
    m1 = _materiel(h, "TAB-00080")
    m2 = _materiel(h, "TAB-00081")
    _pret(h, personne, [(m1, "Tablette TAB-00080")],
          _maintenant() - timedelta(days=2), duree_jours=7)
    _pret(h, personne, [(m2, "Tablette TAB-00081")],
          _maintenant() - timedelta(days=3), duree_jours=7)

    h.etape("Retour en masse", "Ouvrir /retour", "Cocher « Tout sélectionner »",
            "Cliquer « Retour en masse »", "Valider")
    h.goto("/retour")
    h.page.check("#select-all-retour")
    h.page.locator("#btn-retour-masse").click()
    try:
        h.page.wait_for_selector("#modalRetourMasse.show", timeout=5000)
    except Exception:
        h.add("bloquant", "La modale de retour en masse ne s'ouvre pas",
              "La modale de confirmation s'ouvre après la sélection.",
              "Le bouton « Retour en masse » ne répond pas.",
              fichier="templates/retour.html")
        return
    h.page.locator("#btn-confirmer-masse").click()
    h.page.wait_for_load_state("domcontentloaded")

    ouverts = h.valeur("SELECT COUNT(*) FROM prets WHERE retour_confirme = 0")
    h.exiger(ouverts == 0, "bloquant",
             "Le retour en masse laisse des prêts ouverts",
             "Les deux prêts sont clôturés.",
             f"{ouverts} prêt(s) encore ouvert(s) après le retour en masse.",
             fichier="routes/prets.py")
    prets = h.valeur(
        "SELECT COUNT(*) FROM inventaire WHERE etat = 'prete'")
    h.exiger(prets == 0, "bloquant",
             "Le retour en masse ne libère pas le matériel",
             "Les deux objets redeviennent disponibles.",
             f"{prets} objet(s) encore à l'état « prêté ».",
             fichier="routes/prets.py")


def raccourci_fabhome(h: Hunter) -> None:
    """Ajouter un raccourci sur le lanceur FabHome."""
    h.connexion_admin()
    h.etape("Ajouter un raccourci", "Ouvrir /raccourcis",
            "Saisir un nom et une adresse", "Cliquer « Ajouter »")
    h.goto("/raccourcis")
    h.page.fill("#shortcut-name", "Test chasseur")
    h.page.fill("#shortcut-url", "https://example.org")
    h.page.locator("button", has_text="Ajouter").first.click()
    h.page.wait_for_load_state("domcontentloaded")
    existe = h.valeur(
        "SELECT COUNT(*) FROM shortcuts WHERE name = 'Test chasseur'")
    h.exiger(existe == 1, "genant",
             "Le raccourci ajouté n'est pas enregistré",
             "Le raccourci apparaît en base et sur le lanceur.",
             f"{existe} raccourci(s) « Test chasseur » en base.",
             fichier="routes/launcher.py")
    h.etape("Lanceur après ajout", "Ouvrir /",
            "Vérifier la tuile du raccourci")
    h.goto("/")
    h.exiger("Test chasseur" in h.page.content(), "genant",
             "Le raccourci n'apparaît pas sur le lanceur",
             "La tuile « Test chasseur » est visible sur l'accueil.",
             "Le raccourci est en base mais absent du lanceur.",
             fichier="templates/launcher.html")


def master_fabinventory(h: Hunter) -> None:
    """Créer une liste de préparation FabInventory."""
    h.connexion_admin()
    h.etape("Créer un master", "Ouvrir /master/new",
            "Saisir MASTER-CHASSEUR-01", "Cliquer « Creer la liste »")
    h.goto("/master/new")
    h.page.fill('input[name="pc_name"]', "MASTER-CHASSEUR-01")
    h.page.locator(
        "form#masterCreateForm button[type='submit']").first.click()
    h.page.wait_for_load_state("domcontentloaded")
    existe = h.valeur(
        "SELECT COUNT(*) FROM masters WHERE pc_name = 'MASTER-CHASSEUR-01'")
    h.exiger(existe == 1, "genant",
             "Le master créé n'est pas enregistré",
             "Le master apparaît en base après validation.",
             f"{existe} master « MASTER-CHASSEUR-01 » en base.",
             fichier="app.py")


def statistiques(h: Hunter) -> None:
    """Comparer les compteurs affichés sur /statistiques aux valeurs de la base."""
    personne = _personne(h, "Stat", "Test")
    m1 = _materiel(h, "TAB-00070")
    pret = _pret(h, personne, [(m1, "Tablette TAB-00070")],
                 _maintenant() - timedelta(days=2), duree_jours=7)
    conn = h.db(ecriture=True)
    try:
        conn.execute(
            "UPDATE prets SET retour_confirme = 1, date_retour = ? WHERE id = ?",
            (_horodatage(_maintenant()), pret))
        conn.execute(
            "UPDATE inventaire SET etat = 'disponible' WHERE id = ?", (m1,))
        conn.commit()
    finally:
        conn.close()

    h.etape("Statistiques", "Ouvrir /statistiques",
            "Comparer les compteurs à la base")
    h.goto("/statistiques")
    nombres = h.page.eval_on_selector_all(
        ".number", "els => els.map(e => e.textContent.trim())")
    attendus = (
        ("prêts au total",
         "SELECT COUNT(*) FROM prets"),
        ("prêts en cours",
         "SELECT COUNT(*) FROM prets WHERE retour_confirme = 0 "
         "AND IFNULL(type_duree, '') != 'longue_duree'"),
        ("prêts retournés",
         "SELECT COUNT(*) FROM prets WHERE retour_confirme = 1"),
        ("personnes actives",
         "SELECT COUNT(*) FROM personnes WHERE actif = 1"),
        ("matériel actif",
         "SELECT COUNT(*) FROM inventaire WHERE actif = 1"),
    )
    for index, (libelle, requete) in enumerate(attendus):
        if index >= len(nombres):
            break
        attendu = h.valeur(requete)
        h.exiger(nombres[index] == str(attendu), "genant",
                 f"Compteur faux sur /statistiques ({libelle})",
                 f"Le compteur affiche {attendu}.",
                 f"Le compteur affiche « {nombres[index]} ».",
                 fichier="templates/statistiques.html")


def mise_en_page(h: Hunter) -> None:
    """Débordement horizontal sur les écrans du quotidien."""
    for chemin in ("/", "/retour", "/nouveau-pret"):
        h.etape(f"Mise en page {chemin}", f"Ouvrir {chemin}",
                "Mesurer la largeur de la page")
        h.goto(chemin)
        debord = h.page.evaluate(
            "() => document.documentElement.scrollWidth - window.innerWidth")
        h.exiger(debord <= 0, "cosmetique",
                 f"Débordement horizontal sur {chemin}",
                 "La page tient dans la fenêtre.",
                 f"{debord} px de débordement à {h.page.viewport_size['width']} px.",
                 fichier="static/css/style.css")


# ── balayage commun ──────────────────────────────────────────
PAGES_QUOTIDIENNES = {
    "pretgo": [
        "/recherche?q=test", "/historique", "/alertes",
        "/prets-longue-duree", "/reservations", "/inventaire",
        "/categories", "/lieux", "/etiquettes", "/tournee",
        "/statistiques", "/export", "/fiche-vierge", "/personnes",
        "/personnes/importer", "/categories-personnes", "/admin",
        "/admin/reglages", "/admin/rentree", "/admin/rappel-mail",
        "/admin/liste-rouge", "/admin/champs-personnalises",
        "/admin/historique-rappels",
    ],
    "fabtrack": [
        "/historique", "/statistiques", "/etat-machines", "/stock",
        "/stock/articles", "/stock/mouvements", "/stock/fournisseurs",
        "/stock/inventaire", "/calculateur", "/export",
    ],
    "fabinventory": [
        "/sante", "/reseau", "/rapports", "/roadmaps", "/upload",
        "/master/new", "/admin/", "/admin/masters", "/admin/logiciels",
        "/admin/profs", "/admin/settings", "/admin/journal",
        "/admin/backup",
    ],
    "fabhome": [
        "/tableau-de-bord", "/raccourcis", "/outils", "/installer",
        "/animations",
    ],
    "fabboard": ["/parametres", "/ecran/2"],
}


def balayage(h: Hunter) -> None:
    """Ouvre les pages publiques, la page admin et les pages du quotidien."""
    spec = SPECS[h.app]
    for chemin, marqueur in spec.public_pages:
        h.etape(f"Page publique {chemin}", f"Ouvrir {chemin}")
        h.goto(chemin)
        if marqueur:
            h.exiger(marqueur in h.page.content(), "genant",
                     f"Page {chemin} sans son contenu attendu",
                     f"La page contient « {marqueur} ».",
                     f"Marqueur « {marqueur} » absent.",
                     fichier="templates/")
    h.connexion_admin()
    h.etape(f"Page admin {spec.admin_path}", f"Ouvrir {spec.admin_path}")
    h.goto(spec.admin_path)
    if spec.admin_marker:
        h.exiger(spec.admin_marker in h.page.content(), "genant",
                 f"Page admin {spec.admin_path} sans son contenu",
                 f"La page contient « {spec.admin_marker} ».",
                 f"Marqueur « {spec.admin_marker} » absent.",
                 fichier="templates/")
    for chemin in PAGES_QUOTIDIENNES.get(h.app, []):
        h.etape(f"Page du quotidien {chemin}", f"Ouvrir {chemin}")
        h.goto(chemin)


# ── singe ────────────────────────────────────────────────────
CARACTERES = "éàüñç€%$#@!&<>\"'\\/|{}[]()=+*;:,.?~`^"


def _texte_absurde(rng: random.Random, taille: int) -> str:
    return "".join(rng.choice(CARACTERES) for _ in range(taille))


def _refus_signale(h: Hunter, formulaire: str) -> bool:
    """Le refus est-il visible ? Message applicatif, alerte ou champ invalide."""
    texte = h.page.inner_text("body") + " " + " ".join(h.dialogs)
    if any(mot in texte for mot in (
            "obligatoire", "requis", "Veuillez", "Erreur", "erreur")):
        return True
    try:
        return h.page.evaluate(
            "s => document.querySelectorAll(s + ' :invalid').length > 0",
            formulaire)
    except Exception:
        return False


def singe(h: Hunter, rng: random.Random) -> None:
    """Saisies absurdes, double clic, retour arrière : graine fixe."""
    if h.app == "pretgo":
        _singe_pretgo(h, rng)
    elif h.app == "fabhome":
        _singe_fabhome(h)
    elif h.app == "fabinventory":
        _singe_fabinventory(h)
    elif h.app == "fabtrack":
        _singe_fabtrack(h)


def _singe_pretgo(h: Hunter, rng: random.Random) -> None:
    h.etape("Singe — formulaire de prêt vide", "Ouvrir /nouveau-pret",
            "Cliquer « Enregistrer le prêt » sans rien saisir")
    h.dialogs.clear()
    h.goto("/nouveau-pret")
    h.page.locator("#btn-valider-pret").click()
    h.page.wait_for_timeout(600)
    texte = h.page.inner_text("body") + " " + " ".join(h.dialogs)
    h.exiger(
        any(mot in texte for mot in ("Veuillez", "obligatoire", "requis",
                                     "sélectionner", "Erreur")),
        "genant",
        "Formulaire de prêt vide : aucun message",
        "Un message explique ce qui manque.",
        "Le clic ne produit ni message ni navigation.",
        fichier="templates/nouveau_pret.html")

    h.etape("Singe — texte très long et caractères spéciaux",
            "Ouvrir /nouveau-pret", "Saisir 5000 caractères dans les notes",
            "Valider")
    h.goto("/nouveau-pret")
    notes = h.page.locator('textarea[name="notes"], input[name="notes"]').first
    if notes.count():
        notes.fill(_texte_absurde(rng, 5000))
        h.page.locator("#btn-valider-pret").click()
        h.page.wait_for_timeout(600)
        h.verifier_ecran()
        h.verifier_console()

    h.etape("Singe — double clic sur « Enregistrer »",
            "Ouvrir /nouveau-pret", "Choisir un élève et un objet",
            "Double-cliquer sur « Enregistrer le prêt »")
    personne = _personne(h, "Doublon", "Test")
    _materiel(h, "TAB-00050")
    h.goto("/nouveau-pret")
    h.page.fill("#personne-search", "Doublon")
    try:
        h.page.wait_for_selector(
            "#autocomplete-results .autocomplete-item", timeout=5000)
        h.page.locator("#autocomplete-results .autocomplete-item").first.click()
    except Exception:
        h.page.evaluate(
            "id => { document.getElementById('personne_id').value = id; }",
            str(personne))
    h.page.locator('input[name="linked_items_description[]"]').first.fill(
        "TAB-00050")
    h.page.locator("#duree_type_jours").check()
    h.page.fill('input[name="duree_jours"]', "7")
    h.page.locator("#btn-valider-pret").click()
    h.page.wait_for_selector("#modalEngagement.show", timeout=5000)
    # Deux clics sur le bouton de confirmation, sans attendre entre les deux.
    h.page.evaluate(
        """() => {
            const bouton = document.getElementById('btn-confirmer-pret');
            bouton.click();
            bouton.click();
        }"""
    )
    h.page.wait_for_load_state("domcontentloaded")
    doublons = h.valeur(
        "SELECT COUNT(*) FROM prets WHERE personne_id = ?", (personne,))
    h.exiger(doublons <= 1, "genant",
             "Un double clic crée deux prêts",
             "Un seul prêt est créé.",
             f"{doublons} prêts créés pour la même personne.",
             fichier="templates/nouveau_pret.html",
             correctif="Désactiver le bouton dès le premier clic.")


def _singe_fabhome(h: Hunter) -> None:
    h.connexion_admin()
    h.etape("Singe — raccourci sans nom", "Ouvrir /raccourcis",
            "Cliquer « Ajouter » sans nom")
    h.goto("/raccourcis")
    bouton = h.page.locator("button", has_text="Ajouter").first
    if bouton.count():
        bouton.click()
        h.page.wait_for_load_state("domcontentloaded")
        h.exiger(
            _refus_signale(h, "form"),
            "genant",
            "Raccourci vide accepté sans message",
            "Un message explique que le nom est obligatoire.",
            "Aucun message d'erreur visible.",
            fichier="routes/launcher.py")


def _singe_fabinventory(h: Hunter) -> None:
    h.connexion_admin()
    h.etape("Singe — master sans nom", "Ouvrir /master/new",
            "Cliquer « Creer la liste » sans nom")
    h.goto("/master/new")
    bouton = h.page.locator("form#masterCreateForm button[type='submit']").first
    if bouton.count():
        bouton.click()
        h.page.wait_for_load_state("domcontentloaded")
        h.exiger(
            _refus_signale(h, "form#masterCreateForm"),
            "genant",
            "Master vide accepté sans message",
            "Un message explique que le nom est obligatoire.",
            "Aucun message d'erreur visible.",
            fichier="app.py")


def _singe_fabtrack(h: Hunter) -> None:
    h.etape("Singe — saisie sans préparateur", "Ouvrir /",
            "Cliquer « Enregistrer » sans préparateur")
    h.goto("/")
    bouton = h.page.locator("#submitBtn").first
    if bouton.count():
        bouton.click()
        # Le message peut être un toast qui s'efface : on le guette un instant.
        texte = ""
        for _ in range(10):
            h.page.wait_for_timeout(200)
            texte = (h.page.inner_text("body") + " " + " ".join(h.dialogs))
            if any(mot in texte.lower() for mot in (
                    "préparateur", "preparateur", "sélectionner",
                    "erreur")):
                break
        h.exiger(
            any(mot in texte.lower() for mot in (
                "préparateur", "preparateur", "sélectionner", "erreur")),
            "genant",
            "Saisie sans préparateur : aucun message",
            "Un message demande de choisir un préparateur.",
            "Aucun message visible dans les deux secondes après le clic.",
            fichier="Fabtrack/templates/index.html")


# ── scénarios Fabtrack ───────────────────────────────────────
def _fabtrack_preparation(h: Hunter) -> dict[str, int]:
    """Prépare un préparateur, un type, une machine, un matériau et un stock.

    Une base Fabtrack neuve ne contient pas de machine ni de stock : sans
    cette préparation, la page de saisie n'a rien à proposer.
    """
    conn = h.db(ecriture=True)
    try:
        prep = conn.execute(
            "INSERT INTO preparateurs (nom) VALUES ('Chasseur Prep')"
        ).lastrowid
        type_id = conn.execute(
            "INSERT INTO types_activite (nom, unite_defaut) "
            "VALUES ('Impression 3D', 'g')"
        ).lastrowid
        machine = conn.execute(
            "INSERT INTO machines (nom, type_activite_id, statut) "
            "VALUES ('Bambu A1', ?, 'disponible')", (type_id,)
        ).lastrowid
        materiau = conn.execute(
            "INSERT INTO materiaux (nom, unite) VALUES ('Filament PLA', 'g')"
        ).lastrowid
        conn.execute(
            "INSERT INTO machine_type_activite (machine_id, type_activite_id) "
            "VALUES (?, ?)", (machine, type_id))
        conn.execute(
            "INSERT INTO machine_type_materiau "
            "(machine_id, type_activite_id, materiau_id) VALUES (?, ?, ?)",
            (machine, type_id, materiau))
        conn.execute(
            "INSERT INTO stock_articles "
            "(nom, materiau_id, unite, quantite_actuelle, actif) "
            "VALUES ('Bobine PLA', ?, 'g', 1000, 1)", (materiau,))
        # Ligne déjà saisie, avec une quantité : elle sert à l'édition.
        conn.execute(
            "INSERT INTO consommations (date_saisie, preparateur_id, "
            "type_activite_id, materiau_id, nom_preparateur, "
            "nom_type_activite, nom_materiau, quantite, unite, commentaire) "
            "VALUES (?, ?, ?, ?, 'Chasseur Prep', 'Impression 3D', "
            "'Filament PLA', 5, 'pièce', 'ligne de reference')",
            (_horodatage(_maintenant()), prep, type_id, materiau))
        conn.commit()
    finally:
        conn.close()
    return {
        "prep": prep, "type": type_id, "machine": machine,
        "materiau": materiau,
    }


def _attendre_lignes(h: Hunter, attendu: int, essais: int = 20) -> bool:
    """Attend que la base contienne le nombre de consommations attendu."""
    for _ in range(essais):
        if h.valeur("SELECT COUNT(*) FROM consommations") == attendu:
            return True
        h.page.wait_for_timeout(400)
    return False


def consommations_fabtrack(h: Hunter) -> None:
    """Deux saisies le même jour, puis modification d'une ligne existante."""
    ids = _fabtrack_preparation(h)
    h.connexion_admin()

    def saisir(poids: float, commentaire: str) -> None:
        h.page.locator(
            f'.activity-type-btn[data-type-id="{ids["type"]}"]').first.click()
        h.page.wait_for_timeout(300)
        h.page.select_option("[data-action-id] .f-machine", str(ids["machine"]))
        h.page.wait_for_timeout(300)
        h.page.select_option(
            "[data-action-id] .f-materiau", str(ids["materiau"]))
        h.page.fill("[data-action-id] .f-poids", str(poids))
        h.page.fill("[data-action-id] .f-commentaire", commentaire)

    h.etape("Saisie d'une consommation", "Ouvrir /",
            "Choisir le préparateur", "Choisir Impression 3D",
            "Choisir la machine et le filament", "Saisir 100 g",
            "Cliquer « Enregistrer »")
    h.goto("/")
    h.page.select_option("#currentUser", str(ids["prep"]))
    stock_avant = h.valeur(
        "SELECT quantite_actuelle FROM stock_articles LIMIT 1")
    saisir(100, "chasseur-1")
    h.page.locator("#submitBtn").click()
    _attendre_lignes(h, 2)
    lignes = h.valeur("SELECT COUNT(*) FROM consommations")
    h.exiger(lignes == 2, "bloquant",
             "La consommation saisie n'est pas enregistrée",
             "Une ligne de consommation est créée.",
             f"{lignes} ligne(s) en base (1 de référence + 1 saisie attendue).",
             fichier="Fabtrack/routes/api_consommations.py")
    stock = h.valeur("SELECT quantite_actuelle FROM stock_articles LIMIT 1")
    h.exiger(stock == 900, "genant",
             "Le stock ne baisse pas après une consommation",
             f"Le stock passe de {stock_avant} g à 900 g.",
             f"Stock après la saisie : {stock} g.",
             fichier="Fabtrack/routes/api_consommations.py")

    h.etape("Deuxième saisie identique le même jour",
            "Répéter la même saisie", "Cliquer « Enregistrer »")
    saisir(100, "chasseur-2")
    h.page.locator("#submitBtn").click()
    # La deuxième saisie passe par une confirmation : on laisse le POST finir.
    _attendre_lignes(h, 3)
    lignes = h.valeur("SELECT COUNT(*) FROM consommations")
    h.exiger(lignes == 3, "bloquant",
             "La deuxième saisie du jour est perdue",
             "Deux lignes de consommation le même jour.",
             f"{lignes} ligne(s) en base au lieu de 3 (1 référence + 2).",
             fichier="Fabtrack/routes/api_consommations.py",
             correctif="Signaler le doublon sans jeter la saisie.")
    stock = h.valeur("SELECT quantite_actuelle FROM stock_articles LIMIT 1")
    h.exiger(stock == 800, "genant",
             "Le stock ne compte pas la deuxième saisie",
             "Le stock passe à 800 g après deux saisies de 100 g.",
             f"Stock après deux saisies : {stock} g.",
             fichier="Fabtrack/routes/api_consommations.py")

    h.etape("Modifier une ligne existante", "Ouvrir /historique",
            "Cliquer « Modifier » sur la ligne saisie",
            "Remplacer 100 g par 250 g", "Enregistrer")
    h.goto("/historique")
    ligne = h.page.locator("tbody tr", has_text="chasseur-1").first
    try:
        ligne.locator("button[title='Modifier']").click()
        h.page.wait_for_selector("#editEntryModal.show", timeout=5000)
    except Exception:
        h.add("genant", "La modification d'une ligne de consommation est "
              "impossible",
              "Le bouton « Modifier » ouvre la fenêtre d'édition.",
              "La fenêtre d'édition ne s'ouvre pas.",
              fichier="Fabtrack/templates/historique.html")
        return
    h.page.fill("#editPoidsGrammes", "250")
    h.page.locator(
        "#editEntryModal button", has_text="Enregistrer").first.click()
    h.page.wait_for_timeout(2000)
    poids = h.valeur(
        "SELECT poids_grammes FROM consommations "
        "WHERE commentaire = 'chasseur-1'")
    h.exiger(poids == 250, "bloquant",
             "La modification d'une ligne n'enregistre pas la quantité",
             "La ligne modifiée porte 250 g.",
             f"Poids en base après modification : {poids}.",
             fichier="Fabtrack/routes/api_consommations.py")
    stock = h.valeur("SELECT quantite_actuelle FROM stock_articles LIMIT 1")
    h.exiger(stock == 650, "genant",
             "Le stock ne suit pas la modification d'une ligne",
             "Après passage de 100 g à 250 g, le stock vaut 650 g.",
             f"Stock après modification : {stock} g.",
             fichier="Fabtrack/routes/api_consommations.py",
             correctif="Ajuster le stock et journaliser un mouvement à l'édition.")

    h.etape("Modifier une ligne qui portait une quantité",
            "Ouvrir /historique", "Modifier « ligne de reference »",
            "Enregistrer sans toucher à la quantité")
    h.goto("/historique")
    ligne = h.page.locator("tbody tr", has_text="ligne de reference").first
    if ligne.count():
        ligne.locator("button[title='Modifier']").click()
        h.page.wait_for_selector("#editEntryModal.show", timeout=5000)
        h.page.locator(
            "#editEntryModal button", has_text="Enregistrer").first.click()
        h.page.wait_for_timeout(1800)
        quantite = h.valeur(
            "SELECT quantite FROM consommations "
            "WHERE commentaire = 'ligne de reference'")
        h.exiger(quantite == 5, "genant",
                 "Une modification efface la quantité de la ligne",
                 "La quantité 5 est conservée après édition.",
                 f"Quantité en base après édition : {quantite}.",
                 fichier="Fabtrack/templates/historique.html",
                 correctif="Envoyer la quantité et l'unité existantes dans le "
                           "PUT d'édition.")


# ── scénarios FabBoard ──────────────────────────────────────
def _creer_slide(h: Hunter, nom: str) -> None:
    h.page.locator("#btnAddSlide").click()
    h.page.wait_for_selector("#slideModal.show", timeout=5000)
    h.page.wait_for_timeout(400)
    h.page.fill("#slideName", nom)
    h.page.fill("#slideDuration", "10")
    h.page.locator(".layout-option").first.click()
    h.page.locator("#btnSaveSlide").click()
    h.page.wait_for_timeout(1200)


def _ordre_slides(h: Hunter) -> list[int]:
    conn = h.db()
    try:
        return [ligne[0] for ligne in conn.execute(
            "SELECT id FROM slides ORDER BY ordre")]
    finally:
        conn.close()


def _ordre_ecran(h: Hunter) -> list[int]:
    """Ordre réellement diffusé sur la TV, lu par l'API publique."""
    h.page.goto(h.base + "/api/display/slides?ecran=1",
                wait_until="domcontentloaded")
    texte = h.page.inner_text("body")
    try:
        donnees = json.loads(texte)
    except ValueError:
        return []
    # Réponse : {"success": true, "data": [...], "planning_actif": ...}.
    if isinstance(donnees, list):
        slides = donnees
    else:
        slides = donnees.get("data") or donnees.get("slides") or []
    return [slide.get("id") for slide in slides]


def slides_fabboard(h: Hunter) -> None:
    """Créer, réordonner et supprimer un slide, puis recharger la page."""
    h.connexion_admin()
    h.note_limite(
        "Le glisser-déposer de FabBoard vient d'un CDN : si le réseau du "
        "lycée le bloque, le geste ne peut pas être rejoué et il n'existe "
        "aucun bouton monter/descendre.")

    h.etape("Créer deux slides", "Ouvrir /slides", "Cliquer « Ajouter »",
            "Nommer le slide", "Choisir un gabarit", "Enregistrer")
    h.goto("/slides")
    _creer_slide(h, "Chasseur A")
    _creer_slide(h, "Chasseur B")
    ordre = _ordre_slides(h)
    noms = h.valeur("SELECT COUNT(*) FROM slides")
    h.exiger(noms >= 3, "bloquant",
             "Les slides créés ne sont pas enregistrés",
             "Deux slides de plus qu'au départ.",
             f"{noms} slide(s) en base après deux créations.",
             fichier="FabBoard/app.py")
    if len(ordre) < 3:
        return

    h.etape("Réordonner un slide", "Ouvrir /slides",
            "Glisser le dernier slide au-dessus du premier")
    ordre_apres = ordre
    for essai in range(2):
        h.goto("/slides")
        poignees = h.page.locator(".slide-item-handle")
        cible = h.page.locator(".slide-item").first
        if poignees.count() < 2:
            break
        poignee = poignees.nth(poignees.count() - 1)
        poignee.scroll_into_view_if_needed()
        h.page.wait_for_timeout(300)
        depart = poignee.bounding_box()
        arrivee = cible.bounding_box()
        if not depart or not arrivee:
            continue
        h.page.mouse.move(depart["x"] + depart["width"] / 2,
                          depart["y"] + depart["height"] / 2)
        h.page.mouse.down()
        h.page.wait_for_timeout(250)
        h.page.mouse.move(depart["x"] + depart["width"] / 2,
                          depart["y"] - 20, steps=6)
        h.page.mouse.move(arrivee["x"] + arrivee["width"] / 2,
                          arrivee["y"] + 4, steps=15)
        h.page.wait_for_timeout(250)
        h.page.mouse.up()
        h.page.wait_for_timeout(1800)
        ordre_apres = _ordre_slides(h)
        if ordre_apres != ordre:
            break

    h.exiger(ordre_apres != ordre, "genant",
             "Le glisser-déposer ne réordonne pas les slides",
             "Le slide glissé prend la première place.",
             f"Ordre en base inchangé après deux essais : {ordre_apres}.",
             fichier="FabBoard/templates/slides.html",
             correctif="Prévoir aussi des boutons monter/descendre quand le "
                       "glisser ne charge pas (CDN bloqué).")

    h.etape("Recharger /slides après réordonnancement", "Ouvrir /slides",
            "Relire l'ordre affiché")
    h.goto("/slides")
    dom = [int(valeur) for valeur in h.page.locator(
        ".slide-item").evaluate_all(
            "els => els.map(e => e.getAttribute('data-slide-id'))")]
    h.exiger(dom == ordre_apres, "genant",
             "L'ordre des slides n'est pas gardé après rechargement",
             "La page relue montre le même ordre qu'en base.",
             f"Ordre affiché : {dom}, ordre en base : {ordre_apres}.",
             fichier="FabBoard/templates/slides.html")
    ecran = _ordre_ecran(h)
    h.exiger(ecran == ordre_apres, "genant",
             "L'écran TV ne suit pas l'ordre des slides",
             "L'API de l'écran renvoie le même ordre qu'en base.",
             f"Ordre diffusé : {ecran}, ordre en base : {ordre_apres}.",
             fichier="FabBoard/routes/api_slides.py")

    h.etape("Supprimer un slide", "Ouvrir /slides",
            "Sélectionner le deuxième slide", "Cliquer « Supprimer »",
            "Confirmer")
    h.goto("/slides")
    avant = _ordre_slides(h)
    h.page.locator(".slide-item").nth(1).click()
    h.page.wait_for_timeout(400)
    try:
        h.page.locator("#btnDeleteSlide").click()
        h.page.wait_for_timeout(1500)
    except Exception:
        h.add("genant", "Le bouton « Supprimer » d'un slide ne répond pas",
              "Le slide sélectionné est supprimé.",
              "Le clic ne fait rien.",
              fichier="FabBoard/templates/slides.html")
        return
    apres = _ordre_slides(h)
    h.exiger(len(apres) == len(avant) - 1, "genant",
             "Le slide supprimé reste en base",
             "Un slide de moins après la suppression.",
             f"{len(apres)} slide(s) en base avant {len(avant)}.",
             fichier="FabBoard/app.py")
    h.goto("/slides")
    numeros = h.page.locator(".slide-item-order").all_inner_texts()
    attendus = [str(index) for index in range(1, len(apres) + 1)]
    h.exiger([n.strip() for n in numeros] == attendus, "cosmetique",
             "La numérotation des slides garde un trou après suppression",
             f"La liste affiche les numéros {', '.join(attendus)}.",
             f"La liste affiche les numéros {', '.join(numeros)}.",
             fichier="FabBoard/routes/api_slides.py",
             correctif="Renuméroter les ordres après une suppression.")


# ── scénarios FabInventory ───────────────────────────────────
def _master_inventory(h: Hunter, nom: str) -> int:
    conn = h.db(ecriture=True)
    try:
        identifiant = conn.execute(
            "INSERT INTO masters (pc_name, pc_name_key, label, workflow_type) "
            "VALUES (?, ?, ?, 'inventory')", (nom, nom.lower(), nom)
        ).lastrowid
        conn.execute(
            "INSERT INTO snapshots (master_id, scan_date, software_json, "
            "total_software) VALUES (?, ?, '[]', 0)",
            (identifiant, _horodatage(_maintenant())))
        conn.commit()
        return identifiant
    finally:
        conn.close()


def _compteur(h: Hunter, libelle: str) -> int:
    carte = h.page.locator(".stat-card", has_text=libelle).first
    texte = carte.inner_text() if carte.count() else ""
    chiffres = re.findall(r"\d+", texte)
    return int(chiffres[0]) if chiffres else -1


def cycle_master_fabinventory(h: Hunter) -> None:
    """Sortir un master (corbeille) puis le rentrer : compteur et journal.

    FabInventory ne gère pas d'exemplaire à sortir ou à rentrer : le seul
    cycle réel est master → corbeille → restauration. Le vrai prêt d'objet
    est vérifié par les scénarios PretGo.
    """
    master = _master_inventory(h, "CHASSEUR-PC")
    h.connexion_admin()
    h.note_limite(
        "FabInventory ne gère pas d'exemplaire à sortir ou à rentrer : le "
        "cycle vérifié est master → corbeille → restauration. Le prêt "
        "d'objet se vérifie dans PretGo.")

    h.etape("Compteurs avant suppression", "Ouvrir /",
            "Lire la carte « Masters »")
    h.goto("/")
    avant = _compteur(h, "Masters")
    h.exiger(avant >= 2, "genant",
             "Le compteur des masters est faux au départ",
             "Le tableau de bord compte le master de test.",
             f"Compteur « Masters » : {avant}.",
             fichier="FabInventory/FabInventory/app.py")

    h.etape("Sortir un master", f"Ouvrir /master/{master}",
            "Cliquer « Supprimer »", "Confirmer")
    h.goto(f"/master/{master}")
    try:
        h.page.locator(f"form[action='/master/{master}/delete'] button").click()
        h.page.wait_for_load_state("domcontentloaded")
        h.page.wait_for_timeout(800)
    except Exception:
        h.add("genant", "Le bouton « Supprimer » d'un master ne répond pas",
              "Le master part à la corbeille.",
              "Le clic ne mène nulle part.",
              fichier="FabInventory/FabInventory/app.py")
        return
    h.goto("/")
    pendant = _compteur(h, "Masters")
    h.exiger(pendant == avant - 1, "genant",
             "Le compteur des masters ne suit pas la suppression",
             f"Le compteur passe de {avant} à {avant - 1}.",
             f"Compteur après suppression : {pendant}.",
             fichier="FabInventory/FabInventory/app.py")

    h.etape("Corbeille", "Ouvrir /admin/trash", "Vérifier le master supprimé")
    h.goto("/admin/trash")
    h.exiger("CHASSEUR-PC" in h.page.content(), "genant",
             "Le master supprimé n'est pas dans la corbeille",
             "La corbeille liste le master supprimé.",
             "Le master est absent de la corbeille.",
             fichier="FabInventory/FabInventory/app.py")

    h.etape("Rentrer le master", "Ouvrir /admin/trash",
            "Cliquer « Restaurer »")
    formulaire = h.page.locator(
        "form[action^='/admin/trash/'][action$='/restore']").first
    if formulaire.count():
        formulaire.locator("button").click()
        h.page.wait_for_load_state("domcontentloaded")
        h.page.wait_for_timeout(800)
    h.goto("/")
    apres = _compteur(h, "Masters")
    h.exiger(apres == avant, "bloquant",
             "La restauration ne rend pas le master",
             f"Le compteur revient à {avant}.",
             f"Compteur après restauration : {apres}.",
             fichier="FabInventory/FabInventory/app.py")

    h.etape("Journal", "Ouvrir /admin/journal",
            "Chercher la suppression et la restauration")
    h.goto("/admin/journal")
    contenu = h.page.content()
    h.exiger("CHASSEUR-PC" in contenu, "genant",
             "Le journal ne garde pas la trace du master",
             "Le journal cite la suppression et la restauration.",
             "Aucune ligne « CHASSEUR-PC » dans le journal.",
             fichier="FabInventory/FabInventory/app.py")
