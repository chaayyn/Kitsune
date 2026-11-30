from saturn.module import Category, ModuleInfo

MANIFEST = ModuleInfo(
    id="quick_actions",
    name="Raccourcis rapides",
    description="Thème, Ne pas déranger, éclairage nocturne, micro, verrouillage, corbeille et disques.",
    category=Category.SYSTEM,
    entrypoint=".module:QuickActionsModule",
    default_enabled=True,
)
