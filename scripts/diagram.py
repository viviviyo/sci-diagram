#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
diagram.py — 科研示意图/机制图/装置图的模型、布局与 SVG 输出（纯标准库）。

为什么矢量必须自己写：题面要「真·可编辑 SVG」，文字要是 <text> 而不是转曲轮廓。
matplotlib 的 SVG 也能做到（svg.fonttype=none），但它对框线、箭头、分组的控制
不如直接写路径来得确定；而 PDF/PNG 那两条腿交给 out_mpl.py 走同一套几何。

布局是分层的：按拓扑深度定列、按声明顺序定行，先算文字要多大，再定框，
最后画箭头。所有坐标以英寸为单位，SVG 与 matplotlib 两边共用同一份 box。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

CJK = 0x2E80
PALETTE = ["#0072B2", "#E69F00", "#009E73", "#D55E00",
           "#56B4E9", "#CC79A7", "#000000", "#F0E442"]
KINDS = {"schematic", "pathway", "apparatus", "abstract"}


def vwidth(s: str) -> int:
    return sum(2 if ord(c) > CJK else 1 for c in s)


#: 某些符号在中文字体里没有字形，落字会变豆腐块；换成同义的安全写法。
GLYPH_FIX = {"↔": "对应", "⇄": "对应", "⟷": "对应", "⇒": "则", "⇔": "当且仅当",
             "∝": "正比于", "≈": "约"}


def safe_text(s: str) -> str:
    for a, b in GLYPH_FIX.items():
        s = s.replace(a, b)
    return s


def esc(s) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


@dataclass
class Node:
    id: str
    label: str
    kind: str = "box"          # box / ellipse / note / group
    group: str = ""
    color: int = 0
    order: int = 0
    detail: str = ""
    evidence: dict = field(default_factory=dict)   # {line, quote}：图元 → 原句


@dataclass
class Edge:
    src: str
    dst: str
    label: str = ""
    style: str = "arrow"       # arrow / inhibit / dashed
    order: int = 0


@dataclass
class Diagram:
    title: str
    kind: str
    nodes: list[Node] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    source: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- 布局

FS = 9.5                      # 节点字号（pt）
LH = FS * 1.35 / 72.0         # 行高（英寸）
PAD = 0.10                    # 框内边距
GAP_X, GAP_Y = 0.98, 0.50     # 列间距 / 行间距（留出箭头与标注的位置）
MARGIN = 0.35


def _wrap(label: str, max_in: float) -> list[str]:
    """按框宽折行（每行 ≤ max_in 英寸）。中文逐字可断，西文不切词中间。"""
    if not label:
        return [""]
    per = max(6, int(max_in / (FS / 72.0 * 0.52)))
    out, cur, word = [], "", ""
    for ch in label:
        if ch.isascii() and not ch.isspace():
            word += ch
            if vwidth(cur + word) > per:
                out.append((cur + word[:-1]).strip())
                cur, word = word[-1], ""
            continue
        if word:
            cur += word
            word = ""
        cur += ch
        if vwidth(cur) >= per or ch in "，。；：、" and vwidth(cur) > per * 0.6:
            out.append(cur.strip())
            cur = ""
    if word:
        cur += word
    if cur.strip():
        out.append(cur.strip())
    return out or [label]


