from saturn.module import Category, ModuleInfo
from saturn.settings import Setting, SettingType

MANIFEST = ModuleInfo(
    id="media",
    name="Média",
    description="Ce qui joue en ce moment : titre, pochette et commandes, pour tous les lecteurs MPRIS.",
    category=Category.SOUND,
    entrypoint=".module:MediaModule",
    default_enabled=True,
    icon="music",
    settings=(
        Setting(
            "remote_art",
            SettingType.BOOL,
            False,
            "Télécharger les pochettes en ligne",
            "Certains lecteurs (Spotify…) ne donnent qu'une adresse web. Désactivé, seules les pochettes locales s'affichent.",
        ),
    ),
)
