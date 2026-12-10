"""Raccourcis clavier : table commune avec l'extension, écriture, conflits, réglages et profils."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from saturn import shortcuts
from saturn.errors import InvalidSettingError
from saturn.settings import Setting, SettingType

EXTENSION = Path(__file__).resolve().parents[1] / "gnome-extension/saturn@chaayyn.github.com"


def test_table_matches_the_extension() -> None:
    schema = (EXTENSION / "schemas/org.gnome.shell.extensions.saturn.gschema.xml").read_text()
    sync = (EXTENSION / "shortcuts.js").read_text()
    main = (EXTENSION / "extension.js").read_text()
    for item in shortcuts.SHORTCUTS:
        block = re.search(rf'<key name="{item.gkey}" type="as">\s*<default><!\[CDATA\[(.*?)\]\]></default>', schema)
        assert block, item.gkey
        assert block.group(1) == (f"['{item.default}']" if item.default else "[]"), item.gkey
        if not item.gkey.startswith("window-") or item.gkey == "window-switcher":
            assert f"'{item.gkey}': ['{item.module}', '{item.key}']" in sync, item.gkey
        assert f"'{item.gkey}'" in main or item.gkey.startswith("window-"), item.gkey
    assert len({(s.module, s.key) for s in shortcuts.SHORTCUTS}) == len(shortcuts.SHORTCUTS)
    assert len({s.gkey for s in shortcuts.SHORTCUTS}) == len(shortcuts.SHORTCUTS)


def test_every_shortcut_is_a_setting_of_its_module() -> None:
    import importlib

    for item in shortcuts.SHORTCUTS:
        setting = importlib.import_module(f"saturn.modules.{item.module}").MANIFEST.setting(item.key)
        assert setting.type is SettingType.SHORTCUT and setting.default == item.default


def test_parse_same_display() -> None:
    assert shortcuts.same("<Super><Shift>r", "<Shift><Mod4>R")
    assert shortcuts.same("<Primary>q", "<Control>q")
    assert not shortcuts.same("<Super>r", "<Super><Shift>r")
    assert not shortcuts.same("", "")
    assert shortcuts.display("<Control><Super>Left") == "Ctrl + Super + ←"
    assert shortcuts.display("<Shift><Super>r") == "Super + Maj + R"
    assert shortcuts.display("") == ""


@pytest.mark.parametrize(("accel", "ok"), [
    ("", True), ("<Super>r", True), ("<Control><Alt>t", True), ("F5", True), ("<Shift>F2", True),
    ("r", False), ("<Shift>r", False), ("<Super>", False), ("<Super>r r", False), ("<Super", False),
])
def test_setting_validation(accel: str, ok: bool) -> None:
    setting = Setting("shortcut", SettingType.SHORTCUT, "", "Raccourci")
    if ok:
        assert setting.validate(accel) == accel
    else:
        with pytest.raises(InvalidSettingError):
            setting.validate(accel)


def test_qt_keys() -> None:
    shift, control, alt, meta = 0x02000000, 0x04000000, 0x08000000, 0x10000000
    assert shortcuts.from_qt(0x52, meta | shift) == "<Super><Shift>r"
    assert shortcuts.from_qt(0x01000012, control | meta) == "<Control><Super>Left"
    assert shortcuts.from_qt(0x01000034, 0) == "F5"
    assert shortcuts.from_qt(0x31, alt) == "<Alt>1"
    assert shortcuts.from_qt(0x01000022, meta) is None  # Super seul : on attend
    assert shortcuts.from_qt(0x00E9, meta) == ""  # « é » : pas de nom sûr


def test_conflicts_inside_saturn_and_with_the_system() -> None:
    values = {("capture", "shortcut_window"): "<Super><Shift>r"}  # même que l'enregistrement
    system = [shortcuts.Binding("<Super><Shift>c", "GNOME : Pipette système")]
    found = shortcuts.conflicts(values, system)
    assert found[("capture", "shortcut_window")] == ["Saturn : Enregistrer l'écran, ou arrêter"]
    assert found[("recorder", "shortcut")] == ["Saturn : Capturer une fenêtre"]
    assert found[("color_picker", "shortcut")] == ["GNOME : Pipette système"]
    assert ("island", "shortcut") not in found
    assert shortcuts.conflicts({("color_picker", "shortcut"): ""}, system).get(("color_picker", "shortcut")) is None


@pytest.mark.skipif(shutil.which("glib-compile-schemas") is None, reason="glib-compile-schemas absent")
def test_other_extensions_are_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Une extension active qui prend Super+Maj+S est signalée par son nom ; une inactive, non."""
    for uuid, name in (("autre@exemple", "Outil d'exemple"), ("eteinte@exemple", "Éteinte")):
        folder = tmp_path / uuid
        (folder / "schemas").mkdir(parents=True)
        (folder / "metadata.json").write_text(json.dumps({"name": name, "uuid": uuid}))
        schema_id = f"org.gnome.shell.extensions.{uuid.split('@')[0]}"
        (folder / f"schemas/{schema_id}.gschema.xml").write_text(f"""<schemalist>
  <schema id="{schema_id}" path="/org/gnome/shell/extensions/{uuid.split('@')[0]}/">
    <key name="grab" type="as"><default><![CDATA[['<Shift><Super>s']]]></default><summary>x</summary></key>
    <key name="label" type="s"><default>'texte'</default><summary>y</summary></key>
  </schema>
</schemalist>""")
        subprocess.run(["glib-compile-schemas", str(folder / "schemas")], check=True)

    class Shell:
        @staticmethod
        def get_strv(_key):
            return ["autre@exemple"]

    from gi.repository import Gio

    real_new = Gio.Settings.new
    monkeypatch.setattr(Gio.Settings, "new", lambda schema: Shell() if schema == "org.gnome.shell" else real_new(schema))
    source = Gio.SettingsSchemaSource.get_default()
    if source is None or source.lookup("org.gnome.shell", True) is None:
        pytest.skip("schéma org.gnome.shell absent")
    found = shortcuts._extension_bindings(source, [tmp_path])
    assert [(b.accel, b.owner) for b in found] == [("<Shift><Super>s", "Extension Outil d'exemple")]
    assert shortcuts.conflicts({}, found)[("capture", "shortcut_area")] == ["Extension Outil d'exemple"]


def test_system_bindings_never_fail() -> None:
    assert isinstance(shortcuts.system_bindings([]), list)
