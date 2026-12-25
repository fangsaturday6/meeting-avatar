import asyncio
import json
import struct
import re
import time

import pytest
from starlette.testclient import TestClient

from avatar.api import Hub, create_app
from avatar.archive import Archive
from avatar.config import Settings
from avatar.recorder import AudioStore
from tests.fakes import FakeBrain, FakeMouth, FakeWorker


@pytest.fixture
def client(monkeypatch, tmp_path):
    from avatar import glossary, models
    monkeypatch.setattr(glossary, "GLOSSARY_FILE", tmp_path / "glossary.txt")
    monkeypatch.setattr(models, "missing", lambda include_optional=True: [models.ASR])  # 测试里不加载模型
    s = Settings(); s.gap = 0.02; s.silence_nudge = 0.0; s.announce = False
    hub = Hub(settings=s, brain=FakeBrain(["先做登录吧。", "[静]"]), mouth=FakeMouth(),
              worker=FakeWorker(), save_settings=False, archive=Archive(tmp_path),
              audio_store=AudioStore(tmp_path / "audio"))
    hub.meeting.save_delay = 0.01
    with TestClient(create_app(hub)) as c:
        c.hub = hub
        yield c


def wait_for(client, cond, tries=200):
    import time
    for _ in range(tries):
        st = client.get("/api/state").json()
        if cond(st):
            return st
        time.sleep(0.01)
    raise AssertionError("等待超时")


def test_state_before_meeting(client):
    st = client.get("/api/state").json()
    assert st["app"] == "meeting-avatar"           # 桌面应用靠它认出自家后台（app/backend.js）
    assert st["status"] == "off" and st["settings"]["name"] == "小克"
    assert "local" in st["voices"] and st["task_kinds"] == ["查资料", "查代码", "查会议", "做设计"]
    assert st["ready"] == {"ears": False, "speakers": False, "local_voice": False}


def test_actions_require_meeting(client):
    for path, body in [("/api/utterance", {"speaker": "张三", "text": "你好"}), ("/api/say", {"text": "你好"}),
                       ("/api/hush", None), ("/api/tasks", {"kind": "查资料", "brief": "飞书接口"})]:
        r = client.post(path, json=body)
        assert r.status_code == 409 and r.json()["detail"] == "会议还没开始"


def test_full_text_meeting(client):
    assert client.post("/api/meeting/start").json()["status"] == "listening"
    line = client.post("/api/utterance", json={"speaker": "张三", "text": "小克先做什么"}).json()
    assert line["speaker"] == "张三" and line["who"] == "human"
    st = wait_for(client, lambda s: len(s["lines"]) == 2 and s["status"] == "listening")
    assert st["lines"][1]["who"] == "bot" and st["lines"][1]["text"] == "先做登录吧。"
    assert st["speakers"] == [{"id": 1, "name": "张三", "count": 1, "locked": False}]

    assert client.patch("/api/speakers/1", json={"name": "张总"}).json()["name"] == "张总"
    assert client.patch("/api/speakers/9", json={"name": "x"}).status_code == 404
    assert client.get("/api/state").json()["lines"][0]["speaker"] == "张总"

    client.post("/api/say", json={"text": "大家好。"})
    wait_for(client, lambda s: len(s["lines"]) == 3 and s["status"] == "listening")

    assert client.post("/api/mute", json={"muted": True}).json() == {"muted": True}
    assert client.post("/api/hush").json() == {"ok": True}
    client.post("/api/mute", json={"muted": False})

    t = client.post("/api/tasks", json={"kind": "查资料", "brief": "飞书机器人接口"}).json()
    assert t["status"] == "running"
    assert client.post("/api/tasks", json={"kind": "唱歌", "brief": "来一首"}).status_code == 400
    st = wait_for(client, lambda s: s["tasks"][0]["status"] == "done")
    assert st["board_task_id"] == t["id"]
    assert client.post("/api/board", json={"task_id": None}).json() == {"task_id": None}
    assert client.post("/api/board", json={"task_id": 99}).status_code == 404

    assert client.post("/api/meeting/stop").json()["status"] == "off"


def test_settings_patch_validates(client):
    r = client.patch("/api/settings", json={"name": "阿克", "speed": 1.2})
    assert r.json()["changed"] == ["name", "speed"]
    bad = client.patch("/api/settings", json={"voice": "不存在"})
    assert bad.status_code == 400 and bad.json()["detail"] == "没有这个嗓音"
    assert client.patch("/api/settings", json={"project_dir": "/no/such"}).status_code == 400


def test_events_stream_starts_with_snapshot_then_lines(client):
    client.post("/api/meeting/start")
    with client.websocket_connect("/ws/events") as ws:
        first = ws.receive_json()
        assert first["type"] == "snapshot" and first["state"]["status"] == "listening"
        client.post("/api/utterance", json={"speaker": "李四", "text": "人手够"})
        seen = []
        for _ in range(10):
            ev = ws.receive_json()
            seen.append(ev["type"])
            if ev["type"] == "line":
                assert ev["line"]["text"] == "人手够"
                break
        assert "line" in seen



