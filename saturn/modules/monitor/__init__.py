from saturn.module import Category, ModuleInfo

MANIFEST = ModuleInfo(
    id="monitor",
    name="Moniteur",
    description="Processeur, mémoire, batterie, réseau, disque, GPU et énergie. Ne mesure que lorsqu'on regarde.",
    category=Category.ESSENTIAL,
    entrypoint=".module:MonitorModule",
    default_enabled=True,
    icon="gauge",
)
