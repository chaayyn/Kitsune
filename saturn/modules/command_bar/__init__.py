from saturn.module import Category, ModuleInfo
from saturn.settings import Setting, SettingType

MANIFEST = ModuleInfo(
    id="command_bar",
    name="Barre de commande",
    description="Applis, fenêtres, fichiers, historique, extraits, calculs et conversions, au clavier. "
    "Tout se cherche sur cet ordinateur.",
    category=Category.ESSENTIAL,
    entrypoint=".module:CommandBarModule",
    default_enabled=True,
    icon="command",
    settings=(
        Setting("files", SettingType.BOOL, True, "Chercher des fichiers", "Par leur nom, dans le dossier personnel."),
        Setting("folders", SettingType.STRING_LIST, [], "Dossiers où chercher", "Vide : le dossier personnel."),
        Setting("clipboard", SettingType.BOOL, True, "Chercher dans l'historique du presse-papiers"),
        Setting("learn", SettingType.BOOL, True, "Remonter ce que vous ouvrez souvent"),
    ),
)
