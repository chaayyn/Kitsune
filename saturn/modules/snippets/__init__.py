from saturn.module import Category, ModuleInfo

MANIFEST = ModuleInfo(
    id="snippets",
    name="Extraits de texte",
    description="Vos textes fréquents, à insérer depuis la barre de commande ou le menu. "
    "{date}, {heure} et {jour} sont remplacés.",
    category=Category.CLIPBOARD,
    entrypoint=".module:SnippetsModule",
    default_enabled=True,
    icon="text-quote",
)
