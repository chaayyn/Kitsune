from saturn.module import Category, ModuleInfo

MANIFEST = ModuleInfo(
    id="cleaner",
    name="Nettoyeur",
    description="Place prise par les caches, et de quoi la libérer. Rien n'est effacé sans confirmation ; vos "
    "documents ne sont jamais touchés.",
    category=Category.SYSTEM,
    entrypoint=".module:CleanerModule",
    default_enabled=True,
    icon="brush-cleaning",
)
