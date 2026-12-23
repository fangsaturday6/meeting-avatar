"""散会后用云端大模型听写整段重认（cloud_ears.py）。不连网：接口用假的。"""
import json
import os

import httpx
import pytest

from avatar import cloud_ears
from avatar.api import Hub
from avatar.archive import Archive
from avatar.cloud_ears import blocks, spread, usable
from avatar.config import Settings
from avatar.meeting import Line
from avatar.recorder import AudioStore
from tests.fakes import FakeBrain, FakeMouth, FakeWorker


def heard(id, at, seconds, speaker=1, text="", who="human"):
    return Line(id=id, t=0.0, who=who, text=text or f"第{id}句", speaker_id=speaker, at=at, seconds=seconds)


@pytest.fixture(autouse=True)
def no_real_key(monkeypatch, tmp_path):
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    monkeypatch.setattr(cloud_ears, "KEY_FILE", tmp_path / "dashscope_key.txt")


# ---------- 分块 ----------
def test_blocks_follow_one_channel_and_stop_at_the_bot_and_long_pauses():
    lines = [heard(1, 0.0, 3.0), heard(2, 3.5, 2.0, speaker=2),          # 换人不断开：整块交给它听
             Line(id=3, t=0, who="bot", text="好的"),                     # 它说了话：断开
             heard(4, 10.0, 2.0), heard(5, 40.0, 2.0),                    # 停了 28 秒：断开
             heard(6, 43.0, 2.0), heard(7, 46.0, 2.0)]                    # 7 是系统声音那一路
    channel = {i: "mic" for i in range(1, 8)}
    channel[7] = "system"
    assert [(b.line_ids, b.channel, b.start, b.end) for b in blocks(lines, channel)] == [
        ([1, 2], "mic", 0.0, 5.5), ([4], "mic", 10.0, 12.0), ([5, 6], "mic", 40.0, 45.0), ([7], "system", 46.0, 48.0)]


def test_a_block_is_never_longer_than_the_limit():
    lines = [heard(i, i * 10.0, 9.0) for i in range(1, 40)]
    bs = blocks(lines, {i: "mic" for i in range(1, 40)}, limit=170)
    assert all(b.end - b.start <= 170 for b in bs) and sum(len(b.line_ids) for b in bs) == 39


def test_off_the_record_and_typed_lines_are_not_sent():
    off = heard(2, 3.0, 2.0)
    off.off = True
    lines = [heard(1, 0.0, 2.0), off, heard(3, 6.0, 2.0), heard(4, None, 0.0)]
    assert [b.line_ids for b in blocks(lines, {1: "mic", 2: "mic", 3: "mic", 4: "mic"})] == [[1], [3]]


# ---------- 分回每一句 ----------
def test_cloud_words_go_back_to_the_lines_they_were_heard_in():
    texts = ["其可也是一块。", "我说福意错。", "招聘的待遇也需要提升啊。"]
    again = "服务可能也是一块吧，那个福利也不错。招聘的待遇也需要提升吧。"
    assert spread(texts, again) == ["服务可能也是一块吧，", "那个福利也不错。", "招聘的待遇也需要提升吧。"]


def test_words_the_live_pass_missed_join_the_line_before_them():
    assert spread(["今天先说", "预算"], "今天先说一下招聘，再说预算。") == ["今天先说一下招聘，再说", "预算。"]
    assert spread(["预算"], "嗯，预算") == ["嗯，预算"]


def test_a_line_the_cloud_did_not_hear_comes_back_empty():
    assert spread(["好的", "啊啊啊啊", "下周交"], "好的，下周交。") == ["好的，", "", "下周交。"]
    assert spread(["第一句"], "") == [""]
    assert spread([], "多出来的") == []


def test_a_block_that_lost_most_of_its_words_is_not_used():
    assert usable(["我们下周把报价发给客户"], "我们下周把报价发给客户。")
    assert not usable(["我们下周把报价发给客户"], "嗯。")
    assert not usable(["我们下周把报价发给客户"], "")


