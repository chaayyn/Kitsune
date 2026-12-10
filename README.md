<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/icons/saturn-symbolic.svg">
    <img src="docs/images/saturn-logo-ink.svg" width="112" height="112" alt="Saturn logo">
  </picture>
</p>

<h1 align="center">Saturn</h1>

<p align="center">
  A modular, local-first toolbox for the Linux desktop.<br>
  Sound, system monitor, clipboard, command bar, window layouts, AI agent usage and more,<br>
  behind one icon in the top bar and an “island” that drops down from the top of the screen.
</p>

<p align="center">
  <a href="docs/USER_GUIDE.md"><b>User guide</b></a> ·
  <a href="#install">Install</a> ·
  <a href="#keyboard-shortcuts">Shortcuts</a> ·
  <a href="#desktop-support">Desktop support</a> ·
  <a href="docs/MODULES.md">Modules</a> ·
  <a href="docs/ARCHITECTURE.md">Architecture</a> ·
  <a href="docs/PACKAGING.md">Packaging</a>
</p>

<p align="center">
  <img src="docs/screenshots/island-home.png" width="420" alt="The island: volume and brightness, the playing track, and tiles">
  <img src="docs/screenshots/island-ai-agents.png" width="420" alt="AI agents dashboard in the island">
</p>
<p align="center">
  <img src="docs/screenshots/menu-sound.png" width="280" alt="Top bar menu, Sound tab">
  <img src="docs/screenshots/settings-features.png" width="560" alt="Settings window, Features page">
</p>

> **Interface language.** Saturn's interface is in French for now, so the screenshots show French labels. This documentation is in English.

## Why Saturn

- **Install only what you use.** Every feature is a module you can turn on or off. A disabled module is never loaded and disappears from the menu and the island.
- **Local first.** No account, no telemetry. Features that read your data (clipboard, AI agent usage, calendar) read local files only and never send them anywhere.
- **One place.** A top bar menu with tabs, an island with tiles and pages, a command bar, and a settings window with search.
- **Fast and quiet.** The daemon idles at about 0.1 % CPU and sends no updates while nothing changes. Pages measure only while you look at them.

## Features

