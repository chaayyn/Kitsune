from saturn.module import Category, ModuleInfo
from saturn.settings import Setting, SettingType

MANIFEST = ModuleInfo(
    id="timer",
    name="Minuteur",
    description="Minuteur et chronomètre, avec une notification à la fin.",
    category=Category.TOOLS,
    entrypoint=".module:TimerModule",
    default_enabled=True,
    icon="timer",
    settings=(
        Setting("sound", SettingType.BOOL, True, "Son à la fin", "Demandé au bureau avec la notification."),
        Setting(
            "presets",
            SettingType.STRING_LIST,
            ["1", "5", "10", "25", "45", "60"],
            "Durées proposées",
            "En minutes.",
        ),
    ),
)