# ---------- 密钥 ----------
def test_key_is_stored_only_for_the_owner_and_can_be_removed(monkeypatch):
    assert cloud_ears.key() == ""
    cloud_ears.save_key("  sk-abcdef123456  ")
    assert cloud_ears.key() == "sk-abcdef123456"
    if os.name == "posix":
        assert oct(cloud_ears.KEY_FILE.stat().st_mode & 0o777) == "0o600"
    with pytest.raises(ValueError):
        cloud_ears.save_key("短")
    cloud_ears.save_key("")
    assert cloud_ears.key() == ""
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-from-env")
    assert cloud_ears.key() == "sk-from-env"


def test_glossary_goes_along_as_context():
    assert cloud_ears.context_of({}) == ""
    assert "回价、云策ERP" in cloud_ears.context_of({"回价": "供应商回复的报价", "云策ERP": ""})


# ---------- 调接口 ----------
def fake_client(responses: list, seen: list | None = None):
    def handle(request: httpx.Request):
        if seen is not None:
            seen.append(json.loads(request.content))
        status, body = responses.pop(0)
        return httpx.Response(status, json=body)
    return httpx.AsyncClient(transport=httpx.MockTransport(handle))


def answer(text):
    return 200, {"choices": [{"message": {"content": text}}]}


async def test_recognize_sends_the_audio_and_context(monkeypatch):
    monkeypatch.setattr("asyncio.sleep", _no_sleep)
    seen = []
    async with fake_client([(429, {}), answer("你好")], seen) as c:
        assert await cloud_ears.recognize(c, b"\0\0" * 1600, "常用词：回价", api_key="sk-x") == "你好"
    body = seen[-1]
    assert body["model"] == "qwen3-asr-flash" and body["messages"][0]["content"][0]["text"] == "常用词：回价"
    assert body["messages"][1]["content"][0]["input_audio"]["data"].startswith("data:audio/wav;base64,")


async def test_recognize_says_what_went_wrong_in_plain_words(monkeypatch):
    monkeypatch.setattr("asyncio.sleep", _no_sleep)
    async with fake_client([(401, {"error": {}})]) as c:
        with pytest.raises(cloud_ears.CloudError, match="密钥"):
            await cloud_ears.recognize(c, b"\0\0", api_key="sk-x")
    async with fake_client([(429, {})] * 5) as c:
        with pytest.raises(cloud_ears.CloudError, match="太忙"):
            await cloud_ears.recognize(c, b"\0\0", api_key="sk-x")
    async with fake_client([]) as c:
        with pytest.raises(cloud_ears.CloudError, match="密钥"):
            await cloud_ears.recognize(c, b"\0\0")            # 没填密钥


async def _no_sleep(_s):
    return None


# ---------- 散会后接在一起 ----------
@pytest.fixture
def hub(tmp_path):
    h = Hub(settings=Settings(), brain=FakeBrain([]), mouth=FakeMouth(), worker=FakeWorker(),
            save_settings=False, archive=Archive(tmp_path), audio_store=AudioStore(tmp_path / "audio"))
    m = h.meeting
    m.record_id = "2026-12-14_100000"
    m.lines = [heard(1, 0.0, 2.0, text="其可也是一块。"), heard(2, 2.5, 2.0, text="我说福意错。"),
               heard(3, 5.0, 3.0, speaker=2, text="招聘的待遇也需要提升啊。")]
    h.audio_store.clip = lambda mid, a, b, ch="mic": b"\0\0" * int((b - a) * 16000)

    async def channel_of(mid, m):
        return {1: "mic", 2: "mic", 3: "mic"}
    h._channel_of = channel_of
    h.settings.cloud_rehear = True
    cloud_ears.save_key("sk-test-123456")
    return h