def test_events_stream_lets_go_when_the_window_closes(client):
    """窗口关了、之后没有新事件，也要放掉这条连接。否则退出应用时后台一直等它，收不了尾。
    要用真的 uvicorn：测试客户端断开时会直接取消服务端的任务，测不出来。"""
    import socket
    import threading

    import uvicorn
    import websockets.sync.client

    hub = client.hub
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(client.app, host="127.0.0.1", port=port, lifespan="off", log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    try:
        for _ in range(500):
            if server.started:
                break
            time.sleep(0.01)
        with websockets.sync.client.connect(f"ws://127.0.0.1:{port}/ws/events") as ws:
            json.loads(ws.recv())
            assert len(hub.meeting._subs) == 1
        for _ in range(200):
            if not hub.meeting._subs:
                break
            time.sleep(0.01)
        assert not hub.meeting._subs, "窗口关了，事件连接还挂着"
    finally:
        server.should_exit = True
        t.join(5)
    assert not t.is_alive(), "后台没能收尾退出"


def test_stage_receives_clip_and_reports_playback(client):
    client.post("/api/meeting/start")
    with client.websocket_connect("/ws/audio") as stage:
        wait_for(client, lambda s: s["stage_online"])
        client.post("/api/utterance", json={"speaker": "张三", "text": "小克先做什么"})
        frame = stage.receive_bytes()
        n = struct.unpack(">I", frame[:4])[0]
        head = json.loads(frame[4:4 + n])
        assert head["text"] == "先做登录吧。" and frame[4 + n:] == "先做登录吧。".encode()
        assert client.get("/api/state").json()["status"] == "speaking"
        stage.send_text(json.dumps({"type": "clip_started", "id": head["id"]}))
        wait_for(client, lambda s: len(s["lines"]) == 2)
        client.post("/api/hush")
        assert stage.receive_json() == {"type": "stop"}
    wait_for(client, lambda s: not s["stage_online"])


def test_state_says_so_when_the_microphone_goes_quiet(client, monkeypatch):
    """耳机断开这类情况：窗口还连着，麦克风的声音却不来了。状态要如实说，不能照旧显示在听。"""
    from avatar import api
    monkeypatch.setattr(api, "MIC_SILENT_AFTER", 0.1)
    hub = client.hub
    client.post("/api/meeting/start")
    assert client.get("/api/state").json()["mic_online"] is False
    with client.websocket_connect("/ws/audio") as stage:
        stage.send_bytes(b"\0" * 1280)
        wait_for(client, lambda s: s["stage_online"] and s["mic_online"])
        hub.ready["ears"] = True
        hub.ears._speaking = True                 # 话说到一半麦克风断了
        hub.floor.on_speech_start()
        st = wait_for(client, lambda s: not s["mic_online"])
        assert st["stage_online"] and not st["humans_speaking"]      # 不能一直以为有人在说，那样它永远不开口
        stage.send_bytes(b"\0" * 1280)            # 声音回来了，马上恢复
        wait_for(client, lambda s: s["mic_online"])
    wait_for(client, lambda s: not s["mic_online"])


def test_meeting_records_survive_the_meeting(client):
    assert client.get("/api/meetings").json() == [] and client.get("/api/state").json()["meetings"] == []
    assert client.get("/api/meetings/latest").status_code == 404

    client.post("/api/meeting/start")
    client.post("/api/utterance", json={"speaker": "张三", "text": "小克先做什么"})
    st = wait_for(client, lambda s: len(s["lines"]) == 2 and s["status"] == "listening")
    live = client.get(f"/api/meetings/{st['record_id']}")          # 会议进行中读到的也是最新的
    assert live.headers["content-type"].startswith("text/plain")
    assert "张三：小克先做什么" in live.text and "小克：先做登录吧。" in live.text
    client.post("/api/meeting/stop")

    client.post("/api/meeting/start")                               # 下一场会开始，上一场还在
    client.post("/api/utterance", json={"speaker": "李四", "text": "人手够"})
    client.post("/api/meeting/stop")

    newest, oldest = client.get("/api/meetings").json()
    assert oldest["id"] == st["record_id"] and oldest["lines"] == 2 and oldest["speakers"] == ["张三"]
    assert newest["speakers"] == ["李四"]
    assert client.get("/api/state").json()["meetings"] == [newest, oldest]
    assert "张三：小克先做什么" in client.get(f"/api/meetings/{oldest['id']}").text
    assert "李四：人手够" in client.get("/api/meetings/latest").text
    r = client.get("/api/meetings/2020-01-01_000000")
    assert r.status_code == 404 and r.json()["detail"] == "没有这场会议的记录"


def test_identity_role_and_engagement_are_settings(client):
    st = client.get("/api/state").json()
    assert st["roles"] == {"companion": "陪我开会", "delegate": "替我开会"}
    assert list(st["engagements"]) == ["quiet", "normal", "active"]
    assert st["settings"]["engagement"] == "normal" and st["settings"]["role"] == "companion"
    r = client.patch("/api/settings", json={"owner": "老方", "role": "delegate", "engagement": "quiet"})
    assert r.json()["changed"] == ["owner", "role", "engagement"]
    assert client.patch("/api/settings", json={"engagement": "吵"}).status_code == 400
    assert client.patch("/api/settings", json={"role": "boss"}).json()["detail"] == "没有这种角色"


def test_changing_engagement_mid_meeting_reaches_the_brain(client):
    client.post("/api/meeting/start")
    client.patch("/api/settings", json={"engagement": "quiet"})
    client.post("/api/utterance", json={"speaker": "张三", "text": "小克先做什么"})
    wait_for(client, lambda s: len(s["lines"]) == 2 and s["status"] == "listening")
    assert "参与度调成了：少说" in client.hub.brain.prompts[-1]


def test_it_knows_the_projects_next_to_the_main_one(client, tmp_path):
    from avatar import knowledge
    knowledge.forget()
    for name, doc in [("shop", "# 商城\n\n卖东西的网站。"), ("erp", "# erp\n\n进销存。")]:
        (tmp_path / "work" / name).mkdir(parents=True)
        (tmp_path / "work" / name / "README.md").write_text(doc, encoding="utf-8")
    (tmp_path / "work" / "照片").mkdir()
    assert client.get("/api/state").json()["projects"] == {"root": "", "names": []}
    with client.websocket_connect("/ws/events") as ws:
        ws.receive_json()
        client.patch("/api/settings", json={"project_dir": str(tmp_path / "work" / "shop")})
        ev = ws.receive_json()
        while ev["type"] != "projects":           # 认项目要读盘，在后台做，做完发事件
            ev = ws.receive_json()
        assert sorted(ev["projects"]["names"]) == ["erp", "shop"]
    st = client.get("/api/state").json()
    assert st["projects"]["root"] == str(tmp_path / "work")
    briefing = client.hub.briefing()
    assert "这场会主要讨论「shop」" in briefing and "- shop：商城：卖东西的网站。" in briefing and "- erp：进销存。" in briefing
    assert "照片" not in briefing


def test_minutes_are_written_after_a_real_meeting_and_shown_to_the_next_one(client):
    client.hub.brain.replies = ["[静]"] * 20
    client.post("/api/meeting/start")
    for i in range(5):
        client.post("/api/utterance", json={"speaker": "张三", "text": f"第{i}点我们先做登录"})
    st = wait_for(client, lambda s: len(s["lines"]) == 5)
    client.post("/api/meeting/stop")
    row = wait_for(client, lambda s: s["meetings"] and s["meetings"][0]["minutes"] == "yes")["meetings"][0]
    assert row["id"] == st["record_id"] and row["title"] == "登录排期"
    assert "张三：第0点我们先做登录" in client.hub.worker.summarized[0]
    text = client.get("/api/meetings/latest").text
    assert text.index("## 纪要") < text.index("### 结论") < text.index("## 对话")
    client.patch("/api/speakers/1", json={"name": "张总"})        # 会后改名重存，纪要还在
    wait_for(client, lambda s: "张总" in s["meetings"][0]["speakers"])
    assert "- 先做登录" in client.get("/api/meetings/latest").text
    assert "「登录排期」" in client.hub.briefing() and "- 先做登录" in client.hub.briefing()


def test_the_polished_transcript_arrives_after_the_minutes(client):
    client.hub.brain.replies = ["[静]"] * 20
    client.hub.worker.polished = "[10:00:00] 张三：我们先做登录。"
    client.hub.worker.polish_delay = 0.3            # 整理稿比纪要慢：纪要先出来，不等它
    client.post("/api/meeting/start")
    for i in range(5):
        client.post("/api/utterance", json={"speaker": "张三", "text": f"那个第{i}点就是我们先做登录"})
    wait_for(client, lambda s: len(s["lines"]) == 5)
    client.post("/api/meeting/stop")
    wait_for(client, lambda s: s["meetings"] and s["meetings"][0]["minutes"] == "yes")
    assert "## 整理稿" not in client.get("/api/meetings/latest").text
    deadline = time.time() + 3
    while "## 整理稿" not in client.get("/api/meetings/latest").text and time.time() < deadline:
        time.sleep(0.05)
    text = client.get("/api/meetings/latest").text
    assert text.index("## 纪要") < text.index("## 整理稿") < text.index("张三：我们先做登录。") < text.index("## 对话")
    assert "- 先做登录" in text and not client.hub.minuting and not client.hub.polishing


def test_the_polish_is_told_what_the_minutes_say_the_meeting_was_about(client):
    """整理稿等纪要写完再开工，拿纪要的标题和概要当背景：识别错的行话靠它才猜得回来。"""
    client.hub.brain.replies = ["[静]"] * 20
    client.hub.worker.minutes = "询价系统分工\n\n### 概要\n讨论用 router agent 还是固定 workflow。\n\n### 结论\n- 先固定"
    client.hub.worker.polished = "[10:00:00] 张三：我们先用固定流程。"
    client.post("/api/meeting/start")
    for i in range(5):
        client.post("/api/utterance", json={"speaker": "张三", "text": f"第{i}点我们先用固定流程"})
    wait_for(client, lambda s: len(s["lines"]) == 5)
    client.post("/api/meeting/stop")
    wait_for(client, lambda s: not client.hub.minuting and not client.hub.polishing and client.hub.worker.gists)
    assert client.hub.worker.gists == ["询价系统分工。讨论用 router agent 还是固定 workflow。"]


def test_no_polished_transcript_when_there_is_nothing_worth_minutes(client):
    client.hub.brain.replies = ["[静]"] * 20
    client.hub.worker.minutes = "无实质内容"
    client.hub.worker.polished = "[10:00:00] 张三：电视里的声音。"
    client.post("/api/meeting/start")
    for i in range(5):
        client.post("/api/utterance", json={"speaker": "张三", "text": f"电视里的声音{i}"})
    wait_for(client, lambda s: len(s["lines"]) == 5)
    client.post("/api/meeting/stop")
    wait_for(client, lambda s: s["meetings"] and s["meetings"][0]["minutes"] == "none")
    wait_for(client, lambda s: not client.hub.minuting and not client.hub.polishing)
    assert "## 整理稿" not in client.get("/api/meetings/latest").text


def test_short_meetings_get_minutes_only_on_request(client):
    client.post("/api/meeting/start")
    client.post("/api/utterance", json={"speaker": "张三", "text": "小克先做什么"})
    st = wait_for(client, lambda s: len(s["lines"]) == 2 and s["status"] == "listening")
    assert client.post(f"/api/meetings/{st['record_id']}/minutes").status_code == 409     # 还没结束
    client.post("/api/meeting/stop")
    assert client.hub.worker.summarized == [] and client.get("/api/meetings").json()[0]["minutes"] == ""
    r = client.post("/api/meetings/latest/minutes")
    assert r.status_code == 202 and r.json() == {"id": st["record_id"], "state": "running"}
    wait_for(client, lambda s: s["meetings"][0]["minutes"] == "yes" and not s["minuting"])
    assert client.post("/api/meetings/2020-01-01_000000/minutes").status_code == 404


def test_meeting_with_nothing_in_it_is_marked_empty(client):
    client.hub.worker.minutes = "无实质内容"
    client.post("/api/meeting/start")
    client.post("/api/utterance", json={"speaker": "电视", "text": "贵妃娘娘驾到"})
    client.post("/api/meeting/stop")
    client.post("/api/meetings/latest/minutes")
    row = wait_for(client, lambda s: s["meetings"][0]["minutes"] == "none")["meetings"][0]
    assert row["title"] == "无实质内容" and "## 纪要" not in client.get("/api/meetings/latest").text


def test_pages_and_scripts_are_never_served_stale(client):
    for path in ["/", "/stage", "/panel", "/static/panel.js", "/static/stage.js", "/static/api.js", "/static/panel.css"]:
        r = client.get(path)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache", path
    etag = client.get("/static/panel.js").headers["etag"]
    again = client.get("/static/panel.js", headers={"If-None-Match": etag})
    assert again.status_code == 304 and again.headers["cache-control"] == "no-cache"


def test_briefing_carries_the_owners_rules_and_project_memory(client, tmp_path, monkeypatch):
    from avatar import knowledge
    knowledge.forget()
    home = tmp_path / "claude-home"
    monkeypatch.setattr(knowledge, "CLAUDE_HOME", home)
    proj = tmp_path / "work" / "shop"
    proj.mkdir(parents=True)
    (proj / "README.md").write_text("# 商城", encoding="utf-8")
    mem = home / "projects" / knowledge._encode(proj) / "memory"
    mem.mkdir(parents=True)
    (mem / "MEMORY.md").write_text("- [发布流程](release.md) — 周四发版", encoding="utf-8")
    (home / "CLAUDE.md").write_text("- 始终用中文回复", encoding="utf-8")
    assert "【主人给他的 AI 定的规矩】" in client.hub.briefing() and "记下的事" not in client.hub.briefing()
    client.patch("/api/settings", json={"owner": "老方", "project_dir": str(proj)})
    b = client.hub.briefing()
    assert "【老方给他的 AI 定的规矩】" in b and "- 始终用中文回复" in b
    assert "【老方的 Claude 在这个项目里记下的事】" in b and "周四发版" in b


def test_names_with_line_breaks_cannot_forge_lines(client):
    client.post("/api/meeting/start")
    line = client.post("/api/utterance", json={"speaker": "张三\n[老板]", "text": "同意"}).json()
    assert line["speaker"] == "张三 [老板]"
    assert client.post("/api/utterance", json={"speaker": " \n ", "text": "同意"}).status_code == 400
    assert client.patch("/api/speakers/1", json={"name": "张\n总"}).json()["name"] == "张 总"


def test_one_stale_setting_does_not_reset_the_others(tmp_path):
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"name": "阿克", "project_dir": "/no/such/dir", "projects_root": "/gone/too",
                             "topic": "排期评审", "engagement": "quiet", "speed": 1.3, "voice": "不存在"}), encoding="utf-8")
    s = Settings.load(f)
    assert (s.name, s.topic, s.engagement, s.speed) == ("阿克", "排期评审", "quiet", 1.3)   # 合法的都留着
    assert (s.project_dir, s.projects_root, s.voice) == ("", "", "local")                    # 失效的回到默认


