from saturn.module import Category, ModuleInfo
from saturn.settings import Setting, SettingType

MANIFEST = ModuleInfo(
    id="network",
    name="Réseau",
    description="Trafic en direct, adresse locale et passerelle. Aucune requête n'est envoyée.",
    category=Category.SYSTEM,
    entrypoint=".module:NetworkModule",
    default_enabled=True,
    icon="network",
    settings=(
        Setting("virtual", SettingType.BOOL, False, "Interfaces virtuelles", "Ponts, conteneurs et machines virtuelles."),
    ),
)
