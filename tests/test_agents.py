from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime
from pathlib import Path

from saturn.config import Config
from saturn.manager import ModuleManager
from saturn.modules.agents import tools as T
from saturn.modules.agents.module import AgentsModule
from saturn.registry import Registry


def iso(at: float) -> str:
    return datetime.fromtimestamp(at, UTC).isoformat().replace("+00:00", "Z")


def claude_line(id_: str, at: float, **usage: int) -> str:
    return json.dumps({"type": "assistant", "timestamp": iso(at), "message": {
        "id": id_, "content": [{"text": "SECRET"}], "usage": usage}}) + "\n"


def session_file(home: Path, pid: int, started: str, status: str, **extra) -> Path:
    folder = home / ".claude/sessions"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{pid}.json"
    path.write_text(json.dumps({"pid": pid, "procStart": started, "sessionId": f"s{pid}", "cwd": "/home/x/projet",
                                "status": status, "statusUpdatedAt": (time.time() - 300) * 1000, **extra}))
    return path


def proc(root: Path, pid: int, started: str) -> None:
    (root / str(pid)).mkdir(parents=True, exist_ok=True)
    (root / str(pid) / "stat").write_text(f"{pid} (no )de) " + " ".join(["S"] + ["0"] * 18 + [started, "0"]))


def test_claude_usage_is_incremental_and_deduplicated(tmp_path: Path) -> None:
    now = time.time()
    folder = tmp_path / ".claude/projects/p"
    (folder / "s/subagents").mkdir(parents=True)
    log = folder / "a.jsonl"
    log.write_text(
        claude_line("m1", now - 10, input_tokens=1, output_tokens=5)
        + claude_line("m1", now - 10, input_tokens=1, cache_creation_input_tokens=9, output_tokens=50, cache_read_input_tokens=100)
        + "pas du json \"usage\"\n" + '{"type":"user","message":{"usage":{}}}\n'
        + claude_line("vieux", now - 6 * 86400, output_tokens=1000)
    )
    (folder / "s/subagents/b.jsonl").write_text(claude_line("m1", now - 10, output_tokens=50, input_tokens=10, cache_read_input_tokens=100))
    tool = T.ClaudeCode(tmp_path)
    assert tool.present
    tool.scan(now)
    assert T.totals(tool.usage(), now - 3600) == {"input": 10, "output": 50, "cache": 100, "messages": 1}
    # Ligne à moitié écrite, puis finie.
    line = claude_line("m2", now, input_tokens=3, output_tokens=7)
    with log.open("a") as file:
        file.write(line[:40])
        file.flush()
        tool.scan(now)
        assert T.totals(tool.usage(), now - 3600)["messages"] == 1
        file.write(line[40:])
    tool.scan(now)
    assert T.totals(tool.usage(), now - 3600) == {"input": 13, "output": 57, "cache": 100, "messages": 2}
    assert T.totals(tool.usage(), now - T.WEEK)["output"] == 1057
    log.write_text(claude_line("m9", now, output_tokens=1))  # tronqué : on recommence
    tool.scan(now)
    assert T.totals(tool.usage(), now - T.WEEK)["output"] == 51
    assert "SECRET" not in repr(tool.reader.files)


def test_claude_sessions_need_a_living_process(tmp_path: Path) -> None:
    root = tmp_path / "proc"
    proc(root, 10, "111")
    proc(root, 11, "999")
    session_file(tmp_path, 10, "111", "busy", name="Ma session")
    session_file(tmp_path, 11, "111", "busy")  # numéro réutilisé
    session_file(tmp_path, 12, "111", "busy")  # mort
    (tmp_path / ".claude/sessions/13.json").write_text("{")
    found = T.ClaudeCode(tmp_path, root).sessions(time.time())
    assert [(s.name, s.busy, s.waiting) for s in found] == [("Ma session", True, False)]


