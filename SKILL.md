---
name: sci-diagram
description: 从论文或结构化描述生成可编辑的科研示意图、机制/通路图、实验装置与技术路线图、图形摘要——每个框都带原文行号证据、箭头只在原文写着关系时才画，输出 SVG（文字可继续编辑）+ PNG/PDF 三件套。当用户要「画一张机制图」「把这篇论文做成示意图/流程图/图形摘要」「按关系把实体连起来」「做技术路线图」时使用。
version: 1.0.0
license: MIT
---

# 科研示意图 / 机制图 / 装置图 / 图形摘要（sci-diagram）

四类图共用一套「模型 → 布局 → 矢量 + 栅格」的链路，区别只在图型语义：

| workorder | 图型 | 布局语义 |
| --- | --- | --- |
| `editable_relationship_schematic` | `schematic` | 实体成框，关系成箭头，按拓扑深度分列 |
| `biological_mechanism_pathway` | `pathway` | 上下游成列，每列一个层级，颜色标层级 |
| `apparatus_and_technical_route` | `apparatus` | 步骤成链，框角带顺序号 ①②③ |
| `graphical_abstract` | `abstract` | 输入 → 方法 → 产出，横向三段 |

**判断一张图能不能用，不看它好不好看，看三件事**：每个框的文字能否回到原文某一行、
箭头是否只在原文写了关系时才存在、交付的矢量能否继续改字挪框。

## 一、平台运行契约（逐字）

> Create /app/submission/SKILL.md and any required text resources. Use valid name/description YAML frontmatter. … At execution time original input is `/input/case.json` and `task.md`. … Work under `/app/work`; final actual results and editable artifacts belong under `/app/output`, including `result.json` with all original `output_contract` fields and `case_id`. Include honest status, sources, uncertainty and change records. Editable Office/slide/diagram outputs should also have real rendered PDF/PNG previews for inspection. A partial result must identify its limits. Do not fabricate missing software state or scientific data.
>
> Concrete source-bound drawing workorder: … Real editable SVG/PNG/PDF and source-preserving edit required; scientific judgement remains native/LLM Judge, not a literal quote or export pass.

对应行为：读磁盘上的实际材料；产物落 `/app/output`；`result.json` 带 `case_id` 与 `output_contract` 全字段；
SVG 文字是 `<text>`（可改字），PNG 300dpi 预览、PDF 内嵌 TrueType；读不到材料就 `failed`，不画空图。

## 二、调用

```bash
python scripts/run_case.py                      # 自动探测输入/输出
python scripts/run_case.py --input /input --out /app/output
python tests/test_sci_diagram.py                # 18 项回归
```

## 三、输入（两种，优先级明确）

**1）结构化描述（主接口，可复核）**

```json
{
  "case_id": "diag-1",
  "workorder": "biological_mechanism_pathway",
  "output_contract": ["diagram", "nodes", "edges", "layout", "render", "validation"],
  "diagram": {
    "title": "EGFR–PI3K–PTEN 通路",
    "kind": "pathway",
    "nodes": [
      {"id": "egfr", "label": "EGFR", "color": 0},
      {"id": "pi3k", "label": "PI3K", "color": 1, "group": "胞内"},
      {"id": "pten", "label": "PTEN", "color": 1, "group": "胞内"},
      {"id": "arrest", "label": "周期阻滞", "color": 3, "kind": "note"}
    ],
    "edges": [["egfr", "pi3k", "激活"], ["pi3k", "pten", "抑制", "inhibit"],
              ["pten", "arrest", "导致"]],
    "notes": ["箭头示原文所述关系；未标注者不作推断。"]
  }
}
```

**2）只给原文**：从正文抽「A 动词 B」三元组（动词表：促进/抑制/激活/阻断/上调/下调/导致/介导/结合…），
方法节的分步句串成技术路线。抽不到就报「无法确定关系」，并在 `case.json` 里要求补 `diagram`。

实体名（基因/蛋白/物种/化合物）**一字不改**：`case.json` 给什么写什么；从原文抽的，label 直接截原句、
连 `evidence.line` 一起带走，`LABEL_NOT_IN_SOURCE` 会在自查时把「字面在原句里查不到」的节点判为致命错误。

## 四、流水线

