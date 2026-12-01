#!/usr/bin/env python3
"""title_chapters.py — 用 flash 给每章起语义化短标题（可选，成本极低）。

读 chapters.json + translated.txt，对每章取开头一小段文本，串行调 flash
生成 6-12 字短标题，写回 chapters.json 的 title 字段。每章一次调用（输入约
150 字、输出约 10 字），总成本远低于 agent 读全文。

依赖环境变量（与 run_batches.py 一致）:
    ANTHROPIC_BASE_URL / ANTHROPIC_AUTH_TOKEN(或 API_KEY) / ANTHROPIC_DEFAULT_HAIKU_MODEL

用法:
    python3 title_chapters.py <translated.txt> <chapters.json> [--chars 150] [--sleep 1]
"""
import argparse
import json
import os
import re
import socket
import sys
import time
import urllib.request

socket.setdefaulttimeout(120)

BASE_URL = os.environ.get("ANTHROPIC_BASE_URL", "").rstrip("/")
MODEL = os.environ.get("ANTHROPIC_DEFAULT_HAIKU_MODEL") or os.environ.get("ANTHROPIC_MODEL")
AUTH_TOKEN = os.environ.get("ANTHROPIC_AUTH_TOKEN")
API_KEY = os.environ.get("ANTHROPIC_API_KEY")

SYSTEM = ("你是视频章节标题提炼助手。根据章节开头内容，提炼一个 6-12 字的简洁中文标题，"
          "概括本章主题。只输出标题本身，不要引号、标点或任何解释。")


def auth_headers():
    if AUTH_TOKEN:
        return {"Authorization": f"Bearer {AUTH_TOKEN}"}
    if API_KEY:
        return {"x-api-key": API_KEY}
    raise RuntimeError("缺少 ANTHROPIC_AUTH_TOKEN 或 ANTHROPIC_API_KEY")


def call_title(user):
    payload = {"model": MODEL, "max_tokens": 64, "system": SYSTEM,
               "messages": [{"role": "user", "content": user}],
               "thinking": {"type": "disabled"}}
    headers = {"anthropic-version": "2023-06-01", "content-type": "application/json"}
    headers.update(auth_headers())
    req = urllib.request.Request(BASE_URL + "/v1/messages",
                                 data=json.dumps(payload).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode())
    return "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text").strip()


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

    if not BASE_URL:
        sys.exit("未设置 ANTHROPIC_BASE_URL")
    if not MODEL:
        sys.exit("未设置 ANTHROPIC_DEFAULT_HAIKU_MODEL")

    paras = []
    for block in open(args.translated, encoding="utf-8").read().split("\n\n"):
        block = block.strip()
        m = re.match(r"^\[(\d{1,2}):(\d{2})\]\s*(.*)$", block, re.S)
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
