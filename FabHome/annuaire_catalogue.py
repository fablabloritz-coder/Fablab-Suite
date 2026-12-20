"""Annuaire FabHome — catalogue des actions et profils par défaut.

Source unique des actions fines de la Suite. Une action est identifiée par un
identifiant technique stable (``pretgo.loan.create``, ``annuaire.profil.gerer``
...) et rangée dans une section par application. Les actions ``access_policy``
existantes sont reprises telles quelles ; quelques actions de lecture ou
propres à l'Annuaire sont ajoutées.

Les profils par défaut reprennent la maquette validée (Administrateur,
Coordinateur, Comptoir prêts, Comptoir atelier, Enseignant, Lecteur). Ils sont
créés une seule fois, à la première migration, puis modifiables dans l'écran
« Profils et autorisations ».
"""

ACTION_SECTIONS = (
    ('general', 'Générale et Annuaire'),
    ('fabhome', 'FabHome'),
    ('pretgo', 'PretGo'),
    ('fabtrack', 'Fabtrack'),
    ('fabboard', 'FabBoard'),
    ('fabinventory', 'FabInventory'),
)

# (section, identifiant stable, libellé français, précision courte)
ACTION_CATALOG = (
    # ── Générale et Annuaire ──────────────────────────────────
    ('general', 'annuaire.consulter', "Voir l'Annuaire",
     'Lire les fiches, les types et l’historique'),
    ('general', 'annuaire.gerer', "Gérer l'Annuaire",
     'Ajouter, modifier, types, import CSV'),
    ('general', 'annuaire.exporter', "Exporter l'Annuaire", 'CSV des fiches'),
    ('general', 'annuaire.archiver', 'Archiver une fiche',
     'Départ, jamais de suppression'),
    ('general', 'annuaire.annee', "Régler l'année scolaire",
     'Dates, rappel de rentrée, archivage'),
    ('general', 'annuaire.profils', 'Gérer les profils et les autorisations',
     'Profils, droits, personnes'),
    ('general', 'suite.accounts_postes', "Gérer les comptes et les postes",
     'Comptes, accès admin, postes'),
    ('general', 'suite.all_data',
     'Sauvegarder, restaurer, exporter toutes les données', ''),
    ('general', 'suite.screen_export',
     'Exporter les données depuis un écran (CSV, PDF)', ''),
    # ── FabHome ───────────────────────────────────────────────
    ('fabhome', 'fabhome.dashboard.use', 'Ouvrir le tableau de bord et les applis',
     'Voir les cartes des applications'),
    ('fabhome', 'fabhome.profile.display', "Changer de profil d'affichage", ''),
    ('fabhome', 'fabhome.theme', 'Choisir le thème', ''),
    ('fabhome', 'fabhome.shortcuts.manage',
     'Gérer les raccourcis et leurs groupes', ''),
    ('fabhome', 'fabhome.dashboard.manage',
     'Gérer les pages et widgets du tableau de bord', ''),
    ('fabhome', 'fabhome.suite_apps.manage',
     'Gérer les applis de la Suite affichées', ''),
    ('fabhome', 'fabhome.services.manage', 'Gérer les services',
     'Adresses, test de connexion'),
    ('fabhome', 'fabhome.profiles.manage',
     "Créer ou supprimer un profil d'affichage", ''),
    ('fabhome', 'fabhome.config.import_icon',
     'Importer la configuration, envoyer une icône', ''),
    ('fabhome', 'fabhome.secure_access', 'Accès sécurisé (HTTPS, certificat)', ''),
    # ── PretGo ────────────────────────────────────────────────
    ('pretgo', 'pretgo.consulter', 'Voir les prêts et réservations', ''),
    ('pretgo', 'pretgo.loan.create', 'Prêter du matériel', 'Créer un prêt'),
    ('pretgo', 'pretgo.loan.return', 'Rendre du matériel',
     'Retour objet par objet ou retour de masse'),
    ('pretgo', 'pretgo.loan.extend', 'Prolonger un prêt', ''),
    ('pretgo', 'pretgo.loan.edit', 'Corriger un prêt existant', ''),
    ('pretgo', 'pretgo.reservation.edit',
     'Créer, modifier ou annuler une réservation', ''),
    ('pretgo', 'pretgo.zebra.print', 'Imprimer une étiquette Zebra', ''),
    ('pretgo', 'pretgo.tournee.refresh', 'Rafraîchir la tournée du jour', ''),
    ('pretgo', 'pretgo.loan.delete', 'Supprimer un prêt', 'Action sensible'),
    ('pretgo', 'pretgo.reservation.delete', 'Supprimer une réservation',
     'Action sensible'),
    ('pretgo', 'pretgo.people.manage',
     'Gérer les personnes de PretGo', 'Ajouter, modifier, importer'),
    ('pretgo', 'pretgo.people.categories', 'Gérer les catégories de personnes', ''),
    ('pretgo', 'pretgo.inventory.manage',
     'Gérer le matériel (inventaire)', 'Catégories, lieux, photos, import'),
    ('pretgo', 'pretgo.annuaire.sync', "Lancer une synchronisation de l'Annuaire", ''),
    ('pretgo', 'pretgo.redlist.manage', 'Gérer la liste rouge', ''),
    ('pretgo', 'pretgo.loan.custom_fields', 'Gérer les champs personnalisés des prêts', ''),
    ('pretgo', 'pretgo.settings', 'Réglages (Zebra, rappels par mail)', ''),
    ('pretgo', 'pretgo.rentree', 'Rentrée (retour groupé)', ''),
    ('pretgo', 'pretgo.backup.restore', 'Restaurer une sauvegarde', 'Action sensible'),
    ('pretgo', 'pretgo.reset', 'Réinitialiser la base', 'Action sensible'),
    ('pretgo', 'pretgo.demo', 'Générer des données de démonstration', 'Action sensible'),
    # ── Fabtrack ──────────────────────────────────────────────
    ('fabtrack', 'fabtrack.consult', 'Voir les machines et les missions',
     'Consulter, filtrer, trier, imprimer'),
    ('fabtrack', 'fabtrack.mission.create', 'Créer une mission', 'Avec ses étapes'),
    ('fabtrack', 'fabtrack.mission.edit', 'Modifier une mission', ''),
    ('fabtrack', 'fabtrack.mission.steps', 'Saisir une étape de mission',
     'Ajouter ou modifier une étape'),
    ('fabtrack', 'fabtrack.consumption.create', 'Saisir une consommation',
     'Matière, surface, grammage'),
    ('fabtrack', 'fabtrack.stock.movement', 'Entrée ou sortie de stock',
     'Mouvement rapide'),
    ('fabtrack', 'fabtrack.machine.status', 'Changer l’état d’une machine',
     'Panne, disponible ou maintenance'),
    ('fabtrack', 'fabtrack.draft.referent_class',
     'Changer de référent ou de classe sur une saisie', ''),
    ('fabtrack', 'fabtrack.mission.delete', 'Supprimer un prêt ou une mission',
     'Mission ou étape · action sensible'),
    ('fabtrack', 'fabtrack.consumption.edit',
     'Supprimer ou corriger une consommation', 'Action sensible'),
    ('fabtrack', 'fabtrack.stock.inventory.validate', 'Valider un inventaire de stock', ''),
    ('fabtrack', 'fabtrack.ref.manage',
     'Gérer classes, référents, préparateurs, services, catégories', ''),
    ('fabtrack', 'fabtrack.machine.material.manage',
     'Gérer les machines, matériaux et compatibilités', ''),
    ('fabtrack', 'fabtrack.stock.manage',
     'Gérer le stock (articles, fournisseurs, catégories)', ''),
    ('fabtrack', 'fabtrack.custom.settings',
     'Champs personnalisés, année scolaire, seuils', ''),
    ('fabtrack', 'fabtrack.import.csv', 'Importer un CSV', ''),
    ('fabtrack', 'fabtrack.image.library', 'Gérer la bibliothèque d’images', ''),
    ('fabtrack', 'fabtrack.ref.bulk', 'Suppression de masse dans un référentiel', ''),
    ('fabtrack', 'fabtrack.settings', 'Paramètres de l’app et mise en place', ''),
    ('fabtrack', 'fabtrack.backup', 'Sauvegardes (créer, importer, supprimer)', ''),
    ('fabtrack', 'fabtrack.restore', 'Restaurer une sauvegarde', 'Action sensible'),
    ('fabtrack', 'fabtrack.reset', 'Réinitialiser la base', 'Action sensible'),
    ('fabtrack', 'fabtrack.demo', 'Générer des données de démonstration', 'Action sensible'),
    # ── FabBoard ──────────────────────────────────────────────
    ('fabboard', 'fabboard.consulter', 'Voir les écrans et les slides', ''),
    ('fabboard', 'fabboard.slide.manage', 'Modifier les slides',
     'Créer, modifier, supprimer, réordonner une diapo'),
    ('fabboard', 'fabboard.media.manage', 'Envoyer ou supprimer une image ou une vidéo', ''),
    ('fabboard', 'fabboard.source.manage', 'Gérer les sources de données', ''),
    ('fabboard', 'fabboard.settings', 'Paramètres et thème de l’écran', ''),
    ('fabboard', 'fabboard.slides.delete_all', 'Supprimer toutes les diapos',
     'Action sensible'),
    ('fabboard', 'fabboard.demo', 'Générer les diapos de démonstration', ''),
    # ── FabInventory ──────────────────────────────────────────
    ('fabinventory', 'fabinventory.consulter', "Voir l'inventaire IT", ''),
    ('fabinventory', 'fabinventory.master.create_edit',
     'Créer ou modifier un master', 'Suivre son avancement'),
    ('fabinventory', 'fabinventory.master.software',
     'Ajouter un logiciel à un master', 'Marquer présent ou absent'),
    ('fabinventory', 'fabinventory.preparation',
     'Préparer une liste (importants, pack minimal)', ''),
    ('fabinventory', 'fabinventory.roadmap.edit',
     'Ajouter ou modifier une feuille de route', ''),
    ('fabinventory', 'fabinventory.snapshot', 'Prendre un snapshot et le supprimer', ''),
    ('fabinventory', 'fabinventory.request',
     "Proposer ou annuler une demande d'installation", ''),
    ('fabinventory', 'fabinventory.master.delete', 'Supprimer un master',
     'Action sensible'),
    ('fabinventory', 'fabinventory.master.software.remove',
     'Retirer un logiciel ajouté à la main', ''),
    ('fabinventory', 'fabinventory.preparation.delete',
     'Supprimer feuille de route, pack minimal ou liste de préparation', ''),
    ('fabinventory', 'fabinventory.request.review',
     "Valider ou refuser une demande d'installation", ''),
    ('fabinventory', 'fabinventory.admin.catalog',
     'Gérer le catalogue des logiciels', 'Action sensible'),
    ('fabinventory', 'fabinventory.admin.teacher_links',
     'Gérer les liens profs', 'Action sensible'),
    ('fabinventory', 'fabinventory.admin.space',
     'Wiki, paramètres, comptes, journal', 'Action sensible'),
    ('fabinventory', 'fabinventory.admin.trash', 'Corbeille (restaurer ou purger)',
     'Action sensible'),
    ('fabinventory', 'fabinventory.admin.backup',
     'Sauvegarde, restauration, réindexation', 'Action sensible'),
)

