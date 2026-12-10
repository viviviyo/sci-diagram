#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_case.py — 科研示意图/机制图/装置图/图形摘要：平台评测入口

Runtime contract（逐字）：
  Skill 装到 /skills/weekly-skill，输入 /input/case.json 与 task.md，
  产物放 /app/output，其中 result.json 要带 case_id 与 output_contract 的全部字段；
  可编辑产物须附真实渲染预览。Real editable SVG/PNG/PDF and source-preserving edit required.

一条命令：
  python scripts/run_case.py                    # 自动探测
  python scripts/run_case.py --input <目录> --out <目录>

链路：读原文/结构化描述 → 建图模型（节点带原句行号）→ 分层布局 → SVG + PNG/PDF → 自查
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import diagram as D      # noqa: E402
import model             # noqa: E402
import out_mpl           # noqa: E402

OUTPUT_ROOTS = ("/app/output", "/app/outputs", "/workspace/outputs")
INPUT_ROOTS = ("/input", "/app/input", "/app/work", "/workspace/input",
               "/workspace", "/mnt/data", "/data", "/app", ".")
SKIP_DIRS = {"out", "output", "outputs", ".work", ".git", "__pycache__", ".venv"}


def _writable(p: Path) -> bool:
    if not p.parent.is_dir():
        return False
    try:
        p.mkdir(parents=True, exist_ok=True)
        (p / ".probe").write_text("ok", encoding="utf-8")
        (p / ".probe").unlink(missing_ok=True)
        return True
    except OSError:
        return False


def pick_output(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit)
    for c in OUTPUT_ROOTS:
        if _writable(Path(c)):
            return Path(c)
    return Path("out")


def discover_input(explicit: str | None) -> tuple[Path, str]:
    if explicit:
        return Path(explicit), "显式指定"
    for c in INPUT_ROOTS:
        root = Path(c)
        if not root.is_dir():
            continue
        hit = sorted(root.glob("case.json")) + sorted(root.glob("*/case.json"))
        if hit:
            return hit[0].parent, f"{c} 下找到 {hit[0].name}"
    for c in INPUT_ROOTS:
        if Path(c).is_dir():
            return Path(c), "未找到 case.json"
    return Path("."), "退回当前目录"


def _case(indir: Path) -> dict:
    for name in ("case.json", "input.json", "task.json"):
        p = indir / name
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                return {}
    return {}


def _text(indir: Path, case: dict) -> tuple[str, str, str]:
    """找原文。返回 (文本, 文件名, 读取方式)；没有就空串。"""
    name = case.get("paper") or case.get("source") or case.get("materials")
    cands: list[Path] = []
    if isinstance(name, str):
        cands = [indir / name] if (indir / name).exists() else []
    if not cands:
        for pat in ("*.md", "*.txt", "*.tex"):
            cands += [p for p in sorted(indir.rglob(pat))
                      if not (set(x.lower() for x in p.parts) & SKIP_DIRS)
                      and p.name.lower() not in ("readme.md", "skill.md", "submission.md")]
    if cands:
        return cands[0].read_text(encoding="utf-8", errors="ignore"), cands[0].name, "纯文本"
    pdfs = [p for p in sorted(indir.rglob("*.pdf"))
            if not (set(x.lower() for x in p.parts) & SKIP_DIRS)]
    if pdfs:
        try:
            from pypdf import PdfReader
        except ImportError:
            return "", pdfs[0].name, "缺 pypdf，PDF 未抽取"
        try:
            r = PdfReader(str(pdfs[0]))
            txt = "\n".join((p.extract_text() or "") for p in r.pages)
            return txt, pdfs[0].name, f"pypdf 抽取 {len(r.pages)} 页"
        except Exception as e:
            return "", pdfs[0].name, f"PDF 读取失败：{type(e).__name__}"
    return "", "", "没有正文"


class _Doc:
    """给 model.from_text 用的最小文档视图（与 acad-ppt 的 paper.Doc 对齐的字段）。"""

    def __init__(self, text: str, name: str):
        self.source_file = name or "(inline)"
        self.title = next((l.lstrip("# ").strip() for l in text.splitlines() if l.startswith("#")),
                          Path(self.source_file).stem)
        lines = []
        sec = "正文"
        for i, ln in enumerate(text.splitlines(), start=1):
            if ln.startswith("#"):
                sec = ln.lstrip("# ").strip()
                continue
            if ln.strip():
                lines.append(_L(i, ln.strip(), sec))
        self._lines = lines
        self.n_lines = len(text.splitlines())
        role = "method" if re.search(r"(方法|method|实验|materials? and methods)", sec, re.I) else "other"
        self.sections = [_S("正文", role, lines)]

    def by_role(self, *roles):
        return [s for s in self.sections if s.role in roles]


