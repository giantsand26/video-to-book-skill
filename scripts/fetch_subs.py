#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fetch_subs.py — 下载 YouTube 字幕的兜底链，返回明确退出码。

把「反复试错」固化成一条确定的 fallback 链，让调用方（agent）一眼判断下一步。

用法:
    python3 fetch_subs.py <URL> <输出前缀> [--lang zh-TW,zh-Hans,zh] [--auto]

流程（按序尝试，前一步成功即停止）:
    1. 用预导出 cookies（~/.config/yt-dlp/cookies.txt）直接抓
    2. 报「Sign in to confirm you're not a bot」→ 自动从 Chrome 重导 cookies 再抓一次
    3. 字幕内容为空 / 格式不可用 → 走本地代理再抓一次
    4. 切 yt-transcript-pro 多后端级联（watch → auto，打 YouTube 不同接口面）
    5. 仍失败 → 明确诊断 + 退出码 2（转本地 ASR 或 B站镜像）

退出码:
    0   成功，字幕已写入 <前缀>.<lang>.vtt
    2   字幕不可得（含「视频级 bot 检测」），应转本地 ASR 或 B站镜像
    3   其他错误（网络/参数等）
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
COOKIES = HOME / ".config" / "yt-dlp" / "cookies.txt"
PROXY = "http://127.0.0.1:7897"
VENV_BIN = HOME / ".claude" / "venvs" / "ytpro-venv" / "bin"


def yt_dlp_bin():
    # 优先永久 venv 里的 pip 新版（homebrew 老版本有 n-challenge 不兼容 bug）
    for cand in (VENV_BIN / "yt-dlp", shutil.which("yt-dlp")):
        if cand and Path(str(cand)).exists():
            return str(cand)
    raise RuntimeError("未找到 yt-dlp，请先安装")


def yttp_bin():
    p = VENV_BIN / "yt-transcript-pro"
    return str(p) if p.exists() else None


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def reexport_cookies():
    """从 Chrome 重导 cookies 到 ~/.config/yt-dlp/cookies.txt（会弹一次钥匙串）。"""
    r = run([yt_dlp_bin(), "--cookies-from-browser", "chrome", "--cookies", str(COOKIES),
             "--skip-download", "--print", "%(title)s", "https://www.youtube.com/"])
    if r.returncode == 0:
        print(f"已重导 cookies → {COOKIES}", flush=True)
        return True
    print(f"重导 cookies 失败: {r.stderr.strip()[:200]}", file=sys.stderr, flush=True)
    return False


def find_written(prefix):
    """返回 prefix* 下最新非空的字幕文件路径，没有则返回空串。"""
    found = []
    for ext in ("vtt", "srt"):
        found += [p for p in Path(prefix).parent.glob(f"{Path(prefix).name}*.{ext}")
                  if p.stat().st_size > 0]
    return str(max(found, key=lambda p: p.stat().st_mtime)) if found else ""


def try_download(url, prefix, lang, extra_args):
    """返回 (ok, 写出文件路径)。用 yt-dlp 抓，成功且非空才算数。"""
    cmd = [yt_dlp_bin(), "--no-warnings", "--skip-download",
           "--write-auto-subs", "--sub-langs", lang, "--sub-format", "vtt",
           "-o", prefix] + extra_args + [url]
    r = run(cmd)
    written = find_written(prefix)
    if r.returncode == 0 and written:
        return True, written
    return False, r.stderr


def try_yttp(url, prefix, lang):
    """用 yt-transcript-pro 多后端级联抓，成功则复制为 <前缀>.<lang>.vtt。"""
    yttp = yttp_bin()
    if not yttp:
        return False, "yt-transcript-pro 未安装"
    tmp = Path(f"{prefix}.yttp-tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    for backend in ("watch", "auto"):
        cmd = [yttp, "extract", url, "-o", str(tmp), "-f", "vtt",
               "--no-resume", "--cookies", str(COOKIES),
               "--languages", lang, "--proxy", PROXY, "-b", backend]
        run(cmd)
        subs = [p for p in list(tmp.glob("*.vtt")) + list(tmp.glob("*.srt"))
                if p.stat().st_size > 0]
        if subs:
            written = max(subs, key=lambda p: p.stat().st_mtime)
            out = Path(f"{prefix}{written.suffix}")
            shutil.copy(written, out)
            shutil.rmtree(tmp, ignore_errors=True)
            return True, str(out)
    shutil.rmtree(tmp, ignore_errors=True)
    return False, "yt-transcript-pro 未取得字幕"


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

    # 第 4 步：切 yt-transcript-pro 多后端级联（打 YouTube 不同接口面）
    ok, out = try_yttp(args.url, args.prefix, args.lang)
    if ok:
        print(f"OK {out}", flush=True)
        return 0

    # 第 5 步：全部失败 → 明确诊断
    print("字幕不可得：cookies 已重导、代理与 yt-transcript-pro 已尝试仍失败。", file=sys.stderr, flush=True)
    print("建议：转本地 Whisper ASR，或找 B站同源镜像（视频级 bot 检测时）。", file=sys.stderr, flush=True)
    return 2


if __name__ == "__main__":
    sys.exit(main())
