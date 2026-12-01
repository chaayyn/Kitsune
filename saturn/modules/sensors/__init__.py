from saturn.module import Category, ModuleInfo

MANIFEST = ModuleInfo(
    id="sensors",
    name="Températures",
    description="Températures et ventilateurs annoncés par la machine. Ne mesure que lorsqu'on regarde.",
    category=Category.SYSTEM,
    entrypoint=".module:SensorsModule",
    default_enabled=True,
    icon="thermometer",
)