def test_codex(tmp_path: Path) -> None:
    now = time.time()
    folder = tmp_path / ".codex/sessions/2026/12/01"
    folder.mkdir(parents=True)

    def line(type_: str, payload: dict, at: float = now) -> str:
        return json.dumps({"timestamp": iso(at), "type": type_, "payload": payload}) + "\n"

    log = folder / "rollout-x.jsonl"
    log.write_text(
        line("session_meta", {"id": "c1", "cwd": "/home/x/api"})
        + line("event_msg", {"type": "task_started"}, now - 30)
        + line("event_msg", {"type": "token_count", "info": {"last_token_usage": {
            "input_tokens": 100, "cached_input_tokens": 60, "output_tokens": 8}}, "rate_limits": {
            "primary": {"used_percent": 42.5, "window_minutes": 300, "resets_at": now + 60},
            "secondary": {"used_percent": 90, "window_minutes": 10080, "resets_at": now - 60}}})
        + line("event_msg", {"type": "token_count", "info": None})
    )
    tool = T.Codex(tmp_path)
    tool.scan(now)
    assert T.totals(tool.usage(), now - 60) == {"input": 40, "output": 8, "cache": 60, "messages": 1}
    assert [(x.label, x.percent) for x in tool.limits(now)] == [("5 heures", 42.5), ("Semaine", 0.0)]
    assert [(s.id, s.folder) for s in tool.sessions(now)] == [("c1", "/home/x/api")]
    assert tool.sessions(now + T.QUIET + 5) == []
    with log.open("a") as file:
        file.write(line("event_msg", {"type": "task_complete"}))
    tool.scan(now)
    assert tool.sessions(now) == []


def test_gemini(tmp_path: Path) -> None:
    now = time.time()
    folder = tmp_path / ".gemini/tmp/h/chats"
    folder.mkdir(parents=True)
    (folder / "session-1.json").write_text(json.dumps({"messages": [
        {"type": "user", "timestamp": iso(now)},
        {"type": "gemini", "timestamp": iso(now), "tokens": {"input": 20, "cached": 5, "output": 3, "thoughts": 2}}]}))
    (folder / "session-2.json").write_text("[]")
    tool = T.GeminiCli(tmp_path)
    tool.scan(now)
    assert T.totals(tool.usage(), now - 60) == {"input": 15, "output": 5, "cache": 5, "messages": 1}


def test_module_reports_long_tasks(env, isolated_xdg: Path, tmp_path: Path, monkeypatch) -> None:
    home, root = tmp_path / "home", tmp_path / "proc"
    (home / ".claude/projects").mkdir(parents=True)
    proc(root, 10, "1")
    notified: list[tuple[str, str]] = []
    events: list[tuple[str, dict]] = []

    async def notify(_self, title, body):
        notified.append((title, body))

    monkeypatch.setattr(AgentsModule, "_notify", notify)
    monkeypatch.setattr(AgentsModule, "home", home)
    monkeypatch.setattr("saturn.modules.agents.module.all_tools", lambda h: [T.ClaudeCode(h, root), T.Codex(h)])
    monkeypatch.setattr("saturn.modules.agents.module.POLL", 0.05)

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.event_listeners.append(lambda mid, ev, d: mid == "agents" and events.append((ev, d)))
        manager.discover()
        session_file(home, 10, "1", "busy", name="Refonte")
        await manager.set_enabled("agents", True)
        await asyncio.sleep(0.2)
        state = await manager.call_action("agents", "status", {})
        assert [tool["id"] for tool in state["tools"]] == ["claude"] and state["busy"] == 1
        assert state["tools"][0]["sessions"][0]["label"] == "Refonte"
        session_file(home, 10, "1", "idle", name="Refonte")  # 300 s de travail
        await asyncio.sleep(0.3)
        assert notified == [("Claude Code a terminé", "Refonte  ·  5 min")]
        # Tâche courte : évènement, mais pas de notification.
        session_file(home, 10, "1", "busy", statusUpdatedAt=time.time() * 1000)
        await asyncio.sleep(0.2)
        session_file(home, 10, "1", "waiting")
        await asyncio.sleep(0.2)
        manager.set_setting("agents", "names", False)
        state = await manager.call_action("agents", "status", {})
        assert state["tools"][0]["sessions"][0]["label"] == "projet" and state["tools"][0]["sessions"][0]["waiting"]
        await manager.stop()

    asyncio.run(scenario())
    assert len(notified) == 1
    assert [d["waiting"] for ev, d in events if ev == "finished"] == [False, True]


