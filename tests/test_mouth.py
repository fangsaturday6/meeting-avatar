import asyncio
import sys
from unittest.mock import AsyncMock

import pytest

from avatar.config import Settings
from avatar.mouth import Mouth


async def test_no_mac_speech_command_on_windows(monkeypatch):
    spawn = AsyncMock()
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(sys, "platform", "win32")
    with pytest.raises(RuntimeError, match="avatar.models"):
        await Mouth(Settings())._system("测试")
    spawn.assert_not_awaited()
