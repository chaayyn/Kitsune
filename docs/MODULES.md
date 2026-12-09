# Module reference

Each feature of Saturn is a module in `saturn/modules/<id>/`. This page lists what each one does, what it uses on each desktop, and its D-Bus actions (`CallAction(module, action, params)`, see [architecture](ARCHITECTURE.md)). For how to use them, see the [user guide](USER_GUIDE.md).

Data lives in `~/.config/saturn/` (settings) and `~/.local/share/saturn/modules/<id>.db` (SQLite, created on first use), readable by you only.

## Island, menu and media

- **Island** (`island`): catalogue and layout of the island. An item whose module is not running appears nowhere and gets its place back when the module returns. Actions `layout`, `place`, `remove`, `reset`.
- **Menu bar** (`menubar`): CPU, memory, network, battery, timer and busy agents next to the icon in GNOME's top bar. Nothing is measured when no value is chosen. Action `layout`.
- **Media** (`media`): MPRIS players; the one playing comes first. Local artwork is copied to the cache (browsers rewrite or delete theirs); online artwork only if you allow it, and the card offers to. Without artwork, the application icon. Actions `status`, `play_pause`, `next`, `previous`.
- **Sound** (`audio`): volume, per-app mixer (boost up to 200 %), per-app output, default output and microphone, preferred microphone taken back when plugged in, `Super+Shift+O` for the next output. PipeWire (`pw-dump`, `wpctl`, `pw-metadata`) or PulseAudio (`pactl`). Actions `status`, `set`, `select`, `route`, `next_output`, `prefer_mic`.
- **Brightness** (`brightness`): built-in screen and keyboard backlight through systemd-logind; the screen never goes fully black. Actions `status`, `set`.
- **Displays** (`displays`): every connected display, from Mutter's `DisplayConfig` on GNOME, otherwise `kscreen-doctor`, `wlr-randr` or `xrandr`. A display is known by vendor, product and serial, so a custom name (`names`, `id=name`) follows it from port to port. Brightness method per display: `backlight` (built-in, as `brightness`), `ddc` (`ddcutil detect`, run only when the page first opens, then VCP 0x10; one writer per display, so a dragged slider sends only the last value; setting `ddc`), `software` (GNOME: the extension lays a non-reactive dark veil over that display, at least 30 % light, levels kept in `levels.json`), `gamma` (X11, `xrandr --gamma`, reset on stop and reapplied on start), or `none`. Follows `MonitorsChanged`. Actions `status`, `set` (`target`, `value`), `rename`, `refresh`. Event `changed`.

## System

- **Monitor** (`monitor`): CPU, GPU (`gpu_busy_percent`, AMD), memory, battery, network, disk, power. No background task: it measures only while someone looks. Action `sample`.
- **Temperatures** (`sensors`): temperatures and fans from `/sys/class/hwmon` (otherwise `/sys/class/thermal`), one line per chip. Action `status`.
- **Network** (`network`): live throughput, network name (NetworkManager when present), IPv4 and IPv6 addresses, gateway, each copyable. No request is sent. Actions `status`, `copy`.
- **Bluetooth during sleep** (`bluetooth_sleep`, off by default): before sleep (systemd-logind `PrepareForSleep`, with a delay lock released as soon as it is done), lists the BlueZ adapters (`org.bluez`, `GetManagedObjects` on the system bus) and sets `Powered` to false on those that are on. Their paths are kept in `~/.local/state/saturn/bluetooth-sleep.json`, so only they are turned back on at wake-up, even after a daemon restart. Action `status`.
- **Alerts** (`alerts`, off by default): CPU, temperature, memory, disk, low or full battery. A threshold must hold (one minute for the CPU), and an alert returns only after things are back to normal, or after an hour. Actions `status`, `test`.

## Everyday tools

