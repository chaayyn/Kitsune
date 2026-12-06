from saturn.module import Category, ModuleInfo, Requirement
from saturn.settings import Setting, SettingType

MANIFEST = ModuleInfo(
    id="paste_plain",
    name="Coller en texte brut",
    description="Colle sans mise en forme, puis remet le contenu d'origine dans le presse-papiers.",
    category=Category.CLIPBOARD,
    entrypoint=".module:PastePlainModule",
    default_enabled=True,
    icon="paste-text",
    requirements=(
        Requirement.binary("xdotool", "xdotool", sessions=("x11",)),
        Requirement.binary("wl-copy", "wl-clipboard", sessions=("wayland",), families=("kde", "wlroots", "other")),
        Requirement.binary("wl-paste", "wl-clipboard", sessions=("wayland",), families=("kde", "wlroots", "other")),
    ),
    settings=(
        Setting(
            "restore_delay",
            SettingType.INT,
            500,
            "Délai avant de remettre l'original",
            "En millisecondes. À augmenter si une appli lente colle quand même la mise en forme.",
            minimum=100,
            maximum=3000,
        ),
        Setting(
            "terminals",
            SettingType.STRING_LIST,
            [
                "terminal", "ptyxis", "konsole", "kitty", "alacritty", "foot", "wezterm",
                "ghostty", "tilix", "terminator", "xterm", "console",
            ],
            "Terminaux",
            "Dans ces applis, Saturn envoie Ctrl+Maj+V au lieu de Ctrl+V (GNOME et X11).",
        ),
        Setting("image_folder", SettingType.STRING, "", "Dossier des images collées",
                "Pour « Enregistrer l'image copiée ». Vide : « Images collées », dans vos images."),
    ),
)
