#!/usr/bin/env python3
"""split_chapters.py — 按停顿间隔自动划分章节（零 API，免 agent 读全文分章）。

读 whisper/字幕转写 JSON（[{"start","end","text"}]），按相邻段之间的停顿切分：
停顿 >= --gap（默认 4 秒）且当前章节已积累 >= --min（默认 60 秒）时，在此切分。
输出 chapters.json：[{"start": 秒}]，标题由 assemble.py 用时间范围填充。

用法:
    python3 split_chapters.py <transcript.json> <chapters.json> [--gap 4] [--min 60]
"""
import argparse
import json
import sys


def fmt(sec):
    sec = int(round(sec))
    return f"{sec // 60:02d}:{sec % 60:02d}"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", help="whisper/字幕转写 JSON")
    p.add_argument("out", help="输出 chapters.json")
    p.add_argument("--gap", type=float, default=4.0, help="判定分章的停顿秒数（默认 4）")
    p.add_argument("--min", type=float, default=60.0, help="章节最短时长秒数（默认 60）")
    args = p.parse_args()

    segs = json.load(open(args.src, encoding="utf-8"))
    segs = [s for s in segs if s.get("text", "").strip()]
    if not segs:
        sys.exit("转写为空，无法分章")

    chapters = []
    cur_start = segs[0]["start"]
    prev_end = segs[0]["end"]
    for s in segs[1:]:
        gap = s["start"] - prev_end
        if gap >= args.gap and (s["start"] - cur_start) >= args.min:
            chapters.append({"start": round(cur_start, 2)})
            cur_start = s["start"]
        prev_end = s["end"]
    chapters.append({"start": round(cur_start, 2)})

    json.dump(chapters, open(args.out, "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(f"{len(chapters)} 章: " + " ".join(fmt(c["start"]) for c in chapters))


if __name__ == "__main__":
    main()
