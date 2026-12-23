"""主人说了「这场有几个人」之后，拿存下来的录音重新分一次是谁说的：从磁盘上把一场会还原成逐句的样子，分完再写回去。

自动估人数的门槛只能取一个折中：屋里收音时不同人的声纹也很像，五个人抢着说的会会被并成两位
（2026-12-22 一场）；调高了，两个人的会又会被拆成好几位。人数由主人给，就不用猜了。

散会后的记录文件是并过段、去过语气词的，拆不回逐句；逐句的识别结果在 heard.jsonl 里，所以：
听来的话按 heard.jsonl 重建，数字人自己说的、旁注、打字的发言从记录文件里照搬。
"""
from __future__ import annotations

import re
import time

from .archive import _epoch, dialogue_of, render
from .config import Settings
from .meeting import Line, Meeting
from .speakers import SpeakerBook

_ROW = re.compile(r"\[(\d\d):(\d\d):(\d\d)\] ([^：]+)：(.*?)(（被打断）)?")
_NUMBERED = re.compile(r"说话人(\d+)")
_TASKS = "\n## 后台任务\n"
SLACK = 3.0     # 记录里的时刻只到秒，识别还要一会儿：差这么多秒以内算同一句


def head_of(text: str) -> dict[str, str]:
    head = text.partition("\n---\n")[0].splitlines()[1:]
    return {k.strip(): v.strip() for k, _, v in (l.partition(":") for l in head)}


def _paragraphs(text: str, started: float) -> list[tuple[float, str, str, bool]]:
    """记录里「对话」一节的每一段：(时刻, 谁, 文字, 被打断)。过了零点的算第二天。"""
    day = time.localtime(started)
    midnight = time.mktime((day.tm_year, day.tm_mon, day.tm_mday, 0, 0, 0, 0, 0, -1))
    out = []
    for row in dialogue_of(text).partition(_TASKS)[0].splitlines():
        if m := _ROW.fullmatch(row.strip()):
            t = midnight + int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3])
            out.append((t + 86400 if t < started - 43200 else t, m[4], m[5], bool(m[6])))
    return out


def _book(names: list[str]) -> SpeakerBook:
    """按名字重建说话人名册。「说话人3」还是 3 号，新来的编号从后面接，不会重名。"""
    book = SpeakerBook()
    numbers = [int(m[1]) for n in names if (m := _NUMBERED.fullmatch(n))]
    book._next = max(numbers, default=0) + 1
    for name in names:
        m = _NUMBERED.fullmatch(name)
        if m:
            after, book._next = book._next, int(m[1])
            book._new(name)
            book._next = after
        else:
            book._new(name)
    return book


def _typed(said: list[tuple[float, str, str, bool]], heard: str) -> set[str]:
    """打字发言的人：起了名字、说的话在识别结果里几乎都找不到。记录文件没写哪句是打字的，只能这样认；
    光看时刻不行——别人说着话的时候也能打字。"""
    pairs = lambda s: [a + b for a, b in zip(s, s[1:]) if a.isalnum() and b.isalnum()]      # noqa: E731
    known = set(pairs(heard))
    words: dict[str, list[str]] = {}
    for _t, who, text, _cut in said:
        if not _NUMBERED.fullmatch(who):
            words.setdefault(who, []).extend(pairs(text))
    return {who for who, ps in words.items() if sum(p in known for p in ps) < 0.3 * max(1, len(ps))}


def rebuild(text: str, rows: list[tuple[str, dict]], wall: dict[str, float]) -> Meeting | None:
    """记录文件 + 逐句识别结果 → 一场没有存档、不发事件的会。rows：[(哪一路声音, 那一行)]；
    wall：每一路录音是几点开始的。对不上时刻、没有听来的话时返回 None。"""
    head = head_of(text)
    started = _epoch(head.get("started"))
    rows = [(ch, r) for ch, r in rows if r.get("line_id") and r.get("at") is not None and ch in wall]
    if not started or not rows:
        return None
    bot = head.get("bot", "")
    paras = _paragraphs(text, started)
    said = [p for p in paras if p[1] not in (bot, "旁注")]
    typed = _typed(said, "\n".join(r.get("text", "") for _ch, r in rows))
    m = Meeting(Settings(name=bot, owner=head.get("owner", ""), topic=head.get("topic", "")))
    m.record_id, m.started_at, m.ended_at = head.get("id", ""), started, _epoch(head.get("ended"))
    m.private = head.get("private") == "yes"
    m.speakers = _book(list(dict.fromkeys(p[1] for p in said)))
    ids = {sp.name: sp.id for sp in m.speakers.speakers.values()}

    said = [p for p in said if p[1] not in typed]
    spans = []
    for ch, r in rows:
        begin = wall[ch] + r["at"]
        end = begin + (r.get("seconds") or 0.0)
        spans.append((begin, end))
        # 原来记在谁名下：这句说完之前最近的那一段。只用来让新分出来的人尽量沿用原来的名字
        near = [p for p in said if p[0] <= end + SLACK]
        name = near[-1][1] if near else said[0][1] if said else ""
        m.lines.append(Line(id=r["line_id"], t=end, who="human", text=r.get("text", ""), speaker_id=ids.get(name),
                            speaker=name, seconds=r.get("seconds") or 0.0, at=r["at"]))
    m._line_id = max(l.id for l in m.lines)
    for t, who, words, cut in paras:
        human = who not in (bot, "旁注")
        if human and who not in typed and any(a - SLACK <= t <= b + SLACK for a, b in spans):
            continue                                    # 听来的，上面已经有了
        m._line_id += 1
        m.lines.append(Line(id=m._line_id, t=t, who="human" if human else "bot" if who == bot else "note", text=words,
                            speaker_id=ids.get(who) if human else None, speaker="" if who == "旁注" else who, cut=cut))
    m.lines.sort(key=lambda l: l.t)
    return m


def written_back(text: str, m: Meeting) -> str:
    """把重新分好的对话写回记录：换掉对话和说话人名单，去掉旧的整理稿（里面的人是旧的）；纪要、后台任务原样留着。"""
    fresh = render(m)
    now = head_of(fresh)
    head, sep, rest = text.partition("\n---\n")
    keep = [l for l in head.splitlines() if l.partition(":")[0].strip() not in ("speakers", "lines", "people")]
    keep += [f"{k}: {now[k]}" for k in ("speakers", "lines", "people")]
    before, mark, after = rest.partition("\n## 对话\n")
    before = before.partition("\n## 整理稿\n")[0].rstrip("\n") + "\n"
    tasks = after.partition(_TASKS)
    return "\n".join(keep) + sep + before + mark + "\n" + dialogue_of(fresh) + "\n" + (tasks[1] + tasks[2] if tasks[1] else "")