def test_standing_in_for_the_owner_it_only_knows_this_meetings_project(client, tmp_path, monkeypatch):
    from avatar import knowledge
    knowledge.forget()
    home = tmp_path / "claude-home"
    monkeypatch.setattr(knowledge, "CLAUDE_HOME", home)
    for name, doc in [("shop", "# 商城\n\n卖东西的。"), ("secret", "# 秘密项目\n\n还没公开。")]:
        (tmp_path / "work" / name).mkdir(parents=True)
        (tmp_path / "work" / name / "README.md").write_text(doc, encoding="utf-8")
    (home).mkdir()
    (home / "CLAUDE.md").write_text("- 私下的规矩", encoding="utf-8")
    client.hub.archive.root.mkdir(parents=True, exist_ok=True)
    (client.hub.archive.root / "2026-11-10_100000.md").write_text(
        "---\nid: 2026-11-10_100000\ntitle: 跟别人开的会\nstarted: 2026-11-10 10:00:00\nminutes: yes\n---\n\n"
        "# 会议记录\n\n## 纪要\n\n### 结论\n- 报价底线是八折\n\n## 对话\n\n[10:00:05] 张三：好\n", encoding="utf-8")
    client.patch("/api/settings", json={"owner": "老方", "project_dir": str(tmp_path / "work" / "shop")})

    full = client.hub.briefing()                       # 陪我开会：我在场，它什么都知道
    assert "秘密项目" in full and "私下的规矩" in full and "报价底线是八折" in full

    r = client.patch("/api/settings", json={"role": "delegate"}).json()
    assert r["settings"]["open_book"] is False
    guarded = client.hub.briefing()                    # 替我开会：只带这场会的项目
    assert "【这场会聊的项目】shop：商城：卖东西的。" in guarded
    for private in ("秘密项目", "secret", "私下的规矩", "报价底线", "跟别人开的会"):
        assert private not in guarded, private

    client.patch("/api/settings", json={"open_book": True})       # 我明确放开
    assert "秘密项目" in client.hub.briefing() and "报价底线是八折" in client.hub.briefing()


def test_switching_to_stand_in_mid_meeting_tells_it_to_keep_quiet_about_the_rest(client):
    client.post("/api/meeting/start")
    client.patch("/api/settings", json={"role": "delegate"})
    client.post("/api/utterance", json={"speaker": "张三", "text": "小克先做什么"})
    wait_for(client, lambda s: len(s["lines"]) == 2 and s["status"] == "listening")
    assert "这场会之外的事" in client.hub.brain.prompts[-1] and "一概不谈" in client.hub.brain.prompts[-1]


