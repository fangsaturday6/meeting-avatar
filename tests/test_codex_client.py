"""本机 app-server 的标准输入输出协议，只使用模拟进程。"""
import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from avatar import codex_client as cc
from avatar.config import Settings
from avatar.fast_brain import FastBrain, build_prompt


class FakeServer:
    returncode = None

    def __init__(self):
        self.stdin = self
        self.stdout = asyncio.StreamReader()
        self.requests = []
        self.account = {"email": "private123@example.org"}
        self.config = {"features": {"shell_tool": False}, "web_search": "disabled", "mcp_servers": {"personal": {"enabled": False}}}
        self.wait = AsyncMock(return_value=0)
        self.failure = None

    def send(self, **event):
        self.stdout.feed_data(json.dumps(event).encode() + b"\n")

    def write(self, raw):
        req = json.loads(raw)
        self.requests.append(req)
        method = req["method"]
        if method in ("initialized", "turn/interrupt"):
            return
        result = {
            "initialize": {}, "account/read": {"account": self.account},
            "config/read": {"config": self.config},
            "thread/start": {"thread": {"id": "t"}, "sandbox": {"type": "readOnly"}},
            "turn/start": {"turn": {"id": str(req["id"])}},
        }[method]
        self.send(id=req["id"], result=result)
        if method != "turn/start":
            return
        turn = str(req["id"])
        for tid, item, phase, chunks in [
            ("old", "0", "final_answer", ["上轮"]),
            (turn, "1", "commentary", ["进度"]),
            (turn, "2", "final_answer", ["你好，pri", "vate123@example.org"]),
        ]:
            base = {"turnId": tid, "threadId": "t"}
            self.send(method="item/started", params={**base, "item": {
                "id": item, "type": "agentMessage", "phase": phase}})
            for chunk in chunks:
                self.send(method="item/agentMessage/delta", params={**base, "itemId": item, "delta": chunk})
        self.send(method="turn/completed", params={"threadId": "t", "turn": {
            "id": turn, "status": "failed" if self.failure else "completed", "error": self.failure}})

    async def drain(self):
        pass

    def close(self):
        self.returncode = 0

    def terminate(self):
        self.close()


@pytest.fixture
async def server(monkeypatch, tmp_path):
    proc = FakeServer()
    monkeypatch.setattr(cc, "child_env", lambda: {"HOME": str(tmp_path), "CLAUDE_CODE_OAUTH_TOKEN": "fake"})
    (tmp_path / ".codex").mkdir()
    (tmp_path / ".codex/config.toml").write_text('[mcp_servers.personal]\ncommand="foo"')
    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(return_value=proc))
    return proc


async def test_codex_two_turns_and_isolation(server):
    s = Settings(brain_provider="codex")
    brain = FastBrain(s)
    await brain.start()
    stream = await brain.ask("[小明] 小克，你好")
    assert "".join([x async for x in stream]) == "你好，那个邮箱"
    assert brain.alive
    await brain.stop()
    assert not brain.alive
    args = asyncio.create_subprocess_exec.call_args
    assert args.args[0].endswith("codex") and "app-server" in args.args
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in args.kwargs["env"]
    assert "features.shell_tool=false" in args.args and "web_search=\"disabled\"" in args.args
    assert "mcp_servers.personal.enabled=false" in args.args
    assert sum(r["method"] == "turn/start" for r in server.requests) == 2
    p, = [r["params"] for r in server.requests if r["method"] == "thread/start"]
    assert p["sandbox"] == "read-only" and p["ephemeral"] and p["approvalPolicy"] == "never"
    assert s.fast_model not in str(p)
    assert "已经登录的 Codex" in build_prompt(s)


async def test_codex_complete(server):
    assert await cc.complete("测试", search=True) == "你好，那个邮箱"
    assert 'web_search="live"' in asyncio.create_subprocess_exec.call_args.args
    assert server.returncode == 0


async def test_failed_login_does_not_include_raw_errors(server):
    server.failure = {"message": "401 unauthorized PRIVATE"}
    with pytest.raises(cc.CodexError, match="Codex 登录") as err:
        await cc.complete("测试")
    assert "PRIVATE" not in str(err.value)
    assert server.returncode == 0


async def test_no_login_and_unsafe_config_fail_closed(server):
    server.account = None
    with pytest.raises(cc.CodexError, match="Codex 登录"):
        await cc.complete("测试")
    assert not any(r["method"] == "turn/start" for r in server.requests)


async def test_unexpected_mcp_is_rejected(server):
    server.config = {"mcp_servers": {"extra": {}}}
    with pytest.raises(cc.CodexError):
        await cc.complete("测试")
    assert not any(r["method"] == "turn/start" for r in server.requests)


@pytest.mark.parametrize("config", [
    {"features": {"shell_tool": True}}, {"features": {"apps": True}}, {"web_search": "live"},
])
async def test_tool_overrides_fail_before_a_turn(server, config):
    server.config = {**server.config, **config}
    with pytest.raises(cc.CodexError):
        await cc.complete("内容不该发出")
    assert not any(r["method"] == "turn/start" for r in server.requests)


async def test_interrupted_turn_is_skipped(server):
    brain = FastBrain(Settings(brain_provider="codex"))
    await brain.start()
    await brain.ask("等一下")
    await brain.cancel()
    assert server.requests[-1]["method"] == "turn/interrupt"
    stream = await brain.ask("再来一次")
    assert "".join([x async for x in stream]) == "你好，那个邮箱"
    await brain.stop()


async def test_transient_account_read_is_retried_once_without_resending_prompt(server, monkeypatch):
    call = cc.Session._call
    attempts = []

    async def intermittent(self, method, **params):
        if method == "account/read":
            attempts.append(method)
            if len(attempts) == 1:
                raise cc.CodexError("查询超时")
        return await call(self, method, **params)

    monkeypatch.setattr(cc.Session, "_call", intermittent)
    assert await cc.complete("测试")
    assert len(attempts) == 2
    assert sum(r["method"] == "turn/start" for r in server.requests) == 1


def test_windows_profile_without_home(monkeypatch, tmp_path):
    profile = tmp_path / "用户"
    (profile / ".codex").mkdir(parents=True)
    (profile / ".codex/config.toml").write_text('[mcp_servers.local]\ncommand="本机"', encoding="utf-8")
    monkeypatch.setattr(cc, "child_env", lambda: {"USERPROFILE": str(profile), "PATH": str(profile)})
    cmd, env = cc._launch(False)
    assert "mcp_servers.local.enabled=false" in cmd
    assert env["USERPROFILE"] == str(profile)
