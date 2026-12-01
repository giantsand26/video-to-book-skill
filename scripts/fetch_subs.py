#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fetch_subs.py — 下载 YouTube 字幕，带 cookies 自动重导与代理回退。

把「反复试错」固化成一条确定的 fallback 链，并返回明确退出码，让调用方（agent）
一眼判断下一步是「继续」还是「转本地 Whisper ASR」。

用法:
    python3 fetch_subs.py <URL> <输出前缀> [--lang zh-TW,zh-Hans,zh] [--auto]

流程（按序尝试，前一步成功即停止）:
    1. 用预导出 cookies（~/.config/yt-dlp/cookies.txt）直接抓
    2. 报「Sign in to confirm you're not a bot」→ 自动从 Chrome 重导 cookies 再抓一次
    3. 字幕内容为空 / 格式不可用 → 走本地代理再抓一次
    4. 仍失败 → 明确诊断 + 退出码 2（提示转本地 ASR）

退出码:
    0   成功，字幕已写入 <前缀>.<lang>.vtt
    2   字幕不可得，应转本地 Whisper ASR（音频可下）
    3   其他错误（网络/参数等）
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

COOKIES = Path.home() / ".config" / "yt-dlp" / "cookies.txt"
PROXY = "http://127.0.0.1:7897"
# 报错关键字 → 对应 fallback 动作
BOT_MSG = "Sign in to confirm you're not a bot"
NO_FORMAT_MSG = "Requested format is not available"


def yt_dlp_bin():
    # 优先用 PATH 里的；homebrew 老版本有 n-challenge 不兼容 bug 时退回 /tmp 新版
    for cand in (shutil.which("yt-dlp"), "/tmp/ytvenv/bin/yt-dlp"):
        if cand and Path(cand).exists():
            return cand
    raise RuntimeError("未找到 yt-dlp，请先安装")


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def reexport_cookies():
    """从 Chrome 重导 cookies 到 ~/.config/yt-dlp/cookies.txt（会弹一次钥匙串）。"""
    ytdlp = yt_dlp_bin()
    r = run([ytdlp, "--cookies-from-browser", "chrome", "--cookies", str(COOKIES),
             "--skip-download", "--print", "%(title)s", "https://www.youtube.com/"])
    if r.returncode == 0:
        print(f"已重导 cookies → {COOKIES}", flush=True)
        return True
    print(f"重导 cookies 失败: {r.stderr.strip()[:200]}", file=sys.stderr, flush=True)
    return False


def try_download(url, prefix, lang, extra_args):
    """返回 (ok, stderr)。ok=True 且字幕文件非空才算成功。"""
    ytdlp = yt_dlp_bin()
    out = f"{prefix}"
    cmd = [ytdlp, "--no-warnings", "--skip-download",
           "--write-auto-subs", "--sub-langs", lang, "--sub-format", "vtt",
           "-o", out] + extra_args + [url]
    r = run(cmd)
    err = r.stderr
    # 检查是否真的写出了非空字幕
    written = ""
    for ext in ("vtt", "srt"):
        p = Path(f"{out}.{ext}")
        if p.exists() and p.stat().st_size > 0:
            written = str(p)
            break
    if r.returncode == 0 and written:
        return True, written
    return False, err


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("url")
    p.add_argument("prefix")
    p.add_argument("--lang", default="zh-TW,zh-Hans,zh")
    p.add_argument("--auto", action="store_true", help="额外尝试自动字幕")
    args = p.parse_args()

    COOKIES.parent.mkdir(parents=True, exist_ok=True)

    # 第 1 步：预导出 cookies
    if COOKIES.exists():
        ok, out = try_download(args.url, args.prefix, args.lang, ["--cookies", str(COOKIES)])
        if ok:
            print(f"OK {out}", flush=True)
            return 0
    else:
        print("预导出 cookies 不存在", flush=True)

    # 第 2 步：报 bot 验证 → 重导 cookies 再试
    if reexport_cookies():
        ok, out = try_download(args.url, args.prefix, args.lang, ["--cookies", str(COOKIES)])
        if ok:
            print(f"OK {out}", flush=True)
            return 0

    # 第 3 步：走代理再试一次（IP 限流时唯一可能绕过的手段）
    ok, out = try_download(args.url, args.prefix, args.lang, ["--cookies", str(COOKIES), "--proxy", PROXY])
    if ok:
        print(f"OK {out}", flush=True)
        return 0

    # 第 4 步：全部失败 → 明确诊断
    print("字幕不可得：cookies 已重导、代理已尝试仍失败。", file=sys.stderr, flush=True)
    print("建议：转本地 Whisper ASR（下载音频 → transcribe.py）。", file=sys.stderr, flush=True)
    return 2


if __name__ == "__main__":
    sys.exit(main())