def test_old_meetings_without_minutes_get_them_on_the_next_start(monkeypatch, tmp_path):
    """没点「结束会议」就断掉的会（后台被重启、合盖），下次启动时补上纪要。"""
    from avatar import models
    monkeypatch.setattr(models, "missing", lambda include_optional=True: [models.ASR])
    def record(mid, lines, minutes=""):
        body = "".join(f"[10:00:{i:02d}] 张三：第{i}句，先做登录\n\n" for i in range(lines))
        (tmp_path / f"{mid}.md").write_text(
            f"---\nid: {mid}\nstarted: 2026-11-10 10:00:00\nended: 2026-11-10 10:30:00\nbot: 小克\nspeakers: 张三\n"
            f"lines: {lines}\ntopic: \n" + (f"minutes: {minutes}\n" if minutes else "") + "---\n\n# 会议记录\n\n## 对话\n\n" + body,
            encoding="utf-8")
    record("2026-11-10_100000", 8)                      # 没有纪要：要补
    record("2026-11-10_110000", 2)                      # 就两句话：不值得
    record("2026-11-10_120000", 8, "none")              # 整理过，没有实质内容：不再重复
    worker = FakeWorker()
    hub = Hub(settings=Settings(), brain=FakeBrain(), mouth=FakeMouth(), worker=worker, save_settings=False, archive=Archive(tmp_path))
    with TestClient(create_app(hub)) as c:
        st = wait_for(c, lambda s: any(m["minutes"] == "yes" for m in s["meetings"]) and not s["minuting"])
        got = {m["id"]: m["minutes"] for m in st["meetings"]}
        assert got == {"2026-11-10_100000": "yes", "2026-11-10_110000": "", "2026-11-10_120000": "none"}
        assert len(worker.summarized) == 1 and "## 纪要" in c.get("/api/meetings/2026-11-10_100000").text


# ---------- 接给我的智能体 ----------
class FakeConnector:
    """假的登记器：记下被要求做了什么，不碰真实的 Claude Code / Codex 配置。"""

    def __init__(self, **states):
        self.states = {"claude": "off", "codex": "missing", **states}

    def clients(self):
        from avatar import connect
        return [{"id": cid, "name": c["name"], "state": self.states[cid]} for cid, c in connect.CLIENTS.items()]

    def set(self, client_id, connected):
        from avatar import connect
        if why := connect.problem(client_id, self.states[client_id]):
            raise ValueError(why)
        self.states[client_id] = "on" if connected else "off"


def test_agents_can_be_connected_and_tell_others_how_to_connect(client):
    client.hub.agents = FakeConnector()
    r = client.get("/api/agents").json()
    assert r["clients"] == [{"id": "claude", "name": "Claude Code", "state": "off"},
                            {"id": "codex", "name": "Codex", "state": "missing"}]
    # 写给别的智能体看的那段话：三种接法的地址都是这个后台自己的
    assert r["mcp"]["url"] == "http://testserver/mcp" and r["api"] == "http://testserver/api/meetings"
    assert r["mcp"]["command"][-1].replace("\\", "/").endswith("avatar/mcp_server.py")
    for needle in ("http://testserver/mcp", "avatar/mcp_server.py", "http://testserver/api/meetings/latest", "read_meeting"):
        assert needle in r["guide"].replace("\\", "/"), needle

    with client.websocket_connect("/ws/events") as ws:
        ws.receive_json()
        r = client.put("/api/agents/claude", json={"connected": True})
        assert r.status_code == 200 and r.json()["clients"][0]["state"] == "on"
        ev = ws.receive_json()          # 别的窗口跟着变
        assert ev["type"] == "agents" and ev["clients"][0]["state"] == "on"
    assert client.put("/api/agents/claude", json={"connected": False}).json()["clients"][0]["state"] == "off"

    r = client.put("/api/agents/codex", json={"connected": True})       # 动不了的说人话
    assert r.status_code == 409 and r.json()["detail"] == "这台电脑上没装 Codex"
    assert client.put("/api/agents/cursor", json={"connected": True}).status_code == 404
    assert client.put("/api/agents/claude", json={"connected": "yes please"}).status_code == 422


def test_meetings_are_readable_over_http_mcp(client, tmp_path):
    from tests.test_mcp import seed
    seed(tmp_path)

    def rpc(method, id_=1, headers=None, **params):
        return client.post("/mcp", json={"jsonrpc": "2.0", "id": id_, "method": method, "params": params}, headers=headers)

    init = rpc("initialize", protocolVersion="2025-06-18").json()["result"]
    assert init["serverInfo"]["name"] == "meetings" and init["protocolVersion"] == "2025-06-18"
    r = client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert r.status_code == 202 and not r.content           # 通知不回内容
    assert [t["name"] for t in rpc("tools/list").json()["result"]["tools"]] == ["list_meetings", "read_meeting", "read_since",
                                                                                "search_meetings"]
    found = rpc("tools/call", name="search_meetings", arguments={"query": "供应商"}).json()["result"]
    assert not found["isError"] and "供应商接口下周上线" in found["content"][0]["text"]
    assert rpc("resources/list").json()["error"]["code"] == -32601
    assert client.get("/mcp").status_code == 405            # 没有服务端推送，只收 POST

    r = client.post("/mcp", content=b"{not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 400 and r.json()["error"]["code"] == -32700
    # 别的网站的页面读不到，哪怕它把域名指到了本机；本机页面可以
    for origin in ("https://evil.example", "http://evil.example:8765", "null"):
        assert rpc("tools/list", headers={"Origin": origin}).status_code == 403, origin
    assert rpc("tools/list", headers={"Origin": "http://127.0.0.1:8765"}).status_code == 200
    assert rpc("tools/list", headers={"Origin": "http://localhost:5173"}).status_code == 200


def test_http_mcp_sees_the_meeting_in_progress(client):
    client.post("/api/meeting/start")
    client.post("/api/utterance", json={"speaker": "张三", "text": "供应商接口这周能上线吗"})
    r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                  "params": {"name": "read_meeting", "arguments": {"part": "dialogue"}}}).json()
    assert "供应商接口这周能上线吗" in r["result"]["content"][0]["text"]
    client.post("/api/meeting/stop")


# ---------- 常用词 ----------
def test_glossary_can_be_read_replaced_and_imported_into(client, tmp_path):
    assert client.get("/api/glossary").json() == {"text": "", "count": 0}       # 还没有词表
    with client.websocket_connect("/ws/events") as ws:
        ws.receive_json()
        r = client.put("/api/glossary", json={"text": "# 人\n陈默\n北辰：合作方"})
        assert r.json() == {"text": "# 人\n陈默\n北辰：合作方\n", "count": 2}
        assert ws.receive_json() == {"type": "glossary", "text": "# 人\n陈默\n北辰：合作方\n", "count": 2}   # 开着的窗口跟着变
    assert client.get("/api/glossary").json()["count"] == 2

    # 导入只追加没有的；文件名只取最后一段，按后缀认格式
    r = client.post("/api/glossary/import", json={"name": "C:\\名单\\通讯录.csv", "text": "工号,姓名\n1,陈默\n2,周航\n"}).json()
    assert r["added"] == 1 and r["count"] == 3 and r["text"].endswith("\n\n# 从 通讯录.csv 导入\n周航\n")
    assert client.post("/api/glossary/import", json={"text": "周航\n蓝湾"}).json()["added"] == 1
    assert (tmp_path / "glossary.txt").read_text(encoding="utf-8").endswith("# 导入\n蓝湾\n")

    r = client.post("/api/glossary/import", json={"name": "坏的.yaml", "text": "a: [1, 2\n"})      # 读不懂的说人话
    assert r.status_code == 400 and r.json()["detail"] == "这个文件读不懂"
    assert client.post("/api/glossary/import", json={"name": "空的.txt", "text": ""}).status_code == 422
    assert client.put("/api/glossary", json={}).status_code == 422
    assert client.put("/api/glossary", json={"text": ""}).json() == {"text": "", "count": 0}       # 清空


