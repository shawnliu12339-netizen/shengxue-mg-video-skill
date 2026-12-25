#!/usr/bin/env python3
"""第 2 步：由 timing.json（词级时间）生成字幕段 + 章节表 → subs.json

要改两处：
  SUBS = (句号, 起始锚点, [字幕行…])
    · 字幕段起点 = 锚点第一字的词边界时间；段与段之间无缝衔接
    · 一段最多 2 行；每行 ≤ 17 个汉字（字幕条 94px 高，3 行放不下）
    · "".join(lines) 必须等于 text 从锚点开始的一段连续原文（不增删字、不改标点）
    · 每句至少 1 段；长句按语义拆成多段，每段 2 行内
  CH = [(章号, 该章起始句号, 第一行白标题, 第二行红标题), …]
    · 章节起止 = 句子起止：start = 起始句的 start；end = 下一章起始句的 start
    · 最后一章 end = timing.json 的 total
    · 默认 CHAPTER xx / 总章数 由 render.py 自动算（别再写死 /10）
"""
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))
T = json.load(open(os.path.join(BASE, "timing.json")))
SENTS = {s["id"]: s for s in T["sentences"]}

# ↓↓↓ 只改这里 ↓↓↓
SUBS = [
    (1, "这是西安升学", ["这是西安升学模板的示例口播。"]),
    (2, "替换成", ["替换成你的逐字稿，", "就能出一条新视频。"]),
]

CH = [
    ("01", 1, "示例视频", "先跑通"),
    ("02", 2, "换上你的稿", "就出新片"),
]
# ↑↑↑ 只改这里 ↑↑↑


def build_sentence(s):
    text = s["text"]
    words = s["words"]
    n = len(text)
    char_tok = [-1] * n
    cursor = 0
    for wi, w in enumerate(words):
        tok = w["text"]
        pos = text.find(tok, cursor)
        if pos < 0:
            raise ValueError(f"s{s['id']} token not found: {tok!r} after {cursor} in {text!r}")
        for k in range(pos, pos + len(tok)):
            char_tok[k] = wi
        cursor = pos + len(tok)
    last = 0
    for i in range(n):
        if char_tok[i] < 0:
            char_tok[i] = last
        else:
            last = char_tok[i]
    return char_tok


def main():
    segs = []
    for sid, anchor, lines in SUBS:
        s = SENTS[sid]
        i0 = s["text"].find(anchor)
        if i0 < 0:
            raise ValueError(f"anchor not found: s{sid} {anchor!r}")
        disp = "".join(lines)
        chunk = s["text"][i0:i0 + len(disp)]
        if chunk != disp:
            raise ValueError(f"seg mismatch s{sid}: {disp!r} != {chunk!r}")
        segs.append({"sid": sid, "i0": i0, "i1": i0 + len(disp), "lines": lines})
    segs.sort(key=lambda x: (SENTS[x["sid"]]["start"], x["i0"]))
    for seg in segs:
        s = SENTS[seg["sid"]]
        char_tok = build_sentence(s)
        seg["char_tok"] = char_tok[seg["i0"]:seg["i1"]]
        first_tok = seg["char_tok"][0]
        seg["start"] = round(s["start"] + s["words"][first_tok]["t"], 3)
        seg["end"] = round(s["end"] + 0.08, 3)
    for idx, seg in enumerate(segs):
        if idx + 1 < len(segs) and segs[idx + 1]["sid"] == seg["sid"]:
            seg["end"] = segs[idx + 1]["start"]

    chapters = []
    for k, (num, sid, l1, l2) in enumerate(CH):
        start = 0.0 if k == 0 else SENTS[sid]["start"]
        end = SENTS[CH[k + 1][1]]["start"] if k + 1 < len(CH) else float(T["total"])
        chapters.append({"num": num, "start": round(start, 3), "end": round(end, 3), "l1": l1, "l2": l2})

    out = {"total": T["total"], "fps": T["fps"], "duration_voice_end": SENTS[max(SENTS)]["end"],
           "chapters": chapters, "segments": []}
    for seg in segs:
        s = SENTS[seg["sid"]]
        out["segments"].append({
            "start": seg["start"], "end": seg["end"], "lines": seg["lines"],
            "char_tok": seg["char_tok"],
            "words": [{"t": round(s["start"] + w["t"], 3), "text": w["text"]} for w in s["words"]],
        })
    json.dump(out, open(os.path.join(BASE, "subs.json"), "w"), ensure_ascii=False, indent=1)
    for c in chapters:
        print(f"{c['num']} {c['start']:6.2f}-{c['end']:6.2f}  {c['l1']} / {c['l2']}")
    print("segments", len(out["segments"]), "total", out["total"])


if __name__ == "__main__":
    main()