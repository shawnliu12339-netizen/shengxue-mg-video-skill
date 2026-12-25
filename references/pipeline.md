# MG 视频生产流水线（路线 A：Python + PIL 逐帧 + ffmpeg）

> 所有命令都从 `mg-render/` 目录执行，解释器一律用 `<project>/.venv-edge/bin/python`
> （含 edge-tts 7.4.2+ / Pillow / numpy；系统 python3 没有这些包）。
> `<project>` 默认 `/Users/liu/Desktop/升学/xian-zhongkao-video`。

## 目录与命名

```
<project>/
├── docs/<topic>/                     # 选题文件夹（如 2026-12-25-suiqian-zinv）
│   ├── script-douyin.md / 视频脚本.md # 输入：逐字稿 + MG 章节表（已审核）
│   └── mg-render/                    # 渲染工程（本 skill 的 scaffold 生成）
│       ├── tts.py  build_subs.py  make_audio.py  render.py
│       ├── timing.json  subs.json
│       ├── audio/ (sNN.mp3, voice.wav, music.wav, mix.wav)
│       ├── stills/  contact-sheet.png
│       ├── video-only.mp4  final-frames/  final-contact-sheet.png
│       ├── finalize-report.json  production-notes.md
└── out/<slug>-mg/<slug>.mp4 + <slug>-cover.png
```

- 解释器：`PY="<project>/.venv-edge/bin/python"`；ffmpeg / ffprobe 在 PATH。
- 字体：`docs/mg-template/fonts/NotoSansCJKsc-{Black,Bold,Medium,Regular}.otf`（缺了从 googlefonts/noto-cjk 下载，约 64MB，OFL）。

## 流程总览

```bash
SKILL=~/.agents/skills/shengxue-mg-video
PY="<project>/.venv-edge/bin/python"

# 0) 校验文字稿（每句 ≤22 字 / 句类 / 场景 / 章节-句子一一对应）
$PY "$SKILL/scripts/check_script.py" "<project>/docs/<topic>/script-douyin.md"

# 1) 起工程（已有 mg-render/ 就跳过）
$PY "$SKILL/scripts/scaffold.py" --project "<project>" --topic-dir docs/<topic> --slug <slug>

cd "<project>/docs/<topic>/mg-render"
# 2) 改 tts.py 的 SENTENCES  → 逐句 TTS + 词级时间
$PY tts.py                 # → timing.json, audio/sNN.mp3；看 TOTAL 秒数
# 3) 改 build_subs.py 的 SUBS + CH
$PY build_subs.py          # → subs.json（打印每章起止）
# 4) 混音（不改）
$PY make_audio.py          # → voice.wav / music.wav / mix.wav + volumedetect
# 5) 改 render.py 的 SCENES（每章一个 scene_NN）
$PY render.py stills       # → stills/ + contact-sheet.png（先亲眼看！）
$PY render.py video        # → video-only.mp4（逐帧管道；可后台跑）
# 6) 收尾：mux + 校验 + 封面 + 成片抽帧
$PY "$SKILL/scripts/finalize.py" --mg-dir "$PWD" --out "<project>/out/<slug>-mg/<slug>.mp4"
```

时间对齐铁律（手册 6.3）：**先定稿口播 → TTS 拿词级时间 → 章节起止 = 句子起止，元素入场 = 关键词朗读时刻**；禁止凭感觉估时间。

---

## 2) tts.py：SENTENCES

把 `视频脚本.md` →「逐字稿」表逐行抄成：

```python
SENTENCES = [
    {"id": 1, "ch": "01", "text": "户口不在陕西，娃在西安读初中、读高中。", "lines": [...]},
    {"id": 2, "ch": "01", "text": "能在西安中考、高考吗？一条说清。", "lines": [...]},
]
```

- `text` 必须与逐字稿**一字不差**（含数字写法、标点、空格）；`id` 从 1 连续；`ch` 是章号（两位字符串）。
- `lines` 只用于打印，不参与渲染（真字幕在 build_subs.py）。
- 固定参数：`VOICE="zh-CN-shaanxi-XiaoniNeural"`、`RATE="+10%"`、`GAP=0.14`、`LEAD=0.40`、`HOLD=3.0`。
- 输出：`timing.json` = `{total, fps, sentences:[{id,ch,text,start,end,dur,words:[{t,d,text}]}]}`，`total` 已向上取整到秒。
- 实测语速约 **4.3 字/秒**（450 字 ≈ 104s；470 字 ≈ 108s；轻量 130 字 ≈ 32s）。
- 时长调档：
  - 偏长 → 先删字（删一个论点/一句解释）；仍略长可 `RATE="+12%"`（每 +2% 约快 1.5–2s）。
  - 偏短 → `RATE="+8%"` 或把 `HOLD` 加到 3.5s（结尾停留允许 2.5–3.5s）。
  - 目标：深度主推 90–120s（10–12 章）；轻量 30–60s（6 章）。