def test_a_name_typed_for_a_speaker_goes_into_the_glossary(client, tmp_path):
    client.post("/api/meeting/start")
    client.post("/api/utterance", json={"speaker": "说话人1", "text": "先看一下报价"})
    with client.websocket_connect("/ws/events") as ws:
        ws.receive_json()
        assert client.patch("/api/speakers/1", json={"name": "陈默"}).json()["name"] == "陈默"
        seen = [ws.receive_json()]
        while seen[-1]["type"] != "glossary" and len(seen) < 5:     # 和存盘后的会议列表谁先到不一定
            seen.append(ws.receive_json())
    assert seen[-1] == {"type": "glossary", "text": "# 会上的人\n陈默\n", "count": 1}
    client.patch("/api/speakers/1", json={"name": "陈默"})             # 已经有了就不再加
    client.patch("/api/speakers/1", json={"name": "说话人3"})          # 占位的名字不算
    client.patch("/api/speakers/1", json={"name": "周航"})
    assert (tmp_path / "glossary.txt").read_text(encoding="utf-8") == "# 会上的人\n陈默\n周航\n"


# ---------- 录音 ----------
def frames(n: int, start: int = 0, loud: int = 600) -> list[bytes]:
    body = struct.pack("<640h", *([loud] * 640))
    return [b"PCM1" + struct.pack("<I", start + i) + body for i in range(n)]


def test_the_sound_of_a_meeting_is_kept_and_each_line_knows_its_place(client):
    import functools
    import wave
    import numpy as np
    hub = client.hub
    client.post("/api/meeting/start")
    rid = client.get("/api/state").json()["record_id"]
    with client.websocket_connect("/ws/audio") as stage:
        for f in frames(30):
            stage.send_bytes(f)
        wait_for(client, lambda s: s["mic_online"])
        deadline = time.time() + 3
        while hub.audio.samples < 30 * 640 and time.time() < deadline:
            time.sleep(0.01)
        line = client.portal.call(functools.partial(
            hub._heard, "第一点先做登录", np.ones(4, dtype=np.float32), seconds=1.6, at=0.4))
    assert line.at == 0.4 and line.text == "第一点先做登录"
    client.post("/api/meeting/stop")
    st = client.get("/api/state").json()
    assert st["lines"][0]["at"] == 0.4 and st["mic_health"] == "ok"
    store = hub.audio_store
    with wave.open(str(store.folder(rid) / "mic-0000.wav")) as w:
        assert w.getnframes() == 30 * 640
    heard = store.rows(rid, "heard")
    assert [(h["text"], h["line_id"], h["at"], h["echo"]) for h in heard] == [("第一点先做登录", line.id, 0.4, False)]
    assert [r["event"] for r in store.rows(rid, "timeline")] == ["start", "end"]


def test_keep_audio_is_a_setting_with_four_choices(client):
    st = client.get("/api/state").json()
    assert st["settings"]["keep_audio"] == "two_hours"
    assert st["keep_audio_options"] == {"two_hours": "留 2 小时", "always": "一直留着", "until_polished": "整理完就删",
                                        "never": "不留"}
    assert client.patch("/api/settings", json={"keep_audio": "forever"}).status_code == 400
    assert client.patch("/api/settings", json={"keep_audio": "until_polished"}).status_code == 200


def test_until_polished_drops_the_sound_once_the_transcript_is_written(client):
    hub = client.hub
    hub.brain.replies = ["[静]"] * 20
    hub.worker.polished = "[10:00:00] 张三：我们先做登录。"
    hub.worker.polish_delay = 0.3                    # 整理稿比纪要慢
    client.patch("/api/settings", json={"keep_audio": "until_polished"})
    client.post("/api/meeting/start")
    rid = client.get("/api/state").json()["record_id"]
    with client.websocket_connect("/ws/audio") as stage:
        for f in frames(30):
            stage.send_bytes(f)
        deadline = time.time() + 3
        while hub.audio.samples < 30 * 640 and time.time() < deadline:
            time.sleep(0.01)
    for i in range(5):
        client.post("/api/utterance", json={"speaker": "张三", "text": f"第{i}点我们先做登录"})
    wait_for(client, lambda s: len(s["lines"]) >= 5)
    client.post("/api/meeting/stop")
    assert hub.audio_store.has_audio(rid)            # 整理稿还没写好：声音先留着
    deadline = time.time() + 3
    while hub.audio_store.has_audio(rid) and time.time() < deadline:
        time.sleep(0.05)
    assert not hub.audio_store.has_audio(rid)
    assert "## 整理稿" in client.get("/api/meetings/latest").text
    assert hub.audio_store.rows(rid, "timeline")       # 文字那几份留着


def test_it_says_up_front_that_it_keeps_a_record(client):
    hub = client.hub
    hub.settings.announce = True
    hub.settings.owner, hub.settings.role = "老方", "delegate"
    client.post("/api/meeting/start")
    st = wait_for(client, lambda s: s["lines"] and s["status"] == "listening")
    assert st["lines"][0]["who"] == "bot" and st["lines"][0]["text"] == "大家好，我是老方的 AI 助手小克，这场会我会记录下来。"
    client.post("/api/meeting/stop")
    client.patch("/api/settings", json={"announce": False})
    client.post("/api/meeting/start")
    time.sleep(0.2)
    assert client.get("/api/state").json()["lines"] == []


def test_recordings_older_than_two_hours_are_dropped(tmp_path):
    # 不启动后台：启动时它自己也会清一遍，机器忙时那一遍会晚到、和这里抢着删
    hub = Hub(settings=Settings(), brain=FakeBrain([]), mouth=FakeMouth(), worker=FakeWorker(),
              save_settings=False, archive=Archive(tmp_path), audio_store=AudioStore(tmp_path / "audio"))
    r = hub.audio_store
    from avatar.recorder import Recorder
    rec = Recorder(r.folder("2026-11-01_090000"), keep=lambda: "always")
    rec.write(b"\1\0" * 20000)
    rec.event(event="end", at=1.25, wall=time.time() - 3 * 3600)
    rec.close()
    hub.settings.keep_audio = "always"
    assert hub.sweep_audio() == [] and r.has_audio("2026-11-01_090000")
    hub.settings.keep_audio = "two_hours"
    assert hub.sweep_audio() == ["2026-11-01_090000"] and not r.has_audio("2026-11-01_090000")


