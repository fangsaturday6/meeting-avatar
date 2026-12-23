"""Codex 后台任务只提交受限的文本，测试不接触实际登录和个人资料。"""
import asyncio

import pytest

from avatar import glossary, slow_brain
from avatar.config import Settings
from avatar.meeting import Task
from avatar.slow_brain import SlowBrain


@pytest.fixture
def worker(tmp_path, monkeypatch):
    from avatar import codex_client

    monkeypatch.setattr(slow_brain, "MEETINGS_DIR", tmp_path / "meetings")
    monkeypatch.setattr(slow_brain, "DESIGN_DIR", tmp_path / "designs")
    monkeypatch.setattr(glossary, "GLOSSARY_FILE", tmp_path / "glossary.txt")
    brain = SlowBrain(Settings(brain_provider="codex"))
    brain.calls = []
    brain.progress = []
    brain.answer = "做好了"

    async def fake(prompt, *, search=False):
        brain.calls.append((prompt, search))
        if isinstance(brain.answer, BaseException):
            raise brain.answer
        return brain.answer

    async def no_claude(*args, **kwargs):
        pytest.fail("不应调用 Claude")

    monkeypatch.setattr(codex_client, "complete", fake)
    monkeypatch.setattr(brain, "_attempt", no_claude)
    return brain


async def test_research_is_the_only_web_task(worker):
    result = await worker.run(Task(1, "查资料", "联网验证天气"), worker.progress.append)
    assert result.ok and result.text == "做好了" and worker.progress
    prompt, search = worker.calls[0]
    assert search and "联网验证天气" in prompt and "来源" in prompt


async def test_minutes_and_polish_share_the_existing_templates(worker):
    dialogue = "[11:05:00] 小王：下周上线。"
    worker.answer = "上线时间\n\n### 概要\n下周上线。"
    result = await worker.summarize(dialogue)
    assert result.ok and result.text == worker.answer
    prompt, search = worker.calls[0]
    assert not search and "### 待办" in prompt and dialogue in prompt
    worker.answer = "[11:05:00] 小王：下周发布。"
    assert await worker.polish(dialogue) == worker.answer
    assert not worker.calls[-1][1] and dialogue in worker.calls[-1][0]
    worker.answer = "[11:05:00] 陌生人：下周发布。"
    assert await worker.polish(dialogue) == ""


async def test_meeting_context_excludes_private_symlink_and_guarded(worker, tmp_path):
    task = Task(1, "查会议", "上次决定了什么")
    assert not (await worker.run(task, worker.progress.append)).ok
    meetings = tmp_path / "meetings"
    meetings.mkdir()
    (meetings / "2026-11-10_120000.md").write_text("---\nprivate: yes\n---\n不许读")
    (tmp_path / "outside.md").write_text("越界")
    (meetings / "2026-11-10_130000.md").symlink_to(tmp_path / "outside.md")
    assert not (await worker.run(task, worker.progress.append)).ok
    (meetings / "2026-11-10_140000.md").write_text("---\nprivate: \n---\n周一上线")
    assert (await worker.run(task, worker.progress.append)).ok
    prompt, search = worker.calls[0]
    assert not search and "周一上线" in prompt and "不许读" not in prompt and "越界" not in prompt
    worker.settings.role = "delegate"
    assert not (await worker.run(task, worker.progress.append)).ok and len(worker.calls) == 1


async def test_code_uses_main_project_only_and_avoids_sensitive_material(worker, tmp_path):
    task = Task(1, "查代码", "确认连接服务器的 connect_server 在哪")
    assert not (await worker.run(task, worker.progress.append)).ok
    root = tmp_path / "project"
    root.mkdir()
    worker.settings.project_dir = str(root)
    (tmp_path / "private.py").write_text("connect_server 不许读")
    (root / "link.py").symlink_to(tmp_path / "private.py")
    (root / "dirlink").symlink_to(tmp_path, target_is_directory=True)
    for name in ("workspace/secret.py", ".claude/rules.py", ".env", "keys.pem", "credentials.py", "secrets.js"):
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text("connect_server 不许读")
    (root / "server.py").write_text('API_KEY = "不许读"\ndef connect_server():\n    pass\n')
    assert (await worker.run(task, worker.progress.append)).ok
    prompt, search = worker.calls[0]
    assert not search and "server.py" in prompt and "def connect_server" in prompt
    assert "不许读" not in prompt and str(tmp_path) not in prompt
    assert not any(str(tmp_path) in line for line in worker.progress)


