from saturn.module import Category, ModuleInfo
from saturn.settings import Setting, SettingType

MANIFEST = ModuleInfo(
    id="alerts",
    name="Alertes",
    description="Une notification quand le processeur, la température, la mémoire, le disque ou la batterie "
    "dépasse un seuil.",
    category=Category.SYSTEM,
    entrypoint=".module:AlertsModule",
    default_enabled=False,
    icon="bell-ring",
    settings=(
        Setting("cpu", SettingType.BOOL, True, "Processeur"),
        Setting("cpu_limit", SettingType.INT, 90, "Seuil du processeur", "En pourcentage, pendant une minute.", minimum=20, maximum=100),
        Setting("temperature", SettingType.BOOL, True, "Température"),
        Setting("temperature_limit", SettingType.INT, 90, "Seuil de température", "En degrés.", minimum=40, maximum=110),
        Setting("memory", SettingType.BOOL, True, "Mémoire"),
        Setting("memory_limit", SettingType.INT, 90, "Seuil de la mémoire", "En pourcentage.", minimum=20, maximum=100),
        Setting("disk", SettingType.BOOL, True, "Disque"),
        Setting("disk_limit", SettingType.INT, 10, "Espace libre minimal", "En pourcentage du disque.", minimum=1, maximum=50),
        Setting("battery", SettingType.BOOL, True, "Batterie"),
        Setting("battery_limit", SettingType.INT, 15, "Batterie faible", "En pourcentage.", minimum=3, maximum=60),
        Setting("battery_full", SettingType.BOOL, False, "Batterie chargée", "Pour débrancher à temps."),
        Setting("battery_full_limit", SettingType.INT, 80, "Chargée à partir de", "En pourcentage.", minimum=50, maximum=100),
    ),
)
