from saturn.module import Category, ModuleInfo, Requirement
from saturn.settings import Setting, SettingType

MANIFEST = ModuleInfo(
    id="calendar",
    name="Calendrier",
    description="Vos prochains évènements, en lecture seule. Agendas de GNOME (comptes en ligne compris) "
    "ou fichiers .ics.",
    category=Category.TOOLS,
    entrypoint=".module:CalendarModule",
    default_enabled=True,
    icon="calendar",
    requirements=(Requirement.python("dateutil", "python3-dateutil"),),
    settings=(
        Setting("days", SettingType.INT, 7, "Jours à venir", "Aujourd'hui compris.", minimum=1, maximum=60),
        Setting(
            "files",
            SettingType.STRING_LIST,
            [],
            "Fichiers et dossiers .ics",
            "En plus des agendas trouvés tout seuls. Un dossier synchronisé en CalDAV (vdirsyncer) convient.",
        ),
    ),
)
