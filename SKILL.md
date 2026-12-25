---
name: shengxue-mg-video
description: 把「西安升学」账号审核通过的口播稿做成 MG 讲解视频（720×1280 竖版，小红书/抖音通用）。用于：按 MG 模板制作/渲染升学视频、把 视频脚本.md 或 script-douyin.md 的逐字稿＋MG 章节表变成成片、出封面、抽帧 QA、mux 混音收尾。包含工程脚手架、逐句 TTS 词级时间、卡拉 OK 字幕、BGM 合成与混音、PIL 逐帧渲染、交付记录。触发词：MG 视频、做视频、出成片、渲染视频、剪一条升学视频、出封面、抽帧、production-notes。不负责选题抓取与研究卡。
---

# 西安升学 · MG 讲解视频制作

把一份**已审核通过**的文字稿做成一条 MG 讲解视频（路线 A：Python + PIL 逐帧 + ffmpeg）。

**边界**：本 skill 只做「文字稿 → 成片」。选题抓取、研究卡、文案不在内。文字稿必须先经账号拥有者审核；**不发布、不私信、不承诺录取**；只排小红书 + 抖音（视频号暂停）。

## 先读（按需）

- `references/visual-spec.md` — 画布 / 配色 / 五区坐标 / 动画 / 六场景 / 升学适配（写 scene 前必读）
- `references/pipeline.md` — 每一步命令、每个文件改什么、production-notes 模板、报错速查
- `references/pitfalls-qa.md` — 踩坑清单 + 交付 QA
- `references/script-guide.md` — 手上没有脚本时才读（家长视角 / 深度 6 条 / 章节结构 / 钩子公式）
- 项目内规则（在 `xian-zhongkao-video` 时）：`docs/2026-12-23-mg-template-rule.md`、`docs/mg-template/MG视频制作交接手册.md` §3–6、§9、§11、`docs/2026-12-23-parent-perspective-rule.md`

## 路径与前置

```bash
PROJ=/Users/liu/Desktop/升学/xian-zhongkao-video   # 默认项目根（可改）
PY="$PROJ/.venv-edge/bin/python"                    # 必须用它：edge-tts 7.4.2+ / Pillow / numpy
SKILL="$HOME/.agents/skills/shengxue-mg-video"      # 本 skill
```

- 输入：`docs/<topic>/script-douyin.md` 或 `research/weekly/<date>/视频脚本.md`（含 `## 逐字稿` 表 + `## MG 章节表`）
- 字体：`$PROJ/docs/mg-template/fonts/NotoSansCJKsc-{Black,Bold,Medium,Regular}.otf`；ffmpeg / ffprobe 在 PATH
- 输出：`$PROJ/docs/<topic>/mg-render/`（工程 + 记录）、`$PROJ/out/<slug>-mg/<slug>.mp4` + `-cover.png`

## 6 步流水线（每步不过不往下走）

### 0 · 校验脚本

```bash
$PY "$SKILL/scripts/check_script.py" "$PROJ/docs/<topic>/script-douyin.md"
```

必须全过：每句 ≤22 字、句类 ∈ {观点,步骤,数字,对比,结果}、场景在白名单、章节句子不重不漏、末章 `end_cta`。多选题文件（周度 `视频脚本.md`）会逐条检查。

### 1 · 起工程

```bash
$PY "$SKILL/scripts/scaffold.py" --project "$PROJ" --topic-dir docs/<topic> --slug <slug>
cd "$PROJ/docs/<topic>/mg-render"
```

已有 `mg-render/` 就跳过（别覆盖别人的工程）。脚手架 = `tts.py / build_subs.py / make_audio.py / render.py`（全套 chrome + 六场景零件 + 2 个示例 scene，开箱可跑）。

### 2 · 填 SENTENCES → TTS

把逐字稿逐句抄进 `tts.py` 的 `SENTENCES`：`{"id":1,"ch":"01","text":"…","lines":[…]}`，`text` 与逐字稿一字不差，`id` 从 1 连续。

```bash
$PY tts.py     # → timing.json + audio/sNN.mp3
```

看：每条 `text_match=True`；`TOTAL` 秒数落在档位（深度 90–120s / 轻量 30–60s）。不在 → 先删字；再 `RATE` ±2%（+10% ≈ 4.3 字/秒）；`HOLD` 2.5–3.5。

### 3 · 填 SUBS + CH