def test_api_value_is_an_estimate_from_a_dated_table() -> None:
    from saturn.modules.agents import pricing

    assert pricing.DATE == "2026-11-03"
    # Le préfixe le plus long l'emporte ; un nom daté reste reconnu.
    assert pricing.price("claude-opus-5-5") == (4.0, 20.0, 0.20)
    assert pricing.price("claude-opus-5") == (5.0, 25.0, 0.50)
    assert pricing.price("claude-opus-4-1-20250805") == (15.0, 75.0, 1.50)
    assert pricing.price("gpt-5-codex") is None
    # 1 M en entrée, 1 M écrits en cache (1 h), 1 M lus, 1 M en sortie.
    assert pricing.cost("claude-opus-5-5", 10**6, 10**6, 10**6, 0, 10**6) == 4 + 20 + 0.20 + 8
    assert pricing.cost("<synthetic>", 5, 5, 5, 5, 5) == 0.0
    assert pricing.cost("inconnu", 5, 5, 5, 5, 5) is None


def test_dashboard_periods_spend_and_trend(tmp_path: Path) -> None:
    now = time.time()
    home = tmp_path
    folder = home / ".claude/projects/p"
    folder.mkdir(parents=True)
    usage = {"input_tokens": 1000, "output_tokens": 2000, "cache_read_input_tokens": 50000,
             "cache_creation_input_tokens": 4000, "cache_creation": {"ephemeral_1h_input_tokens": 3000}}
    lines = [
        json.dumps({"type": "assistant", "timestamp": iso(at), "message": {
            "id": f"m{k}", "model": "claude-sonnet-5-5", "content": [{"text": "SECRET"}], "usage": usage}}) + "\n"
        for k, at in enumerate([now - 60, T.day_start(now, 3) + 3600, T.day_start(now, 20) + 3600, now - 40 * 86400])
    ]
    (folder / "a.jsonl").write_text("".join(lines))
    tool = T.ClaudeCode(home, tmp_path / "proc")
    tool.scan(now)
    # Les écritures du cache sont séparées par durée ; le message de 40 jours n'entre dans aucune période.
    assert len(tool.usage()) == 4 and {(u.write, u.write_1h, u.model) for u in tool.usage()} == {(1000, 3000, "claude-sonnet-5-5")}
    one = (1000 * 2 + 1000 * 2 * 1.25 + 3000 * 2 * 2 + 50000 * 0.10 + 2000 * 10) / 1e6
    today, week, month = (T.summary(tool.usage(), T.day_start(now, days - 1)) for days in (1, 7, 30))
    assert (today["messages"], week["messages"], month["messages"]) == (1, 2, 3)
    assert today["tokens"] == 5000 + 2000 + 50000 and today["priced"] and abs(today["cost"] - round(one, 4)) < 1e-9
    assert abs(month["cost"] - round(3 * one, 4)) < 1e-9

    module = AgentsModule.__new__(AgentsModule)
    trend = module._trend(tool.usage(), now)
    assert [len(trend[p]) for p in ("today", "week", "month")] == [24, 7, 30]
    assert sum(bar["tokens"] > 0 for bar in trend["month"]) == 3 and trend["week"][-1]["tokens"] == 57000
    # Aujourd'hui : les 24 heures depuis minuit, celles à venir restant vides.
    assert trend["today"][0]["start"] == T.day_start(now) and trend["today"][1]["start"] - trend["today"][0]["start"] == 3600
    # Le texte des échanges n'est jamais gardé.
    assert "SECRET" not in repr(tool.reader.files)
