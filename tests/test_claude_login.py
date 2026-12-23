import os

import pytest

from avatar import claude_login


@pytest.fixture(autouse=True)
def no_real_token(monkeypatch, tmp_path):
    monkeypatch.delenv(claude_login.ENV, raising=False)
    monkeypatch.setattr(claude_login, "TOKEN_FILE", tmp_path / "claude_token.txt")


def test_token_is_stored_only_for_the_owner_and_can_be_removed(monkeypatch):
    assert claude_login.token() == ""
    claude_login.save_token("  sk-ant-oat01-abcdefghijklmnopqrstuvwxyz  ")
    assert claude_login.token() == "sk-ant-oat01-abcdefghijklmnopqrstuvwxyz"
    if os.name == "posix":
        assert claude_login.TOKEN_FILE.stat().st_mode & 0o777 == 0o600
    claude_login.save_token("")
    assert claude_login.token() == "" and not claude_login.TOKEN_FILE.exists()
    monkeypatch.setenv(claude_login.ENV, "sk-ant-oat01-from-env-0123456789")
    assert claude_login.token() == "sk-ant-oat01-from-env-0123456789"


def test_an_api_key_or_garbage_is_not_taken_for_a_token():
    with pytest.raises(ValueError, match="API 密钥"):
        claude_login.save_token("sk-ant-api03-abcdefghijklmnopqrstuvwxyz")
    with pytest.raises(ValueError):
        claude_login.save_token("短")
    with pytest.raises(ValueError):
        claude_login.save_token("有 空格 的 令牌 abcdefghijklmnopqrstuvwxyz")
    assert claude_login.token() == ""


def test_claude_processes_get_the_token_only_when_there_is_one(monkeypatch):
    monkeypatch.setattr(claude_login, "child_env", lambda: {"PATH": "/bin"})
    assert claude_login.ENV not in claude_login.env()
    claude_login.save_token("sk-ant-oat01-abcdefghijklmnopqrstuvwxyz")
    assert claude_login.env() == {"PATH": "/bin", claude_login.ENV: "sk-ant-oat01-abcdefghijklmnopqrstuvwxyz"}


@pytest.mark.parametrize("text, login", [
    ("大脑这一轮没有成功：Failed to authenticate: OAuth session expired and could not be refreshed", True),
    ("Invalid API key · Please run /login", True),
    ("API Error: 401 {\"type\":\"authentication_error\"}", True),
    (claude_login.EXPIRED, True),
    ("网络不稳，没整理成", False),
    ("API Error: Connection error.", False),
    ("Request timed out after 4013ms", False),
    ("", False),
])
def test_login_failures_are_told_apart_from_network_ones(text, login):
    assert claude_login.is_login_error(text) is login
