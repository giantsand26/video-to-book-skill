#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""环境变量回填。

Claude Code 的子进程（尤其 Obsidian 插件 / 子 agent 的 Bash 环境）可能未继承
ANTHROPIC_* 环境变量，导致 run_batches.py / translate.py 缺少 API 凭据而直接退出、
反复重启却无进展。缺省时从 ~/.claude/settings.json 的 env 字段回填，保证脚本独立可运行。

用法（脚本顶部）:
    try:
        from _env import load_env
        load_env()
    except Exception:
        pass
"""
import json
import os
from pathlib import Path

# 需要回填的环境变量（顺序即优先级无关紧要，逐个 setdefault）
_KEYS = (
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_MODEL",
    "ANTHROPIC_DEFAULT_HAIKU_MODEL",
    "ANTHROPIC_DEFAULT_SONNET_MODEL",
    "ANTHROPIC_DEFAULT_OPUS_MODEL",
)


def load_env():
    """把缺失的 ANTHROPIC_* 环境变量从 ~/.claude/settings.json 的 env 字段回填。

    只在「环境变量里没有该值」时回填，绝不覆盖子进程已有的显式设置。
    """
    cfg_path = Path.home() / ".claude" / "settings.json"
    if not cfg_path.exists():
        return
    try:
        env = json.loads(cfg_path.read_text(encoding="utf-8")).get("env") or {}
    except Exception:
        return
    for key in _KEYS:
        if not os.environ.get(key) and env.get(key):
            os.environ[key] = env[key]
