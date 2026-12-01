from __future__ import annotations

import asyncio
from pathlib import Path

from saturn.config import Config
from saturn.manager import ModuleManager
from saturn.modules.menubar.module import ITEMS
from saturn.registry import Registry


def test_values_follow_settings_and_modules(env, isolated_xdg: Path) -> None:
    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        for module in ("menubar", "monitor"):
            await manager.set_enabled(module, True)

        async def items() -> list[str]:
            return (await manager.call_action("menubar", "layout", {}))["items"]

        assert await items() == ["cpu", "memory"]  # minuteur et agents ne tournent pas
        manager.set_setting("menubar", "network", True)
        manager.set_setting("menubar", "cpu", False)
        assert await items() == ["memory", "network"]
        await manager.set_enabled("timer", True)
        assert await items() == ["memory", "network", "timer"]
        await manager.set_enabled("monitor", False)
        assert await items() == ["timer"]
        info = manager.registry.info("menubar")
        assert all(info.setting(key) for key in ITEMS) and set(ITEMS.values()) <= set(manager.registry.infos)
        await manager.stop()

    asyncio.run(scenario())
