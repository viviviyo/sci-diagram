#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
out_mpl.py — 同一份几何的栅格出口：PNG + PDF（matplotlib 在时）。

不做第二次布局：坐标直接取 diagram.layout 的 box，所以 SVG 与 PNG/PDF
在同一个位置上是同一根线。PDF 用 fonttype=42 内嵌 TrueType，换机不会掉字；
SVG 若也走这条路会把文字写成 <text>（fonttype=none），但主 SVG 由 diagram.to_svg
负责，这里只补栅格与 PDF。
"""
from __future__ import annotations

from pathlib import Path

import diagram as D

CJK_FONTS = ("SimHei", "Microsoft YaHei", "Noto Sans CJK SC", "Source Han Sans SC",
             "WenQuanYi Zen Hei", "SimSun")


def _setup():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    names = {f.name for f in font_manager.fontManager.ttflist}
    cjk = [n for n in CJK_FONTS if n in names]
    if cjk:
        plt.rcParams["font.sans-serif"] = cjk + ["DejaVu Sans"]
        plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["pdf.fonttype"] = 42
    plt.rcParams["svg.fonttype"] = "none"
    return plt, bool(cjk)


def export(d, lay, outdir: Path, stem: str = "diagram") -> dict:
    """出 PNG（300dpi）+ PDF。缺 matplotlib 时返回空清单并说明，不假装。"""
    try:
        import matplotlib  # noqa: F401
    except ImportError:
        return {"files": [], "engine": "none",
                "note": "缺 matplotlib，只出 SVG（矢量可编辑）；PNG/PDF 需另行导出。"}
    plt, font_ok = _setup()
    from matplotlib.patches import Circle, Ellipse, FancyArrowPatch, FancyBboxPatch
    W, H = lay["size"]
    dy = 0.30 if d.title else 0.0
    fig = plt.figure(figsize=(W, H + dy))
    # 坐标轴铺满整张图：1 个数据单位 = 1 英寸，才能与 SVG 的坐标逐点对上
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W)
    ax.set_ylim(H + dy, 0)
    ax.axis("off")
    fig.patch.set_facecolor("white")
    fs = lay["fs"]
    pal = lay["palette"]

    if d.title:
        ax.text(W / 2, 0.20, d.title, ha="center", va="center",
                fontsize=fs * 1.12, fontweight="bold", color="#14161A")

    for g in lay["groups"]:
        x, y, gw, gh = g["box"]
        ax.add_patch(FancyBboxPatch((x, y + dy), gw, gh, boxstyle="round,pad=0,rounding_size=0.10",
                                    fill=False, ec="#B9C0CC", lw=1, ls=(0, (5, 4))))
        ax.text(x + 0.06, y + dy - 0.06, g["id"], fontsize=fs * 0.86, color="#5B6270")

    for n in d.nodes:
        if n.id not in lay["boxes"]:
            continue
        x, y, bw, bh = lay["boxes"][n.id]
        c = pal[n.color % len(pal)]
        if n.kind == "ellipse":
            ax.add_patch(Ellipse((x + bw / 2, y + dy + bh / 2), bw, bh,
                                 fc=c + "1A", ec=c, lw=1.2))
        else:
            ax.add_patch(FancyBboxPatch((x, y + dy), bw, bh,
                                        boxstyle="round,pad=0,rounding_size=0.06",
                                        fc=c + "1A", ec=c, lw=1.2,
                                        ls=(0, (3, 3)) if n.kind == "note" else "-"))
        lines = lay["labels"][n.id]
        cy = y + dy + bh / 2 - (len(lines) - 1) * 0.09
        for i, ln in enumerate(lines):
            ax.text(x + bw / 2, cy + i * 0.18, D.safe_text(ln), ha="center", va="center",
                    fontsize=fs, color="#14161A")
        if d.kind == "apparatus":
            num = next((i + 1 for i, nn in enumerate(d.nodes) if nn.id == n.id), 0)
            ax.add_patch(Circle((x + 0.13, y + dy + 0.13), 0.075, fc=c, ec="none"))
            ax.text(x + 0.13, y + dy + 0.135, str(num), ha="center", va="center",
                    fontsize=fs * 0.72, color="white")

    for e in lay["edges"]:
        pts = [(x, y + dy) for x, y in (e.get("pts") or [e["p1"], e["p2"]])]
        color = "#B3261E" if e["style"] == "inhibit" else "#3A4250"
        style = "--" if e["style"] == "dashed" else "-"
        if len(pts) > 2:
            ax.plot([p[0] for p in pts[:-1]], [p[1] for p in pts[:-1]],
                    color=color, lw=1.2, ls=style, solid_capstyle="butt")
        ax.add_patch(FancyArrowPatch(pts[-2], pts[-1], arrowstyle="-|>", mutation_scale=9,
                                     lw=1.2, color=color, linestyle=style,
                                     shrinkA=0, shrinkB=1))
        if e["label"]:
            mx, my = e["mid"]
            ax.text(mx, my + dy, e["label"], ha="left", va="center",
                    fontsize=fs * 0.82, color="#5B6270")

    for i, note in enumerate(d.notes):
        ax.text(0.35, H - 0.16 + i * 0.16, note, fontsize=fs * 0.8, color="#5B6270")

    outdir.mkdir(parents=True, exist_ok=True)
    made = []
    for fmt, kw in (("png", {"dpi": 300}), ("pdf", {}), ("svg", {})):
        p = outdir / f"{stem}.{fmt}"
        fig.savefig(p, bbox_inches="tight", facecolor="white", **kw)
        made.append(p.name)
    plt.close(fig)
    return {"files": made, "engine": "matplotlib", "cjk_font": font_ok,
            "note": "PNG 300dpi；PDF 内嵌 TrueType（fonttype=42）；"
                    "三者与主 SVG 共用同一份布局坐标。"}