def layout(d: Diagram, styled: dict | None = None) -> dict:
    """返回 {size:(w,h), boxes:{id:(x,y,w,h)}, labels:{id:[lines]}, edges:[...], groups:[...]}。"""
    st = styled or {}
    node_w_min = st.get("node_min_w", 1.35)
    node_w_max = st.get("node_max_w", 2.55)

    depth: dict[str, int] = {n.id: 0 for n in d.nodes}
    for _ in range(len(d.nodes) + 1):                 # 拓扑分层，几轮就收敛
        changed = False
        for e in d.edges:
            if e.src in depth and e.dst in depth and depth[e.dst] < depth[e.src] + 1:
                depth[e.dst] = depth[e.src] + 1
                changed = True
        if not changed:
            break

    cols: dict[int, list[Node]] = {}
    for n in sorted(d.nodes, key=lambda x: (x.order, x.id)):
        cols.setdefault(depth.get(n.id, 0), []).append(n)

    boxes: dict[str, tuple[float, float, float, float]] = {}
    labels: dict[str, list[str]] = {}
    x = MARGIN
    col_w = {}
    for ci in sorted(cols):
        w = max(node_w_min, min(node_w_max,
                                max(vwidth(safe_text(n.label)) * FS / 72.0 * 0.52 + PAD * 2
                                    for n in cols[ci])))
        col_w[ci] = w
        total_h = sum(max(1, len(_wrap(safe_text(n.label), w - PAD * 2))) * LH + PAD * 2
                      for n in cols[ci]) + GAP_Y * (len(cols[ci]) - 1)
        top = MARGIN + max(0.0, (st.get("min_h", 2.2) - total_h) / 2)
        for n in cols[ci]:
            lines = _wrap(safe_text(n.label), w - PAD * 2)
            h = len(lines) * LH + PAD * 2
            if n.kind == "ellipse":
                h += 0.10
            boxes[n.id] = (x, top, w, h)
            labels[n.id] = lines
            top += h + GAP_Y
        x += w + GAP_X

    groups = []
    for gid in {n.group for n in d.nodes if n.group}:
        gb = [boxes[n.id] for n in d.nodes if n.group == gid]
        gx0 = min(b[0] for b in gb) - 0.14
        gy0 = min(b[1] for b in gb) - 0.26
        gx1 = max(b[0] + b[2] for b in gb) + 0.14
        gy1 = max(b[1] + b[3] for b in gb) + 0.14
        groups.append({"id": gid, "box": (gx0, gy0, gx1 - gx0, gy1 - gy0)})

    w_total = max([b[0] + b[2] for b in boxes.values()] + [g["box"][0] + g["box"][2] for g in groups]
                  + [1.0]) + MARGIN
    h_total = max([b[1] + b[3] for b in boxes.values()] + [g["box"][1] + g["box"][3] for g in groups]
                  + [1.0]) + MARGIN + (0.34 if d.title else 0)

    edges = []
    for e in sorted(d.edges, key=lambda x: x.order):
        if e.src not in boxes or e.dst not in boxes:
            continue
        a, b = boxes[e.src], boxes[e.dst]
        x1, y1 = a[0] + a[2], a[1] + a[3] / 2
        x2, y2 = b[0], b[1] + b[3] / 2
        if x2 <= x1:                                  # 反向或同列：走上下折线
            x1 = a[0] + a[2] / 2
            y1 = a[1] + a[3] if y2 > a[1] else a[1]
            x2 = b[0] + b[2] / 2
            y2 = b[1] if y2 > a[1] else b[1] + b[3]
        # 折线路由：跨行的边先横到列间空档，再竖直，再横进目标框。
        # 直角折线比斜线更像机制图，也避免斜线压过中间的框。
        if abs(y2 - y1) < 0.08 or x2 <= x1:
            pts = [(x1, y1), (x2, y2)]
            mx, my = x1 + (x2 - x1) * 0.5, y1 - 0.10
        else:
            xm = x1 + max(0.18, min(GAP_X * 0.5, (x2 - x1) * 0.5))
            pts = [(x1, y1), (xm, y1), (xm, y2), (x2, y2)]
            mx, my = xm + 0.05, (y1 + y2) / 2
        edges.append({"src": e.src, "dst": e.dst, "label": e.label, "style": e.style,
                      "p1": (x1, y1), "p2": (x2, y2), "pts": pts, "mid": (mx, my)})

    return {"size": (w_total, h_total), "boxes": boxes, "labels": labels,
            "edges": edges, "groups": groups, "fs": FS, "palette": PALETTE}


# ---------------------------------------------------------------- SVG

