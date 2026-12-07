from saturn.module import Category, ModuleInfo
from saturn.settings import Setting, SettingType

MANIFEST = ModuleInfo(
    id="media_tools",
    name="Outils médias",
    description="Couper ou compresser une vidéo, en faire un GIF, convertir des images par lot, ajouter un filigrane. "
    "Tout se fait sur cet ordinateur.",
    category=Category.CAPTURE,
    entrypoint=".module:MediaToolsModule",
    default_enabled=True,
    icon="sliders",
    settings=(
        Setting("watermark", SettingType.STRING, "", "Texte du filigrane", "Par exemple votre nom ou votre site."),
    ),
)
