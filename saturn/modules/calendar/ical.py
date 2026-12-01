"""Lecture de composants iCalendar (RFC 5545) et de leurs répétitions, sans rien écrire."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from itertools import islice
from typing import Any
from zoneinfo import ZoneInfo

from dateutil.rrule import rruleset, rrulestr

log = logging.getLogger(__name__)

#: Garde-fou : occurrences lues par évènement avant d'abandonner.
MAX_OCCURRENCES = 5000
ESCAPES = {"n": "\n", "N": "\n", ",": ",", ";": ";", "\\": "\\"}
DURATION = re.compile(
    r"^([+-]?)P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$"
)


@dataclass
class Event:
    uid: str
    title: str
    location: str
    start: datetime | date
    length: timedelta
    rules: list[str] = field(default_factory=list)
    extra: list[datetime | date] = field(default_factory=list)
    excluded: list[datetime | date] = field(default_factory=list)
    #: Occurrence remplacée, pour une exception à une répétition.
    replaces: datetime | date | None = None

    @property
    def all_day(self) -> bool:
        return not isinstance(self.start, datetime)


def unfold(text: str) -> list[str]:
    return re.sub(r"\r?\n[ \t]", "", text).splitlines()


def unescape(value: str) -> str:
    return re.sub(r"\\(.)", lambda m: ESCAPES.get(m[1], m[1]), value).strip()


def split_line(line: str) -> tuple[str, dict[str, str], str]:
    """« NOM;PARAM=x:valeur ». Les deux-points entre guillemets font partie des paramètres."""
    quoted = False
    for index, char in enumerate(line):
        if char == '"':
            quoted = not quoted
        elif char == ":" and not quoted:
            break
    else:
        return "", {}, ""
    name, *params = re.split(r';(?=(?:[^"]*"[^"]*")*[^"]*$)', line[:index])
    pairs = dict(p.split("=", 1) for p in params if "=" in p)
    return name.upper(), {k.upper(): v.strip('"') for k, v in pairs.items()}, line[index + 1:]


def zone(name: str) -> tzinfo | None:
    """Fuseau d'un TZID, y compris « /fournisseur/…/Europe/Paris ». ``None`` : fuseau local."""
    parts = name.strip("/").split("/")
    for count in (3, 2, 1):
        try:
            return ZoneInfo("/".join(parts[-count:]))
        except (OSError, ValueError, KeyError):  # ZoneInfoNotFoundError est une KeyError
            continue
    return None


def parse_time(value: str, params: dict[str, str]) -> datetime | date:
    value = value.strip()
    if params.get("VALUE") == "DATE" or len(value) == 8:
        return datetime.strptime(value, "%Y%m%d").date()
    if value.endswith("Z"):
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    moment = datetime.strptime(value, "%Y%m%dT%H%M%S")
    found = zone(params["TZID"]) if "TZID" in params else None
    return moment.replace(tzinfo=found) if found else moment.astimezone()


def parse_duration(value: str) -> timedelta:
    match = DURATION.match(value.strip())
    if not match:
        raise ValueError(f"Durée illisible : {value!r}")
    weeks, days, hours, minutes, seconds = (int(part or 0) for part in match.groups()[1:])
    length = timedelta(weeks=weeks, days=days, hours=hours, minutes=minutes, seconds=seconds)
    return -length if match[1] == "-" else length


def parse_events(text: str) -> list[Event]:
    """Évènements d'un texte ; un évènement illisible ou annulé est laissé de côté."""
    events: list[Event] = []
    stack: list[str] = []
    lines: list[tuple[str, dict[str, str], str]] = []
    for line in unfold(text):
        name, params, value = split_line(line)
        if name == "BEGIN":
            stack.append(value.strip().upper())
            if stack[-1] == "VEVENT":
                lines = []
        elif name == "END":
            if stack and stack.pop() == "VEVENT":
                try:
                    event = _event(lines)
                except (ValueError, KeyError, OverflowError) as exc:
                    log.debug("Évènement illisible : %s", exc)
                    event = None
                if event:
                    events.append(event)
        elif name and stack and stack[-1] == "VEVENT":
            lines.append((name, params, value))
    return events


