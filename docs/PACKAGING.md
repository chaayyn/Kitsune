# Debian package

`scripts/install.sh` installs Saturn for one account, from a checkout, for development. To install it for every user of a machine, or to ship it in a distribution, build the Debian package instead.

## Build

```bash
scripts/build-deb.sh            # writes to dist/
scripts/build-deb.sh /some/dir  # or elsewhere
```

It needs `dpkg-deb`, `glib-compile-schemas`, `gzip` and `git`, and no `sudo`. It installs nothing. Two packages come out:

| Package | What it does |
|---|---|
| `saturn_<version>_all.deb` | Saturn for every user of the machine. |
| `saturn-default-on_<version>_all.deb` | Optional. Turns Saturn on, GNOME extension included, for accounts created after it is installed. |

The version is the one in `pyproject.toml` plus the commit date and hash, for example `0.1.0+git20261210.ee29a3b`. Only files tracked by git go in. The build is reproducible: the same commit gives the same bytes, since all dates come from the commit (`SOURCE_DATE_EPOCH`). Uncommitted changes to tracked files are included and add `+dirty` to the version. `dist/` is ignored by git: the packages are neither committed nor published.

## What `saturn` installs

| Path | Content |
|---|---|
| `/usr/bin/saturn`, `/usr/bin/saturnd` | Launchers: `python3 -m saturn.ui` and `python3 -m saturn`, with `/usr/share/saturn` on `PYTHONPATH`. |
| `/usr/share/saturn/` | The `saturn` Python package (byte-compiled by `postinst`, cleaned by `prerm`) and `assets/icons`. |
| `/usr/share/dbus-1/services/` | `org.saturn.Daemon` and `org.saturn.Ui` start on demand. |
| `/usr/share/applications/saturn.desktop`, `/usr/share/icons/hicolor/*/apps/saturn.png` | Entry in the application list. |
| `/etc/xdg/autostart/saturn.desktop` | Starts Saturn with the session on desktops other than GNOME (`NotShowIn=GNOME`). On GNOME the extension starts it. A user can turn it off in the desktop's startup settings. |
| `/usr/share/fonts/truetype/saturn/` | Space Grotesk (OFL 1.1, text in `/usr/share/doc/saturn/copyright`), used by the extension and the Qt interface. |
| `/usr/share/gnome-shell/extensions/saturn@chaayyn.github.com/` | The GNOME Shell extension, with its compiled settings schema. Installed but off: each user turns it on in **Extensions**, or `saturn-default-on` does it for new accounts. |

Nothing points to a checkout. Settings and data stay in each user's home folder (`~/.config/saturn`, `~/.local/share/saturn`): removing or purging the package leaves them alone.

**Depends** lists what the daemon and the Qt interface need: Python 3.12+, PyGObject, PySide6 with the QML modules, Pillow, JetBrains Mono and a D-Bus session bus. **Recommends** and **Suggests** list what single features use (`wpctl`/`pactl`, `pw-record`, Tesseract, GStreamer, `wl-clipboard`, `xclip`, `xdotool`, `ddcutil`, `grim`/`slurp`, `hyprpicker`…). Saturn says in its settings when a feature misses one.

## On by default for new accounts

`saturn-default-on` puts a marker in `/etc/skel/.config/saturn/`. Only accounts created after the package is installed get a copy. At their first login, a one-shot autostart entry (`/usr/libexec/saturn/first-login`) adds the extension to that account's `enabled-extensions` and removes the marker. GNOME Shell follows the key, so the extension loads at once, without logging in again. Other desktops already start Saturn through `/etc/xdg/autostart`.

- Existing accounts are never touched: they have no marker.
- The account's own list is kept and Saturn is added to it, so the distribution's default extensions stay on. This is why the package does not ship a GSettings override of `enabled-extensions`: an override would replace the distribution's list, and would also apply to existing accounts that never changed it.
- Removing `saturn-default-on` stops this for accounts created later; accounts already set up keep their choice.
- Delete the marker from `/etc/skel` (or don't install the package) to keep Saturn off for new accounts.

## Next to `scripts/install.sh`

Both can live on the same machine. For an account that also ran `scripts/install.sh`, the development copy wins, and the script says so:

- D-Bus services, the GNOME extension (same UUID), the application entry and the autostart entry in the home folder come before the system ones. The daemon and the extension come from the checkout.
- `~/.local/bin/saturn` comes first only if `~/.local/bin` is before `/usr/bin` in `PATH`; otherwise `install.sh` warns that `saturn` typed in a terminal is the packaged one.
- If the packaged daemon is already running, log out and back in.
- `scripts/uninstall.sh` then removes the development copy but keeps the extension on, since the package provides the same one. The package takes over at the next login. Settings are shared by both.

Other accounts on the machine keep the package.

## Checked

- Installed, removed and purged with `dpkg --root` in a throwaway root, against a copy of the dpkg database of a Kali rolling system (based on Debian testing). Dependencies resolved, maintainer scripts ran, and nothing was left after purge, compiled files included.
- In an isolated session (empty home folder, fresh D-Bus session bus, no network), with `/usr` showing the installed package:
  - D-Bus started the daemon from `/usr/bin`;
  - `saturn --background` started the interface and the daemon;
  - the interface found its QML, its icons and its font.
- Nested GNOME Shell 51: the extension loaded from `/usr/share/gnome-shell/extensions` as a system extension, without errors. The daemon came from the package and the menu used the system font.
- `first-login` was checked for a new account, an existing account and an account with other extensions already on.
- Not checked: a real Debian testing system or image, and a real `apt install` with dependencies downloaded.