def to_svg(d: Diagram, lay: dict) -> str:
    W, H = lay["size"]
    px = lambda v: round(v * 96.0, 1)                  # 英寸 → 像素（96dpi）
    w, h = px(W), px(H)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.0f}" height="{h:.0f}" '
           f'viewBox="0 0 {w:.0f} {h:.0f}" font-family="SimHei, Microsoft YaHei, '
           f'Noto Sans CJK SC, sans-serif">',
           f'<rect width="{w:.0f}" height="{h:.0f}" fill="#FFFFFF"/>']
    if d.title:
        out.append(f'<text x="{w / 2:.1f}" y="{px(0.26):.1f}" text-anchor="middle" '
                   f'font-size="{px(FS * 1.12) * 0.75:.1f}" font-weight="600" '
                   f'fill="#14161A">{esc(d.title)}</text>')
    dy = 0.30 if d.title else 0.0
    fs_px = px(FS) * 0.75
    lh_px = px(LH) * 0.75

    for g in lay["groups"]:
        x, y, gw, gh = g["box"]
        out.append(f'<rect x="{px(x):.1f}" y="{px(y + dy):.1f}" width="{px(gw):.1f}" '
                   f'height="{px(gh):.1f}" rx="{px(0.10):.1f}" fill="none" '
                   f'stroke="#B9C0CC" stroke-width="1" stroke-dasharray="5 4"/>')
        out.append(f'<text x="{px(x + 0.06):.1f}" y="{px(y + dy - 0.06):.1f}" '
                   f'font-size="{fs_px * 0.86:.1f}" fill="#5B6270">{esc(g["id"])}</text>')

    for n in d.nodes:
        if n.id not in lay["boxes"]:
            continue
        x, y, bw, bh = lay["boxes"][n.id]
        c = lay["palette"][n.color % len(lay["palette"])]
        fill = c + "1A"                                  # 同色淡填充，边线用实色
        if n.kind == "ellipse":
            out.append(f'<ellipse cx="{px(x + bw / 2):.1f}" cy="{px(y + dy + bh / 2):.1f}" '
                       f'rx="{px(bw / 2):.1f}" ry="{px(bh / 2):.1f}" fill="{fill}" '
                       f'stroke="{c}" stroke-width="1.2"/>')
        elif n.kind == "note":
            out.append(f'<rect x="{px(x):.1f}" y="{px(y + dy):.1f}" width="{px(bw):.1f}" '
                       f'height="{px(bh):.1f}" fill="#FFFFFF" stroke="{c}" stroke-width="0.8" '
                       f'stroke-dasharray="3 3"/>')
        else:
            out.append(f'<rect x="{px(x):.1f}" y="{px(y + dy):.1f}" width="{px(bw):.1f}" '
                       f'height="{px(bh):.1f}" rx="{px(0.06):.1f}" fill="{fill}" '
                       f'stroke="{c}" stroke-width="1.2"/>')
        lines = lay["labels"][n.id]
        ty = y + dy + (bh - len(lines) * LH) / 2 + LH * 0.78
        for ln in lines:
            out.append(f'<text x="{px(x + bw / 2):.1f}" y="{px(ty):.1f}" '
                       f'text-anchor="middle" font-size="{fs_px:.1f}" '
                       f'fill="#14161A">{esc(ln)}</text>')
            ty += LH
        if d.kind == "apparatus":
            num = next((i + 1 for i, nn in enumerate(d.nodes) if nn.id == n.id), 0)
            out.append(f'<circle cx="{px(x + 0.13):.1f}" cy="{px(y + dy + 0.13):.1f}" '
                       f'r="{px(0.075):.1f}" fill="{c}"/>')
            out.append(f'<text x="{px(x + 0.13):.1f}" y="{px(y + dy + 0.175):.1f}" '
                       f'text-anchor="middle" font-size="{fs_px * 0.72:.1f}" '
                       f'fill="#FFFFFF">{num}</text>')

    for e in lay["edges"]:
        c = "#B3261E" if e["style"] == "inhibit" else "#3A4250"
        dash = ' stroke-dasharray="4 3"' if e["style"] == "dashed" else ""
        pts = [(x, y + dy) for x, y in e.get("pts") or [e["p1"], e["p2"]]]
        path_d = " ".join(f"{'M' if i == 0 else 'L'}{px(x):.1f},{px(y):.1f}"
                          for i, (x, y) in enumerate(pts))
        mk = "t" if e["style"] == "inhibit" else "a"
        out.append(f'<path d="{path_d}" fill="none" stroke="{c}" stroke-width="1.2"{dash} '
                   f'marker-end="url(#{mk})"/>')
        if e["label"]:
            mx, my = e["mid"]
            out.append(f'<text x="{px(mx):.1f}" y="{px(my + dy):.1f}" '
                       f'font-size="{fs_px * 0.82:.1f}" '
                       f'fill="#5B6270">{esc(e["label"])}</text>')

    for i, note in enumerate(d.notes):
        out.append(f'<text x="{px(MARGIN):.1f}" y="{px(H - 0.16 + i * 0.16):.1f}" '
                   f'font-size="{fs_px * 0.8:.1f}" fill="#5B6270">{esc(note)}</text>')

    out.insert(1, '<defs>'
                  '<marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
                  'markerHeight="7" orient="auto-start-reverse">'
                  '<path d="M0,0 L10,5 L0,10 z" fill="#3A4250"/></marker>'
                  '<marker id="t" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
                  'markerHeight="7" orient="auto-start-reverse">'
                  '<path d="M1,1 L9,9 M9,1 L1,9" stroke="#B3261E" stroke-width="1.6"/></marker>'
                  '</defs>')
    out.append("</svg>")
    return "\n".join(out)


