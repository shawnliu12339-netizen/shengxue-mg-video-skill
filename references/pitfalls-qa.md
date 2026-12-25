# 踩坑清单 + 交付前 QA

> 来自手册 8.2、两条实拍 MG 片（春秋假 104s / 10 章；科学高中 108s / 11 章）的制作记录，以及之后的经验补充。

## 一、代码坑（PIL / 动画）

1. **PIL 圆角矩形半径**：`radius` 必须 < 短边一半 − 1，否则 `y1 must be greater than or equal to y0`。用 `rrect()`（已钳制），宽高 ≤2 直接跳过。
2. **字号为 0**：`int(25*scale)` 在 scale≈0 时会变 0 → PIL 报错。`_font()` 已 `max(6, …)`；chip 类在 `scale < 0.08` 不画。
3. **easeOutBack 负值**：进度很小时返回负/极小，凡用它算尺寸、坐标先 `if p > 0` 再画；字号用 `min(1.0, p + 0.02)`，半径 `r > 8` 才画。
4. **透明度**：RGB 画布上 RGBA 的 alpha 会被忽略。要半透明先画 RGBA 图层再 `paste`（`layer()` + `paste_alpha()`）；幽灵编号直接用实色 `#2A2A32`。
5. **文字溢出**：所有标题/chip/字幕都先测宽；固定宽度的用 `fit_font(d, s, F_black, 66, 452)`（第 3 参是字体构造函数，别传 `F_med(24)`）。看完 stills 再下结论。
6. **逐帧性能**：背景 `make_bg()` 只算一次（`BG.copy()` 每帧）；别在帧循环里 blur。
7. **11 章 / 12 章片**：`CHAPTER xx / 10` 写死是旧代码的坑——starter 已改成 `len(CH)` 动态。
8. **印章字出圈**：圆内一行太长会顶出内圈。`stamp()` 已按半径缩放；仍挤就拆两行（例：`各市（区）` / `定`）或换短词。
9. **名单类双卡/多列**：先按卡内左右内边距均分列宽，再对每个校名 `fit_font`（如 8 字校名要留 ~192px）。

## 二、时间与字幕坑

1. **别估时间**：章节起止 = 句子起止（`build_subs.py` 自动算）；入场 = `wt(句号, "词")` 词边界时间。
2. **字幕 3 行放不下**：字幕条 94px 高。长句按语义拆成多段，每段 ≤ 2 行、每行 ≤ 17 字。
3. **anchor 对不上**：锚点要和原文完全一致（含空格、全半角）。`anchor not found` / `seg mismatch` 看报错里给的对照串。
4. **数字/英文写法**：edge-tts 词边界不含标点；`3` 和 `三` 混着写会 `token not found`。逐字稿、`tts.py`、`SUBS`、`wt()` 用同一写法。
5. **口播改了要全链重跑**：`tts → build_subs → make_audio → render video → finalize`（sentence id 变了的话 `wt(sid, …)` 也要跟着改）。
6. **RATE**：+10% ≈ 4.3 字/秒。片长超标先删字；微调 ±2%。`HOLD` 2.5–3.5s 凑整秒。
7. **总长凑整**：`tts.py` 的 `total` 已向上取整；mux 的 `-t` 必须用它，否则尾帧/音频长度不齐。

## 三、音频坑

- `alimiter` 默认 `level` 会把音量归一化回 0dB（峰值看着正常其实压线，AAC 后可能过 0）→ 必须 `alimiter=limit=0.82:level=disabled`。
- 期望结果：mean ≈ −19 ~ −22 dB，max ≈ −1.5 ~ −2.5 dB；`finalize.py` 检查 max ≤ 0。
- 口播清晰、BGM 压在口播下约 11 dB，尾 2.2s 淡出（`make_audio.py` 已固定）。
- 改口播后要重跑 `make_audio.py`（它读 `timing.json` 的 `total` 定 BGM 长度）。

## 四、交付坑

- `final-contact-sheet.png` 别用 `fps=1/9` 盲抽（会抽到动画中途的空舞台）→ `finalize.py` 按每章 `end − 0.5s` 抽。
- 封面别选动画没完的帧：取钩子章 `end − 0.6s`（或 `--cover-time` 手指定），要「全要素帧」。
- 渲染 `render.py video` 比较慢时放后台跑，别用前台超时截断（写一半的 `video-only.mp4` 要删掉重渲）。
- 输出目录、文件名：`out/<slug>-mg/<slug>.mp4` + `<slug>-cover.png`，视频笔记两端（小红书/抖音）共用同一成片；**不做视频号版本**。
- **不发布**：成片/封面/文字稿都先交账号拥有者确认；不自动发布、不私信、不承诺录取。

## 五、QA 清单（交付前逐项打勾，并把实测数值写进 production-notes.md）

- [ ] `check_script.py` 通过（每句 ≤22 字、句类合法、场景合法、章节-句子一一对应）
- [ ] `tts.py` 每句 `text_match=True`；`total` 落在档位（深度 90–120s / 轻量 30–60s）
- [ ] `build_subs.py` 无报错；`CHAPTER` 编号连续、总章数正确
- [ ] `volumedetect`：峰值 ≤ 0 dB，均值约 −19 ~ −22 dB
- [ ] 抽帧 contact sheet（`final-contact-sheet.png`，每章 1 帧 + 封面）**亲眼看过**：无文字溢出、无元素重叠、无乱码、无错别字
- [ ] 字幕与口播逐句对齐，卡拉 OK 逐词高亮正常；空档显示灰字「西安升学」
- [ ] 页眉「西安升学 / 西安中考 · 初升高」；结尾 CTA 无二维码/站外联系方式
- [ ] 口径复核：数字都有出处；保留「以当年通知为准」类边界句；无「保送 / 降分 / 包录取」等表述
- [ ] 文件：整数秒、720×1280、30fps、H.264 + AAC、yuv420p、faststart（`finalize.py` 已校验）
- [ ] 封面 PNG：钩子章全要素帧，大号字在画面中心，不空
- [ ] `production-notes.md` 写完（交付物、章节/句级时间表、QA、复现命令）
- [ ] 未发布、未私信、未关注