| 模块 | 做什么 |
| --- | --- |
| `model.py` | 案子结构化描述优先；否则从原文抽三元组/步骤；按 workorder 定图型 |
| `diagram.py` | 拓扑分层定列、按文字量定框宽、直角折线路由、SVG 输出、图面自查 |
| `out_mpl.py` | 同一份几何出 PNG(300dpi)+PDF(fonttype=42)，坐标 1 单位 = 1 英寸，与 SVG 逐点对齐 |
| `run_case.py` | 编排 + 实体保真核对 + 契约字段 + 报告 |

**为什么 SVG 自己写**：题面要求「真·可编辑」，文字必须留在 `<text>` 里，而不是转曲轮廓。
**为什么 PNG/PDF 走 matplotlib**：中文字体嵌入与 300dpi 输出它做得稳，且只要把坐标轴铺满整张图，
就能和 SVG 用同一套英寸坐标——两条腿不会各画一张。

## 五、输出

| 文件 | 内容 |
| --- | --- |
| `diagram.svg` | 主交付：矢量、文字可编辑、箭头是路径 |
| `diagram.png` | 300dpi 预览（评审直接看版面） |
| `diagram.pdf` | 内嵌 TrueType，投稿/汇报可直接插 |
| `diagram_report.md` | 人读版：图元↔原文对照表、关系表、自查清单、导出参数 |
| `result.json` | 契约全字段 + 节点证据 + 布局坐标 + 渲染信息 + 不确定性 |

## 六、自查清单

| code | 级别 | 触发条件 |
| --- | --- | --- |
| `EMPTY_LABEL` | F | 节点没有文字（空白框等于占位符） |
| `DANGLING_EDGE` | F | 箭头指向不存在的节点 |
| `LABEL_NOT_IN_SOURCE` | F | 节点字面在其引用原句里查不到（改写实体名） |
| `NODE_UNPLACED` | F | 节点没排进版面（拓扑环） |
| `OVERLAP` | W | 两个框重叠 |
| `LABEL_TOO_LONG` | W | 折成 4 行以上，该缩成关键词 |
| `ROUTE_TOO_SHORT` | W | 技术路线只有 1 步 |
| `NO_NOTE` | W | 没有图注/缩写说明 |
| `EVIDENCE_WITHOUT_SOURCE` | W | 有行号证据但本次没读到原文，无法核对 |

## 七、最小调用示例（示意输出，非案例结果）

```bash
python scripts/run_case.py --input tests/fixtures/schematic --out _out/sch
```

```
[探测] 输入 tests/fixtures/schematic（显式指定）→ 输出 _out/sch
✓ result.json  status=ok  case_id=diag-schematic
  图型 schematic｜节点 6｜箭头 6｜校验 通过
```

`result.json` 片段（示意）：

```json
{"case_id": "diag-schematic", "status": "ok",
 "diagram": {"kind": "schematic", "size_in": [12.72, 2.91],
             "files": ["diagram.svg", "diagram.png", "diagram.pdf", "diagram.svg"]},
 "nodes": [{"id": "asr", "label": "语音分段（静音 0.8 s）", "group": "预处理", "color": 1}],
 "edges": [{"from": "asr", "to": "align", "label": "时间重叠", "style": "arrow"}]}
```

## 八、异常与降级

| 情况 | 处置 |
| --- | --- |
| 既无结构化描述又无原文 | `failed`，说明缺材料，不画空图 |
| 原文里抽不到关系 / 步骤 | `failed` + 提示补 `diagram.nodes/edges`，不给「意思意思」的空图 |
| 节点有行号证据但原文没读到 | `EVIDENCE_WITHOUT_SOURCE`，提示核对 `paper` 路径 |
| 缺 matplotlib | 只出 SVG（矢量仍可编辑），`render.engine=none` 并写明 PNG/PDF 未生成 |
| 缺中文字体 | PNG/PDF 中文可能变方框，`uncertainty` 如实写；SVG 文字仍可改 |
| 字体无该字形（如 ↔） | 换成同义安全写法（「对应」），避免豆腐块 |
| 拓扑成环 | 分层迭代有上限，环上的节点仍需报 `NODE_UNPLACED` 而不是死循环 |

## 九、依赖与限制

- Python 3.9+；标准库即可出 SVG。`matplotlib>=3.5` 用于 PNG/PDF；`pypdf>=3.0` 可选（读 PDF）。
- 不做领域判断：通路方向、机制真伪由作者与评审负责，本 Skill 只保证「图上写的都在原文里」。
- 不搬位图：输入是文本时没有图内小图标，框里是文字与层级色；如需图标，请在 SVG 里自行插图。
- 布局是分层直排，环状/交叉密集的图会显得拥挤——这类图建议拆成多面板。
