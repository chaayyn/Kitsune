from saturn.module import Category, ModuleInfo
from saturn.settings import Setting, SettingType

MANIFEST = ModuleInfo(
    id="camera",
    name="Miroir",
    description="Un coup d'œil à la caméra avant un appel. Elle n'est allumée que tant que le miroir est "
    "affiché ; rien n'est enregistré.",
    category=Category.CAPTURE,
    entrypoint=".module:CameraModule",
    default_enabled=True,
    icon="camera",
    settings=(
        Setting("mirror", SettingType.BOOL, True, "Inverser comme un miroir"),
        Setting("device", SettingType.STRING, "", "Caméra préférée", hidden=True),
    ),
)
