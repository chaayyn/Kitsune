from saturn.module import Category, ModuleInfo
from saturn.settings import Setting, SettingType

MANIFEST = ModuleInfo(
    id="menubar",
    name="Barre des menus",
    description="Des valeurs à côté de l'icône de Saturn, dans la barre du haut de GNOME.",
    category=Category.ESSENTIAL,
    entrypoint=".module:MenubarModule",
    default_enabled=True,
    icon="menubar",
    settings=(
        Setting("cpu", SettingType.BOOL, True, "Processeur"),
        Setting("memory", SettingType.BOOL, True, "Mémoire"),
        Setting("network", SettingType.BOOL, False, "Réseau", "Débits descendant et montant."),
        Setting("battery", SettingType.BOOL, False, "Batterie"),
        Setting("timer", SettingType.BOOL, True, "Minuteur", "Le temps restant, pendant qu'il tourne."),
        Setting("agents", SettingType.BOOL, True, "Agents IA", "Le nombre de sessions au travail."),
        Setting("interval", SettingType.INT, 3, "Actualisation", "En secondes.", minimum=1, maximum=60),
    ),
)
