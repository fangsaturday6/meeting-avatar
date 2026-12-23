"""本机 Codex app-server。每场会一个临时线程，每项后台任务用独立进程。"""
from __future__ import annotations

import asyncio
import json
import os
import re
import tempfile
import tomllib
from collections.abc import AsyncIterator, Callable
from pathlib import Path

from .config import child_env
from .redact import Redactor, login_email

LOGIN = "Codex 登录失效，请在终端运行 codex login"
_OFF = ("apps", "shell_tool", "shell_snapshot", "unified_exec", "multi_agent", "multi_agent_v2",
        "memories", "hooks", "plugins", "browser_use", "computer_use", "view_image", "image_generation",
        "code_mode", "goals")
_ISOLATION_ERROR = "没能关闭 Codex 的本机工具，已停止本次请求"


class CodexError(RuntimeError):
    """只传可显示的错误，服务商的原始报错可能带账号信息。"""


def _error(detail: object) -> CodexError:
    if re.search(r"401|unauthori[sz]ed|not logged in|authentication|invalid_grant|login required|token expired",
                 str(detail), re.IGNORECASE):
        return CodexError(LOGIN)
    return CodexError("Codex 没能完成这次请求，请检查网络、可用模型和额度")


def _launch(search: bool) -> tuple[list[str], dict]:
    base = child_env()
    home = Path(base.get("USERPROFILE") or base.get("HOME") or Path.home())
    # 从访达启动时通常缺少 npm 全局目录和 node。仅补给子进程。
    paths = [base.get("PATH", "")]
    if os.name != "nt":
        paths += [str(home / ".npm-global/bin"), str(home / ".local/bin"), "/opt/homebrew/bin",
                  "/usr/local/bin", "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS"]
    env = {k: v for k, v in base.items() if not k.startswith(("CLAUDE_", "ANTHROPIC_", "CODEX_THREAD_"))}
    env["PATH"] = os.pathsep.join(filter(None, paths))
    config = Path(env.get("CODEX_HOME") or home / ".codex") / "config.toml"
    try:
        servers = tomllib.loads(config.read_text(encoding="utf-8")).get("mcp_servers", {}) if config.exists() else {}
    except (ValueError, OSError):
        raise CodexError(_ISOLATION_ERROR) from None
    if not isinstance(servers, dict) or any(not re.fullmatch(r"[\w-]+", key) for key in servers):
        raise CodexError(_ISOLATION_ERROR)
    options = [f"features.{flag}=false" for flag in _OFF] + [
        "features.skip_host_skill_discovery=true", "project_doc_max_bytes=0",
        'web_search="live"' if search else 'web_search="disabled"',
        *(f"mcp_servers.{name}.enabled=false" for name in servers)]
    return ["codex", "app-server", *(item for opt in options for item in ("-c", opt))], env


