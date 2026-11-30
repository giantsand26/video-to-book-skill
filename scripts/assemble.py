#!/usr/bin/env python3
"""assemble.py — 本地拼装最终 markdown（零 API，免 agent 读全文拼装）。

读 finish 输出的 translated.txt（[MM:SS] 文本）、split_chapters.py 输出的 chapters.json
和元数据 meta.json，按时间戳把段落归入章节，拼出带 frontmatter + ## 章节 + 版权声明的成稿。

用法:
    python3 assemble.py <translated.txt> <chapters.json> <meta.json> <输出.md>

meta.json 字段（均可选）:
    title, channel, date, duration, url, language, transcription-note, copyright
"""
import json
import re
import sys


def to_sec(ts):
    m, ss = ts.split(":")
    return int(m) * 60 + int(ss)


def fmt(sec):
    sec = int(round(sec))
    return f"{sec // 60:02d}:{sec % 60:02d}"


def load_translated(path):
    paras = []
    for block in open(path, encoding="utf-8").read().split("\n\n"):
        block = block.strip()
        m = re.match(r"^\[(\d{1,2}):(\d{2})\]\s*(.*)$", block, re.S)
        if m:
            paras.append((to_sec(m.group(1) + ":" + m.group(2)), m.group(3).strip()))
    return paras


def main():
    if len(sys.argv) < 5:
        print(__doc__)
        sys.exit(1)
    translated, chapters_path, meta_path, out = sys.argv[1:5]

    paras = load_translated(translated)
    if not paras:
        sys.exit("translated.txt 解析不到任何带时间戳的段落")
    chapters = json.load(open(chapters_path, encoding="utf-8"))
    meta = json.load(open(meta_path, encoding="utf-8"))

    starts = [round(c["start"]) for c in chapters]
    sections = [[] for _ in starts]
    for ts, text in paras:
        idx = 0
        for i in range(len(starts) - 1, -1, -1):
            if ts >= starts[i]:
                idx = i
                break
        sections[idx].append((ts, text))

    lines = ["---"]
    for k in ("title", "channel", "date", "duration", "url", "language",
              "transcription-note"):
        if meta.get(k):
            lines.append(f"{k}: {meta[k]}")
    lines += ["---", ""]

    last_ts = paras[-1][0]
    for i, sec in enumerate(sections):
        if not sec:
            continue
        start = starts[i]
        end = starts[i + 1] if i + 1 < len(starts) else last_ts + 1
        title = chapters[i].get("title")
        head = f"## {title}" if title else f"## {fmt(start)} - {fmt(end)}"
        lines += [head, ""]
        for ts, text in sec:
            lines += [f"[{fmt(ts)}] {text}", ""]

    copyright = meta.get("copyright") or \
        "> 本文档由视频语音转写整理，仅供个人学习研究使用，版权归原作者所有。"
    lines += [copyright, ""]

    open(out, "w", encoding="utf-8").write("\n".join(lines))
    filled = len([s for s in sections if s])
    print(f"成稿 {len(paras)} 段 / {filled} 章 -> {out}")


if __name__ == "__main__":
    main()