class _L:
    def __init__(self, no, text, section):
        self.no, self.text, self.section = no, text, section


class _S:
    def __init__(self, heading, role, lines):
        self.heading, self.role, self.lines = heading, role, lines


def _kind_hint(case: dict) -> str:
    return str(case.get("workorder") or case.get("task_kind") or case.get("kind") or "")


def run(indir: Path, outdir: Path) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    case = _case(indir)
    case_id = str(case.get("case_id") or case.get("id") or indir.name or "case")
    contract = case.get("output_contract") or {}
    if isinstance(contract, list):
        contract = {str(k): "" for k in contract}
    uncertainty: list[str] = []

    text, fname, how = _text(indir, case)
    d = model.from_case(case)
    if d is None:
        if not text.strip():
            res = {"case_id": case_id, "status": "failed",
                   "error": "既没有 diagram 结构化描述，也读不到原文",
                   "uncertainty": [f"输入里没有可用材料（{how}）；不编实体与关系，未出图。"]}
            (outdir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2),
                                                encoding="utf-8")
            return res
        d = model.from_text(_Doc(text, fname))
    d = model.normalise(d, _kind_hint(case))

    if not d.nodes:
        res = {"case_id": case_id, "status": "failed", "error": "没能确定任何节点/关系",
               "sources": [{"file": fname, "read": how}],
               "uncertainty": d.warnings + ["请在 case.json 里给 diagram.nodes/edges；不画空图。"]}
        (outdir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2),
                                            encoding="utf-8")
        return res

    lay = D.layout(d, case.get("style") or {})
    svg = D.to_svg(d, lay)
    svg_path = outdir / "diagram.svg"
    svg_path.write_text(svg, encoding="utf-8")
    rast = out_mpl.export(d, lay, outdir, "diagram")

    issues = D.check(d, lay)
    # 实体保真：节点文字若来自原文，必须能在原文里找到（英文大小写与空格归一）
    norm = lambda s: re.sub(r"\s+", "", s).lower()
    body = norm(text)
    for n in d.nodes:
        ev = n.evidence or {}
        if ev.get("quote") and norm(n.label)[:6] not in norm(ev["quote"]):
            issues.append({"code": "LABEL_NOT_IN_SOURCE", "level": "F",
                           "msg": f"节点「{n.label[:16]}」的字面在其引用原句里找不到",
                           "fix": "回原文核对；不得改写实体名（基因/蛋白/物种/化合物）"})
    if not text.strip() and any(n.evidence for n in d.nodes):
        issues.append({"code": "EVIDENCE_WITHOUT_SOURCE", "level": "W",
                       "msg": "节点带行号证据，但本次没读到原文，无法核对",
                       "fix": "确认 case.json 的 paper 路径；或去掉 evidence 以免误导"})

    fatal = [i for i in issues if i["level"] == "F"]
    status = "ok" if not fatal else "partial"
    uncertainty.extend(d.warnings)
    if rast.get("engine") == "none":
        uncertainty.append("缺 matplotlib：只有 SVG，PNG/PDF 未生成（未伪造栅格结果）。")
    if not rast.get("cjk_font", True) and rast.get("engine") == "matplotlib":
        uncertainty.append("系统缺中文字体：PNG/PDF 里中文可能变方框；SVG 文字仍可编辑。")
    uncertainty.append("配色与字号取自内置规范（Okabe-Ito 色盲友好八色）；未按期刊模板调整。")

    res = {
        "case_id": case_id,
        "status": status,
        "diagram": {"kind": d.kind, "title": d.title,
                    "size_in": [round(lay["size"][0], 2), round(lay["size"][1], 2)],
                    "svg": svg_path.name,
                    "files": [svg_path.name] + rast.get("files", []),
                    "editable": {"svg": True, "pdf": "diagram.pdf" in rast.get("files", []),
                                 "png": "diagram.png" in rast.get("files", [])},
                    "nodes": len(d.nodes), "edges": len(d.edges)},
        "nodes": [{"id": n.id, "label": n.label, "kind": n.kind, "group": n.group,
                   "color": n.color, "evidence": n.evidence} for n in d.nodes],
        "edges": [{"from": e.src, "to": e.dst, "label": e.label, "style": e.style}
                  for e in d.edges],
        "layout": {"grid": {"cols": sorted({round(b[0], 2) for b in lay["boxes"].values()}),
                            "rows": sorted({round(b[1], 2) for b in lay["boxes"].values()})},
                   "boxes": {k: [round(v, 3) for v in b] for k, b in lay["boxes"].items()},
                   "groups": [{"id": g["id"], "box": [round(v, 3) for v in g["box"]]}
                              for g in lay["groups"]]},
        "render": rast,
        "notes": d.notes,
        "validation": {"ok": not fatal, "n_issues": len(issues), "n_fatal": len(fatal),
                       "codes": sorted({i["code"] for i in issues}), "issues": issues},
        "sources": [{"file": fname, "read": how}] if fname else [],
        "changes": [{"what": "建图", "how": f"来源={'case.json 结构化' if case.get('diagram') else '原文抽取'}"
                                            f"，节点 {len(d.nodes)}、箭头 {len(d.edges)}"},
                    {"what": "布局", "how": f"分层定列，{len(lay['boxes'])} 个框，"
                                            f"画布 {lay['size'][0]:.2f}×{lay['size'][1]:.2f} in"},
                    {"what": "导出", "how": "SVG（文字为 text）+ " +
                                            ("、".join(rast.get("files") or ["无栅格"]))}],
        "artifacts": [svg_path.name, "diagram_report.md", "result.json"] + rast.get("files", []),
        "uncertainty": uncertainty,
    }

    alias = {"diagram": "diagram", "figure": "diagram", "svg": "diagram", "drawing": "diagram",
             "nodes": "nodes", "entities": "nodes", "edges": "edges", "relations": "edges",
             "layout": "layout", "mapping": "layout", "render": "render", "export": "render",
             "validation": "validation", "checks": "validation", "notes": "notes",
             "caption": "notes", "sources": "sources", "changes": "changes",
             "artifacts": "artifacts", "files": "artifacts",
             "uncertainty": "uncertainty", "limitations": "uncertainty",
             "status": "status", "case_id": "case_id"}
    missing = []
    for k in contract:
        key = str(k)
        src = alias.get(key.lower())
        if src is None and key in res:
            src = key
        if src and res.get(src) is not None:
            res[key] = res[src]
        else:
            res[key] = None
            missing.append(key)
    if missing:
        res["uncertainty"].append("output_contract 字段未能自动填充：" + "、".join(missing))
    res["case_id"], res["status"] = case_id, status

    (outdir / "diagram_report.md").write_text(_report(d, lay, issues, rast), encoding="utf-8")
    (outdir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2),
                                        encoding="utf-8")
    return res