ACTION_IDS = tuple(entry[1] for entry in ACTION_CATALOG)
ACTION_BY_ID = {entry[1]: entry for entry in ACTION_CATALOG}

DEFAULT_PROFILE_CODE = 'lecteur'
FULL_ACCESS_PROFILE_CODE = 'administrateur'
SYSTEM_PROFILE_CODES = (FULL_ACCESS_PROFILE_CODE, DEFAULT_PROFILE_CODE)

# Profils proposés à la première migration. ``droits=None`` = toutes les
# actions du catalogue (Administrateur).
DEFAULT_PROFILES = (
    {
        'code': 'administrateur',
        'nom': 'Administrateur',
        'description': "Tous les droits sur la Suite. Réservé aux personnes "
                       "qui administrent FabHome et l'Annuaire.",
        'systeme': True,
        'droits': None,
    },
    {
        'code': 'coordinateur',
        'nom': 'Coordinateur',
        'description': "Pilote l'Annuaire et les activités des ateliers : "
                       "prêts, machines, slides et inventaire, sans gérer "
                       "les comptes ni les suppressions.",
        'systeme': False,
        'droits': (
            'annuaire.consulter', 'annuaire.gerer', 'annuaire.exporter',
            'annuaire.archiver', 'annuaire.annee',
            'fabhome.dashboard.use', 'fabhome.shortcuts.manage',
            'fabhome.dashboard.manage', 'fabhome.services.manage',
            'pretgo.consulter', 'pretgo.loan.create', 'pretgo.loan.return',
            'pretgo.loan.extend', 'pretgo.loan.edit', 'pretgo.zebra.print',
            'pretgo.tournee.refresh', 'pretgo.reservation.edit',
            'pretgo.settings',
            'fabtrack.consult', 'fabtrack.mission.create',
            'fabtrack.mission.edit', 'fabtrack.mission.steps',
            'fabtrack.consumption.create', 'fabtrack.stock.movement',
            'fabtrack.machine.status', 'fabtrack.stock.manage',
            'fabboard.consulter', 'fabboard.slide.manage',
            'fabboard.source.manage',
            'fabinventory.consulter', 'fabinventory.master.create_edit',
            'fabinventory.master.software', 'fabinventory.preparation',
            'fabinventory.roadmap.edit', 'fabinventory.request',
        ),
    },
    {
        'code': 'comptoir_prets',
        'nom': 'Comptoir prêts',
        'description': "Accueille et enregistre les prêts de matériel dans "
                       "PretGo, sans toucher aux autres applications.",
        'systeme': False,
        'droits': (
            'annuaire.consulter', 'fabhome.dashboard.use',
            'pretgo.consulter', 'pretgo.loan.create', 'pretgo.loan.return',
            'pretgo.loan.extend', 'pretgo.loan.edit',
            'pretgo.reservation.edit', 'pretgo.zebra.print',
            'pretgo.tournee.refresh', 'pretgo.settings',
            'fabtrack.consult', 'fabinventory.consulter',
        ),
    },
    {
        'code': 'comptoir_atelier',
        'nom': 'Comptoir atelier',
        'description': "Enregistre les consommations et les étapes des "
                       "missions Fabtrack, et tient le stock de l'atelier.",
        'systeme': False,
        'droits': (
            'annuaire.consulter', 'fabhome.dashboard.use',
            'pretgo.consulter', 'pretgo.loan.create', 'pretgo.loan.return',
            'fabtrack.consult', 'fabtrack.consumption.create',
            'fabtrack.mission.steps', 'fabtrack.mission.create',
            'fabtrack.mission.edit', 'fabtrack.stock.movement',
            'fabtrack.machine.status', 'fabtrack.stock.manage',
            'fabinventory.consulter', 'fabinventory.master.create_edit',
            'fabinventory.master.software', 'fabinventory.preparation',
        ),
    },
    {
        'code': 'enseignant',
        'nom': 'Enseignant',
        'description': "Utilise les machines et consulte les écrans pour ses "
                       "classes, sans administrer la Suite.",
        'systeme': False,
        'droits': (
            'annuaire.consulter', 'annuaire.exporter',
            'fabhome.dashboard.use', 'pretgo.consulter', 'pretgo.loan.create',
            'pretgo.loan.return', 'fabtrack.consult', 'fabboard.consulter',
            'fabinventory.consulter',
        ),
    },
    {
        'code': 'lecteur',
        'nom': 'Lecteur',
        'description': "Consultation seule : voir l'Annuaire et les "
                       "applications, sans aucune modification. Profil "
                       "de repli quand aucun autre profil n'est attribué.",
        'systeme': True,
        'droits': (
            'annuaire.consulter', 'fabhome.dashboard.use', 'pretgo.consulter',
            'fabtrack.consult', 'fabboard.consulter',
            'fabinventory.consulter',
        ),
    },
)
