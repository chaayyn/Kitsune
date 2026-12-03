# Saturn

Boîte à outils modulaire et *local-first* pour les bureaux Linux (GNOME, KDE, Hyprland, Sway…, sous Wayland comme sous X11). Chaque fonction est un module que l'on active ou désactive ; un module désactivé n'est même pas chargé.

> État : V1 « Presse-papiers & outils », nouvelle interface (Réglages, menu à onglets, îlot) et quatorze modules.

## Architecture

```
saturnd (Python, asyncio sur la boucle GLib)
├── ModuleManager   active/désactive les modules, applique les réglages
├── Registry        lit le MANIFEST de chaque module sans importer son code
├── Config          ~/.config/saturn/config.json (écriture atomique)
├── desktop.detect  bureau (gnome / kde / wlroots / other) + session (wayland / x11)
└── DBusService     org.saturn.Daemon sur le bus de session

saturn (interface PySide6 + QML, aucune logique métier)
├── DaemonClient    appels et signaux D-Bus via Gio
├── Backend         pont exposé au QML (« Saturn ») + modèles Qt
├── Theme           couleurs, polices, durées (« Theme »)
└── qml/            icône, panneau flottant, fenêtre de réglages

gnome-extension/saturn@chaayyn.github.com (GNOME Shell 50+, GJS)
├── extension.js    raccourcis, nom org.saturn.Shell
├── core.js         état des modules, évènements, actions : le reste ne fait que lire
├── menu.js         menu de la barre du haut : onglets, une section à la fois
├── sections.js     sections du menu
├── island.js       îlot : pages, boutons autour, panneau rapide, outils
├── cards.js, ui.js curseurs, média, moniteur ; briques visuelles
├── cleaning.js, paste.js, clear.js, clipboard.js   ce que seul le Shell peut faire
└── daemon.js       client D-Bus de saturnd, ouverture des fenêtres Qt
```

Données : `~/.config/saturn/` pour les réglages, `~/.local/share/saturn/modules/<id>.db` pour les bases SQLite des modules (créées seulement à la première utilisation).

## Installer

```bash
./scripts/install.sh      # désinstaller : ./scripts/uninstall.sh
```

Sans `sudo`, pour l'utilisateur courant : lanceurs `saturnd` et `saturn` dans `~/.local/bin` (ils pointent vers ce dépôt), activation D-Bus de `org.saturn.Daemon` (le démon démarre à la première demande), police Space Grotesk, extension GNOME Shell, et Saturn dans la liste des applications (il ouvre les Réglages). Hors GNOME, Saturn démarre avec la session (`saturn --background`, entrée XDG `autostart` ; `./scripts/install.sh --no-autostart` pour s'en passer). Sway et Hyprland ne lisent pas ces entrées : ajoutez `exec saturn --background` à leur configuration. Sous GNOME Wayland, l'extension n'est chargée qu'après une déconnexion / reconnexion. Après une mise à jour aussi : tant que GNOME garde l'ancienne, Saturn le signale (notification, Réglages, menu) et ne lui propose que les pages qu'elle connaît.

## Lancer

Dépendances système (Debian / Kali) : `python3-gi` (PyGObject) et `dbus`.

```bash
python3 -m saturn --verbose        # ou `saturnd` après `pip install -e .`
```

`--replace` remplace une instance déjà lancée ; sinon une deuxième instance refuse de démarrer.

## Interface

Dépendances : `python3-pyside6.qtquick` et les modules QML Qt 6.

```bash
sudo apt install python3-pyside6.qtquick qml6-module-qtquick qml6-module-qtquick-controls \
  qml6-module-qtquick-layouts qml6-module-qtquick-window qml6-module-qtquick-templates \
  qml6-module-qtqml-workerscript fonts-jetbrains-mono
sudo apt install libxcb-cursor0   # sessions X11 seulement : requis par Qt 6.5+ pour xcb
python3 -m saturn.ui               # ou `saturn` après `pip install -e .`
```