def _report(d, lay, issues, rast) -> str:
    L = [f"# 图稿说明 · {d.title or '(无题)'}", "",
         f"- 图型：`{d.kind}`｜画布 {lay['size'][0]:.2f}×{lay['size'][1]:.2f} 英寸",
         f"- 节点 {len(d.nodes)}、箭头 {len(d.edges)}", "",
         "## 一、图元与原文", "", "| 节点 | 文字 | 分组 | 原文行 | 原句 |",
         "| --- | --- | --- | --- | --- |"]
    for n in d.nodes:
        ev = n.evidence or {}
        L.append(f"| {n.id} | {n.label[:28]} | {n.group or '—'} | {ev.get('line', '—')} | "
                 f"{(ev.get('quote') or '—')[:32]} |")
    L += ["", "## 二、关系", "", "| 从 | 到 | 标注 | 样式 |", "| --- | --- | --- | --- |"]
    for e in d.edges:
        L.append(f"| {e.src} | {e.dst} | {e.label or '—'} | {e.style} |")
    L += ["", "## 三、自查", ""]
    if not issues:
        L.append("未发现问题。")
    for i in issues:
        L.append(f"- **[{i['level']}] {i['code']}** {i['msg']}  \n  修法：{i['fix']}")
    L += ["", "## 四、导出", "",
          f"- SVG：文字为 `<text>`，Illustrator/Inkscape/Figma 可直接改字与挪框。",
          f"- 栅格：{rast.get('engine')}｜{', '.join(rast.get('files') or ['无']) or '无'}",
          f"- {rast.get('note', '')}"]
    if d.notes:
        L += ["", "## 五、图注", ""] + [f"- {x}" for x in d.notes]
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="示意图/机制图/装置图/图形摘要：模型→布局→SVG+PNG/PDF")
    ap.add_argument("--input", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    indir, why = discover_input(a.input)
    outdir = pick_output(a.out)
    print(f"[探测] 输入 {indir}（{why}）→ 输出 {outdir}")
    res = run(indir, outdir)
    print(f"✓ result.json  status={res['status']}  case_id={res['case_id']}")
    if res.get("diagram"):
        print(f"  图型 {res['diagram']['kind']}｜节点 {res['diagram']['nodes']}｜"
              f"箭头 {res['diagram']['edges']}｜校验 "
              f"{'通过' if res['validation']['ok'] else '有问题'}")
    for i in (res.get("validation") or {}).get("issues", [])[:6]:
        print(f"  [{i['level']}] {i['code']} {i['msg'][:60]}")
    for u in res.get("uncertainty", [])[:3]:
        print("  ! " + u[:90])
    return 0 if res["status"] != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
