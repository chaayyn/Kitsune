from saturn.module import Category, ModuleInfo
from saturn.settings import Setting, SettingType

_TRI = ("system", "on", "off")

MANIFEST = ModuleInfo(
    id="mouse",
    name="Souris",
    description="Sens du défilement, accélération et vitesse du pointeur, clic du milieu, défilement en maintenant "
    "un bouton. Chaque réglage reste celui du système tant qu'on ne le change pas, et revient à la désactivation.",
    category=Category.INPUT,
    entrypoint=".module:MouseModule",
    default_enabled=False,
    icon="mouse",
    settings=(
        Setting("scroll", SettingType.CHOICE, "system", "Sens du défilement de la souris",
                "Le pavé tactile garde le sien.",
                choices=("system", "natural", "classic"),
                choice_labels=("Système", "Naturel : le contenu suit la molette", "Classique")),
        Setting("accel", SettingType.CHOICE, "system", "Accélération du pointeur",
                "Sans accélération, le pointeur parcourt toujours la même distance pour un même geste.",
                choices=("system", "flat", "adaptive"),
                choice_labels=("Système", "Désactivée : mouvement linéaire", "Adaptative")),
        Setting("speed", SettingType.CHOICE, "system", "Vitesse du pointeur",
                choices=("system", "-60", "-30", "0", "30", "60"),
                choice_labels=("Système", "Très lente", "Lente", "Moyenne", "Rapide", "Très rapide")),
        Setting("middle_emulation", SettingType.CHOICE, "system", "Clic du milieu avec gauche + droit",
                "Appuyer sur les deux boutons ensemble fait un clic du milieu. Pour une souris sans molette cliquable.",
                choices=_TRI, choice_labels=("Système", "Activé", "Désactivé")),
        Setting("middle_paste", SettingType.CHOICE, "system", "Coller la sélection au clic du milieu",
                "Le texte sélectionné se colle là où l'on clique avec le bouton du milieu. GNOME seulement.",
                choices=_TRI, choice_labels=("Système", "Activé", "Désactivé")),
        Setting("scroll_button", SettingType.CHOICE, "system", "Défiler en maintenant un bouton",
                "En maintenant ce bouton, bouger la souris fait défiler ; un appui bref reste un clic. Donner une autre "
                "action aux boutons latéraux n'est pas possible proprement sous Wayland : GNOME transmet le clic à "
                "l'appli même si une extension l'intercepte (il faudrait un service système comme input-remapper).",
                choices=("system", "off", "8", "9", "2"),
                choice_labels=("Système", "Non", "Bouton latéral arrière", "Bouton latéral avant",
                               "Bouton du milieu")),
    ),
)
