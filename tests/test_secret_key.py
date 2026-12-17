# -*- coding: utf-8 -*-
"""SECRET_KEY 解析：不再回退公开硬编码默认值。"""
import os
import stat

from app.config import resolve_secret_key


def test_env_value_wins(tmp_path):
    key_file = tmp_path / ".secret_key"
    assert resolve_secret_key("from-env", str(key_file)) == "from-env"
    assert not key_file.exists()


def test_generates_and_persists_random_key(tmp_path):
    key_file = tmp_path / ".secret_key"
    first = resolve_secret_key(None, str(key_file))
    assert len(first) >= 64  # token_hex(32)
    assert first != "dev-secret-please-change-7b3f2a"
    # 重启复用同一密钥，已登录会话不失效
    assert resolve_secret_key(None, str(key_file)) == first
    if os.name == "posix":
        assert stat.S_IMODE(key_file.stat().st_mode) == 0o600


def test_unwritable_path_falls_back_to_ephemeral_random(tmp_path):
    missing_dir_key = tmp_path / "no-such-dir" / ".secret_key"
    a = resolve_secret_key(None, str(missing_dir_key))
    b = resolve_secret_key(None, str(missing_dir_key))
    assert len(a) >= 64 and a != b  # 临时随机，绝不用公开默认值