def check(d: Diagram, lay: dict) -> list[dict]:
    """图面自查：标签空、文字溢出、箭头指向不存在的节点、重叠、编号缺失。"""
    out: list[dict] = []

    def add(code, level, msg, fix):
        out.append({"code": code, "level": level, "msg": msg, "fix": fix})

    for n in d.nodes:
        if not n.label.strip():
            add("EMPTY_LABEL", "F", f"节点 {n.id} 没有文字", "补标签；空白框在图上等于占位符")
        if n.id not in lay["boxes"]:
            add("NODE_UNPLACED", "F", f"节点 {n.id} 没排进版面", "检查拓扑环或分组引用")
    for e in d.edges:
        if e.src not in lay["boxes"] or e.dst not in lay["boxes"]:
            add("DANGLING_EDGE", "F", f"箭头 {e.src}→{e.dst} 指向不存在的节点",
                "改 id 或补节点；悬空箭头是机制图最常见的错")
    bs = list(lay["boxes"].items())
    for i in range(len(bs)):
        for j in range(i + 1, len(bs)):
            a, b = bs[i][1], bs[j][1]
            if a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and \
               a[1] < b[1] + b[3] and b[1] < a[1] + a[3]:
                add("OVERLAP", "W", f"节点 {bs[i][0]} 与 {bs[j][0]} 重叠",
                    "加宽列距或改用分组；重叠会让箭头看不清")
    for nid, lines in lay["labels"].items():
        if len(lines) > 4:
            add("LABEL_TOO_LONG", "W", f"节点 {nid} 折成 {len(lines)} 行",
                "缩成关键词，细节放到图注或备注")
    if d.kind == "apparatus":
        if not all(n.kind != "note" for n in d.nodes[:1]):
            pass
        nums = [n for n in d.nodes if n.kind != "note"]
        if len(nums) < 2:
            add("ROUTE_TOO_SHORT", "W", "技术路线只有 1 步", "补步骤或合并为单框说明")
    if not d.notes:
        add("NO_NOTE", "W", "图下没有图注/缩写说明", "补一条图注：框代表什么、箭头代表什么")
    return out