- **Timer** (`timer`): timer and stopwatch (laps), notification at the end. The state survives a daemon restart and follows the wall clock, sleep included. Actions `status`, `start`, `pause`, `resume`, `add`, `stop`, `sw_toggle`, `sw_lap`, `sw_reset`.
- **Calendar** (`calendar`): current and upcoming events, read only. evolution-data-server calendars (GNOME online accounts included), otherwise `.ics` files (KOrganizer, Orage, vdirsyncer, or files you list). Repeats, exceptions and time zones handled (`python3-dateutil`). Actions `upcoming`, `refresh`.
- **Command bar** (`command_bar`, `Super+Shift+K` or `saturn --command`): applications, windows (GNOME), files by name, clipboard history, snippets, Saturn functions, maths (`20% de 150`, `sqrt(2)`), conversions (`10 km en miles`, `255 en hex`) and `minuteur 10 thé`. `Ctrl+Enter` opens the folder or copies a snippet. The file index stays in memory only while in use. Actions `search`, `prepare`, `run`, `used`, `forget`.
- **Snippets** (`snippets`): texts with an abbreviation and `{date}`, `{heure}`, `{jour}`. Inserted in the active app through plain paste, which then restores the clipboard. Actions `list`, `save`, `delete`, `copy`, `insert`.
- **Scratchpad** (`scratchpad`): notes in tabs, saved as you type, Markdown preview, `.md` export to `~/Documents/Saturn` (configurable) without overwriting. Several windows stay in sync (`notes-changed`). Actions `list`, `get`, `create`, `save`, `delete`, `move`, `export`.
- **Quick toggles** (`quick_actions`): chips in the GNOME menu and the panel, or `saturn --action ID`. Only those possible on the desktop are shown.

  | ID | GNOME | KDE | Elsewhere |
  |---|---|---|---|
  | `dark_theme` | GSettings, plus the GTK 3 theme when its dark variant is installed | `plasma-apply-colorscheme` | GSettings |
  | `dnd` | GSettings | `Notifications.Inhibit` | `makoctl`, `dunstctl`, `swaync-client`, Xfce |
  | `night_light` | GSettings | – | – |
  | `mic_mute` | `wpctl` or `pactl` | same | same |
  | `lock` | `org.gnome.ScreenSaver` | `org.freedesktop.ScreenSaver` | systemd-logind |
  | `trash` | freedesktop trash | same | same |
  | `eject` | UDisks2 | same | same |

  Emptying the trash is permanent, so it is refused without `confirm` (two clicks in the interface, not available on the command line); symbolic links are never followed. Only removable disks are ejected, never one that holds `/`, `/home`…, and a busy volume is not forced. Actions `list`, `run` (`id`, `value`, `confirm`).
