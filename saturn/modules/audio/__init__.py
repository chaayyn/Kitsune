from saturn.module import Category, ModuleInfo
from saturn.settings import Setting, SettingType

MANIFEST = ModuleInfo(
    id="audio",
    name="Son",
    description="Volume, mélangeur par application, choix des sorties et du micro, par PipeWire ou PulseAudio.",
    category=Category.SOUND,
    entrypoint=".module:AudioModule",
    default_enabled=True,
    icon="volume",
    settings=(
        Setting(
            "boost",
            SettingType.INT,
            150,
            "Volume maximal par application",
            "En pourcentage. Au-delà de 100, le son est amplifié et peut saturer.",
            minimum=100,
            maximum=200,
        ),
        Setting("preferred_mic", SettingType.STRING, "", "Micro préféré", hidden=True),
        Setting("hidden_outputs", SettingType.STRING_LIST, [], "Sorties ignorées par le raccourci", hidden=True),
    ),
)