| Area | What you get |
|---|---|
| **Sound** | Per-app volume mixer with boost up to 200 %, per-app output, output switcher shortcut, preferred microphone and its level, media controls for any MPRIS player. |
| **System** | CPU, GPU, memory, battery, network, disk and power monitor; temperatures and fans; network details; alerts for sustained load, heat, memory, disk and battery. Readings can also go in the top bar. Bluetooth turned off during sleep and back on at wake-up (off by default). |
| **Displays** | Brightness of each connected display: the monitor's own backlight through DDC/CI (`ddcutil`) when it accepts it, otherwise software dimming (GNOME) or gamma (X11). Custom display names. |
| **Clipboard, files and text** | Clipboard history with search and favourites (passwords and keys are skipped), paste as plain text, save a copied image as a PNG file, automatic clipboard clearing, Clean URL (tracking parameters), text snippets with abbreviations, and a shelf that holds files, text and links between two drag-and-drops. |
| **Everyday tools** | Island, quick panel, command bar (apps, windows, files, history, snippets, maths, unit conversions), timer and stopwatch, calendar (read only), scratchpad with Markdown preview, quick toggles, keep awake, cleaning mode, colour picker, and a radial menu around the pointer with one profile per app (GNOME). |
| **AI agents** | Claude Code, Codex and Gemini CLI usage from their local files: running sessions, tokens per period, limits when the tool writes them to disk, an estimated API value, and a notice when a long task ends. |
| **Capture and create** | Area, window and screen captures with an editor (arrows, frames, text, blur, masks, crop) and images pinned on screen; screen recording with system sound and microphone on separate tracks, trim and GIF (GNOME); local media tools to compress videos, convert images in batches and add a watermark; offline text recognition with Tesseract; camera mirror. |
| **Windows and dock** (GNOME) | Window previews when hovering a dock icon (Dash to Dock, Dash2Dock and other docks built on GNOME's dash; not the Activities overview), a configurable click on the active app's icon, protection against accidental Ctrl+Q / Ctrl+W, quit chosen apps when their last window closes, fixed workspaces; window switcher with live previews and search, halves, thirds, quarters, next display, restore, and edge or modifier-key snapping. |
| **Keyboard and mouse** (off by default) | Mouse scroll direction, pointer acceleration and speed, middle click with left + right, primary paste on middle click, scrolling while holding a side button; debounce for keys that double; Caps Lock, Menu, right Ctrl or right Alt as an extra Super key, and what a lone Super press does (overview, app grid, command bar, island, radial menu, nothing). Every system setting comes back when you turn it off. |
| **Setup** | Starter profiles (Essential, Development, Creative, Everything) with a preview before anything changes; export your features and settings to a JSON file and import them on another machine. |
| **Apps** | Pending apt and Flatpak updates, uninstall (apt, Flatpak, Snap) with a preview of what goes, cache cleaner, listening ports. Every risky action asks first, and anything that needs `sudo` opens in a terminal where you see the command. |

The [user guide](docs/USER_GUIDE.md) walks through every screen. The [module reference](docs/MODULES.md) lists each module, its settings, its D-Bus actions and what it uses on each desktop.

## Install

```bash
git clone https://github.com/chaayyn/Saturn.git saturn
cd saturn
./scripts/install.sh
```

The script installs for the current user, without `sudo`: the `saturnd` and `saturn` launchers in `~/.local/bin` (pointing to this checkout), D-Bus activation for the daemon, the Space Grotesk font, the GNOME Shell extension, and a Saturn entry in the application list. On GNOME, log out and back in once so the shell loads the extension. Outside GNOME, Saturn starts with the session through an XDG autostart entry (`--no-autostart` skips it); Sway and Hyprland need `exec saturn --background` in their configuration.

To remove it: `./scripts/uninstall.sh`.

For every user of a machine, or for a distribution, build the Debian package with `scripts/build-deb.sh`: launchers in `/usr/bin`, the extension in `/usr/share/gnome-shell/extensions`, declared dependencies, and an optional package that turns Saturn on for new accounts. See [packaging](docs/PACKAGING.md).

### Requirements

Python 3.12 or newer, PyGObject and D-Bus for the daemon; Qt 6 with QML for the settings window and the non-GNOME interface. On Debian, Ubuntu or Kali:

```bash
sudo apt install python3-gi dbus python3-pyside6.qtquick qml6-module-qtquick \
  qml6-module-qtquick-controls qml6-module-qtquick-layouts qml6-module-qtquick-window \
  qml6-module-qtquick-templates qml6-module-qtqml-workerscript fonts-jetbrains-mono
```

Optional, per feature:

| Package | Used by |
|---|---|
| `tesseract-ocr`, `tesseract-ocr-eng` (or another language) | Copy text from the screen |
| `pipewire-bin` (`pw-record`) | Sound in screen recordings |
| `gir1.2-gstreamer-1.0`, `gstreamer1.0-plugins-good` | Camera mirror |
| `python3-dateutil` | Repeating calendar events |
| `wl-clipboard` | Clipboard on KDE, Hyprland, Sway |
| `libxcb-cursor0` | Qt on X11 sessions |
| `hyprpicker`, `grim` + `slurp` | Colour picker on Wayland outside GNOME and KDE (on X11 Saturn needs nothing) |
| `ddcutil` (and membership of the `i2c` group) | Hardware brightness of external monitors |

Saturn tells you in its settings when a feature is missing something, and never installs packages by itself.

## Keyboard shortcuts

Defaults on GNOME. Change any of them in **Réglages › Raccourcis clavier**, or on the page of the feature: click the combination and press a new one. The change applies at once, without logging out, and Saturn warns you when the combination is already taken by another Saturn shortcut, by GNOME or by another extension. Changed shortcuts are saved with your settings and go with exported profiles. Capture a window or the whole screen, record an area, keep awake and cleaning mode also have a shortcut, empty at first. Other desktops: Saturn cannot set a global shortcut there, so each page gives the `saturn` command to bind in the desktop's keyboard settings (see the [user guide](docs/USER_GUIDE.md#keyboard-shortcuts)).

| Shortcut | Action |
|---|---|
| `Super+Shift+I` | Open the island |
| `Super+Shift+K` | Command bar |
| `Super+Shift+V` | Clipboard history |
| `Super+Alt+V` | Paste as plain text |
| `Super+Shift+N` | Scratchpad |
| `Super+Shift+C` | Colour picker |
| `Super+Shift+S` / `Super+Shift+T` | Capture an area / copy text from an area |
| `Super+Shift+R` | Start or stop a screen recording |
| `Super+Shift+F` | Shelf |
| `Super+Alt+I` | Save the copied image as a PNG file |
| `Super+Shift+O` | Next audio output |
| `Super+Shift+W` | Window switcher |
| `Super+Shift+A` | Radial menu around the pointer |
| `Ctrl+Super+←/→/↑/↓` | Left half, right half, maximise, centre |
| `Ctrl+Super+U/I/J/K` | Quarters |
| `Ctrl+Super+E/R/T` | Thirds |
| `Ctrl+Super+Backspace` / `Ctrl+Super+N` | Restore / move to the next display |

## Desktop support

| Desktop | Status |
|---|---|
| **GNOME 50 and 51, Wayland** | Developed and tested here, on a real session (50) and in an isolated nested GNOME Shell (50 and 51). The menu, the island and the window tools live in a GNOME Shell extension. |
| **KDE Plasma, Hyprland, Sway, other Wayland** | Supported by the code (tray icon, Qt island, portals, `wl-clipboard`, layer-shell when available) and covered by automated tests with fake services, but **not yet tried on a real session**. Window tools are GNOME only. |
| **X11** | Tried on Xfce 4 (X11) in an isolated session, not yet on a real one: tray icon, island, command bar, clipboard history, cleaning mode, timer notifications, capture and colour picker work. Without a compositor, the transparent windows (island, command bar) show a black box around them. The menu bar, radial menu and window tools are GNOME only. |

Reports from other desktops are very welcome.

## Privacy

- No network access except what you ask for: there is no telemetry, update check or analytics. Online album art is off until you allow it.
- The clipboard history, notes and snippets stay in `~/.local/share/saturn/`, readable by you only. Content marked by password managers, private keys and common API tokens are never stored.
- AI agent usage comes from the tools' own local files: counters, dates, states and folder names. Saturn never opens credential files and never keeps the text of your conversations. The API value is an estimate from a dated public price table, not a bill.
- Text recognition runs on your computer. The camera mirror keeps one frame in memory and stops as soon as its page closes.

## Development

```bash
python3 -m saturn --verbose     # the daemon
python3 -m saturn.ui            # the Qt interface
python3 -m pytest               # tests: private D-Bus, fake desktop services, offscreen Qt
```

The daemon (`saturnd`, Python with asyncio on the GLib loop) owns all the logic and exposes it on D-Bus as `org.saturn.Daemon`. The Qt interface and the GNOME Shell extension only display state and call actions. See [architecture](docs/ARCHITECTURE.md) for the D-Bus API and how to write a module.

## Credits

- Inspired by [Vorssaint](https://github.com/vorssaint/vorssaint-utils), a modular utility app for macOS. Saturn is an independent project for Linux and shares no code or assets with it.
- Icons: [Lucide](https://lucide.dev) (ISC), see `assets/icons/ui/`. Fonts: Space Grotesk (OFL), JetBrains Mono.

## License

GPL-3.0-or-later.
