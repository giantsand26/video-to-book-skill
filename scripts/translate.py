#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
translate.py — 分块翻译视频转写为简体中文 markdown（忠实翻译，不转述）

把「翻译」从 agent 上下文里剥离，直接调用 Codex CLI 分块翻译：
块与块互不共享上下文，译文流式追加写文件，从根本上省 token。

用法:
    python3 translate.py <transcript.json|grouped.txt> <输出.md> [model]

    transcript.json : faster-whisper 输出（[{"start","end","text"}...]）
    grouped.txt     : group.py 输出（带 [MM:SS] 前缀，时间戳会被剥离）

Codex 版本使用本机 Codex CLI，模型由 Codex 当前配置决定，也可用
CODEX_TRANSLATION_MODEL 指定低成本模型。
    CHUNK_CHARS                    可选，单块字符数，默认 2500

    model 可用命令行参数显式覆盖。

特性:
    - 断点续传：中途报错/中断，重跑会从上次完成处继续
    - 自动重试：单块失败先切半再试，仍失败则打印 request_id 并中止
    - 自动剥离国旗 emoji，减少特殊符号触发内容过滤的概率
"""

import json
import os
import re
import subprocess
import sys
import urllib.error

# ---------------------------------------------------------------------------
# 配置
# ---------------------------------------------------------------------------
CHUNK_CHARS = int(os.environ.get("CHUNK_CHARS", "2500"))
MAX_TOKENS = 4096
API_VERSION = "2023-06-01"

SYSTEM_PROMPT = (
    "你是专业的字幕翻译。请将下面的视频语音转写文本逐句忠实翻译成简体中文。\n"
    "要求：\n"
    "- 忠实原文，逐句翻译，不省略、不总结、不改写成第三人称转述\n"
    "- 原文是语音转写，可能缺标点或有错别字，请结合语境补全标点、修正明显错误，但不得增删原意\n"
    "- 修正明显的专名误译（如品牌名、人名），但不得增删原意\n"
    "- 直接输出翻译结果，不要解释、不要加任何说明、不要输出原文"
)


# ---------------------------------------------------------------------------
# 剥离国旗 emoji（region indicator symbols U+1F1E6..U+1F1FF）
# 国旗符号在部分模型的内容过滤中可能触发误判，翻译前先剥离。
# ---------------------------------------------------------------------------
def strip_flags(text):
    return re.sub(r"[\U0001F1E6-\U0001F1FF]", "", text)


# ---------------------------------------------------------------------------
# 输入读取：把两种格式统一成纯文本
# ---------------------------------------------------------------------------
def load_text(path):
    if path.endswith(".json"):
        segs = json.load(open(path, encoding="utf-8"))
        return "".join(s.get("text", "").strip() for s in segs)
    # grouped.txt：剥离行首的 [MM:SS] 时间戳
    raw = open(path, encoding="utf-8").read()
    return re.sub(r"(?m)^\s*\[\d{1,2}:\d{2}\]\s*", "", raw)


# ---------------------------------------------------------------------------
# 切块：按句子边界切，尽量接近 CHUNK_CHARS 而不切断句子
# ---------------------------------------------------------------------------
def split_chunks(text):
    sentences = re.findall(r".*?[。！？!?]|.+$", text, flags=re.S)
    chunks, cur = [], ""
    for s in sentences:
        if len(cur) + len(s) > CHUNK_CHARS and cur:
            chunks.append(cur)
            cur = s
        else:
            cur += s
    if cur.strip():
        chunks.append(cur)
    return chunks


# ---------------------------------------------------------------------------
# Codex CLI 调用
# ---------------------------------------------------------------------------
def call_api(text, model, base_url, auth_headers):
    codex = os.environ.get("CODEX_APP_RUNTIME_CLI_PATH", "codex")
    cmd = [codex, "exec", "--ephemeral", "--skip-git-repo-check",
           "--sandbox", "read-only", "--color", "never"]
    if model:
        cmd.extend(["--model", model])
    result = subprocess.run(cmd, input=SYSTEM_PROMPT + "\n\n" + text,
                            text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=600, check=False)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"Codex CLI 退出码 {result.returncode}")
    return result.stdout.strip()


# ---------------------------------------------------------------------------
# 带重试的翻译：失败先把块切半，仍失败抛出带 request_id 的错误
# ---------------------------------------------------------------------------
def translate_chunk(text, model, base_url, auth_headers, depth=0):
    try:
        return call_api(text, model, base_url, auth_headers)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "ignore")
        rid = ""
        try:
            rid = json.loads(body)["error"].get("request_id", "")
        except Exception:
            pass
        # 块还够切半，且没切太多次 → 切半重试（应对单块过大 / 单块命中风控）
        if len(text) > 400 and depth < 3:
            half = len(text) // 2
            a = translate_chunk(text[:half], model, base_url, auth_headers, depth + 1)
            b = translate_chunk(text[half:], model, base_url, auth_headers, depth + 1)
            return a + b
        raise RuntimeError(
            f"翻译失败 HTTP {e.code}: {body} (request_id: {rid})"
        ) from e


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)

    src, out = sys.argv[1], sys.argv[2]

    # 模型：命令行 > CODEX_TRANSLATION_MODEL > Codex 当前配置
    model = sys.argv[3] if len(sys.argv) > 3 else (
        os.environ.get("CODEX_TRANSLATION_MODEL")
        or ""
    )
    base_url = ""
    auth_headers = {}

    text = strip_flags(load_text(src))
    chunks = split_chunks(text)
    total = len(chunks)
    print(f"共 {total} 块，每块约 {CHUNK_CHARS} 字，Codex 模型 {model or '当前配置'}")

    # 断点续传：从 progress 文件读取已完成块数
    progress_path = out + ".progress"
    done = 0
    if os.path.exists(progress_path):
        done = int(open(progress_path).read().strip() or 0)
        print(f"检测到断点，从第 {done + 1}/{total} 块继续")

    # 流式追加写
    f = open(out, "a", encoding="utf-8")
    try:
        for i in range(done, total):
            chunk = chunks[i]
            print(f"[{i + 1}/{total}] 翻译中…（{len(chunk)} 字）", flush=True)
            translated = translate_chunk(chunk, model, base_url, auth_headers).strip()
            f.write(translated + "\n\n")
            f.flush()
            open(progress_path, "w").write(str(i + 1))
    finally:
        f.close()

    os.remove(progress_path)
    print(f"完成，已写入 {out}")


if __name__ == "__main__":
    main()
