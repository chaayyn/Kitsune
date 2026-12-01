from saturn.module import Category, ModuleInfo

MANIFEST = ModuleInfo(
    id="apps",
    name="Applications",
    description="Mises à jour disponibles et désinstallation (apt, Flatpak, Snap). Chaque opération montre sa "
    "commande, demande une confirmation, puis s'ouvre dans un terminal.",
    category=Category.SYSTEM,
    entrypoint=".module:AppsModule",
    default_enabled=True,
    icon="package",
)