- **Keep awake** (`keep_awake`): blocks sleep for a set time or until stopped. GNOME session manager, otherwise the XDG portal (KDE, Hyprland…), otherwise `org.freedesktop.ScreenSaver` for the screen; the rest (and the lid) through systemd-logind. Inhibitions are tied to the daemon's D-Bus connection: if `saturnd` stops, even abruptly, sleep goes back to normal. Settings: default duration, keep the screen on, ignore the lid, stop below a battery level (UPower, 10 % by default), start with the daemon. Actions `start` (`minutes`, 0 = no end), `stop`, `toggle`, `status`. Event `state-changed` (`reason`: `user`, `timer`, `battery`, `settings`, `error`).
- **Cleaning mode** (`cleaning`): a full-screen black veil that blocks the keyboard. Exit by holding the button 1.5 s or at the end of the delay (60 s by default, 10 to 600); with “block the mouse too”, only the delay ends it. On GNOME the extension uses a modal grab of the shell: keys, desktop shortcuts and clicks reach nothing. On X11 the Qt interface grabs keyboard and mouse. On KDE, Hyprland or Sway the full-screen window gets the keys, but compositor shortcuts stay active. The daemon owns the clock: if `saturnd` disappears the veil drops at once, and it drops 5 s after the announced end anyway. Actions `start`, `stop`, `status`.
- **Radial menu** (`radial`, GNOME): profiles in `~/.local/share/saturn/modules/radial/profiles.json`, up to 12 profiles of 8 items. Item kinds: `app` (desktop ID), `file`, `url` (`http`, `https`, `mailto`), `keys` (`<Control><Shift>t`, typed through a virtual keyboard of the shell), `tool` (the island's tools). The extension (`radial.js`) opens a modal wheel at the pointer with `Super+Shift+A`; the profile follows the focused app. Actions `wheel` (`app` or `profile`), `profiles`, `save` (`profiles` as JSON, checked item by item), `reset`.
- **Colour picker** (`color_picker`): XDG portal `Screenshot.PickColor` (GNOME, KDE), otherwise `hyprpicker` (Hyprland), `grim` + `slurp` (Sway and other wlroots) or `xcolor`; on X11 without any of them, the Qt interface freezes the screen and shows a magnifier (`saturn/ui/grabber.py`, actions `ack` and `chosen`). Copy through the extension on GNOME Wayland, `wl-copy` on other Wayland desktops, `xclip` or `xsel` on X11. Settings: copied format (`hex`, `rgb`, `hsl`, `none`), number of swatches kept. Actions `pick` (result through the `picked` event), `list`, `copy`, `delete`, `clear`.

## Keyboard and mouse

Both are off by default, and every setting starts at `system` (untouched). `saturn/managed.py` writes the original value of each changed setting to `~/.local/state/saturn/<module>-…json` before changing it, and restores it when the setting goes back to `system`, when the module stops (disabled or daemon quit) or at the next start after a crash; a value changed elsewhere in the meantime is kept.

- **Mouse** (`mouse`): on GNOME, `org.gnome.desktop.peripherals.mouse` (`natural-scroll`, `accel-profile`, `speed`, `middle-click-emulation`, `scroll-wheel-emulation-button`) and `org.gnome.desktop.interface gtk-enable-primary-paste`; on Sway, `swaymsg input type:pointer` (read back from `swaymsg -t get_inputs`); on Hyprland, `hyprctl keyword input:…` (scroll direction, acceleration and speed only). Elsewhere a notice points to the desktop's settings. Settings `scroll`, `accel`, `speed`, `middle_emulation`, `middle_paste`, `scroll_button`. Action `status`.
- **Keyboard** (`keyboard`, GNOME): bounce keys through `org.gnome.desktop.a11y.keyboard` (`bouncekeys-enable`, `bouncekeys-delay`); extra Super key through one option added to `org.gnome.desktop.input-sources xkb-options` (`caps:super`, `altwin:menu_win`, `ctrl:swap_rwin_rctl`, `altwin:swap_ralt_rwin`), without touching your other options; an option that uses the same key is reported, and set aside only with `replace_options`. The lone Super press is mutter's `overlay-key` signal: the extension (`keyboard.js`) pauses the Shell's handler (`GObject.signal_handlers_block_matched`) only while `tap_action` is not `overview`, and resumes it when the setting changes back, the daemon stops or the extension is disabled. If more than one handler listens, nothing is paused and the conflict is reported through the `environment` action. Actions `status`, `environment`.

Not offered, because it is not possible cleanly on Wayland: other actions for side buttons and a double-click filter (an extension sees clicks but cannot keep them from the app), and smooth wheel scrolling (no compositor or libinput support).

## Clipboard

- **Clipboard history** (`clipboard`, off by default): text, images and copied files, with search, pins, preview and copy back. Secrets are skipped: content marked by password managers (KeePassXC…), private keys, GitHub / GitLab / Slack tokens, AWS, Google and Stripe keys, `sk-…` API keys, JWTs. On GNOME Wayland only the extension can read the clipboard, so it relays copies to the daemon; on KDE, Hyprland, Sway… it uses `wl-paste` / `wl-copy` (`wl-clipboard`); on X11, GTK 3. Storage: `clipboard.db` and `clipboard/images/` under `~/.local/share/saturn/modules/`. Actions `push`, `list`, `get`, `copy`, `pin`, `delete`, `clear`. Events `history-changed`, `ignored`, `link-cleaned`, `write`.
- **Auto clear** (`clipboard_clear`, off by default): empties the system clipboard after a delay (60 s, 0 = never), on lock and before sleep, without reading the content and without touching the history. On GNOME the extension clears on request (and just before GNOME disables it at lock time); elsewhere `wl-paste --watch` / `wl-copy --clear` or GTK 3 on X11. Lock and sleep come from systemd-logind (`LockedHint`, `Lock`, `PrepareForSleep`) and `org.freedesktop.ScreenSaver`; sleep is held at most 1.5 s. Actions `clear`, `status`, `touched`, `cleared`.
- **Paste as plain text** (`paste_plain`): pastes without formatting, then restores the original content with all its formats. On GNOME Wayland the extension reads, pastes and has a small XWayland helper put the original back (GJS can offer only one format at a time; without XWayland, plain text stays and Saturn says so). On X11, GTK 3 and `xdotool`. On Sway, Hyprland and other wlroots, `wtype` types single-line text without touching the clipboard; for several lines the original formatting cannot be restored (a `wl-copy` limit). On KDE Wayland, `ydotool` when installed, otherwise the plain text is ready for `Ctrl+V`. The history does not record the swap, and a copy made meanwhile is never overwritten. Actions `paste`, `restore`, `finished`.
- **Clean URL** (`clean_url`): removes tracking parameters (`utm_*`, `fbclid`, `gclid`, `si`…), with extra parameters to remove or always keep. Action `clean`.

## AI agents

`agents` reads the local files of Claude Code (`~/.claude/projects`, `~/.claude/sessions`), Codex (`~/.codex/sessions`) and Gemini CLI (`~/.gemini/tmp`): counters, dates, states, models and folder names. It never opens `auth.json`, `oauth_creds.json`, `.credentials.json` or `*.key`, and never keeps the text of conversations. It keeps 30 days of history.

- Sessions and their state (busy, waiting for you, idle), with a notification when a long task ends.
- Tokens per period (today, 7 days, 30 days), split into input, output, cache reads and cache writes (5-minute and 1-hour).
- Limits only when the tool writes them to disk (Codex today).
- An estimated API value from `saturn/modules/agents/pricing.py`, a dated table of public prices. It is an estimate, not a bill. Unknown models are left unpriced.

Action `status`, returning per tool `sessions`, `limits`, `periods`, `last_active`, `icons` (icon theme names), plus `spend` and `trend` (24 hourly bars for today, daily bars for 7 and 30 days).

## Capture and camera

- **Capture** (`capture`): area (`Super+Shift+S`), window or screen, copied and saved; `Super+Shift+T` reads the text of an area and copies it. Through the extension on GNOME Wayland; on X11 the Qt interface freezes each screen and lets you draw an area or click a window (`saturn/ui/grabber.py`, request with `by: ui`); the portal elsewhere. Text recognition runs locally with Tesseract (`tesseract-ocr` plus a language pack), optional. Actions `area`, `window`, `screen`, `text`, `status`.
- **Mirror** (`camera`): camera preview in the island. Capture (GStreamer: `gir1.2-gstreamer-1.0`, `gstreamer1.0-plugins-good`) runs in a separate process, killed as soon as the page closes, when nobody asked for a frame for 4 seconds, or when the daemon stops. Only one frame exists, in memory, readable by you only. Actions `status`, `start`, `stop`.

## Shelf, recording and media

- **Shelf** (`shelf`): files (kept by path), texts and links in `shelf.json`, newest first, without duplicates, up to `max_items`. On GNOME the extension opens it when a drag reaches the right edge of the screen (`Main.xdndHandler` / `dnd-position-change`), places it there above other windows, and closes it after the drag if nothing was dropped. Actions `list`, `add` (`uris`, `text`), `remove`, `clear`, `copy`, `open`, `reveal` (`org.freedesktop.FileManager1`).
- **Copied image** (`paste_plain.save_image`): on GNOME Wayland the extension reads the clipboard image and sends it as `data`; elsewhere `wl-paste` or `xclip`. Converted to PNG with PIL and saved under a dated name.
- **Capture editor** (`capture.edit`, setting `editor`): the Qt editor replays annotations on the original with `QPainter` (`saturn/ui/editor.py`); pins are Qt windows that the extension keeps above and on all workspaces.
- **Screen recording** (`recorder`, GNOME): the extension calls `org.gnome.Shell.Screencast` (it records H.264 in MP4 on GNOME 51); the daemon records `pw-record` streams for the system sound (`stream.capture.sink=true`) and the microphone, then `saturn/media/gst.py` muxes them into MKV without re-encoding the image. Actions `screen`, `area`, `toggle`, `finish`, `status`; `started` and `stopped` are the extension's replies.
- **Media tools** (`media_tools`): GStreamer for video (`transcode` with a time window, scale and bitrate; `to_gif` through an app sink and PIL), PIL for images. Actions `trim`, `compress`, `gif`, `convert`, `watermark`, `status`; results through the `done` event.

## Windows and dock (GNOME)

`windows` holds the settings; the GNOME extension does the work (`windows.js`, `layouts.js`, `switcher.js`, `dock.js`).

- **Switcher and layouts**: switcher with live previews and filter (`Super+Shift+W`), layouts with `Ctrl+Super` plus arrows, `U I J K` (quarters), `E R T` (thirds), `Backspace` (restore), `N` (next display), in the menu and the island. Snapping at screen edges, or with a held key (`drag_key`: the zone under the pointer, only while the key is down). Shortcuts are set in the extension's GSettings schema.
- **Dock previews** (`dock_previews`): the extension finds the app icons of every dock built on GNOME's dash (`Dash.DashIcon` inside `Dash.DashItemContainer`), outside the overview, and listens to their hover and button events only. Other extensions' settings are read (to report conflicts), never written.
- **Dock click** (`dock_click`: `default`, `minimize`, `hide`, `cycle`): only for the focused app with windows on the current workspace, primary button without Shift or Ctrl.
- **Close protection** (`protect`: `off`, `double`, `hold`; `protect_close`; `protect_apps`): the `guard-quit` and `guard-close` shortcuts of the extension schema are grabbed only while a protected app has the focus. A confirmed shortcut is released and sent again in full (Ctrl included, GNOME drops a duplicate if Ctrl is still held); a held Ctrl+Q asks the app to quit.
- **Quit on close** (`quit_apps`): when the last window of a listed app closes, after 1.5 s: `Shell.App.request_quit()` while GNOME still tracks the app, otherwise the `quit` action of its GApplication (`org.gtk.Actions` on the session bus), otherwise `SIGTERM` to the processes of its last windows. Never `SIGKILL`.
- **Fixed workspaces** (`fixed_workspaces`, `workspace_count`): sets `org.gnome.mutter dynamic-workspaces` and `org.gnome.desktop.wm.preferences num-workspaces`; the previous values are kept in `~/.local/state/saturn/windows-workspaces.json` and restored when the setting is turned off or the module stops.

Actions `status`, `environment` (conflicts reported by the extension, shown as the module notice), `toggle_app` (`list`: `protect_apps` or `quit_apps`, `app`).

## Apps, cleaner, ports

- **Applications** (`apps`): updates already known (apt, Flatpak, no network) and uninstall (apt, Flatpak, Snap) with the list of what would be removed. A package the system needs is refused. Actions `updates`, `list`, `preview`, `uninstall`, `update`, `refresh`.
- **Cleaner** (`cleaner`): known caches (closed browsers, thumbnails, pip…) and system clean-ups. Actions `scan`, `clean`, `system`.
- **Ports** (`ports`): listening programs and addresses, and which ones the network can reach; `stop_process` closes one of your own programs. Actions `status`, `stop_process`.

For these three, nothing happens without confirmation (`confirm` in the call), and anything that needs `sudo` opens in a terminal where the command is visible: Saturn never raises its privileges.
