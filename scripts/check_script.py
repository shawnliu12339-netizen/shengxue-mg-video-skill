#!/usr/bin/env python3
"""校验「视频脚本.md / script-douyin.md」里的 逐字稿表 + MG 章节表 是否符合 MG 模板硬规则。

支持一份文件里多个选题（按出现顺序把第 i 张逐字稿表和 第 i 张 MG 章节表配对）。

检查项：
  逐字稿：编号连续、句类合法、每句 ≤22 字（只数汉字/数字/字母，不数标点空格）、章号连续、章数（深度 10–12 / 轻量 6 左右）、
          口播总字数与预估时长（按 4.3 字/秒 @ +10% 语速）
  章节表：场景在白名单（single_focus / vs_compare / stamp_and_documents / numbered_list / end_cta / tag_chips）、
          标题两行（" / " 分隔，每行建议 ≤8 字）、句子编号覆盖全部逐字稿且不重复、最后一章 end_cta

用法：python3 check_script.py <视频脚本.md>
退出码：0 通过（可有 warning）；1 有 error。
"""
import re
import sys

ALLOWED_TYPES = {"观点", "步骤", "数字", "对比", "结果"}
ALLOWED_SCENES = {"single_focus", "vs_compare", "stamp_and_documents", "numbered_list", "end_cta", "tag_chips"}
MAX_LEN = 22
CHARS_PER_SEC = 4.3


def clen(x):
    """口播字数：只数汉字/数字/字母，不数标点和空格。"""
    return len(re.findall(r"[0-9A-Za-z\u4e00-\u9fff]", x))