`build_subs.py`：`SUBS = (句号, 锚点, [≤2 行, 每行 ≤17 字])`；`CH = (章号, 起始句号, 白标题, 红标题)`。`"".join(lines)` 必须等于句子原文的连续切片。

```bash
$PY build_subs.py     # → subs.json，打印每章起止；核对章数 / 章号连续
```

### 4 · 混音（代码不改）

```bash
$PY make_audio.py     # → voice.wav / music.wav / mix.wav + volumedetect
```

期望：mean ≈ −19 ~ −22 dB、max ≈ −1.5 ~ −2.5 dB（≤0 即过）。

### 5 · 写 SCENES → 静帧 → 成片

每章一个 `scene_NN(img, t)`，**只改 SCENES 段**（chrome：`draw_header / draw_subtitles / draw_chapter` 不动）：

- 入场一律 `wt(句号, "关键词")`（该词被朗读的绝对时刻），别写死秒数；`if p > 0:` 再画；`ease_back` 字号用 `min(1.0, p + 0.02)`。
- 只用六种场景：`single_focus` / `vs_compare` / `stamp_and_documents` / `numbered_list` / `end_cta` / `tag_chips`。
- 用现成零件：`chip / card_box / doc_card / numbered_card / stamp / vs_badge / fit_font / ctext_mid / paste_alpha / layer`。

```bash
$PY render.py stills   # → stills/ + contact-sheet.png ← 必须亲眼看：溢出 / 重叠 / 错字
$PY render.py video    # → video-only.mp4（可后台跑）
```

### 6 · 收尾（mux + 校验 + 封面 + 抽帧）

```bash
$PY "$SKILL/scripts/finalize.py" --mg-dir "$PWD" --out "$PROJ/out/<slug>-mg/<slug>.mp4"
```

自动：mux（AAC 160k、faststart、`-t total`）→ ffprobe / volumedetect 校验 → 封面（钩子章 `end−0.6s`）→ 每章 `end−0.5s` 抽帧拼 `final-contact-sheet.png` → `finalize-report.json`。退出码 1 = 有硬伤（时长/尺寸/编码/峰值），先修。封面要另挑时刻：`--cover-time 7.4`。

## 交付物（缺一不可）

1. `out/<slug>-mg/<slug>.mp4` — 成片（720×1280、30fps、H.264+AAC、整数秒）
2. `out/<slug>-mg/<slug>-cover.png` — 封面（钩子章全要素帧）
3. `mg-render/production-notes.md` — 按 `references/pipeline.md` 模板：交付物、章节时间表、句级时间表（从 timing.json 生成）、QA 实测、复现命令
4. `mg-render/final-contact-sheet.png` — 成片抽帧（+ `stills/contact-sheet.png` 静帧）
5. 更新 `docs/<topic>/README.md` 的成片 / 封面路径（若该文件存在）

**汇报**：用 `<RichMediaCard>` 内联 mp4 + 封面（本地绝对路径）；文档走 `present_files`；说明路线（路线 A）、时长、章数、QA 结论；**不发布，等账号拥有者确认**。

## 绝不能做

- 改版式：配色、五区坐标、三种入场、六场景之外的花样。
- 套用手册第 2 节 Shawn Sourcing 品牌内容（英文口播、羊奶粉插画、WhatsApp、qilanor.com）。页眉固定「西安升学 / 西安中考 · 初升高」，logo「升」，口播 `zh-CN-shaanxi-XiaoniNeural`。
- 估时间、编数字、预测分数线、承诺录取、「保送 / 降分」口径。
- 自动发布 / 私信；做视频号版本；做小学 / 幼儿园 / 小升初单列选题。

## 快速排错

| 报错 | 处理 |
|---|---|
| `ModuleNotFoundError: edge_tts` | 用了系统 python3 → 换 `.venv-edge/bin/python` |
| `KeyError (sid, tok)` | `wt()` 关键词不在该句 words → 换词（看 timing.json） |
| `anchor not found` / `seg mismatch` | SUBS 锚点 / 分行与原文不一致（空格、全半角、漏字） |
| `token not found` | 数字 / 英文写法让词边界对不上 → 统一写法 |
| 峰值 > 0 dB | `make_audio.py` 里 voice 1.55 / music 0.42 / alimiter 0.78 |
| 字幕压出条 | 拆成 2 段，各 ≤2 行 |
| 其它 | `references/pitfalls-qa.md` |