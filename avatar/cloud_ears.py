"""散会后通过云坊或阿里云百炼调用 qwen3-asr-flash 整段重认。

实测（2026-12-14，`workspace/vendor-test` 公开会议录音，见录音路线图结论区）：三人抢话那段错字率
31.6%→17.6%（腾讯会议 25.7%、飞书妙记 26.1%）。按我们的断句一句句交给它只到 27.4%：
整段给它，断句漏掉的抢话它也听得到。所以这里按「块」认（一块不超过 BLOCK 秒），认出的字再按和
本机逐句结果的对齐，分回会上那几句（spread）——说话人、时刻都还是会上的。

只在主人打开设置里的开关、填了所选服务商的密钥时用。「不给智能体看」的会不上传。
这是重新识别，不是改字（改字只在整理稿里做）。
"""
from __future__ import annotations

import base64
import io
import logging
import os
import re
import tempfile
import wave
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from .config import WORKSPACE

log = logging.getLogger("avatar.cloud_ears")

URL = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
MODEL = "qwen3-asr-flash"
KEY_FILE = WORKSPACE / "dashscope_key.txt"
YUNFANG_KEY_FILE = WORKSPACE / "yunfang_key.txt"
YUNFANG_URL = "https://airouter.ickey.com.cn/v1/chat/completions"
BLOCK = 170.0       # 一块最长这么多秒（接口一次最多收 3 分钟）
GAP = 20.0          # 两句之间停了这么久，另起一块（没人说话的声音不用传）
KEEP = 0.5          # 云端认出的字不到会上的这个比例，这块不用（多半是接口出了岔子）
_PUNCT = set("，。？！、；：,.?!;:…“”\"'‘’（）() ")


class UploadStopped(Exception):
    """用户撤回了上传许可。"""


class CloudError(Exception):
    """云端没认成。message 是给人看的话。"""


# ---------- 密钥 ----------
@dataclass(frozen=True)
class Service:
    name: str
    url: str
    env: str
    path: Path


def service(provider: str) -> Service:
    """地址和凭据来源成对固定，不接受外部传入的地址。"""
    if provider == "yunfang":
        return Service("云坊", YUNFANG_URL, "AIROUTER_API_KEY", YUNFANG_KEY_FILE)
    if provider == "bailian":
        return Service("百炼", URL, "DASHSCOPE_API_KEY", KEY_FILE)
    raise ValueError("未知的云端重听服务商")


def env_key(provider: str = "bailian") -> str:
    return os.environ.get(service(provider).env, "").strip()


def key(provider: str = "bailian") -> str:
    """只读所选服务商的密钥，环境变量优先。"""
    env = env_key(provider)
    if env:
        return env
    try:
        for line in service(provider).path.read_text(encoding="utf-8-sig").splitlines():
            if line.strip() and not line.startswith("#"):
                return line.strip()
    except OSError:
        pass
    return ""


def save_key(value: str, provider: str = "bailian") -> None:
    """存密钥（只有自己能读）。空的就删掉。"""
    path = service(provider).path
    if not value:
        path.unlink(missing_ok=True)
        return
    value = value.strip()
    if value.startswith("#") or not re.fullmatch(r"[\x21-\x7e]{8,200}", value):
        raise ValueError("密钥格式不对")
    path.parent.mkdir(parents=True, exist_ok=True)
    # 临时文件创建时就只有本人可读写。写完再替换，保存失败仍能用原来的密钥。
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with tmp:
            tmp.write((value + "\n").encode("utf-8"))
        os.replace(tmp.name, path)
    except OSError:
        os.unlink(tmp.name)
        raise


# ---------- 分块 ----------
@dataclass
class Block:
    line_ids: list[int]
    channel: str
    start: float
    end: float
    texts: list[str] = field(default_factory=list)      # 会上认出的，一句一项


def blocks(lines, channel_of: dict[int, str], limit: float = BLOCK, gap: float = GAP) -> list[Block]:
    """会议记录按录音切成几块：同一路声音、中间没有数字人说话或打字、停顿不超过 gap、一块不超过 limit 秒。
    lines 是 Meeting.lines。"""
    out: list[Block] = []
    cur: Block | None = None
    for line in lines:
        ch = channel_of.get(line.id)
        if not (line.who == "human" and line.at is not None and not line.off and ch is not None):
            cur = None
            continue
        end = line.at + (line.seconds or 0.0)
        if cur is not None and ch == cur.channel and line.at - cur.end <= gap and end - cur.start <= limit:
            cur.line_ids.append(line.id)
            cur.texts.append(line.text)
            cur.end = max(cur.end, end)
        else:
            cur = Block([line.id], ch, line.at, end, [line.text])
            out.append(cur)
    return out


# ---------- 分回每一句 ----------
def _bare(text: str) -> str:
    return "".join(c for c in text if c not in _PUNCT)


