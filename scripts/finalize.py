#!/usr/bin/env python3
"""MG 成片收尾：mux → 技术校验（ffprobe + volumedetect）→ 封面 PNG → 成片抽帧 contact sheet。

用法（用项目 .venv-edge/bin/python，需 Pillow）：
  python finalize.py --mg-dir docs/<topic>/mg-render --out out/<slug>-mg/<slug>.mp4 \
      [--cover-time 7.4] [--no-cover] [--frames-at 12]

产物：
  <out>.mp4                     成片（H.264 copy + AAC 160k，-t = timing.json 的 total，faststart）
  <out 去掉 .mp4>-cover.png     封面（默认钩子章结束前 0.6s 的全要素帧；可用 --cover-time 指定）
  <mg-dir>/final-frames/        各章结束前 0.5s 的抽帧
  <mg-dir>/final-contact-sheet.png   抽帧拼图（每格带章号/时刻标签）
  <mg-dir>/finalize-report.json 校验结果（时长、分辨率、编码、volumedetect）
退出码：0 = 全部通过；1 = 有硬伤（时长偏差 >0.2s / 峰值 >0dB / 编码不是 H.264+AAC / 尺寸不对）。
"""
import argparse
import json
import os
import re
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def probe(path):
    r = run(["ffprobe", "-v", "error", "-show_entries",
             "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate",
             "-of", "json", path])
    j = json.loads(r.stdout or "{}")
    info = {"duration": float(j.get("format", {}).get("duration", 0))}
    for st in j.get("streams", []):
        if st.get("codec_type") == "video":
            info.update(w=st.get("width"), h=st.get("height"), vcodec=st.get("codec_name"),
                        fps=st.get("r_frame_rate"))
        elif st.get("codec_type") == "audio":
            info["acodec"] = st.get("codec_name")
    return info


def volumedetect(path):
    r = run(["ffmpeg", "-hide_banner", "-i", path, "-af", "volumedetect", "-f", "null", "-"])
    mean = re.search(r"mean_volume:\s*(-?[\d.]+) dB", r.stderr)
    mx = re.search(r"max_volume:\s*(-?[\d.]+) dB", r.stderr)
    return (float(mean.group(1)) if mean else None, float(mx.group(1)) if mx else None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mg-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cover-time", type=float, default=None)
    ap.add_argument("--no-cover", action="store_true")
    args = ap.parse_args()

    mg = os.path.abspath(os.path.expanduser(args.mg_dir))
    out = os.path.abspath(os.path.expanduser(args.out))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    for f in ("video-only.mp4", os.path.join("audio", "mix.wav"), "timing.json", "subs.json"):
        if not os.path.exists(os.path.join(mg, f)):
            sys.exit(f"missing: {os.path.join(mg, f)}")

    timing = json.load(open(os.path.join(mg, "timing.json")))
    subs = json.load(open(os.path.join(mg, "subs.json")))
    total = float(timing["total"])
    chapters = subs["chapters"]

    # 1) mux
    r = run(["ffmpeg", "-y", "-i", os.path.join(mg, "video-only.mp4"), "-i", os.path.join(mg, "audio", "mix.wav"),
             "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-t", f"{total:g}", "-movflags", "+faststart", out])
    if r.returncode != 0:
        print(r.stderr[-1500:]); sys.exit("mux failed")
    print("[mux]", out)

    # 2) tech checks
    info = probe(out)
    mean, mx = volumedetect(out)
    print(f"[probe] {info['duration']:.2f}s  {info.get('w')}x{info.get('h')}  fps={info.get('fps')}  "
          f"v={info.get('vcodec')}  a={info.get('acodec')}  | mean={mean} dB  max={mx} dB")

    problems = []
    if abs(info["duration"] - total) > 0.2:
        problems.append(f"时长 {info['duration']:.2f}s ≠ timing.total {total}")
    if (info.get("w"), info.get("h")) != (720, 1280):
        problems.append(f"尺寸 {info.get('w')}x{info.get('h')} ≠ 720x1280")
    if info.get("vcodec") != "h264" or info.get("acodec") != "aac":
        problems.append(f"编码 {info.get('vcodec')}/{info.get('acodec')} ≠ h264/aac")
    if mx is not None and mx > 0.0:
        problems.append(f"音频峰值 {mx} dB > 0")

    # 3) cover
    cover = None
    if not args.no_cover:
        tt = args.cover_time
        if tt is None:
            c0 = chapters[0]
            tt = round(min(max(c0["start"] + 0.3, c0["end"] - 0.6), total - 0.05), 2)
        cover = os.path.splitext(out)[0] + "-cover.png"
        r = run([sys.executable, os.path.join(mg, "render.py"), "cover", f"{tt}", cover])
        print(r.stdout.strip() or r.stderr[-500:])

    # 4) final contact sheet
    frames_dir = os.path.join(mg, "final-frames")
    os.makedirs(frames_dir, exist_ok=True)
    times = []
    for c in chapters:
        t = min(max(c["start"] + 0.3, c["end"] - 0.5), total - 0.05)
        times.append((c, round(t, 2)))
    tiles = []
    for i, (c, tt) in enumerate(times):
        fp = os.path.join(frames_dir, f"frame-{i + 1:02d}-{tt:.1f}.png")
        run(["ffmpeg", "-y", "-ss", f"{tt}", "-i", out, "-frames:v", "1", "-q:v", "2", fp])
        if os.path.exists(fp):
            tiles.append((c, tt, fp))
    if tiles:
        tw_, th_ = 240, 427
        cols = 4
        rows = (len(tiles) + cols - 1) // cols
        label_h = 26
        sheet = Image.new("RGB", (cols * tw_, rows * (th_ + label_h)), (10, 10, 13))
        sd = ImageDraw.Draw(sheet)
        font = None
        for cand in ("/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/STHeiti Medium.ttc"):
            if os.path.exists(cand):
                try:
                    font = ImageFont.truetype(cand, 15); break
                except Exception:
                    pass
        for k, (c, tt, fp) in enumerate(tiles):
            im = Image.open(fp).convert("RGB").resize((tw_, th_), Image.LANCZOS)
            x, y = (k % cols) * tw_, (k // cols) * (th_ + label_h)
            sheet.paste(im, (x, y))
            sd.rectangle([x, y + th_, x + tw_, y + th_ + label_h], fill=(22, 22, 28))
            sd.text((x + 6, y + th_ + 4), f"{c['num']} · {tt:.1f}s · {c['l1']}", font=font, fill=(245, 245, 247))
        sheet_path = os.path.join(mg, "final-contact-sheet.png")
        sheet.save(sheet_path)
        print(f"[contact-sheet] {sheet_path}  ({len(tiles)} 帧)")

    rep = {"out": out, "cover": cover, "total": total, "probe": info,
           "volumedetect": {"mean_db": mean, "max_db": mx}, "problems": problems,
           "frames": [{"ch": c["num"], "t": tt} for c, tt in times]}
    json.dump(rep, open(os.path.join(mg, "finalize-report.json"), "w"), ensure_ascii=False, indent=1)
    print("[report]", os.path.join(mg, "finalize-report.json"))
    if problems:
        print("✗ 硬伤："); [print("  -", p) for p in problems]; sys.exit(1)
    print("✓ finalize OK")


if __name__ == "__main__":
    main()