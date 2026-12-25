#!/usr/bin/env python3
"""给新选题起一个 MG 渲染工程骨架：<project>/<topic-dir>/mg-render/ ← assets/mg-render-starter/*

用法：
  python3 scaffold.py --project "/Users/liu/Desktop/升学/xian-zhongkao-video" \
      --topic-dir docs/2026-12-25-suiqian-zinv --slug xian-suiqian-zinv

写入 tts.py / build_subs.py / make_audio.py / render.py，并建 out/<slug>-mg/。
mg-render/ 已存在时不覆盖（除非 --force）。
"""
import argparse
import os
import shutil
import sys

STARTER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "mg-render-starter")
FILES = ["tts.py", "build_subs.py", "make_audio.py", "render.py"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default="/Users/liu/Desktop/升学/xian-zhongkao-video")
    ap.add_argument("--topic-dir", required=True, help="选题目录，相对 project（如 docs/2026-12-25-suiqian-zinv）")
    ap.add_argument("--slug", required=True, help="成片文件名前缀（如 xian-suiqian-zinv）→ out/<slug>-mg/")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()

    proj = os.path.abspath(os.path.expanduser(a.project))
    if not os.path.isdir(proj):
        sys.exit(f"project not found: {proj}")
    topic = os.path.join(proj, a.topic_dir.strip("/"))
    dest = os.path.join(topic, "mg-render")
    out_dir = os.path.join(proj, "out", f"{a.slug}-mg")

    exists = os.path.isdir(dest) and any(f in os.listdir(dest) for f in FILES)
    if exists and not a.force:
        print(f"[skip] mg-render 已存在：{dest}（要覆盖加 --force）")
    else:
        os.makedirs(dest, exist_ok=True)
        for f in FILES:
            shutil.copy2(os.path.join(STARTER, f), os.path.join(dest, f))
        print(f"[ok] 骨架已写入：{dest}")

    os.makedirs(out_dir, exist_ok=True)
    print(f"[ok] 输出目录：{out_dir}")
    fonts = os.path.join(proj, "docs", "mg-template", "fonts")
    if not os.path.isdir(fonts):
        print(f"[warn] 字体目录不存在：{fonts}（从 docs/mg-template/fonts 取 NotoSansCJKsc-*.otf）")

    py = os.path.join(proj, ".venv-edge", "bin", "python")
    skill = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    print("\n下一步（改完 tts.py 的 SENTENCES → 依次运行）：")
    print(f"  cd \"{dest}\"")
    for c in ["tts.py", "build_subs.py", "make_audio.py", "render.py stills", "render.py video"]:
        print(f"  \"{py}\" {c}")
    print(f"  \"{py}\" \"{skill}/scripts/finalize.py\" --mg-dir \"{dest}\" --out \"{out_dir}/{a.slug}.mp4\"")


if __name__ == "__main__":
    main()