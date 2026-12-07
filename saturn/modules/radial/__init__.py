from saturn.module import Category, ModuleInfo

MANIFEST = ModuleInfo(
    id="radial",
    name="Menu radial",
    description="Une roue autour du pointeur : applis, fichiers, liens, raccourcis clavier et outils, au choix. "
    "Un profil par appli si vous voulez. GNOME seulement (Super+Maj+A).",
    category=Category.TOOLS,
    entrypoint=".module:RadialModule",
    default_enabled=True,
    icon="radial",
)
