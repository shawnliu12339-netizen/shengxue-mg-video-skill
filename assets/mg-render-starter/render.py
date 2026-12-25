#!/usr/bin/env python3
"""MG 讲解视频渲染器 — 路线 A：Python + PIL 逐帧 + ffmpeg（720×1280, 30fps）。

版式/配色/动画严格按 docs/mg-template/MG视频制作交接手册.md 第 3–5 节（升学适配版）。
新片只需要改：① SCENES 里每章一个 scene_NN 函数 ② scene 内容（文字/卡片/入场时刻）。
不要改：make_bg / draw_header / draw_subtitles / draw_chapter / 配色常量 / 缓动函数。

用法：
  python render.py stills            # 每章结束前 0.6s 抽一帧 → stills/ + contact-sheet.png
  python render.py video             # 逐帧管道 → video-only.mp4（无音轨，配合 make_audio 的 mix.wav）
  python render.py cover [t] [out]   # 指定时刻（默认钩子章 review 时刻）→ PNG 封面
"""
import json
import math
import os
import subprocess
import sys
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont, ImageFilter

BASE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.normpath(os.path.join(BASE, "..", "..", "mg-template", "fonts"))
W, H, FPS = 720, 1280, 30

SUB = json.load(open(os.path.join(BASE, "subs.json")))
TIMING = json.load(open(os.path.join(BASE, "timing.json")))
DUR = float(SUB["total"])
CH = SUB["chapters"]
SEGS = SUB["segments"]
VOICE_END = float(SUB["duration_voice_end"])

BLACK = (10, 10, 13); WHITE = (245, 245, 247); RED = (230, 30, 45)
GRAY = (150, 150, 158); DARK = (28, 28, 34); CARD = (22, 22, 28)
PINK = (255, 120, 130)


# ---------------- fonts ----------------
@lru_cache(maxsize=256)
def _font(weight, size):
    path = os.path.join(FONT_DIR, f"NotoSansCJKsc-{weight}.otf")
    return ImageFont.truetype(path, max(6, int(round(size))))


def F_black(s): return _font("Black", s)
def F_bold(s): return _font("Bold", s)
def F_med(s): return _font("Medium", s)
def F_reg(s): return _font("Regular", s)


# ---------------- easing（全片只用这三条） ----------------
def clamp01(x): return max(0.0, min(1.0, x))
def seg(t, a, b): return clamp01((t - a) / (b - a)) if b > a else 1.0
def ease_out(x): return 1 - (1 - x) ** 3                  # 滑入 / 淡入
def ease_back(x):
    x = clamp01(x); c = 1.70158
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2  # 弹入（会过冲到 ~1.1，绘制前先判 >0）
def lerp(a, b, x): return a + (b - a) * x


def wt(sid, tok, occ=0):
    """第 sid 句里，包含子串 tok 的第 occ 个词的绝对朗读时刻（入场用）。"""
    s = next(x for x in TIMING["sentences"] if x["id"] == sid)
    ms = [w for w in s["words"] if tok in w["text"]]
    if not ms:
        raise KeyError((sid, tok))
    return s["start"] + ms[occ]["t"]


# ---------------- background（预渲染一次） ----------------
def make_bg():
    img = Image.new("RGB", (W, H), BLACK)
    glow = Image.new("RGB", (W, H), BLACK)
    gd = ImageDraw.Draw(glow)
    gd.ellipse([W - 360, -260, W + 260, 360], fill=(70, 8, 14))
    gd.ellipse([-300, H - 420, 320, H + 200], fill=(46, 6, 10))
    glow = glow.filter(ImageFilter.GaussianBlur(90))
    img = Image.blend(img, glow, 0.85)
    d = ImageDraw.Draw(img, "RGBA")
    for x in range(30, W, 46):
        for y in range(150, 820, 46):
            d.ellipse([x - 2, y - 2, x + 2, y + 2], fill=(255, 255, 255, 13))
    return img


BG = make_bg()


# ---------------- primitives ----------------
def tw(d, s, f): return d.textlength(s, font=f)


def ctext(d, cx, y, s, f, fill):
    w = tw(d, s, f); d.text((cx - w / 2, y), s, font=f, fill=fill); return w


