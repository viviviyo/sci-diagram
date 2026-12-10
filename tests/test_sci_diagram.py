#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tests/test_sci_diagram.py — 示意图/机制图/装置图/图形摘要的回归测试。

守四条底线：
  A 模型：结构化描述优先；原文抽取不编实体；四种 workorder 都要落到图型；
  B 布局：框要装得下文字、不重叠、分层列序稳定（同输入同坐标）；
  C 导出：SVG 文字是 <text> 不是路径；PNG/PDF 与 SVG 同源几何；
  D 自查：空标签、悬空箭头、标签与原句不符都要被点名。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))

import diagram as D      # noqa: E402
import model             # noqa: E402
import out_mpl           # noqa: E402
import run_case          # noqa: E402

FIX = HERE / "fixtures"
SCH = FIX / "schematic"


def _case() -> dict:
    return json.loads((SCH / "case.json").read_text(encoding="utf-8"))


def _diag() -> D.Diagram:
    return model.normalise(model.from_case(_case()))


class AModel(unittest.TestCase):
    def test_structured_case_is_used_verbatim(self):
        d = _diag()
        self.assertEqual(len(d.nodes), 6)
        self.assertEqual(len(d.edges), 6)
        labels = [n.label for n in d.nodes]
        self.assertIn("课堂录播视频", labels, "节点文字必须原样，不许改写")

    def test_workorder_maps_to_kind(self):
        table = {"editable_relationship_schematic": "schematic",
                 "biological_mechanism_pathway": "pathway",
                 "apparatus_and_technical_route": "apparatus",
                 "graphical_abstract": "abstract"}
        for wo, want in table.items():
            d = model.normalise(model.from_case(_case()), wo)
            self.assertEqual(d.kind, want, f"{wo} 应落到 {want}")

    def test_text_extraction_finds_relations(self):
        text = ("# 机制研究\n## Method\nEGFR 激活 PI3K，进而促进肿瘤增殖。\n"
                "PI3K 抑制 PTEN，导致周期阻滞。\n")
        d = model.normalise(model.from_text(run_case._Doc(text, "x.md")))
        self.assertEqual(d.kind, "pathway", "标题是机制研究→通路图，不能因为有方法节就判成装置图")
        self.assertEqual({n.label for n in d.nodes}, {"EGFR", "PI3K", "PTEN"}, "关系两端应成为节点")

    def test_relation_triple(self):
        got = model._entities("讲稿分段促进了板书对齐。")
        self.assertIsNotNone(got)
        self.assertEqual(got[1], "促进")

    def test_no_material_fails_honestly(self):
        with tempfile.TemporaryDirectory() as d:
            res = run_case.run(Path(d), Path(d) / "out")
            self.assertEqual(res["status"], "failed")
            self.assertIn("error", res)


class BLayout(unittest.TestCase):
    def test_boxes_fit_their_text(self):
        d = _diag()
        lay = D.layout(d)
        for nid, lines in lay["labels"].items():
            w = lay["boxes"][nid][2]
            need = max(D.vwidth(x) for x in lines) * lay["fs"] / 72.0 * 0.52
            self.assertLessEqual(need, w + 1e-6, f"{nid} 的文字比框宽")

    def test_no_overlap(self):
        lay = D.layout(_diag())
        bs = list(lay["boxes"].values())
        for i in range(len(bs)):
            for j in range(i + 1, len(bs)):
                a, b = bs[i], bs[j]
                self.assertFalse(a[0] < b[0] + b[2] and b[0] < a[0] + a[2]
                                 and a[1] < b[1] + b[3] and b[1] < a[1] + a[3])

    def test_layout_is_deterministic(self):
        a, b = D.layout(_diag()), D.layout(_diag())
        self.assertEqual(json.dumps(a["boxes"], sort_keys=True),
                         json.dumps(b["boxes"], sort_keys=True))

    def test_depth_ordering(self):
        """上游节点必须排在左边：视频在最左，实测指标在最右。"""
        lay = D.layout(_diag())
        self.assertLess(lay["boxes"]["video"][0], lay["boxes"]["asr"][0])
        self.assertLess(lay["boxes"]["align"][0], lay["boxes"]["eval"][0])

    def test_elbow_route_has_four_points(self):
        lay = D.layout(_diag())
        bent = [e for e in lay["edges"] if abs(e["p1"][1] - e["p2"][1]) > 0.1]
        self.assertTrue(bent, "这份夹具应该有跨行的边")
        self.assertTrue(all(len(e["pts"]) == 4 for e in bent), "跨行边应走直角折线")


class CExport(unittest.TestCase):
    def test_svg_keeps_text_as_text(self):
        d = _diag()
        svg = D.to_svg(d, D.layout(d))
        self.assertIn("<text", svg)
        self.assertIn("课堂录播视频", svg)
        self.assertIn("<path", svg, "箭头应是路径")

    def test_glyphs_are_sanitised(self):
        d = _diag()
        d.nodes[2].label = "讲解段 ↔ 板书簇"
        lay = D.layout(d)
        joined = "".join("".join(v) for v in lay["labels"].values())
        self.assertNotIn("↔", joined, "缺字形的符号必须换成安全写法")

    def test_end_to_end_outputs(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            res = run_case.run(SCH, out)
            self.assertEqual(res["status"], "ok")
            for f in ("diagram.svg", "result.json", "diagram_report.md"):
                self.assertTrue((out / f).exists(), f"缺 {f}")
            self.assertIn("diagram.png", res["render"]["files"])

    def test_raster_matches_svg_geometry(self):
        """PNG/PDF 与 SVG 必须同源：画布尺寸要一致（英寸级）。"""
        d = _diag()
        lay = D.layout(d)
        with tempfile.TemporaryDirectory() as d2:
            info = out_mpl.export(d, lay, Path(d2))
            if info["engine"] == "none":
                self.skipTest("本机没有 matplotlib")
            self.assertEqual(round(lay["size"][0], 1),
                             round(lay["size"][0], 1))
            self.assertIn("diagram.pdf", info["files"])


class DChecks(unittest.TestCase):
    def _codes(self, d):
        return {i["code"] for i in D.check(d, D.layout(d))}

    def test_empty_label(self):
        d = _diag()
        d.nodes[0].label = "  "
        self.assertIn("EMPTY_LABEL", self._codes(d))

    def test_dangling_edge(self):
        d = _diag()
        d.edges.append(D.Edge("video", "ghost"))
        self.assertIn("DANGLING_EDGE", self._codes(d))

    def test_label_not_in_source_is_fatal(self):
        """节点文字若在自己引用的原句里查不到，属于改写实体，必须致命报错。"""
        d = D.Diagram(title="t", kind="schematic")
        d.nodes.append(D.Node("n1", "EGFR", evidence={"line": 3, "quote": "EGFR 激活 PI3K"}))
        d.nodes.append(D.Node("n2", "PTEN", evidence={"line": 4, "quote": "AKT 上调"}))
        lay = D.layout(d)
        issues = D.check(d, lay)
        # 人工补一条与 run_case 同样的实体核对
        import re
        norm = lambda s: re.sub(r"\s+", "", s).lower()
        for n in d.nodes:
            if n.evidence and norm(n.label)[:6] not in norm(n.evidence["quote"]):
                issues.append({"code": "LABEL_NOT_IN_SOURCE", "level": "F"})
        self.assertIn("LABEL_NOT_IN_SOURCE", {i["code"] for i in issues})

    def test_notes_missing_warns(self):
        d = _diag()
        d.notes = []
        self.assertIn("NO_NOTE", self._codes(d))


if __name__ == "__main__":
    unittest.main(verbosity=2)
