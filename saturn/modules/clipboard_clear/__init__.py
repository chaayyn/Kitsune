from saturn.module import Category, ModuleInfo, Requirement
from saturn.settings import Setting, SettingType

_WL = {"sessions": ("wayland",), "families": ("kde", "wlroots", "other")}

MANIFEST = ModuleInfo(
    id="clipboard_clear",
    name="Vidage automatique",
    description="Vide le presse-papiers après un délai, au verrouillage et à la mise en veille. "
    "L'historique est conservé.",
    category=Category.CLIPBOARD,
    entrypoint=".module:ClipboardClearModule",
    default_enabled=False,
    icon="timer-off",
    requirements=(
        Requirement.binary("wl-paste", "wl-clipboard", **_WL),
        Requirement.binary("wl-copy", "wl-clipboard", **_WL),
    ),
    settings=(
        Setting(
            "delay",
            SettingType.INT,
            60,
            "Vider après (secondes)",
            "Compté depuis la dernière copie. 0 = jamais.",
            minimum=0,
            maximum=86400,
        ),
        Setting("on_lock", SettingType.BOOL, True, "Vider au verrouillage"),
        Setting("on_sleep", SettingType.BOOL, True, "Vider à la mise en veille"),
    ),
)
