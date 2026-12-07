from saturn.module import Category, ModuleInfo
from saturn.settings import Setting, SettingType

MANIFEST = ModuleInfo(
    id="capture",
    name="Capture d'écran",
    description="Zone, fenêtre ou écran : copiés, enregistrés, ou lus comme du texte sans passer par Internet.",
    category=Category.CAPTURE,
    entrypoint=".module:CaptureModule",
    default_enabled=True,
    icon="crop",
    settings=(
        Setting("copy", SettingType.BOOL, True, "Copier l'image"),
        Setting("save", SettingType.BOOL, True, "Enregistrer l'image"),
        Setting("editor", SettingType.BOOL, False, "Ouvrir l'éditeur après une capture",
                "Pour annoter, recadrer, flouter ou épingler l'image avant de la partager."),
        Setting("folder", SettingType.STRING, "", "Dossier", "Vide : « Captures d'écran », dans vos images."),
        Setting("languages", SettingType.STRING, "fra+eng", "Langues du texte", "Codes Tesseract séparés par un +."),
        Setting("keep_lines", SettingType.BOOL, True, "Garder les retours à la ligne", "Dans le texte lu à l'écran."),
    ),
)