def test_speakers_are_checked_again_after_the_meeting(client):
    """会上把两个人都当成了「张三」：散会后拿整场的声纹重新分，B 的几句分给新的一位，再整理纪要。"""
    import numpy as np
    hub = client.hub
    hub.brain.replies = ["[静]"] * 20
    rng = np.random.default_rng(3)
    a, b = rng.normal(size=32), rng.normal(size=32)
    client.post("/api/meeting/start")
    with client.websocket_connect("/ws/audio") as stage:
        for f in frames(3):
            stage.send_bytes(f)
        deadline = time.time() + 3
        while hub.audio.samples < 3 * 640 and time.time() < deadline:
            time.sleep(0.01)
    voices = [a, b, a, b, a, b]
    for i in range(len(voices)):
        client.post("/api/utterance", json={"speaker": "张三", "text": f"第{i}句"})
    st = wait_for(client, lambda s: len(s["lines"]) == 6)
    for line, v in zip(st["lines"], voices):
        line_obj = next(l for l in hub.meeting.lines if l.id == line["id"])
        hub.audio.heard(line["text"], v + rng.normal(scale=0.2, size=32), 3.0, 0.0, line_obj)
    client.post("/api/meeting/stop")
    st = client.get("/api/state").json()
    who = [l["speaker"] for l in st["lines"]]
    assert who[0::2] == ["张三"] * 3 and len(set(who[1::2])) == 1 and who[1] != "张三"
    wait_for(client, lambda s: s["meetings"] and s["meetings"][0]["minutes"] == "yes")
    assert f"{who[1]}：第1句" in hub.worker.summarized[0]            # 纪要用的是核对过的名字


def test_one_line_can_be_given_to_someone_else(client):
    client.hub.brain.replies = ["[静]"] * 20
    client.post("/api/meeting/start")
    client.post("/api/utterance", json={"speaker": "张三", "text": "我先说"})
    client.post("/api/utterance", json={"speaker": "李四", "text": "我补充"})
    st = wait_for(client, lambda s: len(s["lines"]) == 2)
    first, second = st["lines"]
    r = client.patch(f"/api/lines/{first['id']}", json={"speaker_id": second["speaker_id"]})
    assert r.status_code == 200 and r.json()["speaker"] == "李四" and r.json()["pinned"]
    assert client.patch("/api/lines/999", json={"speaker_id": second["speaker_id"]}).status_code == 404
    assert client.patch(f"/api/lines/{first['id']}", json={"speaker_id": 999}).status_code == 404
    r = client.patch(f"/api/speakers/{second['speaker_id']}", json={"name": "张三"})   # 起成别人的名字 = 是同一个人
    assert r.json()["name"] == "张三"
    assert {l["speaker"] for l in client.get("/api/state").json()["lines"]} == {"张三"}


def test_a_meeting_can_be_kept_from_the_agents(client):
    client.hub.brain.replies = ["[静]"] * 20
    client.post("/api/meeting/start")
    client.post("/api/utterance", json={"speaker": "张三", "text": "这事先别外传"})
    rid = wait_for(client, lambda s: s["lines"])["record_id"]
    assert client.patch(f"/api/meetings/{rid}", json={"private": True}).json()["private"] is True
    client.post("/api/meeting/stop")
    assert client.get("/api/meetings").json()[0]["private"] is True             # 散会重存后标记还在
    r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                  "params": {"name": "read_meeting", "arguments": {"id": rid}}})
    assert r.json()["result"]["isError"] and "不给智能体看" in r.json()["result"]["content"][0]["text"]
    assert client.patch(f"/api/meetings/{rid}", json={"private": False}).json()["private"] is False
    assert client.patch("/api/meetings/2020-01-01_000000", json={"private": True}).status_code == 404


def test_off_the_record_over_the_api(client):
    assert client.post("/api/record", json={"on": False}).status_code == 409
    client.post("/api/meeting/start")
    assert client.post("/api/record", json={"on": False}).json() == {"recording": False}
    client.post("/api/utterance", json={"speaker": "张三", "text": "工资是这个数"})
    st = wait_for(client, lambda s: s["lines"])
    assert st["recording"] is False and st["lines"][0]["off"] is True
    client.post("/api/record", json={"on": True})
    assert client.get("/api/state").json()["recording"] is True


def sys_frames(n: int, start: int = 0, loud: int = 600) -> list[bytes]:
    return [b"SYS1" + f[4:] for f in frames(n, start, loud)]


def test_in_a_call_the_mic_is_you_and_the_system_sound_is_everyone_else(client):
    import functools
    hub = client.hub
    hub.brain.replies = ["[静]"] * 20
    client.patch("/api/settings", json={"scene": "call", "owner": "老方"})
    client.post("/api/meeting/start")
    rid = client.get("/api/state").json()["record_id"]
    with client.websocket_connect("/ws/audio") as stage:
        for f, g in zip(frames(20), sys_frames(20)):
            stage.send_bytes(f)
            stage.send_bytes(g)
        deadline = time.time() + 3
        while (hub.audio.samples < 20 * 640 or hub.system_audio.samples < 20 * 640) and time.time() < deadline:
            time.sleep(0.01)
        mine = client.portal.call(functools.partial(hub._heard, "我先说两句", None, seconds=1.2, at=0.1))
        theirs = client.portal.call(functools.partial(hub._heard_system, "我们这边没问题", None, seconds=1.6, at=0.3))
    assert mine.speaker == "老方" and theirs.speaker != "老方"
    client.post("/api/meeting/stop")
    store = hub.audio_store
    assert len(store.pcm(rid)) == 20 * 1280 and len(store.pcm(rid, "system")) == 20 * 1280
    assert store.rows(rid, "heard")[0]["known"] is True
    assert store.rows(rid, "system-heard")[0]["text"] == "我们这边没问题"


def test_system_frames_are_ignored_unless_you_are_in_a_call(client):
    hub = client.hub
    client.post("/api/meeting/start")
    with client.websocket_connect("/ws/audio") as stage:
        for g in sys_frames(5):
            stage.send_bytes(g)
        stage.send_bytes(frames(1)[0])
        deadline = time.time() + 2
        while hub.audio.samples < 640 and time.time() < deadline:
            time.sleep(0.01)
    assert hub.system_audio.samples == 0


def test_two_channels_make_one_signal_and_its_own_voice_never_cuts_it_off(client):
    hub = client.hub
    client.post("/api/meeting/start")
    hub._speech("mic", True)
    hub._speech("system", True)
    hub._speech("mic", False, 0.5)
    assert hub.meeting.humans_speaking                       # 线上的人还在说
    hub._speech("system", False, 0.5)
    assert not hub.meeting.humans_speaking
    hub.floor._attempt = type("A", (), {"playing": True})()  # 它正在说：这时系统声音里有它自己
    hub._speech("system", True)
    assert not hub.meeting.humans_speaking
    hub.floor._attempt = None


def test_live_words_reach_the_state_but_not_its_own_voice(client):
    hub = client.hub
    hub.ears.on_partial("我们先")                             # 没开会：不出
    assert client.get("/api/state").json()["hearing"] == {}
    client.post("/api/meeting/start")
    hub.ears.on_partial("我们先把登录")
    hub.system_ears.on_partial("线上")
    assert client.get("/api/state").json()["hearing"] == {"mic": "我们先把登录", "system": "线上"}
    hub.ears.on_partial("")
    hub.floor._attempt = type("A", (), {"playing": True})()  # 它正在说：听到的多半是它自己
    hub.system_ears.on_partial("线上的人说")
    assert client.get("/api/state").json()["hearing"] == {}
    hub.floor._attempt = None


