---
name: video-to-book
description: 把视频/链接转成可阅读的文档（markdown + EPUB），存到本机 Downloads，并自动复制到 ~/同步空间/readify待上传/ 文件夹。用于用户发来 YouTube 等视频链接并说「转书」「转成文档」「存为 epub」「转书skill」「video to book」等。流程：判断有无字幕→有字幕直接抓取（优先中文，只有英文则翻译成简体）→无字幕则本地 Whisper 转写→人工校对整理成 markdown→转成 EPUB 存到 ~/Downloads 并复制到 readify待上传/。readify.ai 书架需用户手动登录上传（无法自动化），故用待上传文件夹汇总。
---

# 转书 skill

把视频/链接转成文档（`.md` + `.epub`），存到本机 Downloads。

## 前置环境（若缺失需重建）

- **代理**：YouTube 等需走本地代理 `127.0.0.1:7897`，每条命令前 export：
  `export https_proxy=http://127.0.0.1:7897 http_proxy=http://127.0.0.1:7897 HTTPS_PROXY=http://127.0.0.1:7897 HTTP_PROXY=http://127.0.0.1:7897`
- **yt-dlp / yt-transcript-pro**：统一装在永久 venv `~/.claude/venvs/ytpro-venv`（Python 3.11）。下文所有 `yt-dlp` 均指 `~/.claude/venvs/ytpro-venv/bin/yt-dlp`。⚠️ 勿用 homebrew 版（2026.10.26 的 n-challenge 求解器不兼容，只能下到图片）；Python 3.15 装不了 yt-transcript-pro 的 multidict，必须用 3.11。缺失时重建：
  ```
  /Users/nongnong/.local/bin/python3.11 -m venv ~/.claude/venvs/ytpro-venv
  ~/.claude/venvs/ytpro-venv/bin/pip install -U "yt-dlp[default]" yt-dlp-ejs yt-transcript-pro youtube-transcript-api
  ```
- **Cookie**：已预导出到 `~/.config/yt-dlp/cookies.txt`。`fetch_subs.py` 遇「Sign in to confirm you're not a bot」会自动从 Chrome 重导（弹一次钥匙串，选「始终允许」）。
- **ffmpeg**：`/opt/homebrew/bin/ffmpeg`，混合语言切段用。
- **faster-whisper**：`/tmp/whisper-venv`（被清则重建 `python3 -m venv /tmp/whisper-venv && /tmp/whisper-venv/bin/pip install faster-whisper`；模型缓存在 `~/.cache/huggingface`）。

## 工作流

1. **元数据 + 判断字幕**：`yt-dlp --cookies ~/.config/yt-dlp/cookies.txt --print "%(title)s ||| %(channel)s ||| %(duration)s秒 ||| %(upload_date)s" <URL>` 拿标题/频道/时长/日期；`yt-dlp --list-subs <URL>` 看字幕。
2. **有字幕 → 抓取**：统一 `python3 scripts/fetch_subs.py <URL> <输出前缀> [--lang zh-TW,zh-Hans,zh]`。它内置完整回退链：预导出 cookies → 自动重导 Chrome cookies → 本地代理 → yt-transcript-pro `watch`/`auto` 多后端级联。优先 `zh`/`zh-Hans`；仅英文（或 en-US 误判）抓英文再翻译。退出码 `2` = 字幕拿不到，转步骤 3 或找 B站同源镜像。
3. **无字幕/字幕不可得 → 判断语言后转写**（关键：很多访谈/解读类是混合语言）：
   - 看标题、频道、简介和音频前几句，判断**纯中文 / 纯英文 / 混合**（常见：英文访谈 + 中文主播点评，或反之）。
   - 纯中文：`transcribe.py` 默认 `zh`；纯英文：`transcribe.py <audio> <out> en` 再逐句译中文。
   - 混合：先下整段音频，按语言切换点用 ffmpeg 切成多段，各段用对应语言转写，再按时间拼接。音频下载：
     `yt-dlp -f "bestaudio/best" -x --audio-format mp3 --extractor-args "youtube:player_client=web_embedded" --js-runtimes "node:$(command -v node)" -o "audio.%(ext)s" URL`
   - **B站镜像**（YouTube 视频级封锁时）：找同内容 B站视频，`yt-dlp --cookies-from-browser chrome --write-subs --sub-langs "ai-zh" -o "sub" <BV链接>` 抓 AI 字幕，中文原声此路最稳。
4. **分组 + 分章**（本地，零 API）：`scripts/group.py <transcript.json> <grouped.txt>` 分段加 `[MM:SS]`；`scripts/split_chapters.py <transcript.json> <chapters.json>` 按停顿切章节边界。
5. **翻译/校订 + 拼装**（agent 不读全文）：`batch_text.py prepare` → `run_batches.py work/batches --sleep 4` → `batch_text.py finish` 得 `translated.txt`；`scripts/assemble.py <translated.txt> <chapters.json> <meta.json> <输出.md>` 拼 frontmatter+章节+版权。agent 只写几行 `meta.json`（title/channel/date/duration/url/language）。可选 `title_chapters.py` 起语义章节标题。
6. **转 EPUB**：`python3 scripts/md2epub.py <md> <输出.epub>` → `~/Downloads`。文件名用清理后的完整视频标题（去非法字符、空格/分隔符统一短横线），不用视频 ID、序号或 `audio/transcript` 等临时名。
7. **归档**：`mkdir -p ~/同步空间/readify待上传 && cp "<输出.epub>" ~/同步空间/readify待上传/`。
8. **readify.ai**：提示用户手动登录 `https://app.readifyai.com/library` 整批拖入（需登录，无法自动化）。