async def test_cloud_rehear_replaces_the_words_and_joins_one_persons_fragments(hub, monkeypatch):
    async def recognize(client, pcm, context="", api_key=None, *, allowed=None):
        return "服务可能也是一块吧，那个福利也不错。招聘的待遇也需要提升吧。"
    monkeypatch.setattr(cloud_ears, "recognize", recognize)
    assert await hub.cloud_rehear() == 2
    assert [(l.id, l.speaker_id, l.text) for l in hub.meeting.lines] == [
        (1, 1, "服务可能也是一块吧，那个福利也不错。"), (3, 2, "招聘的待遇也需要提升吧。")]


async def test_cloud_rehear_is_skipped_when_off_private_or_without_a_key(hub, monkeypatch):
    calls = []

    async def recognize(*a, **k):
        calls.append(1)
        return "不该被调用"
    monkeypatch.setattr(cloud_ears, "recognize", recognize)
    hub.settings.cloud_rehear = False
    assert await hub.cloud_rehear() is None
    hub.settings.cloud_rehear = True
    hub.meeting.private = True                      # 「不给智能体看」的会不上传
    assert await hub.cloud_rehear() is None
    hub.meeting.private = False
    cloud_ears.save_key("")
    assert await hub.cloud_rehear() is None
    assert hub.cloud_state() == {"has_key": False, "source": "", "error": "还没填百炼的密钥"}
    assert calls == [] and hub.meeting.lines[0].text == "其可也是一块。"


async def test_when_the_cloud_fails_the_local_rehear_takes_over(hub, monkeypatch):
    async def recognize(*a, **k):
        raise cloud_ears.CloudError("百炼的密钥不对，或者没开通这个模型")
    monkeypatch.setattr(cloud_ears, "recognize", recognize)
    local = []

    async def rehear(m=None):
        local.append(1)
        return 0
    hub.rehear = rehear
    hub.make_minutes = lambda mid: None
    await hub.after_meeting(hub.meeting.record_id)
    assert local == [1] and hub.cloud_state()["error"] == "百炼的密钥不对，或者没开通这个模型"
    assert hub.meeting.lines[0].text == "其可也是一块。"


@pytest.mark.parametrize("change", ["private", "disabled", "archived", "removed", "replaced"])
async def test_cloud_rechecks_before_next_block(hub, monkeypatch, change):
    from copy import copy
    m = hub.meeting if change != "archived" else copy(hub.meeting)
    m.lines = [heard(1, 0.0, 2.0), heard(2, 40.0, 3.0)]
    sent = []
    monkeypatch.setattr(hub.archive, "meta", lambda mid: {"private": bool(sent)})

    async def recognize(*args, **kwargs):
        sent.append(1)
        if change == "private":
            hub.meeting.private = True
        if change == "disabled":
            hub.settings.cloud_rehear = False
        if change in ("removed", "replaced"):
            cloud_ears.save_key("" if change == "removed" else "new-test-key")
        return ""

    monkeypatch.setattr(cloud_ears, "recognize", recognize)
    await hub.cloud_rehear(m)
    assert len(sent) == 1


async def test_retry_checks_permission_again(monkeypatch):
    monkeypatch.setattr("asyncio.sleep", _no_sleep)
    seen = []

    async def allowed():
        return not seen

    async with fake_client([(429, {}), answer("你好")], seen) as client:
        with pytest.raises(cloud_ears.UploadStopped):
            await cloud_ears.recognize(client, b"\0\0", api_key="fake", allowed=allowed)
    assert len(seen) == 1


def test_failed_replacement_keeps_original_key(monkeypatch):
    cloud_ears.save_key("original-example")

    def fail(*args):
        raise OSError("write failed")

    monkeypatch.setattr(cloud_ears.os, "replace", fail)
    with pytest.raises(OSError):
        cloud_ears.save_key("replacement-example")
    assert cloud_ears.key() == "original-example"
    assert list(cloud_ears.KEY_FILE.parent.iterdir()) == [cloud_ears.KEY_FILE]
