from saturn.module import Category, ModuleInfo
from saturn.settings import Setting, SettingType

MANIFEST = ModuleInfo(
    id="windows",
    name="Fenêtres",
    description="Sélecteur de fenêtres avec aperçus, disposition en moitiés, tiers et quarts, aperçus et clics du "
    "dock, protection contre les fermetures accidentelles. Sous GNOME.",
    category=Category.WINDOWS,
    entrypoint=".module:WindowsModule",
    default_enabled=True,
    icon="app-window",
    settings=(
        Setting("gap", SettingType.INT, 8, "Marge entre les fenêtres", "En pixels.", minimum=0, maximum=48),
        Setting("cycle", SettingType.BOOL, True, "Répéter pour changer de taille",
                "Le même raccourci passe de la moitié au tiers, puis aux deux tiers."),
        Setting("drag", SettingType.BOOL, False, "Aimanter aux bords",
                "En déplaçant une fenêtre à la souris. À laisser désactivé si une autre extension le fait déjà."),
        Setting("drag_key", SettingType.CHOICE, "none", "Touche à maintenir pour aimanter",
                "Avec une touche, la fenêtre se place selon la zone de l'écran sous le pointeur, et seulement "
                "quand la touche est enfoncée.",
                choices=("none", "ctrl", "shift", "super"),
                choice_labels=("Aucune : près des bords", "Ctrl", "Maj", "Super")),
        Setting("all_workspaces", SettingType.BOOL, True, "Sélecteur : tous les espaces de travail"),
        Setting("dock_previews", SettingType.BOOL, True, "Aperçus au survol du dock",
                "Les fenêtres de l'appli, sur tous les espaces de travail, à activer, réduire, placer ou fermer."),
        Setting("dock_click", SettingType.CHOICE, "default", "Clic sur l'appli active dans le dock",
                choices=("default", "minimize", "hide", "cycle"),
                choice_labels=("Comportement du dock", "Réduire sa fenêtre", "Réduire toutes ses fenêtres",
                               "Passer à sa fenêtre suivante")),
        Setting("protect", SettingType.CHOICE, "off", "Protection contre Ctrl+Q",
                "Pour les applis de la liste ci-dessous.",
                choices=("off", "double", "hold"),
                choice_labels=("Désactivée", "Appuyer deux fois", "Maintenir enfoncé")),
        Setting("protect_close", SettingType.BOOL, False, "Protéger aussi Ctrl+W", "Fermeture d'onglet ou de fenêtre."),
        Setting("protect_apps", SettingType.STRING_LIST, [], "Applis protégées",
                "Identifiants d'applis (par exemple firefox-esr). Aussi depuis l'aperçu du dock."),
        Setting("quit_apps", SettingType.STRING_LIST, [], "Quitter à la fermeture de la dernière fenêtre",
                "Identifiants d'applis qui restent sinon en arrière-plan. Aussi depuis l'aperçu du dock."),
        Setting("fixed_workspaces", SettingType.BOOL, False, "Espaces de travail fixes",
                "Leur nombre et leur ordre ne changent plus quand un espace se vide. Le réglage précédent de GNOME "
                "revient quand on désactive."),
        Setting("workspace_count", SettingType.INT, 4, "Nombre d'espaces fixes", minimum=1, maximum=12),
    ),
)
