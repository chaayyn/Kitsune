from saturn.module import Category, ModuleInfo
from saturn.settings import Setting, SettingType

MANIFEST = ModuleInfo(
    id="agents",
    name="Agents IA",
    description="Sessions, jetons et limites de Claude Code, Codex et Gemini CLI, lus dans leurs fichiers "
    "locaux. Aucun réseau, aucune conversation lue.",
    category=Category.TOOLS,
    entrypoint=".module:AgentsModule",
    default_enabled=True,
    icon="agents",
    settings=(
        Setting("notify", SettingType.BOOL, True, "Prévenir à la fin d'une longue tâche"),
        Setting("long_task", SettingType.INT, 2, "Longue à partir de", "En minutes.", minimum=1, maximum=120),
        Setting("names", SettingType.BOOL, True, "Montrer le nom des sessions", "Sinon, seulement leur dossier."),
    ),
)