def spread(texts: list[str], again: str) -> list[str]:
    """云端整块认出的 again 按字对齐到会上逐句的 texts，切回同样多句。

    对齐用编辑距离（标点不算）：对上的字（一样的或认得不一样的）归那个字原来所在的那一句；
    会上没认出、云端多出来的字归前一个对上的字那一句（开头的归第一句）；标点跟着前一个字走。
    某句一个字都没分到，就是空的（调用方留会上的）。"""
    local = [(c, i) for i, t in enumerate(texts) for c in _bare(t)]
    toks = [c for c in again if not c.isspace()]
    cloud = [k for k, c in enumerate(toks) if c not in _PUNCT]
    n, m = len(local), len(cloud)
    owner = [0] * len(toks)
    if n and m:
        prev = list(range(m + 1))
        back = bytearray((n + 1) * (m + 1))                 # 0 对角 1 上（会上多的） 2 左（云端多的）
        for j in range(1, m + 1):
            back[j] = 2
        for i in range(1, n + 1):
            cur = [i] + [0] * m
            a = local[i - 1][0]
            row = i * (m + 1)
            back[row] = 1
            for j in range(1, m + 1):
                d = prev[j - 1] + (a != toks[cloud[j - 1]])
                u = prev[j] + 1
                l = cur[j - 1] + 1
                if d <= u and d <= l:
                    cur[j] = d
                elif u <= l:
                    cur[j], back[row + j] = u, 1
                else:
                    cur[j], back[row + j] = l, 2
            prev = cur
        line_of = [None] * m                                # 每个云端的字归哪一句；云端多出来的先空着
        i, j = n, m
        while i or j:
            b = back[i * (m + 1) + j]
            if i and j and b == 0:
                line_of[j - 1] = local[i - 1][1]
                i, j = i - 1, j - 1
            elif i and (b == 1 or not j):
                i -= 1
            else:
                j -= 1
        last = next((x for x in line_of if x is not None), 0)
        for j in range(m):
            if line_of[j] is None:
                line_of[j] = last
            last = line_of[j]
        k = 0
        cur_line = line_of[0] if m else 0
        for t in range(len(toks)):
            if k < m and cloud[k] == t:
                cur_line = line_of[k]
                k += 1
            owner[t] = cur_line
    out = [""] * len(texts)
    if not texts:
        return out
    for t, c in enumerate(toks):
        out[owner[t] if m else 0] += c
    return [o.lstrip("".join(_PUNCT)) if _bare(o) else "" for o in out]


def usable(texts: list[str], again: str) -> bool:
    """整块的结果能不能用：字数不能比会上少太多。"""
    live = len(_bare("".join(texts)))
    return bool(_bare(again)) and len(_bare(again)) >= KEEP * live


# ---------- 调接口 ----------
def wav_of(pcm: bytes, rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def context_of(words: dict[str, str], limit: int = 1500) -> str:
    """交给它当背景的常用词（人名、公司名、行话）：它自己按上下文决定用不用，不是照读音替换。"""
    text = "、".join(words)
    return ("会上可能出现的人名、公司名和行话：" + text[:limit]) if text else ""


async def recognize(client: httpx.AsyncClient, pcm: bytes, context: str = "", api_key: str | None = None,
                    retries: int = 4, *, provider: str = "bailian",
                    allowed: Callable[[], Awaitable[bool]] | None = None) -> str:
    """一段 16k 单声道 PCM 交给云端认，返回文字。限流就等一等再试；认不成抛 CloudError。"""
    import asyncio
    target = service(provider)
    api_key = api_key or key(provider)
    if not api_key:
        raise CloudError(f"还没填{target.name}的密钥")
    body = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": [{"type": "text", "text": context}]},
            {"role": "user", "content": [{"type": "input_audio", "input_audio": {
                "data": "data:audio/wav;base64," + base64.b64encode(wav_of(pcm)).decode()}}]},
        ],
        "stream": False,
        "asr_options": {"language": "zh", "enable_itn": False},
    }
    for attempt in range(retries + 1):
        if attempt and allowed and not await allowed():
            raise UploadStopped
        try:
            r = await client.post(target.url, json=body, headers={"Authorization": f"Bearer {api_key}"}, timeout=120)
        except httpx.HTTPError as e:
            if attempt == retries:
                raise CloudError(f"连不上{target.name}") from e
            await asyncio.sleep(3 * (attempt + 1))
            continue
        if r.status_code == 200:
            try:
                return r.json()["choices"][0]["message"]["content"] or ""
            except (ValueError, KeyError, IndexError, TypeError) as e:
                raise CloudError(f"{target.name}返回的结果看不懂") from e
        if r.status_code in (401, 403):
            raise CloudError(f"{target.name}的密钥不对，或者没开通这个模型")
        if r.status_code == 429 or r.status_code >= 500:
            if attempt < retries:
                await asyncio.sleep(3 * (attempt + 1))
                continue
            raise CloudError(f"{target.name}这会儿太忙")
        log.warning("云端听写返回 %s", r.status_code)
        raise CloudError(f"{target.name}没认成")
    raise CloudError(f"{target.name}没认成")
