from saturn.module import Category, ModuleInfo
from saturn.settings import Setting, SettingType


def _zone(key: str, label: str, *default: str) -> Setting:
    return Setting(key, SettingType.STRING_LIST, list(default), label, hidden=True)


MANIFEST = ModuleInfo(
    id="island",
    name="Îlot",
    description="Votre musique, vos commandes et vos outils du quotidien, réunis en haut de l'écran. "
    "Facultatif : sans lui, tout reste accessible par le menu.",
    category=Category.ESSENTIAL,
    entrypoint=".module:IslandModule",
    default_enabled=True,
    icon="island",
    settings=(
        _zone("left", "À gauche", "panel", "media", "notes"),
        _zone("right", "À droite", "system", "tools", "clipboard"),
        _zone("bottom", "En dessous", "settings", "awake"),
        _zone("tiles", "Tuiles", "volume", "awake", "pipette", "dark_theme"),
        Setting("scale", SettingType.INT, 100, "Taille", "En pourcentage. Aussi avec la poignée de l'aperçu.",
                minimum=80, maximum=140),
        Setting(
            "trigger",
            SettingType.CHOICE,
            "hover",
            "Ouverture",
            "Depuis la languette en haut de l'écran, ou seulement avec Super + Maj + I.",
            choices=("hover", "click", "shortcut"),
            choice_labels=("Au survol", "Au clic", "Raccourci seul"),
        ),
        Setting("sliders", SettingType.BOOL, True, "Curseurs de volume et de luminosité"),
        Setting("media", SettingType.BOOL, True, "Carte média"),
    ),
)