def test_in_a_call_what_leaks_from_the_speakers_into_the_mic_is_dropped(client):
    """没戴耳机：线上的人说的话从扬声器漏进麦克风，又被当成你说的记一遍。对得上系统声音里的话就丢掉。"""
    import asyncio
    import functools
    hub = client.hub
    hub.brain.replies = ["[静]"] * 20
    client.patch("/api/settings", json={"scene": "call", "owner": "老方"})
    client.post("/api/meeting/start")
    heard = lambda fn, text: client.portal.call(functools.partial(fn, text, None, seconds=2.0, at=1.0))  # noqa: E731
    assert heard(hub._heard_system, "登录页的接口下周三可以联调").speaker != "老方"
    assert heard(hub._heard, "登录页的接口下周三可以连掉") is None          # 漏进来的
    assert heard(hub._heard, "好的我这边没问题").speaker == "老方"

    async def mic_first():
        hub.system_ears._speaking = True                   # 线上的人还在说，那句的文字还没出来
        mic = asyncio.create_task(hub._heard("另外支付那块还要再等一周", None, seconds=2.0, at=5.0))
        await asyncio.sleep(0.1)
        await hub._heard_system("另外支付那块还要再等一周", None, seconds=2.0, at=5.0)
        hub.system_ears._speaking = False
        return await mic
    assert client.portal.call(mic_first) is None
    texts = [l["text"] for l in client.get("/api/state").json()["lines"]]
    assert texts.count("另外支付那块还要再等一周") == 1


def test_after_the_meeting_broken_up_lines_are_heard_again_before_the_minutes(client):
    import functools
    import numpy as np
    hub = client.hub
    hub.brain.replies = ["[静]"] * 20
    client.post("/api/meeting/start")
    with client.websocket_connect("/ws/audio") as stage:
        for f in frames(100):                                   # 4 秒声音
            stage.send_bytes(f)
        deadline = time.time() + 3
        while hub.audio.samples < 100 * 640 and time.time() < deadline:
            time.sleep(0.01)
        voice = np.ones(4, dtype=np.float32)
        for text, at in (("先做登录", 0.2), ("再做注", 1.5), ("册然后上线", 2.8)):     # 一句话被断句切成了三截
            client.portal.call(functools.partial(hub._heard, text, voice, seconds=1.0, at=at))
    wait_for(client, lambda s: len(s["lines"]) == 3)
    got = []

    def recognize(samples, lead):
        got.append((len(samples), len(lead)))
        return "先做登录，再做注册，然后上线。"
    hub.ready["ears"] = True
    hub.ears.recognize = recognize
    client.post("/api/meeting/stop")
    st = wait_for(client, lambda s: len(s["lines"]) == 1)
    assert st["lines"][0]["text"] == "先做登录，再做注册，然后上线。" and st["lines"][0]["at"] == 0.2
    assert got == [(int(3.6 * 16000), int(0.2 * 16000))]       # 从第一截到最后一截，再往前多带 0.2 秒
    deadline = time.time() + 3
    while "## 纪要" not in client.get("/api/meetings/latest").text and time.time() < deadline:
        time.sleep(0.05)
    text = client.get("/api/meetings/latest").text
    assert "## 纪要" in text and "先做登录，再做注册，然后上线。" in text and "再做注" not in text.replace("再做注册", "")


def test_after_the_meeting_a_line_two_people_said_is_cut_between_them(client):
    import functools
    import numpy as np
    hub = client.hub
    hub.brain.replies = ["[静]"] * 20
    client.post("/api/meeting/start")
    a, b = np.eye(4, dtype=np.float32)[:2]
    with client.websocket_connect("/ws/audio") as stage:
        for f in frames(250):                                   # 10 秒声音
            stage.send_bytes(f)
        deadline = time.time() + 3
        while hub.audio.samples < 250 * 640 and time.time() < deadline:
            time.sleep(0.01)
        for text, voice, at, seconds in (("我们先做登录", a, 0.2, 2.0), ("好的那我做注册吧", a, 2.5, 4.0),
                                         ("注册下周给你", b, 7.0, 2.0)):
            client.portal.call(functools.partial(hub._heard, text, voice, seconds=seconds, at=at))
    wait_for(client, lambda s: len(s["lines"]) == 3)
    voices = iter([[a], [a, a, b, b], [b]])                    # 中间那句后半截换了个人
    hub.ready["ears"] = True
    hub.ears.has_speaker_model = True
    hub.ears.windows = lambda samples, starts, width: np.stack(next(voices))
    hub.ears.timed = lambda samples, lead: (list("好的，那我做注册吧。"),
                                           [0.2, 0.5, 1.9, 2.0, 2.2, 2.5, 2.8, 3.1, 3.4, 3.7])
    hub.ears.recognize = lambda samples, lead: ""               # 重听认不出东西：留着原来的
    client.post("/api/meeting/stop")
    st = wait_for(client, lambda s: len(s["lines"]) == 4)
    got = [(l["text"], l["speaker"], l["at"]) for l in st["lines"]]
    first, second = got[0][1], got[3][1]
    assert first != second
    assert got == [("我们先做登录", first, 0.2), ("好的，", first, 2.5), ("那我做注册吧。", second, 4.375),
                   ("注册下周给你", second, 7.0)]


def test_the_owner_says_how_many_people_and_the_meeting_is_split_again(client):
    import functools
    import numpy as np
    hub = client.hub
    hub.brain.replies = ["[静]"] * 20
    client.patch("/api/settings", json={"cloud_rehear": False})
    client.post("/api/meeting/start")
    voices = np.eye(4, dtype=np.float32)
    with client.websocket_connect("/ws/audio") as stage:
        for f in frames(250):
            stage.send_bytes(f)
        deadline = time.time() + 3
        while hub.audio.samples < 250 * 640 and time.time() < deadline:
            time.sleep(0.01)
        for k, text in enumerate(("我们先做登录", "那我做注册", "测试交给我")):     # 会上全认成了同一位
            client.portal.call(functools.partial(hub._heard, text, voices[0], seconds=2.0, at=0.5 + 3 * k))
        client.post("/api/utterance", json={"speaker": "李工", "text": "接口文档我来写"})
    mid = client.get("/api/state").json()["record_id"]
    assert client.post(f"/api/meetings/{mid}/people", json={"people": 0}).status_code == 422
    client.post("/api/meeting/stop")
    wait_for(client, lambda s: not s["minuting"])
    url = f"/api/meetings/{mid}/people"
    assert client.post(url, json={"people": 3}).status_code == 409          # 认人的模型没加载
    hub.ready["ears"] = hub.ears.has_speaker_model = True
    hub.ears.recognize = lambda samples, lead: ""
    hub.ears.timed = lambda samples, lead: ([], [])
    said = iter(voices[:3])
    hub.ears.windows = lambda samples, starts, width: np.stack([next(said)] * len(starts))
    assert client.post("/api/meetings/2020-01-01_000000/people", json={"people": 3}).status_code == 404
    assert client.post(url, json={"people": 3}).status_code == 202
    wait_for(client, lambda s: not s["minuting"] and s["meetings"][0]["people"] == 3)
    text = client.get(f"/api/meetings/{mid}").text
    who = dict(re.findall(r"(?m)^\[[\d:]+\] ([^：]+)：(.+)$", text.partition("## 对话")[2]))
    assert len(who) == 4 and "接口文档" in who["李工"]                       # 三个人分开了，打字的还在
    assert client.get("/api/state").json()["meetings"][0]["speakers"]
    assert len(list((hub.archive.root / "backup").glob(f"{mid}.*.md"))) == 1
    hub.audio_store.drop_audio(mid)
    r = client.post(url, json={"people": 2})
    assert r.status_code == 409 and "录音" in r.json()["detail"]


