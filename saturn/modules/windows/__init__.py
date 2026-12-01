from saturn.module import Category, ModuleInfo
from saturn.settings import Setting, SettingType

MANIFEST = ModuleInfo(
    id="windows",
    name="Fenêtres",
    description="Sélecteur de fenêtres avec aperçus, et disposition en moitiés, tiers et quarts. Sous GNOME.",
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
        Setting("all_workspaces", SettingType.BOOL, True, "Sélecteur : tous les espaces de travail"),
    ),
)
