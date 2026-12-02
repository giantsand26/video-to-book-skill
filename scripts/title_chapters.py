#!/usr/bin/env python3
"""title_chapters.py — 用 Codex 低成本模型给每章起语义化短标题（可选）。

读 chapters.json + translated.txt，对每章取开头一小段文本，串行调 Codex
生成 6-12 字短标题，写回 chapters.json 的 title 字段。每章一次调用（输入约
150 字、输出约 10 字），总成本远低于 agent 读全文。

可选环境变量:
    CODEX_TRANSLATION_MODEL 低成本模型名，缺省使用 Codex 当前配置模型

用法:
    python3 title_chapters.py <translated.txt> <chapters.json> [--chars 150] [--sleep 1]
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

MODEL = os.environ.get("CODEX_TRANSLATION_MODEL", "")
CODEX = os.environ.get("CODEX_APP_RUNTIME_CLI_PATH", "codex")

SYSTEM = ("你是视频章节标题提炼助手。根据章节开头内容，提炼一个 6-12 字的简洁中文标题，"
          "概括本章主题。只输出标题本身，不要引号、标点或任何解释。")


def call_title(user):
    cmd = [CODEX, "exec", "--ephemeral", "--skip-git-repo-check",
           "--sandbox", "read-only", "--color", "never"]
    if MODEL:
        cmd.extend(["--model", MODEL])
    result = subprocess.run(cmd, input=SYSTEM + "\n\n" + user, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            timeout=180, check=False)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"Codex CLI 退出码 {result.returncode}")
    return result.stdout.strip()


def to_sec(ts):
    m, ss = ts.split(":")
    return int(m) * 60 + int(ss)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("translated", help="finish 输出的 translated.txt")
    p.add_argument("chapters", help="chapters.json")
    p.add_argument("--chars", type=int, default=150, help="每章送入模型的字符数（默认 150）")
    p.add_argument("--sleep", type=int, default=1, help="每次调用间隔秒数（默认 1）")
    args = p.parse_args()

    paras = []
    for block in open(args.translated, encoding="utf-8").read().split("\n\n"):
        block = block.strip()
        m = re.match(r"^\[(\d+):(\d{2})\]\s*(.*)$", block, re.S)
        if m:
            paras.append((to_sec(m.group(1) + ":" + m.group(2)), m.group(3).strip()))
    if not paras:
        sys.exit("translated.txt 解析不到任何带时间戳的段落")

    chapters = json.load(open(args.chapters, encoding="utf-8"))
    starts = [round(c["start"]) for c in chapters]

    for i, c in enumerate(chapters):
        start = starts[i]
        end = starts[i + 1] if i + 1 < len(starts) else float("inf")
        snippet = " ".join(t for ts, t in paras if start <= ts < end)[:args.chars]
        if not snippet:
            continue
        c["title"] = call_title(snippet)
        print(f"第{i + 1}章 {c['title']}", flush=True)
        if i < len(chapters) - 1:
            time.sleep(args.sleep)

    json.dump(chapters, open(args.chapters, "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(f"已写回 {len(chapters)} 章标题 -> {args.chapters}")


if __name__ == "__main__":
    main()
