from saturn.module import Category, ModuleInfo

MANIFEST = ModuleInfo(
    id="brightness",
    name="Luminosité",
    description="Luminosité de l'écran intégré et éclairage du clavier, par systemd-logind.",
    category=Category.ENERGY,
    entrypoint=".module:BrightnessModule",
    default_enabled=True,
    icon="sun",
)
