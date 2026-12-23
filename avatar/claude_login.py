"""本机 claude 的登录。

`claude auth login` 的登录放在钥匙串里，令牌几个小时就要续期，续期令牌作废了（好几个进程同时续期、
续期时正好断网）就会掉线，每一轮都报「OAuth session expired」。`claude setup-token` 给的长期令牌
能用一年，不用续期，但命令行只从环境变量 CLAUDE_CODE_OAUTH_TOKEN 读它；后台是从图形界面启动的，
拿不到终端里配的环境变量，所以存在 workspace/claude_token.txt，起 claude 进程时带上（见 env）。
"""

from __future__ import annotations

import os
import re

from .config import WORKSPACE, child_env

ENV = "CLAUDE_CODE_OAUTH_TOKEN"
TOKEN_FILE = WORKSPACE / "claude_token.txt"
# 给人看的那句：大脑、纪要、派工因为登录失败没做成时都用它，界面也靠「登录过期」四个字认
EXPIRED = "Claude 登录过期了，到设置里填长期令牌"
_LOGIN_FAIL = re.compile(r"failed to authenticate|oauth|authentication_error|invalid api key|"
                         r"/login|not logged in|\b401\b|登录过期", re.IGNORECASE)


def token() -> str:
    """长期令牌：先看环境变量，再看 workspace/claude_token.txt。没有就是空的（那就用钥匙串里的登录）。"""
    env = os.environ.get(ENV, "").strip()
    if env:
        return env
    try:
        for line in TOKEN_FILE.read_text(encoding="utf-8-sig").splitlines():
            if line.strip() and not line.startswith("#"):
                return line.strip()
    except OSError:
        pass
    return ""


def save_token(value: str) -> None:
    """存长期令牌（只有自己能读）。空的就删掉，回到钥匙串里的登录。"""
    value = value.strip()
    if not value:
        TOKEN_FILE.unlink(missing_ok=True)
        return
    if value.startswith("sk-ant-api"):
        raise ValueError("这是 API 密钥，不是长期令牌：在终端运行 claude setup-token 拿令牌")
    if not re.fullmatch(r"[\x21-\x7e]{20,400}", value):
        raise ValueError("令牌格式不对")
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_text(value + "\n", encoding="utf-8")
    TOKEN_FILE.chmod(0o600)


def env() -> dict:
    """起 claude 进程用的环境：child_env（带代理）再带上长期令牌。读盘，事件循环里用 asyncio.to_thread 调。"""
    e = child_env()
    t = token()
    if t:
        e[ENV] = t
    return e


def is_login_error(text: str) -> bool:
    """claude 报的错是不是登录问题（登录过期、令牌不对），而不是网络。"""
    return bool(text) and bool(_LOGIN_FAIL.search(text))


def check(model: str, timeout: float = 40) -> str:
    """拿现在的登录问 claude 一句最短的话，看能不能用。返回 ok / login（登录不对）/ unknown（网络等别的原因，判断不了）。

    会花一次最小的调用和几秒钟：只在刚填了令牌时跑。阻塞，事件循环里用 asyncio.to_thread 调。
    """
    import json
    import subprocess
    cmd = ["claude", "-p", "只回答一个字：好", "--output-format", "json", "--tools", "",
           "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence"]
    if model:
        cmd += ["--model", model]
    try:
        r = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout, env=env(), check=False,
                           stdin=subprocess.DEVNULL, cwd=str(WORKSPACE))
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    try:
        out = json.loads(r.stdout)
    except ValueError:
        out = {}
    text = f"{out.get('result') or ''} {r.stderr[-300:]}"
    if out and not out.get("is_error"):
        return "ok"
    return "login" if is_login_error(text) else "unknown"
