from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("dateutil")

from saturn.config import Config
from saturn.manager import ModuleManager
from saturn.modules.calendar import ical, sources
from saturn.registry import Registry

PARIS = ZoneInfo("Europe/Paris")


def occurrences(body: str, since: datetime, until: datetime) -> list[tuple[str, str]]:
    found = ical.occurrences(ical.parse_events(body), since, until)
    return [(e["title"], datetime.fromtimestamp(e["start"], PARIS).strftime("%d/%m %H:%M")) for e in found]


def vevent(*lines: str) -> str:
    return "\r\n".join(["BEGIN:VEVENT", *lines, "END:VEVENT"]) + "\r\n"


@pytest.fixture(autouse=True)
def paris(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/Paris")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_folding_escapes_and_parameters() -> None:
    body = vevent("UID:1", 'DTSTART;X="a:b;c";TZID="Europe/Paris":20261201T090000', "DURATION:PT1H30M",
                  "SUMMARY:Point\\, équ", " ipe\\nligne 2", "LOCATION;LANGUAGE=fr:Salle\\; 4",
                  "BEGIN:VALARM", "SUMMARY:alarme", "TRIGGER:-PT15M", "END:VALARM")
    event = ical.parse_events("BEGIN:VCALENDAR\r\n" + body + "END:VCALENDAR")[0]
    assert event.title == "Point, équipe\nligne 2" and event.location == "Salle\; 4"
    assert event.length == timedelta(minutes=90)
    # Annulé ou abîmé : ignoré, sans perdre les autres.
    assert ical.parse_events(vevent("DTSTART:20261201T090000Z", "STATUS:CANCELLED") + vevent("DTSTART:demain")
                             + vevent("SUMMARY:sans date") + "n'importe quoi") == []


def test_timezones() -> None:
    assert ical.zone("/freeassociation.sourceforge.net/Europe/Paris") == PARIS
    assert ical.zone("America/Argentina/Buenos_Aires") == ZoneInfo("America/Argentina/Buenos_Aires")
    assert ical.zone("Romance Standard Time") is None  # nom Windows : heure locale
    since, until = datetime(2026, 12, 1, tzinfo=PARIS), datetime(2026, 12, 2, tzinfo=PARIS)
    body = vevent("UID:a", "DTSTART:20261201T080000Z", "SUMMARY:utc") + vevent(
        "UID:b", "DTSTART;TZID=America/New_York:20261201T090000", "SUMMARY:ny") + vevent(
        "UID:c", "DTSTART:20261201T101500", "SUMMARY:flottant")
    assert occurrences(body, since, until) == [("utc", "01/12 09:00"), ("ny", "01/12 15:00"), ("flottant", "01/12 10:15")]


def test_recurrence_keeps_the_wall_clock_across_dst() -> None:
    body = vevent("UID:r", "DTSTART;TZID=Europe/Paris:20261019T090000", "DURATION:PT1H", "SUMMARY:hebdo",
                  "RRULE:FREQ=WEEKLY;UNTIL=20261102T090000Z", "EXDATE;TZID=Europe/Paris:20261026T090000")
    since, until = datetime(2026, 10, 1, tzinfo=PARIS), datetime(2026, 12, 1, tzinfo=PARIS)
    assert occurrences(body, since, until) == [("hebdo", "19/10 09:00"), ("hebdo", "02/11 09:00")]


def test_moved_occurrence_and_other_rules() -> None:
    since, until = datetime(2026, 12, 1, tzinfo=PARIS), datetime(2027, 1, 1, tzinfo=PARIS)
    daily = vevent("UID:m", "DTSTART;TZID=Europe/Paris:20261201T090000", "SUMMARY:jour", "RRULE:FREQ=DAILY;COUNT=3")
    moved = vevent("UID:m", "RECURRENCE-ID;TZID=Europe/Paris:20261202T090000", "SUMMARY:déplacé",
                   "DTSTART;TZID=Europe/Paris:20261202T140000")
    assert sorted(occurrences(daily + moved, since, until)) == [
        ("déplacé", "02/12 14:00"), ("jour", "01/12 09:00"), ("jour", "03/12 09:00")]
    assert occurrences(vevent("UID:x", "DTSTART:20260105T080000Z", "SUMMARY:m", "RRULE:FREQ=MONTHLY;BYDAY=-1FR"),
                       since, until) == [("m", "25/12 09:00")]
    # Répétition sans fin commencée il y a longtemps : toujours rapide.
    began = time.monotonic()
    assert len(occurrences(vevent("UID:y", "DTSTART:19900101T080000Z", "SUMMARY:vieux", "RRULE:FREQ=DAILY"),
                           since, until)) == 31
    assert time.monotonic() - began < 2
    assert occurrences(vevent("UID:z", "DTSTART:20261201T080000Z", "SUMMARY:z", "RRULE:FREQ=BOF"), since, until) == []


def test_all_day_and_ongoing() -> None:
    since = datetime(2026, 12, 1, 12, tzinfo=PARIS)
    until = datetime(2026, 12, 4, tzinfo=PARIS)
    body = (
        vevent("UID:a", "DTSTART;VALUE=DATE:20261201", "DTEND;VALUE=DATE:20261202", "SUMMARY:aujourd'hui")
        + vevent("UID:b", "DTSTART;VALUE=DATE:20261130", "DTEND;VALUE=DATE:20261201", "SUMMARY:hier")
        + vevent("UID:c", "DTSTART;VALUE=DATE:20201203", "SUMMARY:anniversaire", "RRULE:FREQ=YEARLY")
        + vevent("UID:d", "DTSTART;TZID=Europe/Paris:20261201T113000", "DURATION:PT1H", "SUMMARY:en cours")
        + vevent("UID:e", "DTSTART;TZID=Europe/Paris:20261201T090000", "DURATION:PT1H", "SUMMARY:fini")
        + vevent("UID:f", "DTSTART;VALUE=DATE:20261204", "SUMMARY:trop loin")
    )
    assert [title for title, _ in occurrences(body, since, until)] == ["aujourd'hui", "anniversaire", "en cours"]


def test_source_description() -> None:
    data = "[Data Source]\nDisplayName=Perso\nEnabled=true\n\n[Calendar]\nColor=#62a0eaff\nSelected=true\n"
    assert sources.describe_source(data) == {"name": "Perso", "color": "#62a0ea"}
    assert sources.describe_source(data.replace("Selected=true", "Selected=false")) is None
    assert sources.describe_source("[Data Source]\n[Mail Account]\n") is None
    assert sources.describe_source("pas un fichier") is None
    assert sources.clean_color("red; background: url(x)") == ""


def test_module_reads_files(env, isolated_xdg: Path, tmp_path: Path, monkeypatch) -> None:
    async def no_eds(*_args):
        return None

    monkeypatch.setattr(sources, "read_eds", no_eds)
    monkeypatch.setattr("saturn.dbus_async.get_bus", no_eds)
    folder = tmp_path / "agenda"
    folder.mkdir()
    (folder / "color").write_text("#ff0000\n")
    soon = datetime.now().astimezone() + timedelta(hours=2)
    (folder / "a.ics").write_text("BEGIN:VCALENDAR\n" + vevent("UID:1", f"DTSTART:{soon.astimezone(ZoneInfo('UTC')):%Y%m%dT%H%M%SZ}",
                                                               "SUMMARY:Dentiste") + "END:VCALENDAR\n")

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        await manager.set_enabled("calendar", True)
        manager.set_setting("calendar", "files", [str(folder), "/nulle/part"])
        await asyncio.sleep(0.3)
        state = await manager.call_action("calendar", "upcoming", {})
        # Deux jours possibles si le test tourne tard le soir : « days » couvre la semaine.
        event = state["events"][0]
        assert event["title"] == "Dentiste" and event["color"] == "#ff0000" and state["source"] == "Fichiers .ics"
        assert abs(event["start"] - soon.timestamp()) < 2
        manager.set_setting("calendar", "files", [])
        assert (await manager.call_action("calendar", "refresh", {}))["events"] == []
        await manager.stop()

    asyncio.run(scenario())