def test_long_lived_claude_token_is_tried_before_it_is_kept(client, monkeypatch, tmp_path):
    from avatar import claude_login
    monkeypatch.delenv(claude_login.ENV, raising=False)
    monkeypatch.setattr(claude_login, "TOKEN_FILE", tmp_path / "claude_token.txt")
    verdict = {"v": "login"}
    monkeypatch.setattr(claude_login, "check", lambda model, timeout=40: verdict["v"])
    client.hub.meeting.set_flag("login_ok", False)
    state = client.get("/api/state").json()
    assert state["login_ok"] is False and state["claude_login"] == {"has_token": False, "ok": False}

    r = client.put("/api/claude-login/token", json={"token": "sk-ant-oat01-abcdefghijklmnopqrstuvwxyz"})
    assert r.status_code == 400 and "用不了" in r.json()["detail"]
    assert not claude_login.TOKEN_FILE.exists()                     # 用不了的不留

    verdict["v"] = "ok"
    r = client.put("/api/claude-login/token", json={"token": "sk-ant-oat01-abcdefghijklmnopqrstuvwxyz"})
    assert r.status_code == 200 and r.json() == {"has_token": True, "ok": True}
    assert "sk-ant" not in client.get("/api/state").text            # 令牌本身读不回来
    assert client.get("/api/claude-login").json() == {"has_token": True, "ok": True}

    assert client.put("/api/claude-login/token", json={"token": "sk-ant-api03-abcdefghijklmnopqrstuvwxyz"}).status_code == 400
    assert client.put("/api/claude-login/token", json={"token": ""}).json()["has_token"] is False


@pytest.mark.parametrize("origin", ["https://other.example", "null", "http://[invalid"])
def test_foreign_pages_cannot_access_local_meetings(client, origin):
    from fastapi import WebSocketDisconnect

    headers = {"Origin": origin}
    assert client.post("/api/meeting/start", headers=headers).status_code == 403
    assert client.get("/api/state", headers=headers).status_code == 403
    for endpoint in ("/ws/events", "/ws/audio"):
        with pytest.raises(WebSocketDisconnect) as err:
            with client.websocket_connect(endpoint, headers=headers):
                pytest.fail("外站不应连上会议")
        assert err.value.code == 1008
    assert not client.hub.meeting.active


def test_local_page_can_still_receive_events(client):
    with client.websocket_connect("/ws/events", headers={"Origin": "http://127.0.0.1:8765"}) as ws:
        assert ws.receive_json()["type"] == "snapshot"


@pytest.fixture
def cloud_keys(monkeypatch, tmp_path):
    from avatar import cloud_ears
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    monkeypatch.delenv("AIROUTER_API_KEY", raising=False)
    monkeypatch.setattr(cloud_ears, "KEY_FILE", tmp_path / "dashscope_key.txt")
    monkeypatch.setattr(cloud_ears, "YUNFANG_KEY_FILE", tmp_path / "yunfang_key.txt", raising=False)
    return cloud_ears


def test_cloud_provider_switch_keeps_both_keys_private(client, cloud_keys):
    path = "/api/cloud-asr/key"
    yunfang = {"provider": "yunfang", "key": "test-only-yunfang"}
    bailian = {"provider": "bailian", "key": "test-only-bailian"}
    assert client.get("/api/cloud-asr").json() == {
        "provider": "yunfang", "has_key": False, "source": "", "error": ""}
    for stale in (bailian, {"key": bailian["key"]}):
        reply = client.put(path, json=stale)
        assert reply.status_code == 409 and stale["key"] not in reply.text
    assert not cloud_keys.key("yunfang") and not cloud_keys.key("bailian")
    saved = client.put(path, json=yunfang)
    assert saved.json() == {"provider": "yunfang", "has_key": True, "source": "file", "error": ""}
    assert client.patch("/api/settings", json={"cloud_provider": "unknown"}).status_code == 400
    assert client.patch("/api/settings", json={"cloud_provider": "bailian"}).status_code == 200
    assert client.get("/api/cloud-asr").json() == {
        "provider": "bailian", "has_key": False, "source": "", "error": ""}
    assert client.put(path, json=bailian).json() == {**saved.json(), "provider": "bailian"}
    assert client.patch("/api/settings", json={"cloud_provider": "yunfang"}).status_code == 200
    assert client.put(path, json={"provider": "bailian", "key": ""}).status_code == 409
    with client.websocket_connect("/ws/events") as ws:
        snapshot = ws.receive_json()["state"]
        assert snapshot["cloud_asr"] == saved.json() and snapshot["settings"]["cloud_rehear"] is False
        assert all(payload["key"] not in json.dumps(snapshot) for payload in (bailian, yunfang))
    assert cloud_keys.key("yunfang") == yunfang["key"]
    assert client.put(path, json={"provider": "yunfang", "key": ""}).json()["has_key"] is False
    assert cloud_keys.key("bailian") == bailian["key"]


def test_cloud_consent_is_bound_to_the_provider_shown_on_screen(client, cloud_keys):
    path = "/api/settings"
    for stale in ({}, {"expected_cloud_provider": "bailian"}):
        assert client.patch(path, json={"cloud_rehear": True, **stale}).status_code == 409
        assert not client.hub.settings.cloud_rehear
    consent = {"cloud_rehear": True, "expected_cloud_provider": "yunfang"}
    assert client.patch(path, json=consent).json()["settings"]["cloud_rehear"]
    client.patch(path, json={"cloud_rehear": False, "cloud_provider": "bailian"})
    assert client.patch(path, json=consent).status_code == 409
    assert client.patch(path, json={"cloud_rehear": True}).status_code == 200


def test_cloud_yunfang_env_protects_only_its_own_key(client, cloud_keys, monkeypatch):
    monkeypatch.setenv("AIROUTER_API_KEY", "test-only-yunfang-env")
    assert client.get("/api/cloud-asr").json() == {
        "provider": "yunfang", "has_key": True, "source": "env", "error": ""}
    for key in ("", "test-only-ignored"):
        reply = client.put("/api/cloud-asr/key", json={"provider": "yunfang", "key": key})
        assert reply.status_code == 409 and "test-only" not in reply.text
    assert client.patch("/api/settings", json={"cloud_provider": "bailian"}).status_code == 200
    assert not client.get("/api/cloud-asr").json()["has_key"]
    assert client.put("/api/cloud-asr/key", json={"key": "test-only-bailian"}).status_code == 200
    assert cloud_keys.key("bailian") == "test-only-bailian"


def test_cloud_key_controls_are_separate_from_upload_consent(client, monkeypatch, cloud_keys):
    assert client.patch("/api/settings", json={"cloud_provider": "bailian"}).status_code == 200
    path = "/api/cloud-asr/key"
    key = "example-test-only"
    saved = client.put(path, json={"key": key})
    assert saved.json() == {"provider": "bailian", "has_key": True, "source": "file", "error": ""}
    assert client.get("/api/cloud-asr").json() == saved.json()
    state = client.get("/api/state")
    assert key not in state.text and state.json()["cloud_asr"] == saved.json()
    assert state.json()["settings"]["cloud_rehear"] is False
    for bad in ("invalid format", key * 15, "   ", "#example123"):
        reply = client.put(path, json={"key": bad})
        assert reply.status_code in (400, 422) and bad not in reply.text
        assert cloud_keys.key() == key

    monkeypatch.setenv("DASHSCOPE_API_KEY", "environment-test-only")
    assert client.get("/api/cloud-asr").json() == {"provider": "bailian", "has_key": True, "source": "env", "error": ""}
    assert client.put(path, json={"key": ""}).status_code == 409
    assert client.put(path, json={"key": "ignored-test-only"}).status_code == 409
    monkeypatch.delenv("DASHSCOPE_API_KEY")
    assert cloud_keys.key() == key
    assert client.put(path, json={"key": ""}).json() == {"provider": "bailian", "has_key": False, "source": "", "error": ""}
    assert not cloud_keys.KEY_FILE.exists()


def test_invalid_claude_token_is_not_echoed(client):
    invalid = "example-" * 60
    response = client.put("/api/claude-login/token", json={"token": invalid})
    assert response.status_code == 422
    assert invalid not in response.text
