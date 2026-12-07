from saturn.module import Category, ModuleInfo
from saturn.settings import Setting, SettingType

MANIFEST = ModuleInfo(
    id="quit_apps",
    name="Quitter des applis",
    description="Les applis ouvertes, à fermer une par une, toutes, ou toutes sauf celle au premier plan. "
    "Une demande normale de fermeture, jamais un arrêt forcé. Sous GNOME.",
    category=Category.WINDOWS,
    entrypoint=".module:QuitAppsModule",
    default_enabled=True,
    icon="power",
    settings=(
        Setting("keep", SettingType.STRING_LIST, [], "Applis jamais fermées en lot",
                "Identifiants d'applis (par exemple org.gnome.Terminal) ignorées par « Tout quitter »."),
    ),
)