- 看到 `text_match=False`：字被 TTS 读成别的 token（数字/英文/多音字）→ 改成逐字稿同一写法或换成中文数字后重跑。

## 3) build_subs.py：SUBS + CH

```python
SUBS = [
    (1, "户口不在", ["户口不在陕西，", "娃在西安读初中、读高中。"]),   # (句号, 锚点, [≤2 行 ≤17 字])
    (2, "能在西安", ["能在西安中考、高考吗？", "一条说清。"]),
]
CH = [
    ("01", 1, "户口不在陕西", "能在西安高考吗"),   # (章号, 起始句号, 第一行白, 第二行红)
    ("02", 3, "谁算随迁子女", "两个条件"),
]
```

- `anchor` 是该句原文里**连续出现的子串**（一般取段首 3–5 字）；`"".join(lines)` 必须等于 `text` 从 anchor 开始的连续切片。
- 每段 ≤ 2 行、每行 ≤ 17 个汉字（字幕条 94px 高，3 行放不下）；长句按语义拆多段，每段单独列一行 SUBS。
- 每句至少 1 条 SUBS；所有 SUBS 合起来要覆盖整句（中间不能漏字）。
- `CH` 决定章节：start = 起始句 start；end = 下一章起始句 start；最后一章 end = total。**章数 = len(CH)**，`CHAPTER xx / 总章数` 由 render.py 自动算。
- 报错含义：
  - `anchor not found` → 锚点和句子原文不一致（空格/标点/写法）。
  - `seg mismatch` → `join(lines)` 和原文切片不一致。
  - `token not found` → edge-tts 词边界和原文对不上（多半是数字/英文写法）。

## 4) make_audio.py（不改）

- 人声轨：每句 `adelay` 到 `start` 再 `amix`（`normalize=0`）。
- BGM：numpy 合成 124 BPM、Am–F–C–G 四和弦（8 分音符琶音 + 根音 + 底鼓 + 反拍踩镲），头 0.3s 淡入、尾 2.2s 淡出。
- 混音：`voice volume=1.65`、`music volume=0.45`、`alimiter=limit=0.82:level=disabled`（**level 必须 disabled**，否则会被归一化回 0dB）。
- 期望 `volumedetect`：mean ≈ −19 ~ −22 dB，max ≈ −1.5 ~ −2.5 dB（≤ 0 dB 即过）。
- 若峰值 > 0：voice 改 1.55、music 改 0.42（或 alimiter 0.78）再跑。
- 改完口播重跑：只需 `tts.py → build_subs.py → make_audio.py`（再 `render.py video` 重渲）。

## 5) render.py：SCENES

脚手架已带：字体、配色、缓动、`wt()`、`make_bg`、primitives（`chip / card_box / doc_card / numbered_card / stamp / vs_badge / rrect / fit_font / ctext_mid / paste_alpha / layer`）、chrome（`draw_header / draw_subtitles / draw_chapter`）、`review_times()`、三种 CLI。
**只改 `SCENES` 上面的 scene_NN 函数**（每章一个，列表顺序 = 章序）。

```python
def scene_03(img, t):
    """章 03：西安中考 / 三个三 — numbered_list"""
    d = ImageDraw.Draw(img, "RGBA")
    p = ease_out(seg(t, CH[2]["start"] + 0.05, CH[2]["start"] + 0.5))
    if p > 0:
        ctext(d, W / 2, 186, "西安中考：三个三", F_black(46), WHITE + (255,))
    items = [
        (wt(5, "初中") - 0.05, "1", "初中学籍满 3 年", "在西安初中连续就读"),
        (wt(6, "居住证") - 0.05, "2", "父母一方居住证满 3 年", "西安市公安局分县局签发"),
        (wt(7, "社保") - 0.05, "3", "持证期间缴社保满 3 年", "城镇职工基本养老保险"),
    ]
    for i, (t0, num, title, sub) in enumerate(items):
        p = ease_out(seg(t, t0, t0 + 0.72))
        if p <= 0: continue
        lay = layer()
        numbered_card(lay, 342 + i * 156, num, title, sub)
        img.paste(lay, (int(lerp(420, 0, p)), 0), lay)
```

