#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ws_contact_sheet.py — 面向 bio-reviewer 的联系图生成器（蓝图 Part III 3.4 / FIX-P1-09）。

当 results/ 下交付图 > 8 张时，用 Pillow 按 3×3（可 --cols 4）自动拼接生成
带清晰相对路径文件名标题框的联系图，保存至 <task>/.ws_state/contact_sheets/sheet_N.png。
**不落 results/，零污染计算资产与 SHA**；≤8 张直接跳过（逐张细看即可）。
用法：python3 .ws/bin/ws_contact_sheet.py --task-dir <dir> [--cols 3]
"""
import argparse
import json
import os
import sys

IMG_EXTS = (".png", ".jpg", ".jpeg")


def _fit(im, box_w, box_h):
    w, h = im.size
    scale = min(box_w / max(w, 1), box_h / max(h, 1), 1.0)
    return im.resize((max(int(w * scale), 1), max(int(h * scale), 1)))


def _draw_cell(canvas, img, rel, x0, y0, cell_w, cell_h, title_h):
    # BUG-S5-02：缩略图上限用单格高度 cell_h（非整页 canvas.height），
    # 底边锁定 y0+title_h+cell_h-1（非 canvas.height-1），防竖图越格覆盖下行
    from PIL import ImageDraw
    draw = ImageDraw.Draw(canvas)
    draw.rectangle([x0, y0, x0 + cell_w, y0 + title_h], fill=(235, 235, 235))
    draw.text((x0 + 6, y0 + 6), rel, fill=(20, 20, 20))
    th = _fit(img.convert("RGB"), cell_w - 12, cell_h - 12)
    canvas.paste(th, (x0 + 6, y0 + title_h + 6))
    draw.rectangle([x0, y0, x0 + cell_w, y0 + title_h + cell_h - 1],
                   outline=(150, 150, 150))


def build_sheets(task_dir, cols=3):
    from PIL import Image, ImageDraw
    results = os.path.join(task_dir, "results")
    imgs = []
    if os.path.isdir(results):
        for dp, dns, fns in os.walk(results):
            dns[:] = [d for d in dns if d != "logs"]
            for fn in sorted(fns):
                if fn.lower().endswith(IMG_EXTS):
                    imgs.append(os.path.relpath(os.path.join(dp, fn), task_dir)
                                .replace(os.sep, "/"))
    if len(imgs) <= 8:
        return {"ok": True, "skipped": "%d 张 ≤ 8（无需联系图）" % len(imgs),
                "n_images": len(imgs), "sheets": []}
    title_h, cell_w, cell_h = 28, 480, 380
    per = cols * 3
    out_dir = os.path.join(task_dir, ".ws_state", "contact_sheets")
    os.makedirs(out_dir, exist_ok=True)
    sheets = []
    for page in range(0, len(imgs), per):
        chunk = imgs[page:page + per]
        rows = (len(chunk) + cols - 1) // cols
        canvas = Image.new("RGB", (cols * cell_w, rows * (cell_h + title_h)),
                           (255, 255, 255))
        for i, rel in enumerate(chunk):
            r, c = divmod(i, cols)
            x0, y0 = c * cell_w, r * (cell_h + title_h)
            try:
                with Image.open(os.path.join(task_dir, rel)) as img:
                    _draw_cell(canvas, img, rel, x0, y0, cell_w - 1, cell_h, title_h)
            except Exception:
                fallback_img = Image.new("RGB", (cell_w - 12, cell_h - 12),
                                         (250, 210, 210))
                _draw_cell(canvas, fallback_img, rel, x0, y0, cell_w - 1, cell_h,
                           title_h)
        n = page // per + 1
        out = os.path.join(out_dir, "sheet_%d.png" % n)
        canvas.save(out, format="PNG")
        sheets.append({"sheet": os.path.relpath(out, task_dir),
                       "images": chunk})
    return {"ok": True, "n_images": len(imgs), "n_sheets": len(sheets),
            "sheets": sheets}


def main():
    ap = argparse.ArgumentParser(description="Contact sheets for bio-reviewer")
    ap.add_argument("--task-dir", required=True)
    ap.add_argument("--cols", type=int, default=3, choices=[3, 4])
    args = ap.parse_args()
    task_dir = os.path.abspath(args.task_dir)
    if not os.path.isdir(task_dir):
        print(json.dumps({"ok": False, "error": "任务目录不存在"}, ensure_ascii=False))
        return 1
    try:
        res = build_sheets(task_dir, cols=args.cols)
    except ImportError:
        print(json.dumps({"ok": False, "error": "Pillow 不可用（fail-open："
                          "reviewer 退回逐张 ViewImage）"}, ensure_ascii=False))
        return 1
    res["results_pollution"] = False  # 产物只落 .ws_state/
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