- **Icône** dans la zone de notification (StatusNotifierItem), pour KDE, Hyprland, Sway… Sous GNOME, l'extension de Saturn la remplace : l'icône Qt se masque toute seule tant que l'extension tourne (nom D-Bus `org.saturn.Shell`).
- **Menu** (clic sur l'icône) : onglets d'icônes par catégorie, une section, Réglages et Quitter (qui arrête `saturnd`). Un onglet n'existe que si une de ses fonctions tourne. Sous Wayland, c'est le compositeur qui place la fenêtre.
- **Îlot** : curseurs de volume et de luminosité, carte média, tuiles, boutons ronds autour, pages Système, Outils, Presse-papiers, Média et panneau rapide (avec recherche). Sous GNOME, il est dans l'extension : languette en haut au centre (au survol ou au clic) ou `Super+Maj+I`. Ailleurs : `saturn --island`, collé en haut avec LayerShellQt s'il est installé (module QML `org.kde.layershell`), placé par Saturn sous X11, par le compositeur sinon.
- **Réglages** : barre latérale avec recherche (réglages compris, sans tenir compte des accents) et groupes repliables, une page par fonction, éditeur visuel de l'îlot (ajout par +, glisser-déposer, poignée de taille).
- **Icônes** : [Lucide](https://lucide.dev) (licence ISC), seulement celles utilisées, dans `assets/icons/ui` (licence et correspondance à côté). Le logo reste celui de Saturn.
- **Démon arrêté** : l'interface l'indique et propose de lancer `saturnd` (journal dans `~/.local/state/saturn/saturnd.log`).
- **Une seule instance** : relancer `saturn` ouvre le panneau de l'instance existante (`--panel`, `--settings [module]`, `--clipboard`, `--scratchpad`, `--clean`). `--pick`, `--paste-plain` et `--action ID` ne font qu'une demande au démon, sans ouvrir l'interface.
- **Polices** : Space Grotesk (titres, livrée dans `assets/fonts/` sous licence OFL) et JetBrains Mono (valeurs, paquet `fonts-jetbrains-mono`). Sans elles, repli sur Adwaita Sans / Fira Code ; `SATURN_DISPLAY_FONT` et `SATURN_MONO_FONT` imposent une autre famille installée.
- **Animations** : expo-out, 200 à 450 ms, coupées si GNOME a désactivé les animations ou si `SATURN_REDUCED_MOTION=1`.

## Extension GNOME Shell

Le menu et l'îlot de Saturn dans le Shell. À l'activation, l'extension démarre `saturnd` par activation D-Bus s'il ne tourne pas ; sinon le menu propose de le lancer.

Elle ne fait que relayer l'API D-Bus du démon : aucune logique métier côté Shell. Pour la tester sans toucher à sa session, on peut lancer un GNOME Shell isolé : `dbus-run-session gnome-shell --headless --wayland --virtual-monitor 1280x800`, avec `XDG_DATA_HOME` / `XDG_CONFIG_HOME` temporaires.

L'interface parle au démon avec Gio plutôt que QtDBus : PySide6 convertit mal les `a{sv}` de l'API, et la boucle Qt sous Linux est une boucle GLib, donc les rappels Gio y sont traités directement.

## Modules

### Îlot, Média, Volume, Luminosité, Moniteur

- **Îlot** (`island`) : catalogue et disposition. Un élément dont le module ne tourne pas n'apparaît nulle part, et retrouve sa place quand il revient. Actions `layout`, `place`, `remove`, `reset`.
- **Média** (`media`) : lecteurs MPRIS ; celui qui joue passe devant. Pochettes locales, copiées dans le cache (un navigateur réécrit ou efface la sienne) ; celles en ligne (Spotify…) seulement si on l'autorise, et la carte le propose. Sans pochette, l'icône de l'application. Actions `status`, `play_pause`, `next`, `previous`.
- **Minuteur** (`timer`) : minuteur et chronomètre (tours), dans le menu et l'îlot, notification à la fin. L'état survit à un redémarrage du démon et suit l'horloge, veille comprise. Actions `status`, `start`, `pause`, `resume`, `add`, `stop`, `sw_toggle`, `sw_lap`, `sw_reset`.
- **Calendrier** (`calendar`) : évènements en cours et à venir, en lecture seule. Agendas d'evolution-data-server (comptes en ligne de GNOME compris), sinon fichiers .ics (KOrganizer, Orage, vdirsyncer, ou ceux que vous indiquez). Répétitions, exceptions et fuseaux pris en compte (`python3-dateutil`). Actions `upcoming`, `refresh`.
- **Agents IA** (`agents`) : sessions en cours, jetons (5 heures, jour, 7 jours) et limites de Claude Code, Codex et Gemini CLI, avec une notification à la fin d'une longue tâche. Seuls des fichiers locaux sont lus : compteurs, dates, états et dossiers, jamais les identifiants ni le texte des échanges. Les limites n'existent que pour Codex, seul à les écrire sur le disque. Dans l'îlot, un tableau de bord par période (aujourd'hui, 7 jours, 30 jours) : une carte par outil avec l'icône de l'appli installée, la valeur API estimée des jetons (table de prix publics datée dans `agents/pricing.py`, pas une facture ; les modèles absents de la table ne sont pas chiffrés), l'activité de chaque outil et un histogramme. Action `status`.
- **Miroir** (`camera`) : aperçu de la caméra dans l'îlot. La capture (GStreamer : `gir1.2-gstreamer-1.0`, `gstreamer1.0-plugins-good`) tourne dans un processus à part, tué dès que la page se ferme, que plus personne ne la réclame pendant 4 secondes ou que le démon s'arrête. Une seule image existe, en mémoire, lisible par vous seul. Actions `status`, `start`, `stop`.
- **Barre des menus** (`menubar`) : processeur, mémoire, réseau, batterie, minuteur et agents au travail à côté de l'icône, dans la barre du haut de GNOME. Rien n'est mesuré si aucune valeur n'est choisie. Action `layout`.
- **Barre de commande** (`command_bar`, `Super+Maj+K` ou `saturn --command`) : applications, fenêtres (GNOME), fichiers par leur nom, historique du presse-papiers, extraits, fonctions de Saturn, calculs (`20% de 150`, `sqrt(2)`), conversions (`10 km en miles`, `255 en hex`) et `minuteur 10 thé`. `Ctrl+Entrée` ouvre le dossier, ou copie un extrait. L'index des fichiers n'est gardé en mémoire que pendant l'usage. Actions `search`, `prepare`, `run`, `used`, `forget`.
- **Extraits de texte** (`snippets`) : textes avec abréviation, `{date}`, `{heure}`, `{jour}`. Insérés dans l'appli active par « Coller en texte brut », qui remet ensuite le presse-papiers. Actions `list`, `save`, `delete`, `copy`, `insert`.
- **Capture d'écran** (`capture`) : zone (`Super+Maj+S`), fenêtre ou écran, copiée et enregistrée ; `Super+Maj+T` lit le texte d'une zone et le copie. Par l'extension sous GNOME, par le portail ailleurs. La lecture se fait sur l'ordinateur avec Tesseract (`tesseract-ocr`, `tesseract-ocr-fra`), facultatif. Actions `area`, `window`, `screen`, `text`, `status`.
- **Applications** (`apps`) : mises à jour déjà connues (apt, Flatpak, sans réseau) et désinstallation (apt, Flatpak, Snap), avec la liste de ce qui partirait. Un paquet nécessaire au système est refusé. Actions `updates`, `list`, `preview`, `uninstall`, `update`, `refresh`.
- **Nettoyeur** (`cleaner`) : caches connus (navigateurs fermés, vignettes, pip…) et nettoyages système. Actions `scan`, `clean`, `system`.
- **Ports en écoute** (`ports`) : programmes, adresses, et ceux que le réseau peut joindre ; `stop_process` ferme un programme à vous. Actions `status`, `stop_process`.

  Pour ces trois fonctions, rien ne se fait sans confirmation (`confirm` dans l'appel), et tout ce qui demande `sudo` s'ouvre dans un terminal où la commande se voit : Saturn n'élève jamais ses droits.
- **Fenêtres** (`windows`, GNOME) : sélecteur avec aperçus vivants et filtre (`Super+Maj+W`), disposition par `Ctrl+Super` + flèches, `U I J K` (quarts), `E R T` (tiers), `Retour` (remettre en place), `N` (écran suivant), dans le menu et l'îlot. Aimantation aux bords en option, désactivée au départ. Les raccourcis se changent dans le schéma GSettings de l'extension.
- **Réseau** (`network`) : débits en direct, nom du réseau (NetworkManager s'il est là), adresses IPv4 et IPv6, passerelle, à copier d'un clic. Aucune requête n'est envoyée. Actions `status`, `copy`.
- **Températures** (`sensors`) : températures et ventilateurs de `/sys/class/hwmon` (sinon `/sys/class/thermal`), une ligne par puce. Action `status`.
- **Alertes** (`alerts`, désactivé au départ) : processeur, température, mémoire, disque, batterie faible ou chargée. Un seuil doit être tenu (une minute pour le processeur) et une alerte ne revient qu'après un retour à la normale, ou au bout d'une heure. Actions `status`, `test`.
- **Son** (`audio`) : volume, mélangeur par application (amplification réglable jusqu'à 200 %), sortie par application, sortie et micro par défaut, micro préféré repris dès qu'il est branché, `Super+Maj+O` pour la sortie suivante. PipeWire (`pw-dump`, `wpctl`, `pw-metadata`) ou PulseAudio (`pactl`). Actions `status`, `set`, `select`, `route`, `next_output`, `prefer_mic`.
- **Luminosité** (`brightness`) : écran intégré et clavier, par systemd-logind ; l'écran ne descend jamais jusqu'au noir. Actions `status`, `set`.
- **Moniteur** (`monitor`) : processeur, GPU (`gpu_busy_percent`, AMD), mémoire, batterie, réseau, disque, énergie. Aucune tâche de fond : il ne mesure que lorsqu'on regarde. Action `sample`.

### Clean URL

Retire les paramètres de pistage des liens (`utm_*`, `fbclid`, `gclid`, `si`…), avec des listes de paramètres à retirer en plus ou à toujours garder. Action `clean`.

### Presse-papiers

Historique local du presse-papiers : texte, images et fichiers copiés, avec recherche, favoris, aperçu et recopie. Désactivé par défaut.

- **Fenêtre d'historique** : `Super+Maj+V` sous GNOME (raccourci de l'extension), sinon `saturn --clipboard` à lier à un raccourci de son bureau, ou le menu de l'icône. Saisir pour chercher, `↑↓` pour naviguer, `Entrée` pour recopier, `Ctrl+P` pour épingler, `Ctrl+Suppr` pour supprimer.
- **Secrets ignorés** : contenus marqués par un gestionnaire de mots de passe (KeePassXC…), clés privées, jetons GitHub / GitLab / Slack, clés AWS, Google, Stripe, clés d'API `sk-…`, JWT.
- **Réglages** : nombre d'éléments et durée de conservation (les favoris ne sont jamais supprimés), images et fichiers on/off, nettoyage automatique des liens copiés (via Clean URL).
- **Selon le bureau** : sous GNOME Wayland, seule l'extension peut lire le presse-papiers, elle relaie donc les copies au démon. Sous KDE, Hyprland, Sway… c'est `wl-paste` / `wl-copy` (paquet `wl-clipboard`). Sous X11, c'est Gtk 3.
- **Stockage** : `~/.local/share/saturn/modules/clipboard.db` et les images dans `~/.local/share/saturn/modules/clipboard/images/`, lisibles par vous seul.

Actions : `push`, `list`, `get`, `copy`, `pin`, `delete`, `clear`. Évènements : `history-changed`, `ignored`, `link-cleaned`, `write` (écriture demandée à l'extension GNOME).

### Vidage automatique

Vide le presse-papiers du système après un délai (60 s, réglable, 0 = jamais), au verrouillage et à la mise en veille. L'historique n'est jamais touché, et le contenu des copies n'est pas lu. Désactivé par défaut ; fonctionne avec ou sans l'historique.

- **GNOME Wayland** : l'extension vide à la demande du démon. GNOME la désactive en verrouillant, elle vide donc juste avant ; un vidage demandé pendant le verrouillage est fait à son retour.
- **Ailleurs** : `wl-paste --watch` / `wl-copy --clear` sous Wayland, Gtk 3 sous X11.
- **Verrouillage et veille** : systemd-logind (`LockedHint`, `Lock`, `PrepareForSleep`) et `org.freedesktop.ScreenSaver` ; la veille est retenue au plus 1,5 s, le temps de vider.

Actions : `clear`, `status`, `touched` et `cleared` (extension). Évènements : `clear`, `cleared`.

### Coller en texte brut

Colle le presse-papiers sans mise en forme, puis remet le contenu d'origine (tous ses formats). Actif par défaut.

- **Lancer** : `Super+Alt+V` sous GNOME, sinon `saturn --paste-plain` à lier à un raccourci de son bureau.
- **Selon le bureau** : sous GNOME Wayland, l'extension lit, colle et fait remettre l'original par un petit processus XWayland, car GJS ne sait offrir qu'un format à la fois (sans XWayland, le texte brut reste et c'est signalé). Sous X11, tout se fait avec Gtk 3 et `xdotool`. Sous Sway, Hyprland et autres wlroots, `wtype` tape le texte d'une ligne sans toucher au presse-papiers ; pour plusieurs lignes, la mise en forme d'origine ne peut pas être remise (limite de `wl-copy`) et c'est signalé. Sous KDE Wayland, `ydotool` s'il est installé, sinon le texte brut est prêt et il reste à faire Ctrl+V.
- L'historique n'enregistre pas l'échange. Si une autre copie arrive entre-temps, elle n'est pas écrasée.

Actions : `paste` (résultat par l'évènement `pasted`), `restore` et `finished` (extension).

### Bloc-notes

Notes rapides en onglets, enregistrées au fil de la frappe (dans `~/.local/share/saturn/modules/scratchpad.db`). Le titre d'un onglet est la première ligne de la note.

- **Ouvrir** : `Super+Maj+N` sous GNOME, le bouton « Notes » du menu, `saturn --scratchpad` ou le menu de l'icône.
- **Éditer, Aperçu, Les deux** : l'aperçu met en forme le Markdown. `Ctrl+N` nouvelle note, `Ctrl+E` bascule l'aperçu, `Ctrl+Tab` note suivante. Supprimer un onglet demande une confirmation (deux clics sur ×).
- **Exporter** écrit la note en `.md` dans `~/Documents/Saturn` (réglable), sans jamais écraser un fichier existant.
- Plusieurs fenêtres ou clients restent synchronisés : chaque modification est diffusée (`notes-changed`).

Actions : `list`, `get`, `create`, `save`, `delete`, `move`, `export`. Réglages : dossier d'export, taille du texte.

### Raccourcis rapides

Des puces dans le menu GNOME et le panneau, ou `saturn --action ID` à lier à un raccourci. Seuls ceux qui sont possibles sur le bureau s'affichent.

| ID | GNOME | KDE | Ailleurs |
|---|---|---|---|
| `dark_theme` | GSettings, et le thème GTK 3 si sa variante est installée | `plasma-apply-colorscheme` | GSettings |
| `dnd` | GSettings | `Notifications.Inhibit` | `makoctl`, `dunstctl`, `swaync-client`, Xfce |
| `night_light` | GSettings | – | – |
| `mic_mute` | `wpctl` ou `pactl` | idem | idem |
| `lock` | `org.gnome.ScreenSaver` | `org.freedesktop.ScreenSaver` | systemd-logind |
| `trash` | corbeille FreeDesktop | idem | idem |
| `eject` | UDisks2 | idem | idem |

- **Corbeille** : définitif, donc refusé sans `confirm` (deux clics dans l'interface, pas disponible en ligne de commande). Les liens symboliques ne sont jamais suivis.
- **Disques** : seulement les disques amovibles, jamais un disque qui porte `/`, `/home`… Un volume occupé n'est pas forcé.

Actions : `list`, `run` (`id`, `value`, `confirm`). Évènement : `changed`.

### Rester éveillé

Empêche la mise en veille pour 15 min, 30 min, 1 h, 2 h, 5 h ou jusqu'à nouvel ordre. Actif par défaut, mais rien n'est bloqué tant qu'on ne lance pas le mode.

- **Où** : en tête du panneau Qt et du menu GNOME (grand bouton, durées, compte à rebours), et dans le menu de l'icône. Sous GNOME, l'icône de la barre passe au doré tant que le mode est actif.
- **Comment, selon le bureau** : gestionnaire de session GNOME, sinon portail XDG (KDE, Hyprland…), sinon `org.freedesktop.ScreenSaver` pour l'écran ; ce qui reste (et le capot) passe par systemd-logind. Les inhibitions sont liées à la connexion D-Bus de `saturnd` : s'il s'arrête, même brutalement, la veille redevient normale.
- **Réglages** : durée par défaut, garder l'écran allumé (sinon seule la veille est bloquée), ignorer la fermeture du capot, arrêt sous un seuil de batterie (UPower, 10 % par défaut), activation au démarrage de `saturnd`.
- La fin de session suit l'horloge murale : après une mise en veille forcée, l'heure de fin reste juste. Quand le démon arrête le mode (durée écoulée, batterie), l'interface et GNOME affichent une notification.

Actions : `start` (`minutes`, 0 = sans fin ; sinon la durée par défaut), `stop`, `toggle`, `status`. Évènement : `state-changed` (avec `reason` : `user`, `timer`, `battery`, `settings`, `error`).

### Mode nettoyage

Un voile noir plein écran qui bloque le clavier, le temps d'essuyer l'écran et les touches. Actif par défaut.

- **Lancer** : ligne « Mode nettoyage » du menu GNOME ou du panneau, menu de l'icône, ou `saturn --clean` (à lier à un raccourci de son bureau).
- **Sortir** : maintenir le bouton 1,5 s, ou attendre la fin du délai (60 s par défaut, de 10 à 600). Avec « Bloquer aussi la souris », seule la fin du délai fait sortir.
- **Ce qui est bloqué, selon le bureau** : sous GNOME, l'extension pose le voile avec une prise modale du Shell : touches, raccourcis du bureau et clics n'atteignent plus rien. Sous X11, l'interface Qt capture clavier et souris. Sous KDE, Hyprland ou Sway (Wayland), la fenêtre plein écran reçoit les touches, mais les raccourcis du compositeur restent actifs.
- **Sécurité** : le démon tient l'horloge ; si `saturnd` disparaît, le voile tombe aussitôt, et il tombe de toute façon 5 s après la fin annoncée. Pendant le nettoyage, l'écran ne s'éteint pas.

Actions : `start` (`seconds`, sinon la durée réglée), `stop`, `status`. Évènement : `state-changed` (`surface` : `shell` ou `ui`, selon qui affiche le voile).

### Pipette

Prélève la couleur d'un point de l'écran et la copie (HEX par défaut, ou RGB, HSL). Actif par défaut.

- **Lancer** : `Super+Maj+C` sous GNOME, tuile « Pipette » du menu ou du panneau, menu de l'icône, ou `saturn --pick`.
- **Nuancier** : les dernières couleurs (12 par défaut) en pastilles sous les tuiles ; un clic recopie la couleur. Sous GNOME, une bulle affiche la couleur et ce qui a été copié.
- **Selon le bureau** : portail XDG `Screenshot.PickColor` (GNOME, KDE), sinon `hyprpicker` (Hyprland), `grim` + `slurp` (Sway et autres wlroots) ou `xcolor` (X11). La copie passe par l'extension sous GNOME Wayland, par `wl-copy` sous les autres Wayland, par `xclip` ou `xsel` sous X11.
- **Réglages** : format copié (`hex`, `rgb`, `hsl` ou `none`), nombre de couleurs gardées.

Actions : `pick` (rend la main tout de suite ; le résultat arrive par l'évènement `picked`, `status` : `ok`, `cancelled` ou `error`), `list`, `copy` (`hex`, `format`), `delete`, `clear`. Évènements : `picked`, `history-changed`, `write`.

## API D-Bus

Nom `org.saturn.Daemon`, objet `/org/saturn/Daemon`, interface `org.saturn.Daemon1`.

| Méthode | Rôle |
|---|---|
| `ListModules() → aa{sv}` | tous les modules : `id`, `name`, `description`, `category`, `enabled`, `running`, `available`, `missing`, `error`, `actions` |
| `GetModule(s) → a{sv}` | un module |
| `SetModuleEnabled(s, b) → a{sv}` | activer / désactiver (persisté) |
| `GetSettingsSchema(s) → aa{sv}` | description typée des réglages |
| `GetSettings(s) → a{sv}` / `SetSetting(s, s, v)` / `ResetSetting(s, s)` | réglages |
| `CallAction(s, s, a{sv}) → a{sv}` | action propre à un module |
| `GetEnvironment() → a{sv}` | bureau et session détectés |
| `Quit()` | arrête le démon |

Propriété `Version`. Signaux : `ModuleStateChanged(s, a{sv})`, `SettingChanged(s, s, v)`, `ModuleEvent(s, s, a{sv})`. Les erreurs ont des noms `org.saturn.Error.*`.

```bash
D() { gdbus call --session -d org.saturn.Daemon -o /org/saturn/Daemon -m org.saturn.Daemon1.$1 "${@:2}"; }
D ListModules
D SetModuleEnabled clean_url false
D CallAction clean_url clean "{'url': <'https://youtu.be/abc?si=xyz'>}"
D SetSetting clean_url extra_params "<['ref_*']>"
```

## Écrire un module

Un module est un sous-paquet de `saturn/modules/` :

- `__init__.py` ne contient que le `MANIFEST` (`ModuleInfo` : id, nom, catégorie, réglages, dépendances système). Il est lu même quand le module est désactivé, donc pas d'import lourd ici.
- l'implémentation (par ex. `module.py`) hérite de `saturn.module.Module`. Elle est importée seulement à l'activation : `start()` / `stop()` pour les ressources, `on_setting_changed()`, et des méthodes marquées `@action()` appelables par D-Bus.

Le contexte `self.ctx` donne les réglages, l'environnement détecté (`ctx.env`), une base SQLite paresseuse (`ctx.database()`), `ctx.emit()` pour pousser des évènements, `ctx.set_notice()` pour afficher un avertissement sous le module, et `ctx.call_module()` pour appeler l'action d'un autre module. Une dépendance peut être limitée à un bureau : `Requirement.binary("wl-paste", sessions=("wayland",), families=("kde", "wlroots"))`. `saturn/modules/clean_url/` sert d'exemple.

## Tests

```bash
python3 -m pytest
```

Les tests D-Bus lancent un vrai `saturnd` sur un bus privé (`dbus-daemon` requis) et n'écrivent jamais dans votre `~/.config`. Ce bus sert aussi de bus système : « Rester éveillé », le mode nettoyage et la pipette y parlent à de faux GNOME, portails, logind et UPower (`tests/fake_desktop_services.py`), jamais aux vrais. Les tests de l'interface tournent hors écran (`QT_QPA_PLATFORM=offscreen`).

## Licence

GPL-3.0-or-later.