写 scene 的检查顺序：
1. 入场时刻都用 `wt(句号, "关键词", occ)`；关键词找不到就 `KeyError` → 换一个在 `timing.json` words 里出现过的词（用 `grep` 看）。
2. 所有 `ease_back` 出来的比例先 `if p > 0:` 再画；字体大小 `max(8, int(x * p))`；圆角 `rrect` 已钳制。
3. 文字：`fit_font(d, "长标题", F_black, 66, 452)`；chip 自己有 `max_w`。
4. 每章元素 ≤ 5 个；舞台 y 150–810，别压字幕条。
5. 先 `render.py stills` 看 `contact-sheet.png`，再 `render.py video`。
6. 科学高中那种 11 章片：`CHAPTER xx / 10` 已改动态，不用动。

## 6) finalize.py

```bash
$PY "$SKILL/scripts/finalize.py" --mg-dir "$PWD" --out "<project>/out/<slug>-mg/<slug>.mp4" \
    [--cover-time 7.4] [--no-cover]
```

它做四件事并逐项打印：
1. mux：`ffmpeg -i video-only.mp4 -i audio/mix.wav -c:v copy -c:a aac -b:a 160k -t <total> -movflags +faststart out.mp4`
2. 校验：ffprobe（时长≈total、720×1280、h264/aac、30fps）+ `volumedetect`（max ≤ 0 dB）→ 写 `finalize-report.json`
3. 封面：默认钩子章 `end − 0.6s`（元素都已入场的全要素帧）→ `out/<slug>-cover.png`；也可 `--cover-time` 指定
4. 抽帧：每章 `end − 0.5s` 抽帧 → `final-frames/` → 拼 `final-contact-sheet.png`（每格带 `章号 · 秒 · 第一行标题` 标签）

若 `finalize.py` 报硬伤（时长差 >0.2s / 尺寸 / 编码 / 峰值 >0）先修再交。

## production-notes.md 模板（交付时写进 `mg-render/`）

```markdown
# 制作记录｜<选题> MG 视频（家长视角 vN）

## 交付物
| 类型 | 路径 |
| 成片 MP4 | out/<slug>-mg/<slug>.mp4 |
| 封面 PNG | out/<slug>-mg/<slug>-cover.png（钩子章 t=xx.xs） |
| 渲染工程 | docs/<topic>/mg-render/ |
| 抽帧 contact sheet | docs/<topic>/mg-render/final-contact-sheet.png |

- 路线：路线 A（Python + PIL 逐帧 + ffmpeg），复用 docs/mg-template/render_sample.py 版式
- 口播：zh-CN-shaanxi-XiaoniNeural，rate +10%，逐句 TTS + WordBoundary
- 时长：xx 秒整数（口播 0.4s 入场；结尾停留 x.xx s）
- 画面：720×1280，30fps；H.264 + AAC，yuv420p，CRF 18，faststart；xx.x s；x.xx MB
- 音频：voice 1.65 / BGM 0.45；volumedetect 均值 −xx dB、峰值 −x.x dB
- 平台：<小红书 + 抖音 / 仅小红书>；视频号暂停，不做视频号版本
- 未发布：等账号拥有者确认

## 章节时间表  | 章 | 起–止(s) | 大标题（白 / 红） | 场景 | 对应句 |
## 口播逐句时间 | 句 | 开始 | 结束 | 时长 | 口播 |   （从 timing.json 生成）
## QA 结果（逐项打勾，写实测数值）
## 复现命令
```

句级时间表可直接从 `timing.json` 生成：

```bash
$PY - <<'EOF'
import json
t=json.load(open("timing.json"))
for s in t["sentences"]:
    print(f'| {s["id"]} | {s["start"]:.2f} | {s["end"]:.2f} | {s["dur"]:.2f} | {s["text"]} |')
EOF
```

## 常见故障速查

| 症状 | 原因 / 处理 |
|---|---|
| `ModuleNotFoundError: edge_tts` | 用了系统 python3，换 `.venv-edge/bin/python` |
| edge-tts 403 / WSS 错 | edge-tts 版本旧，`pip install -U edge-tts`（≥7.4.2） |
| `KeyError (sid, tok)` | `wt()` 的关键词不在该句 words 里；换词或看 `timing.json` |
| `anchor not found` | SUBS 锚点与句子原文不一致（空格/全半角/标点） |
| `seg mismatch` | `"".join(lines)` ≠ 原文切片（改了字/漏了标点/分行符） |
| `token not found` | 数字/英文写法让词边界对不上；统一写法（如「三」vs「3」） |
| 字幕 3 行压出字幕条 | 该段拆成 2 段各 ≤2 行 |
| 标题被挤小 | 章标题行 >8 字；改短，或接受 `fit_font` 自动缩 |
| 画面某处文字溢出卡片 | 用 `fit_font`，或拆行；看 stills 亲眼确认 |
| 峰值 > 0 dB | 降 voice 到 1.55 / music 0.42 / alimiter 0.78 重跑 make_audio |
| 成片时长不是整数秒 | `timing.json total` 已是 ceil 整秒；mux 的 `-t` 用同值 |