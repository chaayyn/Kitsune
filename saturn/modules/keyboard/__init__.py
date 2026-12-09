from saturn.module import Category, ModuleInfo
from saturn.settings import Setting, SettingType

MANIFEST = ModuleInfo(
    id="keyboard",
    name="Clavier",
    description="Anti-rebond des touches qui se répètent toutes seules, une autre touche qui fait Super, et ce que "
    "fait un appui seul sur Super. Sous GNOME. Rien ne change tant qu'on ne choisit pas, et tout revient à la "
    "désactivation.",
    category=Category.INPUT,
    entrypoint=".module:KeyboardModule",
    default_enabled=False,
    icon="keyboard",
    settings=(
        Setting("bounce", SettingType.CHOICE, "off", "Anti-rebond des touches",
                "Une deuxième frappe de la même touche, arrivée avant ce délai, est ignorée : pour un clavier qui "
                "double les lettres. Fonction d'accessibilité de GNOME : son icône s'affiche dans la barre du haut.",
                choices=("off", "50", "100", "200", "300", "500"),
                choice_labels=("Désactivé", "50 ms", "100 ms", "200 ms", "300 ms", "500 ms")),
        Setting("super_key", SettingType.CHOICE, "none", "Autre touche Super",
                "Cette touche devient une touche Super de plus : raccourcis, et appui seul ci-dessous.",
                choices=("none", "caps", "menu", "rctrl", "ralt"),
                choice_labels=("Aucune", "Verr. Maj", "Menu", "Ctrl droite",
                               "Alt droite (AltGr) : les caractères @ # € … ne se tapent plus")),
        Setting("replace_options", SettingType.BOOL, False, "Remplacer une option clavier en conflit",
                "Si une option du clavier utilise déjà cette touche (Verr. Maj en Échap…), elle est mise de côté tant "
                "que la fonction est active, puis revient."),
        Setting("tap_action", SettingType.CHOICE, "overview", "Appui seul sur Super",
                "Vaut pour toutes les touches Super : GNOME ne dit pas laquelle a été appuyée.",
                choices=("overview", "apps", "command", "island", "radial", "none"),
                choice_labels=("Vue d'ensemble (comme GNOME)", "Liste des applis", "Barre de commande de Saturn",
                               "Îlot", "Menu radial", "Rien")),
    ),
)