def _event(lines: list[tuple[str, dict[str, str], str]]) -> Event | None:
    single: dict[str, tuple[dict[str, str], str]] = {}
    rules: list[str] = []
    extra: list[datetime | date] = []
    excluded: list[datetime | date] = []
    for name, params, value in lines:
        if name == "RRULE":
            rules.append(value.strip())
        elif name in {"RDATE", "EXDATE"}:
            target = extra if name == "RDATE" else excluded
            target += [parse_time(part.split("/")[0], params) for part in value.split(",") if part]
        else:
            single.setdefault(name, (params, value))
    if single.get("STATUS", ({}, ""))[1].strip().upper() == "CANCELLED":
        return None
    start = parse_time(single["DTSTART"][1], single["DTSTART"][0])
    if "DTEND" in single:
        length = _minus(parse_time(single["DTEND"][1], single["DTEND"][0]), start)
    elif "DURATION" in single:
        length = parse_duration(single["DURATION"][1])
    else:
        length = timedelta(0) if isinstance(start, datetime) else timedelta(days=1)
    replaced = single.get("RECURRENCE-ID")
    return Event(
        uid=single.get("UID", ({}, ""))[1],
        title=unescape(single.get("SUMMARY", ({}, ""))[1]),
        location=unescape(single.get("LOCATION", ({}, ""))[1]),
        start=start,
        length=max(length, timedelta(0)),
        rules=rules,
        extra=extra,
        excluded=excluded,
        replaces=parse_time(replaced[1], replaced[0]) if replaced else None,
    )


def _minus(end: datetime | date, start: datetime | date) -> timedelta:
    if isinstance(end, datetime) != isinstance(start, datetime):
        return timedelta(0)
    if isinstance(end, datetime) and isinstance(start, datetime):
        return end.astimezone(UTC) - start.astimezone(UTC)
    return end - start


def local(moment: datetime | date) -> datetime:
    """Instant, ou minuit local pour une date."""
    if isinstance(moment, datetime):
        return moment.astimezone()
    return datetime.combine(moment, time()).astimezone()


def _key(moment: datetime | date) -> str:
    return moment.astimezone(UTC).isoformat() if isinstance(moment, datetime) else moment.isoformat()


def starts(event: Event, since: datetime, until: datetime) -> list[datetime | date]:
    """Débuts des occurrences qui touchent [since, until[."""
    if not event.rules and not event.extra:
        candidates: Any = [event.start]
    else:
        # dateutil travaille en heure murale : 9 h reste 9 h au changement d'heure.
        tz = event.start.tzinfo if isinstance(event.start, datetime) else None
        wall = _wall(event.start, tz)
        dates = rruleset()
        dates.rdate(wall)
        for rule in event.rules:
            dates.rrule(rrulestr(_naive_until(rule, tz), dtstart=wall))
        for moment in event.extra:
            dates.rdate(_wall(moment, tz))
        first = _wall((since - event.length - timedelta(days=1)), tz)
        last = _wall(until + timedelta(days=1), tz)
        found = islice(dates.xafter(first, inc=True), MAX_OCCURRENCES)
        candidates = []
        for moment in found:
            if moment > last:
                break
            candidates.append(moment.replace(tzinfo=tz) if isinstance(event.start, datetime) else moment.date())
    excluded = {_key(moment) for moment in event.excluded}
    # EXDATE peut n'être qu'une date alors que l'évènement a une heure.
    days = {m for m in event.excluded if not isinstance(m, datetime)}
    result = []
    for moment in candidates:
        if _key(moment) in excluded or (isinstance(moment, datetime) and moment.date() in days):
            continue
        begin = local(moment)
        end = _end(moment, event.length)
        if begin < until and (end > since or (end == begin and begin >= since)):
            result.append(moment)
    return result


def _end(start: datetime | date, length: timedelta) -> datetime:
    if isinstance(start, datetime):
        return (start.astimezone(UTC) + length).astimezone()
    return local(start + length)


def _wall(moment: datetime | date, tz: tzinfo | None) -> datetime:
    if isinstance(moment, datetime):
        return (moment.astimezone(tz) if tz else moment.astimezone()).replace(tzinfo=None)
    return datetime.combine(moment, time())


def _naive_until(rule: str, tz: tzinfo | None) -> str:
    """UNTIL en heure murale, comme le début."""
    def convert(match: re.Match[str]) -> str:
        moment = parse_time(match[1], {})
        if not isinstance(moment, datetime):
            moment = datetime.combine(moment, time(23, 59, 59), tzinfo=tz)
        return f"UNTIL={_wall(moment, tz):%Y%m%dT%H%M%S}"

    return re.sub(r"UNTIL=(\d{8}(?:T\d{6}Z?)?)", convert, rule, flags=re.IGNORECASE)


def occurrences(events: list[Event], since: datetime, until: datetime) -> list[dict[str, Any]]:
    """Occurrences à plat, exceptions appliquées."""
    replaced = {(e.uid, _key(e.replaces)) for e in events if e.replaces is not None}
    result = []
    for event in events:
        try:
            found = starts(event, since, until)
        except (ValueError, OverflowError, TypeError) as exc:
            log.debug("Répétition illisible : %s", exc)
            continue
        for start in found:
            if event.replaces is None and (event.uid, _key(start)) in replaced:
                continue
            result.append({
                "title": event.title or "Sans titre",
                "location": event.location,
                "start": local(start).timestamp(),
                "end": _end(start, event.length).timestamp(),
                "all_day": event.all_day,
            })
    return result
