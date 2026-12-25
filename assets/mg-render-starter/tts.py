#!/usr/bin/env python3
"""第 1 步：逐句 TTS + 词级时间 → timing.json + audio/sNN.mp3

口播：西安话女声 zh-CN-shaanxi-XiaoniNeural，rate +10%（两条实拍片实测约 4.3 字/秒）。
只改 SENTENCES：每句 {"id", "ch", "text", "lines"}。
  text  = 视频脚本里「逐字稿」那一句的口播原文（一字不改；数字/标点/空格照抄）
  ch    = 所属章号（"01"…），仅记录用，不影响合成
  lines = 该句分行草稿（仅打印用；真正上屏的字幕段写在 build_subs.py 的 SUBS）
"""
import asyncio
import json
import os
import re
import subprocess

BASE = os.path.dirname(os.path.abspath(__file__))
AUDIO = os.path.join(BASE, "audio")
VOICE = "zh-CN-shaanxi-XiaoniNeural"
RATE = "+10%"   # 成片超时长优先删字；微调可 +8% ~ +12%
GAP = 0.14      # 句间静默（s）
LEAD = 0.40     # 口播整体延迟入场（手册 6.3）
HOLD = 3.0      # 最后一句结束后的停留（s），凑整秒用

# ↓↓↓ 只改这里：把逐字稿逐句粘进来（id 连续从 1 开始） ↓↓↓
SENTENCES = [
    {"id": 1, "ch": "01", "text": "这是西安升学模板的示例口播。",
     "lines": ["这是西安升学模板的示例口播。"]},
    {"id": 2, "ch": "02", "text": "替换成你的逐字稿，就能出一条新视频。",
     "lines": ["替换成你的逐字稿，", "就能出一条新视频。"]},
]
# ↑↑↑ 只改这里 ↑↑↑


async def synth_one(s):
    import edge_tts
    mp3 = os.path.join(AUDIO, f"s{s['id']:02d}.mp3")
    c = edge_tts.Communicate(s["text"], VOICE, rate=RATE, boundary="WordBoundary")
    audio = b""
    words = []
    async for ch in c.stream():
        if ch["type"] == "audio":
            audio += ch["data"]
        elif ch["type"] == "WordBoundary":
            words.append({"t": round(ch["offset"] / 1e7, 3), "d": round(ch["duration"] / 1e7, 3), "text": ch["text"]})
    if not audio:
        raise RuntimeError(f"no audio for sentence {s['id']}")
    open(mp3, "wb").write(audio)
    dur = float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", mp3]).decode().strip())
    return mp3, dur, words


async def main():
    os.makedirs(AUDIO, exist_ok=True)
    timeline = []
    cursor = LEAD
    for s in SENTENCES:
        mp3, dur, words = await synth_one(s)
        joined = "".join(w["text"] for w in words)
        norm = lambda x: re.sub(r"[^\w]", "", x)   # 词边界不含标点/空格，比对前去掉
        ok = norm(joined) == norm(s["text"])
        print(f"s{s['id']:02d} dur={dur:.2f}s start={cursor:.2f} words={len(words)} text_match={ok}")
        if not ok:
            print(f"  !! 词边界拼起来和原文对不上：{joined!r} vs {s['text']!r}（build_subs 会报 anchor/token 错）")
        timeline.append({**s, "mp3": os.path.relpath(mp3, BASE), "dur": round(dur, 3),
                         "start": round(cursor, 3), "end": round(cursor + dur, 3), "words": words})
        cursor += dur + GAP
    total_raw = timeline[-1]["end"] + HOLD
    total = int(total_raw) + (1 if total_raw % 1 > 0.01 else 0)  # ceil → 整秒
    out = {"voice": VOICE, "rate": RATE, "fps": 30, "lead": LEAD, "gap": GAP, "total": total,
           "sentences": timeline}
    json.dump(out, open(os.path.join(BASE, "timing.json"), "w"), ensure_ascii=False, indent=1)
    print("TOTAL", total, "raw_end", round(timeline[-1]["end"], 2))


if __name__ == "__main__":
    import edge_tts  # noqa: F401  (缺包时早报错)
    asyncio.run(main())