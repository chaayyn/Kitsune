from saturn.module import Category, ModuleInfo
from saturn.settings import Setting, SettingType

MANIFEST = ModuleInfo(
    id="displays",
    name="Écrans",
    description="Luminosité de chaque écran branché : par DDC/CI avec ddcutil quand l'écran l'accepte, sinon par "
    "atténuation logicielle. Noms personnalisés.",
    category=Category.ENERGY,
    entrypoint=".module:DisplaysModule",
    default_enabled=True,
    icon="display",
    settings=(
        Setting("names", SettingType.STRING_LIST, [], "Noms des écrans",
                "Une entrée par écran, sous la forme identifiant=nom. Se règle plus simplement dans cette page."),
        Setting("ddc", SettingType.BOOL, True, "Utiliser DDC/CI",
                "Règle le rétroéclairage de l'écran lui-même avec ddcutil, s'il est installé et autorisé."),
    ),
)
