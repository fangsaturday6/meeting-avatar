"""会议大脑切换。只用假部件和临时文件，不依赖本机登录。"""
import pytest
from starlette.testclient import TestClient

from avatar import knowledge, models
from avatar.api import Hub, create_app
from avatar.archive import Archive
from avatar.config import Settings
from avatar.recorder import AudioStore
from tests.fakes import FakeBrain, FakeMouth, FakeWorker


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "missing", lambda include_optional=True: [models.ASR])
    save = Settings.save
    monkeypatch.setattr(Settings, "save", lambda self: save(self, tmp_path / "settings.json"))
    project = tmp_path / "projects" / "shop"
    project.mkdir(parents=True)
    (project / "README.md").write_text("# 店铺\n\n测试店铺简介。", encoding="utf-8")
    settings = Settings(project_dir=str(project), fast_model="claude-fast", slow_model="claude-slow",
                        announce=False, silence_nudge=0.0)
    hub = Hub(settings=settings, brain=FakeBrain(), mouth=FakeMouth(), worker=FakeWorker(),
              archive=Archive(tmp_path / "meetings"), audio_store=AudioStore(tmp_path / "audio"))
    with TestClient(create_app(hub)) as c:
        c.hub = hub
        yield c


def test_legacy_settings_default_to_claude(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text('{"name":"小林","fast_model":"claude-fast"}', encoding="utf-8")
    settings = Settings.load(path)
    assert settings.brain_provider == "claude"
    assert (settings.name, settings.fast_model) == ("小林", "claude-fast")


@pytest.mark.parametrize("provider", ["", "unknown", None, 1, ["codex"]])
def test_provider_rejects_invalid_values(client, provider):
    response = client.patch("/api/settings", json={"brain_provider": provider})
    assert response.status_code == 400
    assert client.get("/api/state").json()["settings"]["brain_provider"] == "claude"


def test_switch_persists_resets_login_and_keeps_models(client, tmp_path):
    original = client.get("/api/state").json()["settings"]
    client.hub.meeting.set_flag("login_ok", False)
    response = client.patch("/api/settings", json={"brain_provider": "codex"})
    assert response.status_code == 200 and response.json()["changed"] == ["brain_provider"]
    state = client.get("/api/state").json()
    assert state["login_ok"] is True
    assert state["settings"] == {**original, "brain_provider": "codex"}
    assert Settings.load(tmp_path / "settings.json").to_dict() == state["settings"]

    client.hub.meeting.set_flag("login_ok", False)
    assert client.patch("/api/settings", json={"brain_provider": "claude"}).status_code == 200
    assert client.get("/api/state").json()["login_ok"] is True
    assert Settings.load(tmp_path / "settings.json").to_dict() == original


def test_switch_rejected_during_meeting(client):
    assert client.post("/api/meeting/start").json()["status"] == "listening"
    assert client.patch("/api/settings", json={"brain_provider": "codex"}).status_code == 409
    assert client.patch("/api/settings", json={"engagement": "quiet"}).status_code == 200
    assert client.get("/api/state").json()["settings"]["brain_provider"] == "claude"


@pytest.mark.parametrize("pending", ["minuting", "polishing", "redoing"])
def test_switch_rejected_while_processing_recording(client, monkeypatch, pending):
    # 只模拟登记中的任务，退出前恢复，避免让 close() 去取消假任务。
    with monkeypatch.context() as patch:
        patch.setattr(client.hub, pending, {"test"} if pending == "redoing" else {"test": object()})
        assert client.patch("/api/settings", json={"brain_provider": "codex"}).status_code == 409
        assert client.get("/api/state").json()["settings"]["brain_provider"] == "claude"
    assert client.patch("/api/settings", json={"brain_provider": "codex"}).status_code == 200


def test_codex_briefing_omits_claude_context_and_previous_minutes(client, monkeypatch):
    hub = client.hub
    session = knowledge.Session(1, "历史会话标题", "shop", hub.settings.project_dir)
    monkeypatch.setattr(knowledge, "recent_sessions", lambda projects: [session])
    monkeypatch.setattr(knowledge, "owner_rules", lambda: "私下规矩")
    monkeypatch.setattr(knowledge, "memory_index", lambda project: "私有记忆")
    monkeypatch.setattr(hub.archive, "last_minutes", lambda: "上次会议报价")
    private = ("历史会话标题", "私下规矩", "私有记忆", "上次会议报价")
    claude = hub.briefing()
    assert all(item in claude for item in private)
    assert client.patch("/api/settings", json={"brain_provider": "codex"}).status_code == 200
    codex = hub.briefing()
    assert not any(item in codex for item in private)


def test_invalid_patch_cannot_partially_switch(client):
    patch = {"brain_provider": "codex", "speed": 100}
    assert client.patch("/api/settings", json=patch).status_code == 400
    assert client.hub.settings.brain_provider == "claude"


def test_archive_keeps_original_provider_when_resaved(client):
    client.patch("/api/settings", json={"brain_provider": "codex"})
    client.post("/api/meeting/start")
    m = client.hub.meeting
    m.add_line("human", "今天的测试安排")
    client.post("/api/meeting/stop")
    client.patch("/api/settings", json={"brain_provider": "claude"})
    m.save()
    assert m.archive.meta(m.record_id)["brain_provider"] == "codex"


def test_generated_page_is_isolated(client):
    from avatar.config import DESIGN_DIR

    (DESIGN_DIR / "demo.html").write_text("<h1>test</h1>")
    response = client.get("/designs/demo.html")
    assert response.status_code == 200
    assert "sandbox allow-scripts;" in response.headers["Content-Security-Policy"]


async def test_backfill_does_not_send_old_meetings_to_a_new_provider(tmp_path):
    hub = Hub(Settings(brain_provider="codex"), brain=FakeBrain(), mouth=FakeMouth(), worker=FakeWorker(),
              archive=Archive(tmp_path), save_settings=False)
    for n, provider in enumerate(("", "brain_provider: claude\n", "brain_provider: codex\n")):
        (tmp_path / f"2026-11-1{n}_090000.md").write_text(
            f"---\n{provider}lines: 6\n---\n\n## 对话\n\n[09:01:02] 小李：测试{n}\n")
    await hub._backfill_minutes()
    assert len(hub.worker.summarized) == 1 and "测试2" in hub.worker.summarized[0]
    await hub.close()


async def test_cancelled_polish_broadcasts_unlock(tmp_path):
    import asyncio
    hub = Hub(Settings(), brain=FakeBrain(), mouth=FakeMouth(), worker=FakeWorker(),
              archive=Archive(tmp_path), save_settings=False)
    q = hub.meeting.subscribe()
    stale = asyncio.create_task(asyncio.sleep(60))
    hub.polishing["previous"] = stale
    hub._cancel_polish("previous")
    assert q.get_nowait() == {"type": "polishing", "polishing": []}
    await asyncio.gather(stale, return_exceptions=True)
    await hub.close()
