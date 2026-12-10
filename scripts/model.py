#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
model.py — 从案子或原文得到图模型（节点/关系/分组）。

两条来源，优先级明确：
  1. `case.json` 里给了 `diagram` 结构化描述 → 直接照它画（这是主接口，可复核）；
  2. 没给 → 从原文抽：因果动词连接的两个实体成一条关系边，方法节的分步句成路线。

抽不到就报「无法确定关系」，不画空图、也不编实体。图上每个节点的 label
都带 `evidence`（原文行号 + 原句），这是「图与源数据/原文可对应」这条的落点。
"""
from __future__ import annotations

import re

import diagram as D

#: 关系动词：左右两侧的短语就是这条边的两端。只认这些，别的不猜。
REL_VERBS = ("促进", "抑制", "激活", "阻断", "上调", "下调", "导致", "引起", "依赖",
             "调控", "介导", "转化为", "生成", "结合", "识别", "招募", "磷酸化",
             "降低", "提高", "增强", "减弱", "驱动", "抑制了", "促进了")
REL_EN = ("promotes", "inhibits", "activates", "blocks", "upregulates", "downregulates",
          "induces", "requires", "mediates", "binds", "recruits", "reduces", "increases")
STEP_MARKS = re.compile(r"(?:^|[。；\n])\s*(?:①|②|③|④|⑤|⑥|⑦|⑧|\(1\)|\(2\)|\(3\)|"
                        r"步骤\s*\d|第[一二三四五六七八九十]步)")
APPARATUS_HINT = re.compile(r"(装置|设备|平台|仪器|系统由|技术路线|流程|pipeline|apparatus)")
ABSTRACT_IN = re.compile(r"(输入|采用|基于|给定|收集|采集|input|given)")
ABSTRACT_OUT = re.compile(r"(输出|得到|产出|结果|提升|下降|output|yields?)")


def _node(nid, label, **kw) -> D.Node:
    return D.Node(id=str(nid), label=str(label).strip(), **kw)


def from_case(case: dict) -> D.Diagram | None:
    """案子给了结构化图描述就用它。字段名宽松些：nodes/edges 也接受实体/关系。"""
    spec = case.get("diagram") or case.get("figure") or {}
    nodes = spec.get("nodes") or spec.get("entities") or []
    if not nodes:
        return None
    d = D.Diagram(title=spec.get("title") or case.get("title") or "",
                  kind=str(spec.get("kind") or case.get("kind") or "schematic"))
    for i, n in enumerate(nodes):
        if isinstance(n, str):
            d.nodes.append(_node(f"n{i + 1}", n, order=i))
        else:
            d.nodes.append(_node(n.get("id") or f"n{i + 1}", n.get("label") or n.get("name") or "",
                                 kind=str(n.get("kind") or "box"), group=str(n.get("group") or ""),
                                 color=int(n.get("color") or 0), order=int(n.get("order") or i),
                                 detail=str(n.get("detail") or "")))
    for i, e in enumerate(spec.get("edges") or spec.get("relations") or []):
        if isinstance(e, (list, tuple)) and len(e) >= 2:
            d.edges.append(D.Edge(str(e[0]), str(e[1]), str(e[2]) if len(e) > 2 else "", order=i))
        elif isinstance(e, dict):
            d.edges.append(D.Edge(str(e.get("from") or e.get("src")), str(e.get("to") or e.get("dst")),
                                  str(e.get("label") or ""),
                                  str(e.get("style") or "arrow"), order=i))
    d.notes = [str(x) for x in (spec.get("notes") or spec.get("caption") or [])]
    return d


def _entities(sent: str) -> tuple[str, str, str] | None:
    """在一句里找「A 促进了 B」这种三元组。返回 (A, 动词, B) 或 None。

    取「最早出现」的那个动词，而不是词表里排第一的：一句里常有
    「EGFR 激活 PI3K，进而促进增殖」，按词表顺序会错抓后面的「促进」。
    """
    best = None
    for v in REL_VERBS + REL_EN:
        i = sent.find(v)
        if i >= 0 and (best is None or i < best[0]):
            best = (i, v)
    if not best:
        return None
    i, v = best
    left, right = sent[:i], sent[i + len(v):]
    left = re.sub(r"^[^，。；：]{0,6}[，。；：]", "", left).strip(" ，。；：")
    right = re.split(r"[。；，,]", right)[0].strip(" ，。；：")
    # 「不依赖」「未激活」这类否定式不画成边：方向会反过来，宁可留白
    if left.rstrip().endswith(("不", "未", "无", "非")):
        return None
    if 2 <= D.vwidth(left) <= 28 and 2 <= D.vwidth(right) <= 28:
        return left, v, right
    return None


def from_text(doc) -> D.Diagram:
    """从原文抽。抽到什么画什么，抽不到就留 warnings，不补造。"""
    # 图型按标题语义定，再按内容兜底；顺序不能反，否则「机制图+方法节」会被误判成装置图
    t = doc.title or ""
    if re.search(r"(机制|通路|mechanism|pathway)", t, re.I):
        kind = "pathway"
    elif re.search(r"(装置|设备|仪器|平台|技术路线|流程|pipeline|apparatus)", t, re.I):
        kind = "apparatus"
    else:
        kind = "schematic"
    d = D.Diagram(title=doc.title, kind=kind,
                  source={"file": doc.source_file, "lines": doc.n_lines})

    seen: dict[str, str] = {}

    def nid(label: str) -> str:
        if label not in seen:
            seen[label] = f"n{len(seen) + 1}"
        return seen[label]

    triples = []
    for sec in doc.sections:
        for ln in sec.lines:
            for sent in re.split(r"(?<=[。；!?])", ln.text):
                t = _entities(sent)
                if t:
                    triples.append((t, ln))

    if triples and kind in ("schematic", "pathway"):
        for (a, v, b), ln in triples[:12]:
            for lbl in (a, b):
                if lbl not in seen:
                    d.nodes.append(_node(nid(lbl), lbl, order=len(d.nodes),
                                         evidence={"line": ln.no, "quote": ln.text}))
            d.edges.append(D.Edge(nid(a), nid(b), v, order=len(d.edges)))
        d.notes = ["箭头示原文所述关系；未标注的关联不作推断。"]
        return d

    # 装置/路线：按方法节分步句串成链
    steps = []
    for ln in [l for s in doc.by_role("method") for l in s.lines]:
        for part in re.split(r"[；。]", ln.text):
            if D.vwidth(part) >= 8:
                steps.append((part.strip(), ln.no))
    steps = steps[:6]
    for i, (txt, no) in enumerate(steps):
        d.nodes.append(_node(f"n{i + 1}", txt[:34],
                             order=i, evidence={"line": no, "quote": txt}))
        if i:
            d.edges.append(D.Edge(f"n{i}", f"n{i + 1}", "", order=i - 1))
    if steps:
        d.notes = ["按原文方法节的步骤顺序排列；①② 为步骤号，非原文编号时已改写为顺序号。"]
    else:
        d.warnings.append("原文里既没有可识别的关系句，也没有可分的步骤，未能成图；"
                          "请在 case.json 里给出 diagram.nodes/edges。")
    return d


def normalise(d: D.Diagram, kind_hint: str = "") -> D.Diagram:
    """把 workorder 的类型映射到四种图型之一。"""
    k = (kind_hint or d.kind or "").lower()
    if "pathway" in k or "mechanism" in k:
        d.kind = "pathway"
    elif "apparatus" in k or "route" in k or "technical" in k:
        d.kind = "apparatus"
    elif "abstract" in k:
        d.kind = "abstract"
    elif k in D.KINDS:
        d.kind = k
    else:
        d.kind = "schematic"
    # 通路图：按列排成上下两栏的分子类别，颜色区分位置层级
    if d.kind in ("pathway", "abstract"):
        depth = {n.id: 0 for n in d.nodes}
        for _ in range(len(d.nodes)):
            for e in d.edges:
                if e.dst in depth and e.src in depth:
                    depth[e.dst] = max(depth[e.dst], depth[e.src] + 1)
        for n in d.nodes:
            n.color = min(depth.get(n.id, 0), len(D.PALETTE) - 1)
    return d
