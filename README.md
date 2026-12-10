# sci-diagram · 科研示意图 / 机制图 / 装置图 / 图形摘要

把论文或结构化描述变成**敢用**的图：每个框带原文行号，箭头只在原文写了关系时才画，
交付 SVG（可继续改字）+ PNG 300dpi + PDF（内嵌字体）。

> 参赛作品 · 玻尔 Playground 郑大分站赛 第二期

```bash
pip install -r requirements.txt
python scripts/run_case.py --input tests/fixtures/schematic --out _out/sch
python tests/test_sci_diagram.py     # 18 项回归
```

四种图型由 `workorder` 决定：`editable_relationship_schematic` / `biological_mechanism_pathway` /
`apparatus_and_technical_route` / `graphical_abstract`。

## 目录

```
scripts/
├── run_case.py  入口：模型 → 布局 → 三件套 → 自查 → result.json
├── model.py     结构化描述优先；否则从原文抽三元组/步骤
├── diagram.py   分层布局、直角折线、SVG 输出、图面自查
└── out_mpl.py   同一份几何出 PNG/PDF（1 单位 = 1 英寸）
tests/           18 项回归 + schematic 夹具
```

MIT