async def test_design_requires_html_and_writes_only_a_new_fixed_file(worker, tmp_path):
    task = Task(17, "做设计", "出一个登录页")
    assert not (await worker.run(task, worker.progress.append)).ok
    worker.answer = "```html\n<!DOCTYPE html><html><head></head><body>登录页</body></html>\n```"
    result = await worker.run(task, worker.progress.append)
    assert result.ok and result.artifact.startswith("/designs/task-17-")
    path = tmp_path / result.artifact.lstrip("/")
    assert path.name == "index.html" and "登录页" in path.read_text() and "```" not in path.read_text()
    assert "Content-Security-Policy" in path.read_text() and "<html>" not in result.text
    assert not worker.calls[-1][1] and str(tmp_path) not in worker.calls[-1][0]


async def test_codex_failures_and_cancel_do_not_fall_back(worker):
    from avatar.codex_client import CodexError

    worker.answer = CodexError("Codex 登录已过期")
    fail = await worker.summarize("[11:05:00] 小王：测试。")
    assert not fail.ok and "Codex 登录" in fail.text
    worker.answer = TimeoutError()
    assert not (await worker.run(Task(2, "查资料", "接口"), worker.progress.append)).ok
    worker.answer = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await worker.run(Task(2, "查资料", "接口"), worker.progress.append)


async def test_lookup_with_only_excluded_files_stays_local(worker, tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    worker.settings.project_dir = str(root)
    (root / "server.py").write_text("-----BEGIN PRIVATE KEY-----\nexcluded\n")
    (root / ".env").write_text("excluded")
    task = Task(2, "查代码", "检查 server.py")
    assert not (await worker.run(task, worker.progress.append)).ok
    worker.settings.project_dir = str(root / "workspace")
    (root / "workspace").mkdir()
    (root / "workspace" / "server.py").write_text("excluded")
    assert not (await worker.run(task, worker.progress.append)).ok and not worker.calls


async def test_symlinked_design_directory_cannot_escape_workspace(worker, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / "designs").symlink_to(outside, target_is_directory=True)
    worker.answer = "<html>登录</html>"
    task = Task(1, "做设计", "登录")
    assert not (await worker.run(task, worker.progress.append)).ok
    assert not list(outside.iterdir())


async def test_research_and_minutes_failures_are_safe(worker):
    from avatar.codex_client import CodexError

    worker.answer = CodexError("Codex 登录已过期")
    fail = await worker.run(Task(1, "查资料", "接口"), worker.progress.append)
    assert not fail.ok and "Codex 登录" in fail.text
    worker.answer = TimeoutError()
    fail = await worker.summarize("[11:05:00] 小王：测试。")
    assert not fail.ok and "太长" in fail.text
    worker.answer = "  "
    fail = await worker.summarize("[11:05:00] 小王：测试。")
    assert not fail.ok and "没有得到结果" in fail.text


async def test_disconnected_codex_does_not_leak_raw_errors(worker):
    worker.answer = BrokenPipeError("不应公开的底层异常")
    result = await worker.summarize("[11:05:00] 小王：测试。")
    assert not result.ok and "Codex" in result.text and "不应公开" not in result.text


async def test_history_never_pads_results_with_unrelated_records(worker, tmp_path):
    meetings = tmp_path / "meetings"
    meetings.mkdir()
    (meetings / "2026-11-09_120000.md").write_text("---\nprivate: \n---\n蓝色版本周五发布")
    (meetings / "2026-11-10_120000.md").write_text("---\nprivate: \n---\n橙色预算")
    assert (await worker.run(Task(3, "查会议", "蓝色版本"), worker.progress.append)).ok
    assert "橙色预算" not in worker.calls[0][0]
    assert not (await worker.run(Task(4, "查会议", "紫色歌曲"), worker.progress.append)).ok
    assert len(worker.calls) == 1
    assert (await worker.run(Task(5, "查会议", "上次讨论了什么"), worker.progress.append)).ok
    assert "橙色预算" in worker.calls[-1][0] and "蓝色版本" not in worker.calls[-1][0]


async def test_last_meeting_excludes_current_record(worker, tmp_path):
    meetings = tmp_path / "meetings"
    meetings.mkdir()
    (meetings / "2026-11-09_120000.md").write_text("---\nprivate: \n---\n昨天的旧记录")
    (meetings / "2026-11-10_120000.md").write_text("---\nprivate: \n---\n本场内容")
    worker.current_id = lambda: "2026-11-10_120000"
    assert (await worker.run(Task(1, "查会议", "上次开会"), worker.progress.append)).ok
    assert "昨天的旧记录" in worker.calls[0][0] and "本场内容" not in worker.calls[0][0]