def ctext_mid(d, cx, cy, s, f, fill):
    """以 (cx, cy) 为中心画一行字（用字形 bbox 垂直居中）。"""
    bbox = d.textbbox((0, 0), s, font=f)
    w = bbox[2] - bbox[0]; h = bbox[3] - bbox[1]
    d.text((cx - w / 2 - bbox[0], cy - h / 2 - bbox[1]), s, font=f, fill=fill); return w


def fit_font(d, s, maker, size, max_w, min_size=14):
    """超宽自动缩字号。maker 是字体构造函数（F_black / F_bold …），别传 F_med(24)。"""
    while size > min_size:
        f = maker(size)
        if tw(d, s, f) <= max_w: return f
        size -= 2
    return maker(min_size)


def layer(): return Image.new("RGBA", (W, H), (0, 0, 0, 0))


def paste_alpha(base, lay, alpha):
    if alpha >= 0.999: base.paste(lay, (0, 0), lay)
    elif alpha > 0.01:
        lay.putalpha(lay.split()[3].point(lambda v: int(v * alpha)))
        base.paste(lay, (0, 0), lay)


def rrect(d, box, r, fill, outline=None, width=1):
    bw, bh = box[2] - box[0], box[3] - box[1]
    if bw <= 2 or bh <= 2: return
    d.rounded_rectangle(box, radius=max(0, min(int(r), int((min(bw, bh) - 2) // 2))),
                        fill=fill, outline=outline, width=width)


def rgba(c, a=255): return tuple(c) + (a,) if len(c) == 3 else tuple(c)


def chip(d, cx, cy, label, scale=1.0, fill=WHITE, fg=BLACK, dot=RED, max_w=610):
    """胶囊标签（场景 6 通用零件）。scale<0.08 不画。"""
    if scale < 0.08: return 0
    size = 26 * scale
    f = F_bold(size)
    pad = 58 * scale
    while size > 12 and tw(d, label, f) + pad > max_w:
        size -= 1; f = F_bold(size)
    w = tw(d, label, f) + pad; h = int(56 * scale)
    x0, y0 = cx - w / 2, cy - h / 2
    rrect(d, [x0 + 4, y0 + 6, x0 + w + 4, y0 + h + 6], h // 2, (0, 0, 0, 110))
    rrect(d, [x0, y0, x0 + w, y0 + h], h // 2, rgba(fill))
    r = int(9 * scale)
    d.ellipse([x0 + 22 * scale - r, cy - r, x0 + 22 * scale + r, cy + r], fill=rgba(dot))
    d.text((x0 + 40 * scale, cy - f.size * 0.62), label, font=f, fill=rgba(fg))
    return w


def card_box(d, box, fill=CARD, outline=(255, 255, 255, 40), r=26, shadow=True):
    if shadow:
        rrect(d, [box[0] + 5, box[1] + 8, box[2] + 5, box[3] + 8], r, (0, 0, 0, 90))
    rrect(d, box, r, rgba(fill), outline=outline, width=2)


def doc_card(lay, cx, cy, w, h, title, sub, title_col=BLACK, sub_col=(110, 110, 118), tag=""):
    """白色文件卡（深色页眉条 + 标题 + 灰色副标题）。印章 + 文件卡场景用。"""
    ld = ImageDraw.Draw(lay, "RGBA")
    x0, y0 = cx - w / 2, cy - h / 2
    rrect(ld, [x0 + 4, y0 + 6, x0 + w + 4, y0 + h + 6], 14, (0, 0, 0, 100))
    rrect(ld, [x0, y0, x0 + w, y0 + h], 14, (245, 245, 247, 255))
    rrect(ld, [x0, y0, x0 + w, y0 + 30], 14, (22, 22, 28, 255))
    ld.rectangle([x0, y0 + 16, x0 + w, y0 + 30], fill=(22, 22, 28, 255))
    if tag:
        ld.text((x0 + 12, y0 + 5), tag, font=F_bold(16), fill=(150, 150, 158, 255))
    ft = fit_font(ld, title, F_black, 27, w - 22)
    ctext(ld, cx, y0 + 42, title, ft, rgba(title_col))
    if sub:
        fs = fit_font(ld, sub, F_med, 21, w - 20)
        ctext(ld, cx, y0 + 80, sub, fs, rgba(sub_col))


def numbered_card(lay, cy, num, title, sub, sub_col=GRAY, x0=70, x1=650, h=116):
    """编号横卡（红数字圆 + 粗标题 + 灰副标题）。"""
    ld = ImageDraw.Draw(lay, "RGBA")
    rrect(ld, [x0 + 4, cy - h / 2 + 6, x1 + 4, cy + h / 2 + 6], 22, (0, 0, 0, 95))
    rrect(ld, [x0, cy - h / 2, x1, cy + h / 2], 22, CARD + (255,), outline=(255, 255, 255, 42), width=2)
    r = 38
    ld.ellipse([x0 + 26, cy - r, x0 + 26 + 2 * r, cy + r], fill=RED + (255,))
    ctext_mid(ld, x0 + 26 + r, cy, num, F_black(42), WHITE + (255,))
    tx = x0 + 122
    ft = fit_font(ld, title, F_black, 37, x1 - tx - 18)
    ld.text((tx, cy - 44), title, font=ft, fill=WHITE + (255,))
    if sub:
        fs = fit_font(ld, sub, F_med, 24, x1 - tx - 18)
        ld.text((tx + 2, cy + 4), sub, font=fs, fill=rgba(sub_col))


def stamp(d, cx, cy, r, line1, line2="", l1_size=30, l2_size=46):
    """红色圆印章（带内圈描边）。line2 为空时单行居中；两行时 line1 小在上、line2 大在下。"""
    if r < 10: return
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=RED + (255,), outline=WHITE + (255,), width=6)
    d.ellipse([cx - r * 0.86, cy - r * 0.86, cx + r * 0.86, cy + r * 0.86], outline=(255, 255, 255, 170), width=3)
    k = r / 102.0
    if line2:
        f1 = fit_font(d, line1, F_bold, l1_size * k, r * 1.34, 9)
        ctext_mid(d, cx, cy - r * 0.22, line1, f1, WHITE + (255,))
        f2 = fit_font(d, line2, F_black, l2_size * k, r * 1.2, 10)
        ctext_mid(d, cx, cy + r * 0.22, line2, f2, WHITE + (255,))
    else:
        f1 = fit_font(d, line1, F_black, l2_size * 0.8 * k, r * 1.3, 10)
        ctext_mid(d, cx, cy, line1, f1, WHITE + (255,))


def vs_badge(d, cx, cy, r, text="VS"):
    """红色 VS 圆徽章（r 传缩放后半径；<8 不画）。"""
    if r < 8: return
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=RED + (255,), outline=WHITE + (255,), width=5)
    ctext_mid(d, cx, cy, text, F_black(max(10, int(r * 0.84))), WHITE + (255,))


# ---------------- scenes（新片只改这一段） ----------------
# 真实片子：入场时刻一律用 wt(句号, "关键词")（= 那个词被读到的时刻），别写死秒数。
def scene_01(img, t):
    """章 01 示例：单点聚焦钩子（大字 + 旋转虚线环 + 两枚 chip + 底部红 chip）。"""
    d = ImageDraw.Draw(img, "RGBA")
    c0 = CH[0]["start"]
    p = ease_back(seg(t, c0 + 0.25, c0 + 0.82))
    if p > 0:
        chip(d, W / 2, 204, "西安升学 · MG 模板", scale=0.88 * p, fill=DARK, fg=WHITE, dot=RED)
    t0 = c0 + 0.45
    p = ease_out(seg(t, t0, t0 + 0.8))
    if p > 0:
        cx, cy, R = W / 2, 490, 236
        rot = (t - t0) * 24
        for i in range(36):
            a0 = math.radians(i * 10 + rot); a1 = math.radians(i * 10 + 5 + rot)
            d.line([cx + R * math.cos(a0), cy + R * math.sin(a0),
                    cx + R * math.cos(a1), cy + R * math.sin(a1)],
                   fill=(230, 30, 45, int(130 * p)), width=5)
    p = ease_back(seg(t, c0 + 0.70, c0 + 1.32))
    if p > 0:
        ctext_mid(d, W / 2, 412, "示例口播", F_black(96 * min(1.0, p + 0.02)), WHITE + (255,))
    p = ease_back(seg(t, c0 + 0.98, c0 + 1.58))
    if p > 0:
        ctext_mid(d, W / 2, 520, "先跑通", F_black(104 * min(1.0, p + 0.02)), RED + (255,))
    p = ease_back(seg(t, c0 + 1.35, c0 + 1.90))
    if p > 0: chip(d, 206, 664, "改 tts.py", scale=0.88 * p, fill=WHITE, fg=BLACK)
    p = ease_back(seg(t, c0 + 1.60, c0 + 2.15))
    if p > 0: chip(d, 514, 664, "改 build_subs.py", scale=0.88 * p, fill=WHITE, fg=BLACK)
    p = ease_back(seg(t, c0 + 1.90, c0 + 2.45))
    if p > 0:
        chip(d, W / 2, 750, "再改 render.py 出片", scale=0.86 * p, fill=RED, fg=WHITE, dot=WHITE)


def scene_02(img, t):
    """章 02 示例：编号清单（2 卡，右侧滑入）。"""
    d = ImageDraw.Draw(img, "RGBA")
    c1 = CH[1]["start"]
    p = ease_out(seg(t, c1 + 0.08, c1 + 0.5))
    if p > 0:
        ctext(d, W / 2, 186, "接着改这两个文件", F_black(46), WHITE + (255,))
    items = [
        (c1 + 0.35, "1", "改 SENTENCES", "tts.py → timing.json"),
        (c1 + 1.45, "2", "改 SUBS / CH", "build_subs.py → subs.json"),
    ]
    for i, (t0, num, title, sub) in enumerate(items):
        p = ease_out(seg(t, t0, t0 + 0.72))
        if p <= 0: continue
        dx = lerp(420, 0, p)
        lay = layer()
        numbered_card(lay, 360 + i * 156, num, title, sub)
        img.paste(lay, (int(dx), 0), lay)


SCENES = [scene_01, scene_02]


# ---------------- 固定功能区（不要改） ----------------
def draw_header(img, t):
    d = ImageDraw.Draw(img, "RGBA")
    rrect(d, [36, 38, 96, 98], 14, RED + (255,))
    ctext_mid(d, 66, 68, "升", F_black(36), WHITE + (255,))
    d.text((112, 36), "西安升学", font=F_black(31), fill=WHITE + (255,))
    d.text((113, 80), "西安中考 · 初升高", font=F_bold(19), fill=GRAY + (255,))
    cx, cy, r = W - 82, 68, 45
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=CARD + (255,), outline=WHITE + (255,), width=4)
    ctext_mid(d, cx, cy - 1, "升", F_black(40), WHITE + (255,))
    d.line([36, 132, W - 36, 132], fill=(255, 255, 255, 46), width=2)


def draw_subtitles(img, t):
    cur = None
    for i, s in enumerate(SEGS):
        end = SEGS[i + 1]["start"] if i + 1 < len(SEGS) else VOICE_END
        if s["start"] <= t < end:
            cur = (s, end); break
    d = ImageDraw.Draw(img, "RGBA")
    rrect(d, [36, 822, W - 36, 916], 16, WHITE + (255,))
    if cur is None:
        ctext_mid(d, W / 2, 869, "西安升学", F_bold(30), (120, 120, 128, 255))
        return
    s, end = cur
    words = s["words"]
    cur_tok = 0
    for i, w in enumerate(words):
        if w["t"] <= t + 0.02: cur_tok = i
        else: break
    lines = s["lines"]; char_tok = s["char_tok"]
    f = F_black(31)
    while f.size > 20 and any(tw(d, ln, f) > W - 130 for ln in lines):
        f = F_black(f.size - 2)
    lh = f.size + 9
    y = 869 - lh * len(lines) / 2 - 2
    pos = 0
    for ln in lines:
        widths = [tw(d, ch, f) for ch in ln]
        total = sum(widths)
        x = W / 2 - total / 2
        run_start = None; run_x0 = 0
        for j, ch in enumerate(ln):
            cidx = pos + j
            tok = char_tok[cidx] if cidx < len(char_tok) else -1
            is_hl = (tok == cur_tok and ch not in "，。！？：；、—…%  ")
            if is_hl and run_start is None:
                run_start = j; run_x0 = x
            if (not is_hl) and run_start is not None:
                rrect(d, [run_x0 - 4, y - 3, x + 4, y + f.size + 7], 8, (255, 226, 229, 255))
                run_start = None
            x += widths[j]
        if run_start is not None:
            rrect(d, [run_x0 - 4, y - 3, x + 4, y + f.size + 7], 8, (255, 226, 229, 255))
        x = W / 2 - total / 2
        for j, ch in enumerate(ln):
            cidx = pos + j
            tok = char_tok[cidx] if cidx < len(char_tok) else -1
            is_hl = (tok == cur_tok and ch not in "，。！？：；、—…%  ")
            col = RED + (255,) if is_hl else (18, 18, 22, 255)
            d.text((x, y), ch, font=f, fill=col)
            x += widths[j]
        pos += len(ln)
        y += lh


def draw_chapter(img, t):
    ch = CH[-1]
    for c in CH:
        if c["start"] <= t < c["end"]: ch = c; break
    a, num, l1, l2 = ch["start"], ch["num"], ch["l1"], ch["l2"]
    d = ImageDraw.Draw(img, "RGBA")
    gf = F_black(190)
    gw = tw(d, num, gf)
    d.text((W - 36 - gw, 946), num, font=gf, fill=(42, 42, 50, 255))
    p = ease_out(seg(t, a, a + 0.45)); dx = lerp(-46, 0, p)
    d.rectangle([36 + dx, 962, 96 + dx, 970], fill=RED + (255,))
    d.text((36 + dx, 982), f"CHAPTER {num} / {len(CH):02d}", font=F_bold(21), fill=GRAY + (255,))
    f1 = fit_font(d, l1, F_black, 66, 452)
    f2 = fit_font(d, l2, F_black, 66, 466)
    d.text((36 + dx, 1012), l1, font=f1, fill=WHITE + (255,))
    d.text((36 + dx, 1090), l2, font=f2, fill=RED + (255,))
    d.rectangle([36, 1218, W - 36, 1226], fill=(255, 255, 255, 52))
    d.rectangle([36, 1218, 36 + (W - 72) * clamp01(t / DUR), 1226], fill=RED + (255,))
    for c in CH[1:]:
        x = 36 + (W - 72) * c["start"] / DUR
        d.rectangle([x - 2, 1214, x + 2, 1230], fill=(10, 10, 13, 255))


def render_frame(t):
    img = BG.copy()
    ci = 0
    for i, c in enumerate(CH):
        if c["start"] <= t < c["end"]: ci = i; break
    SCENES[ci](img, t)
    draw_header(img, t)
    draw_subtitles(img, t)
    draw_chapter(img, t)
    return img


def review_times():
    """每章结束前 0.6s（此时本章元素均已入场）——抽帧复核 / 默认封面时刻。"""
    ts = []
    for c in CH:
        t = max(c["start"] + 0.3, c["end"] - 0.6)
        ts.append(round(min(t, DUR - 0.05), 2))
    return ts


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "video"
    if mode == "stills":
        times = review_times()
        os.makedirs(os.path.join(BASE, "stills"), exist_ok=True)
        cols = 4
        rows = (len(times) + cols - 1) // cols
        sheet = Image.new("RGB", (W // 2 * cols, H // 2 * rows), BLACK)
        for i, tt in enumerate(times):
            fr = render_frame(tt)
            fr.save(os.path.join(BASE, "stills", f"still-{i + 1:02d}-{tt:.1f}.png"))
            sheet.paste(fr.resize((W // 2, H // 2), Image.LANCZOS), ((i % cols) * W // 2, (i // cols) * H // 2))
        sheet.save(os.path.join(BASE, "contact-sheet.png"))
        print("stills done", len(times), times)
    elif mode == "cover":
        tt = float(sys.argv[2]) if len(sys.argv) > 2 else review_times()[0]
        out = sys.argv[3] if len(sys.argv) > 3 else os.path.join(BASE, "cover.png")
        render_frame(tt).save(out)
        print("cover", out, "t=", tt)
    else:
        raw = os.path.join(BASE, "video-only.mp4")
        cmd = ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
               "-i", "-", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
               "-preset", "medium", raw]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        n = int(round(DUR * FPS))
        for i in range(n):
            proc.stdin.write(render_frame(i / FPS).tobytes())
            if i % 300 == 0: print(f"frame {i}/{n}", flush=True)
        proc.stdin.close(); rc = proc.wait()
        print("video-only done", rc)