def split_row(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def parse_tables(text):
    lines = text.splitlines()
    tables = []
    i = 0
    while i < len(lines) - 1:
        s = lines[i].strip()
        if s.startswith("|") and lines[i + 1].strip().startswith("|") and "---" in lines[i + 1]:
            header = split_row(s)
            rows = []
            j = i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                cells = split_row(lines[j])
                if len(cells) == len(header):
                    rows.append(cells)
                j += 1
            # nearest preceding level-1 heading (fallback: any heading)
            title = ""
            for k in range(i - 1, -1, -1):
                ls = lines[k].lstrip()
                if ls.startswith("# "):
                    title = ls[2:].strip(); break
                if ls.startswith("#") and not title:
                    title = ls.lstrip("# ").strip()
            tables.append({"header": header, "rows": rows, "line": i + 1, "title": title})
            i = j
        else:
            i += 1
    return tables


def is_script_table(t):
    h = "".join(t["header"])
    return "口播" in h and "句类" in h


def is_chapter_table(t):
    h = "".join(t["header"])
    return "两行大标题" in h or ("场景" in h and "句子" in h)


def to_int(x):
    m = re.search(r"\d+", x)
    return int(m.group()) if m else None


def check_pair(idx, st, ct, errors, warns):
    rows = st["rows"]
    name = st["title"] or ct["title"] if ct else (st["title"] or f"脚本 {idx}")
    print(f"\n== 脚本 {idx}：{name} ==")

    sents = []
    for r in rows:
        sid = to_int(r[0]); ch = r[1].strip(); typ = r[2].strip(); text = r[3].strip()
        sents.append({"id": sid, "ch": ch, "type": typ, "text": text})

    # ids
    ids = [s["id"] for s in sents]
    if ids != list(range(1, len(sents) + 1)):
        errors.append(f"逐字稿编号不连续：{ids}")
    # types
    bad_types = [f"#{s['id']} {s['type']}" for s in sents if s["type"] not in ALLOWED_TYPES]
    if bad_types:
        errors.append("句类不在 {观点,步骤,数字,对比,结果}：" + "、".join(bad_types))
    # length
    lens = [clen(s["text"]) for s in sents]
    over = [(s["id"], clen(s["text"])) for s in sents if clen(s["text"]) > MAX_LEN]
    if over:
        errors.append(f"超过 {MAX_LEN} 字的句子：" + "、".join(f"#{i}({n}字)" for i, n in over))
    # chapters in script
    chs = []
    for s in sents:
        n = to_int(s["ch"])
        if n is not None and n not in chs:
            chs.append(n)
    if not chs or chs != list(range(1, max(chs) + 1)):
        errors.append(f"逐字稿章号不连续：{sorted(set(chs))}")
    n_ch = max(chs) if chs else 0
    total_chars = sum(lens)
    est = total_chars / CHARS_PER_SEC
    band = (90, 120) if n_ch >= 9 else (25, 65)
    band_ok = band[0] * 0.85 <= est <= band[1] * 1.1

    print(f"  句子 {len(sents)} 条 · 章 {n_ch} · 口播 {total_chars} 字（只数汉字数字字母）· 预估 {est:.0f}s"
          f"（目标 {'90–120' if n_ch >= 9 else '30–60'}s：{'✓' if band_ok else '⚠ 不在带内'}）")
    print(f"  每句字数：最长 {max(lens)}，平均 {sum(lens)/len(lens):.1f}")
    if not band_ok:
        warns.append(f"预估时长 {est:.0f}s 与章数档位不匹配（{n_ch} 章：{'深度 90–120s' if n_ch >= 9 else '轻量 30–60s'}）")
    if n_ch >= 9 and not (10 <= n_ch <= 12):
        warns.append(f"深度档章数 {n_ch}，建议 10–12 章")
    if n_ch < 9 and n_ch != 6:
        warns.append(f"轻量档章数 {n_ch}，建议 6 章（钩子 1 + 内容 3 + 行动清单 1 + CTA 1）")

    if ct is None:
        warns.append("没找到配对的 MG 章节表")
        return
    crows = ct["rows"]
    used = []
    for r in crows:
        ch_no = to_int(r[0]); title = r[1].strip(); scene = r[2].strip(); sent_ref = r[3]; stage = r[4] if len(r) > 4 else ""
        if scene not in ALLOWED_SCENES:
            errors.append(f"第 {ch_no} 章场景不在白名单：{scene!r}")
        parts = [p.strip() for p in re.split(r"\s*[/／]\s*", title) if p.strip()]
        if len(parts) != 2:
            errors.append(f"第 {ch_no} 章标题不是两行：{title!r}（用 ' / ' 分隔两行）")
        else:
            for p in parts:
                if clen(p) > 8:
                    warns.append(f"第 {ch_no} 章标题行偏长（{clen(p)} 字，建议 ≤8）：{p}")
        refs = [int(x) for x in re.findall(r"\d+", sent_ref)]
        if not refs:
            errors.append(f"第 {ch_no} 章没写句子编号：{sent_ref!r}")
        for x in refs:
            if x < 1 or x > len(sents):
                errors.append(f"第 {ch_no} 章引用了不存在的句子 #{x}")
        used += refs
        if not stage.strip():
            warns.append(f"第 {ch_no} 章舞台要点为空")

    if sorted(used) != list(range(1, len(sents) + 1)):
        missing = sorted(set(range(1, len(sents) + 1)) - set(used))
        dup = sorted({x for x in used if used.count(x) > 1})
        errors.append(f"章节表的句子引用不是 1..{len(sents)} 的一一对应（缺 {missing}，重 {dup}）")
    if len(crows) != n_ch:
        errors.append(f"章节表 {len(crows)} 行 ≠ 逐字稿章数 {n_ch}")
    scenes = [r[2].strip() for r in crows]
    if scenes and scenes[-1] != "end_cta":
        warns.append(f"最后一章场景是 {scenes[-1]!r}，按模板应为 end_cta")
    if len(scenes) >= 2 and scenes[-2] != "numbered_list" and scenes[-2] != "end_cta":
        warns.append(f"倒数第二章场景是 {scenes[-2]!r}，模板建议行动清单 numbered_list")
    ct_text = " ".join(r[4] if len(r) > 4 else "" for r in crows)
    print(f"  章节表 {len(crows)} 行 · 场景：{', '.join(scenes)}")
    return name


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    text = open(sys.argv[1], encoding="utf-8").read()
    tables = parse_tables(text)
    scripts = [t for t in tables if is_script_table(t)]
    chapters = [t for t in tables if is_chapter_table(t)]
    if not scripts:
        sys.exit("没有找到「逐字稿」表（表头需含 句类 + 口播）")
    errors, warns = [], []
    for i, st in enumerate(scripts):
        ct = chapters[i] if i < len(chapters) else None
        check_pair(i + 1, st, ct, errors, warns)
    print("\n---- 汇总 ----")
    if warns:
        print(f"⚠ warning {len(warns)} 条：")
        for w in warns:
            print("  -", w)
    if errors:
        print(f"✗ error {len(errors)} 条：")
        for e in errors:
            print("  -", e)
        sys.exit(1)
    print("✓ 硬规则通过（每句 ≤22 字、句类合法、场景合法、章节句子一一对应）")


if __name__ == "__main__":
    main()