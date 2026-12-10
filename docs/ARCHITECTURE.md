# Architecture

Back to the [README](../README.md) · [Module reference](MODULES.md) · [User guide](USER_GUIDE.md)

Saturn has three parts. The daemon holds all the logic; the two interfaces only display its state and call its actions over D-Bus.

```
saturnd (Python, asyncio on the GLib loop)
├── ModuleManager   turns modules on and off, applies settings
├── Registry        reads each module's MANIFEST without importing its code
├── Config          ~/.config/saturn/config.json (atomic writes)
├── desktop.detect  desktop family (gnome / kde / wlroots / other) and session (wayland / x11)
└── DBusService     org.saturn.Daemon on the session bus

saturn (PySide6 + QML interface, no business logic)
├── DaemonClient    D-Bus calls and signals through Gio
├── Backend         bridge exposed to QML as "Saturn", plus Qt models
├── Theme           colours, fonts, durations ("Theme")
└── qml/            tray menu, island, settings, clipboard, scratchpad, command bar

gnome-extension/saturn@chaayyn.github.com (GNOME Shell 50+, GJS)
├── extension.js    shortcuts, org.saturn.Shell name
├── shortcuts.js    copies the shortcuts chosen in Saturn's settings to the extension's GSettings keys
├── core.js         module state, events, actions: everything else only reads it
├── menu.js         top bar menu: tabs, one section at a time
├── sections.js     menu sections
├── island.js       island: pages, round buttons, quick panel, tools
├── agents.js, cards.js, system.js, timer.js, calendar.js…   cards shared by menu and island
├── commandbar.js, switcher.js, layouts.js, windows.js, capture.js
├── cleaning.js, paste.js, clear.js, clipboard.js   what only the shell can do
└── daemon.js       D-Bus client for saturnd, opens the Qt windows
```

The Qt interface talks to the daemon with Gio rather than QtDBus: PySide6 converts the API's `a{sv}` poorly, and the Qt event loop on Linux is a GLib loop, so Gio callbacks run there directly.

On GNOME the extension replaces the Qt tray icon (the icon hides itself while the `org.saturn.Shell` name is owned). When GNOME still runs an older copy of the extension, the daemon compares build identifiers, tells the user to log in again, and offers that copy only the pages it knows.

## Running from the checkout

```bash
python3 -m saturn --verbose     # daemon; --replace takes over a running instance
python3 -m saturn.ui            # interface
```

`pip install -e .` provides the `saturnd` and `saturn` commands. The interface uses Space Grotesk (bundled in `assets/fonts/`, OFL) and JetBrains Mono, falling back to Adwaita Sans and Fira Code; `SATURN_DISPLAY_FONT` and `SATURN_MONO_FONT` force other families. Animations use expo-out easing (200 to 450 ms) and stop when GNOME disables animations or `SATURN_REDUCED_MOTION=1`.

## D-Bus API

Name `org.saturn.Daemon`, object `/org/saturn/Daemon`, interface `org.saturn.Daemon1`.

| Method | Purpose |
|---|---|
| `ListModules() → aa{sv}` | all modules: `id`, `name`, `description`, `category`, `enabled`, `running`, `available`, `missing`, `error`, `actions` |
| `GetModule(s) → a{sv}` | one module |
| `SetModuleEnabled(s, b) → a{sv}` | turn a module on or off (saved) |
| `GetSettingsSchema(s) → aa{sv}` | typed description of the settings |
| `GetSettings(s) → a{sv}` / `SetSetting(s, s, v)` / `ResetSetting(s, s)` | settings |
| `CallAction(s, s, a{sv}) → a{sv}` | a module's own action |
| `GetEnvironment() → a{sv}` | detected desktop and session |
| `ListPresets() → aa{sv}` | starter profiles: `id`, `name`, `description`, `modules` |
| `ApplyPreset(s, b) → a{sv}` | preview (`false`) or apply (`true`) a profile; returns `enable`, `disable`, `skipped`, `changes` |
| `ExportSettings() → s` | JSON export: state of each module and only the changed settings |
| `ImportSettings(s, b) → a{sv}` | check a JSON export, then preview (`false`) or apply (`true`) it; files over 1 MB are refused |
| `Quit()` | stop the daemon |

Property `Version`. Signals `ModuleStateChanged(s, a{sv})`, `SettingChanged(s, s, v)`, `ModuleEvent(s, s, a{sv})`. Errors are named `org.saturn.Error.*`.

```bash
D() { gdbus call --session -d org.saturn.Daemon -o /org/saturn/Daemon -m org.saturn.Daemon1.$1 "${@:2}"; }
D ListModules
D SetModuleEnabled clean_url false
D CallAction clean_url clean "{'url': <'https://youtu.be/abc?si=xyz'>}"
D SetSetting clean_url extra_params "<['ref_*']>"
```

## Writing a module

A module is a sub-package of `saturn/modules/`:

- `__init__.py` holds only the `MANIFEST` (`ModuleInfo`: id, name, category, settings, system requirements). It is read even when the module is off, so no heavy import there.
- The implementation (for example `module.py`) subclasses `saturn.module.Module`. It is imported only when the module starts: `start()` and `stop()` for resources, `on_setting_changed()`, and methods marked `@action()` that D-Bus can call.

The context `self.ctx` gives the settings, the detected environment (`ctx.env`), a lazy SQLite database (`ctx.database()`), `ctx.emit()` to push events, `ctx.set_notice()` to show a warning under the module, and `ctx.call_module()` to call another module's action. A requirement can be limited to some desktops: `Requirement.binary("wl-paste", sessions=("wayland",), families=("kde", "wlroots"))`. `saturn/modules/clean_url/` is a small example.

A keyboard shortcut is a setting of type `shortcut` (a GNOME accelerator such as `<Super><Shift>r`, empty for none), declared once in `saturn/shortcuts.py`: every module listed there gets the setting in its manifest, so it shows on the module's page, on **Raccourcis clavier**, and in exported profiles. On GNOME, `shortcuts.js` writes the value to the extension key of the same name and GNOME rebinds it at once; the extension also needs the key in its schema and a handler in `extension.js` (a test checks that the three agree). While the settings window listens for a new combination, it calls `org.saturn.Shell1.SuspendShortcuts(true)` so Saturn's own bindings do not catch the keys (released after 30 s at most).

A new island page needs an entry in the island catalogue (`saturn/modules/island/catalog.py`), the extension (`island.js`, `core.js`) and the Qt interface (`IslandView.qml`, `backend.py`); a test checks that they agree.

## Tests

```bash
python3 -m pytest
```

D-Bus tests start a real `saturnd` on a private bus (`dbus-daemon` required) and never write to your `~/.config`. That bus also stands in for the system bus: keep awake, cleaning mode and the colour picker talk to fake GNOME, portal, logind and UPower services (`tests/fake_desktop_services.py`), never the real ones. Interface tests run offscreen (`QT_QPA_PLATFORM=offscreen`).

To try the extension without touching your session, run an isolated shell: `dbus-run-session gnome-shell --headless --wayland --virtual-monitor 1280x800` with temporary `XDG_DATA_HOME` and `XDG_CONFIG_HOME`. The screenshots in `docs/screenshots/` were taken that way, with made-up data.