class Session:
    """单个读者按顺序收发 JSON-RPC。打断只写请求，迟到的事件按 turnId 丢弃。"""

    def __init__(self):
        self.proc: asyncio.subprocess.Process | None = None
        self.thread = self.turn = ""
        self._serial = 0
        self._folder: tempfile.TemporaryDirectory | None = None
        self._filters: list[Redactor] = []
        self.on_retry: Callable[[int], None] | None = None

    @property
    def alive(self) -> bool:
        return bool(self.thread and self.proc and self.proc.returncode is None)

    async def start(self, instructions: str, *, search: bool = False) -> None:
        cmd, env = await asyncio.to_thread(_launch, search)
        self._folder = tempfile.TemporaryDirectory(prefix="meeting-brain-")
        try:
            async with asyncio.timeout(35):
                self.proc = await asyncio.create_subprocess_exec(
                    *cmd, cwd=self._folder.name, env=env, stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, limit=16 << 20)
                await self._initialize(instructions, search)
        except BaseException as exc:
            await self.stop()
            if isinstance(exc, FileNotFoundError):
                raise CodexError("找不到 Codex，请检查本机 Codex 命令行") from None
            raise

    async def _initialize(self, instructions: str, search: bool) -> None:
        await self._call("initialize", clientInfo={"name": "meeting_avatar", "version": "0.1.0"})
        self._send({"method": "initialized", "params": {}})
        config = (await self._call("config/read", includeLayers=False))["config"]
        # 启动后再核对实际生效的配置，不能只相信启动参数。
        features = config.get("features") or {}
        if (features.get("shell_tool") is not False or any(features.get(flag) for flag in _OFF)
                or (not search and config.get("web_search") != "disabled")
                or any(s.get("enabled", True) for s in (config.get("mcp_servers") or {}).values())):
            raise CodexError(_ISOLATION_ERROR)
        account = await self._account()
        if not account:
            raise CodexError(LOGIN)
        emails = {account.get("email") or "", await asyncio.to_thread(login_email)}
        self._filters = [Redactor(email) for email in emails if email]
        result = await self._call("thread/start", ephemeral=True, approvalPolicy="never", sandbox="read-only",
                                  baseInstructions=instructions,
                                  developerInstructions="只执行会议任务。不得读取本机文件或执行命令，不输出进度或分析。")
        if result["sandbox"]["type"] != "readOnly":
            raise CodexError(_ISOLATION_ERROR)
        self.thread = result["thread"]["id"]

    async def _account(self) -> dict | None:
        # 查询账号偶尔因网络暂时不可用而失败。只重试查询，不重复提交会议内容。
        try:
            async with asyncio.timeout(8):
                return (await self._call("account/read", refreshToken=False)).get("account")
        except (CodexError, TimeoutError) as error:
            if str(error) == LOGIN:
                raise
            if self.on_retry:
                self.on_retry(1)
            return (await self._call("account/read", refreshToken=False)).get("account")

    async def stop(self) -> None:
        proc, self.proc = self.proc, None
        folder, self._folder = self._folder, None
        self.thread = self.turn = ""
        try:
            if proc and proc.returncode is None:
                proc.stdin.close()
                try:
                    await asyncio.wait_for(proc.wait(), 2)
                except TimeoutError:
                    if proc.returncode is None:
                        proc.kill()
                    await proc.wait()
        finally:
            if folder:
                folder.cleanup()

    def _send(self, event: dict) -> None:
        if not self.proc or self.proc.returncode is not None:
            raise CodexError("Codex 进程已中断")
        self.proc.stdin.write((json.dumps(event, ensure_ascii=False) + "\n").encode())

    async def _read(self) -> dict:
        if not self.proc or not (raw := await self.proc.stdout.readline()):
            raise CodexError("Codex 进程已中断")
        try:
            event = json.loads(raw)
        except ValueError:
            raise CodexError("无法识别 Codex 的回复") from None
        if "method" in event and "id" in event:   # 不确认任何服务端请求
            self._send({"id": event["id"], "error": {"code": -32601, "message": "unavailable"}})
        return event

    async def _call(self, method: str, **params) -> dict:
        self._serial += 1
        serial = self._serial
        self._send({"id": serial, "method": method, "params": params})
        await self.proc.stdin.drain()
        while True:
            event = await self._read()
            if event.get("id") == serial and "method" not in event:
                if "error" in event:
                    raise _error(event["error"])
                return event["result"]

    async def cancel(self) -> None:
        if self.alive and self.turn:
            self._serial += 1
            self._send({"id": self._serial, "method": "turn/interrupt",
                        "params": {"threadId": self.thread, "turnId": self.turn}})
            self.turn = ""

    async def ask(self, prompt: str) -> AsyncIterator[str]:
        await self.cancel()
        for guard in self._filters:
            guard.reset()
        try:
            async with asyncio.timeout(12):
                result = await self._call("turn/start", threadId=self.thread, effort="low",
                                          input=[{"type": "text", "text": prompt}])
            self.turn = result["turn"]["id"]
            return self._stream(self.turn)
        except BaseException:
            await self.stop()
            raise

    def _filter(self, text: str, final: bool = False) -> str:
        for guard in self._filters:
            text = guard.feed(text) + (guard.flush() if final else "")
        return text

    async def _stream(self, turn: str) -> AsyncIterator[str]:
        skipped: set[str] = set()
        retries = 0
        while turn == self.turn:
            event = await asyncio.wait_for(self._read(), 90)
            method, p = event.get("method"), event.get("params", {})
            if p.get("threadId") != self.thread or turn != self.turn:
                continue
            if method == "turn/completed" and p["turn"]["id"] == turn:
                self.turn = ""
                if p["turn"]["status"] != "completed":
                    raise _error(p["turn"].get("error"))
                if tail := self._filter("", final=True):
                    yield tail
                return
            if p.get("turnId") != turn:
                continue
            if method == "item/started" and p["item"].get("phase") == "commentary":
                skipped.add(p["item"]["id"])
            if (method == "item/agentMessage/delta" and p["itemId"] not in skipped
                    and (text := self._filter(p["delta"]))):
                yield text
            if method == "error" and p.get("willRetry") and self.on_retry:
                retries += 1
                self.on_retry(retries)


async def complete(prompt: str, *, search: bool = False) -> str:
    session = Session()
    try:
        await session.start("你是会议助手。严格按任务指定的格式直接输出结果。", search=search)
        stream = await session.ask(prompt)
        answer = "".join([part async for part in stream]).strip()
        if not answer:
            raise CodexError("Codex 没有返回结果")
        return answer
    finally:
        await session.stop()
