from saturn.module import Category, ModuleInfo, Requirement
from saturn.settings import Setting, SettingType

MANIFEST = ModuleInfo(
    id="ports",
    name="Ports en écoute",
    description="Les programmes qui attendent des connexions, et ceux qui sont visibles depuis le réseau.",
    category=Category.SYSTEM,
    entrypoint=".module:PortsModule",
    default_enabled=True,
    icon="plug",
    requirements=(Requirement.binary("ss", "iproute2"),),
    settings=(Setting("udp", SettingType.BOOL, False, "Montrer aussi UDP"),),
)