## 核心规则（务必遵守）

- **忠实逐句，不做转述或总结**：访谈保留一问一答 + `**A**：` / `> **主持人**：` 标注，第一人称逐句译，不省略、不写成「他表示/他认为」；独白保留第一人称原貌。
- **中文原声只整理不改写**：补标点、改正同音错字/专名/数字（如「福利投资」→「复利投资」「归股」→「硅谷」）、删 ASR 幻觉重复。要按语义捋顺句子，不能把 Whisper 逗号分段当成品，但不得改原意语气。
- **英文原声逐句译简体**：修正明显 ASR 专名错误（the video→NVIDIA、clock release→Claude 发布 等），不增删原意。
- **agent 绝不读全文**：`grouped.txt`/转写/译文只喂脚本，绝不读进 agent 上下文——这是最大的 token 浪费源。章节、拼装、说话人标注都交本地脚本或 flash 单 pass。
- **串行不并发**：`run_batches.py work/batches --sleep 4` 串行执行，脚本内建指数退避与「只补缺失段」；绝不手动并发或整批重发（并发曾把 18 次调用膨胀成约 100 次）。连续两次失败的段交当前会话校订。
- **中文默认全篇校订 `--all`**：Whisper 中文逗号切句/缺标点/近音错字普遍且规则测不到，默认全篇捋顺；只有分层抽样（开头/中间/结尾 + 专名密集 + 低音质段）近乎干净才跳过。禁止凭标点数量或小样本宣布「干净」。
- **专名表每视频维护一次**：只记有上下文证据的名称，保持原始转写，疑似幻觉先核对再删；无说话人证据不虚构标签。
- **frontmatter**：title/channel/date/duration/url/language/transcription-note（注明「英文部分逐句翻译、中文部分按原话整理」等）；正文用 `##` 分节，结尾加版权声明。
- **完稿自检**：程序检查时间戳/空段/重复/超长无标点段，EPUB 的 ZIP/目录/正文，比对 Downloads 与同步副本哈希；只修失败环节，结构检查与语义抽查各一轮，修复后只复查受影响部分。

## 脚本（本 skill 的 scripts/ 目录下）

- `fetch_subs.py <URL> <前缀> [--lang ...]` —— 字幕兜底链：预导出 cookies → 重导 Chrome cookies → 代理 → yt-transcript-pro 级联；退出码 `2` 转 ASR/镜像。
- `transcribe.py <audio.mp3> <transcript.json> [language]` —— faster-whisper small/int8 转写，缺省 `zh`。
- `group.py <json> <grouped.txt>` / `split_chapters.py <json> <chapters.json>` —— 分段+时间戳 / 章节边界（零 API）。
- `batch_text.py prepare|accept|finish` —— 结构化小批次、逐 ID 缓存、只补失败段、完整性检查。
- `run_batches.py <workdir> [--sleep 4] [--glossary FILE]` —— 串行调 API、指数退避、自动 accept 只补缺失段。
- `title_chapters.py <translated.txt> <chapters.json>` —— 可选：flash 给每章起 6-12 字标题。
- `assemble.py <translated.txt> <chapters.json> <meta.json> <out.md>` —— 拼 frontmatter+章节+版权（零 API）。
- `md2epub.py <md> <epub>` —— 标准 EPUB3（nav + toc.ncx），按 `##` 分章。
- `translate.py <json|txt> <out.md>` —— 旧兼容脚本（剥离时间戳，不保逐段对应），成品需时间戳时勿用。
- 翻译/校订依赖 env：`ANTHROPIC_BASE_URL` / `ANTHROPIC_AUTH_TOKEN`(或 `ANTHROPIC_API_KEY`) / `ANTHROPIC_DEFAULT_HAIKU_MODEL`。

## 输出位置

- markdown：vault 的 `youtube-transcript/` 目录。
- EPUB：`/Users/nongnong/Downloads/`，并自动复制到 `/Users/nongnong/同步空间/readify待上传/`；两处均用清理后的完整视频标题命名。

## 注意

- **混合语言不能用单一 language 转写**——英文段用 `zh` 会产生大量无意义幻觉重复；务必先切段再分语言。
- 中文音频优先直接转写（比「英文字幕再翻译」更准）；YouTube 中文翻译/自动字幕常 429 限流，无字幕直接 Whisper 最稳。
- 「Sign in to confirm you're not a bot」若**对照视频能过、目标视频仍报错**，是「视频级 bot 检测」，cookie/代理/yt-transcript-pro 都绕不开 → 直接 B站镜像或本地 ASR，别反复重试。
- 生成的 EPUB 用 Apple Books（图书）双击打开。
