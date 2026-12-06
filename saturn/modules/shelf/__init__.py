from saturn.module import Category, ModuleInfo
from saturn.settings import Setting, SettingType

MANIFEST = ModuleInfo(
    id="shelf",
    name="Étagère",
    description="Déposez-y des fichiers, du texte ou des liens pendant un glisser-déposer, pour les reprendre plus "
    "tard : les faire glisser ailleurs, les copier, les ouvrir.",
    category=Category.TOOLS,
    entrypoint=".module:ShelfModule",
    default_enabled=True,
    icon="shelf",
    settings=(
        Setting("show_on_drag", SettingType.BOOL, True, "Apparaître pendant un glisser-déposer",
                "Sous GNOME : l'étagère s'ouvre au bord de l'écran dès qu'on fait glisser quelque chose."),
        Setting("max_items", SettingType.INT, 30, "Éléments gardés", "Les plus anciens partent au-delà.",
                minimum=5, maximum=200),
    ),
)
