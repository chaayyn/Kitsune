from saturn.module import Category, ModuleInfo, Requirement
from saturn.settings import Setting, SettingType

MANIFEST = ModuleInfo(
    id="recorder",
    name="Enregistrement d'écran",
    description="Vidéo de l'écran ou d'une zone, avec le son du système et le micro sur des pistes séparées, "
    "puis coupe et GIF. Sous GNOME, par le service d'enregistrement du bureau.",
    category=Category.CAPTURE,
    entrypoint=".module:RecorderModule",
    default_enabled=True,
    icon="video",
    requirements=(Requirement.binary("pw-record", "pipewire-bin"),),
    settings=(
        Setting("system_audio", SettingType.BOOL, True, "Son du système", "Ce que vous entendez, sur sa propre piste."),
        Setting("microphone", SettingType.BOOL, False, "Micro", "Sur une autre piste, pour régler les deux séparément."),
        Setting("cursor", SettingType.BOOL, True, "Montrer le pointeur"),
        Setting("framerate", SettingType.INT, 30, "Images par seconde", minimum=10, maximum=60),
        Setting("gif", SettingType.BOOL, False, "Faire aussi un GIF", "Les 30 premières secondes, 10 images par seconde."),
        Setting("folder", SettingType.STRING, "", "Dossier", "Vide : « Enregistrements d'écran », dans vos vidéos."),
    ),
)
