#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/gen_design.py —— 山谷驿站夜景：按取值表生成设计稿、标注与页面数据。

产出（全部出自下面这一份取值表 LAYERS，不含随机数与时间戳，复跑逐字节相同）：
  02-inputs/设计稿-插画.svg        自绘分层设计稿，<g id> 分出 sky / moon / ridge / pines / cabin / path
  02-inputs/标注.json              每个图层的外接框、填充色、描边宽度
  03-reference/src/design-data.js  页面叠加层与悬停标注读取的设计稿数据

用法：python tools/gen_design.py（任意目录下执行均可，路径按脚本所在位置解析）
"""
import json
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
except Exception:
    pass

TASK_DIR = Path(__file__).resolve().parent.parent
CANVAS_W, CANVAS_H = 1200, 750
EXPECTED_IDS = ["sky", "moon", "ridge", "pines", "cabin", "path"]
EXPECTED_TOTAL = 42
NOTE = (
    "外接框为图层内全部图形几何外接框的并集，单位是 SVG 用户单位（1:1 显示时即像素），不含描边；"
    "填充色取自图层的第一个图形（底形）；描边宽度是该图层带描边图形共用的描边宽度，"
    "图层内没有带描边图形时为 0。"
)


def shape(tag, stroke=None, sw=None, **attrs):
    """一个基本图形：几何属性在前，fill 居中，stroke 与 stroke-width 在后。"""
    if stroke is not None:
        attrs["stroke"] = stroke
        attrs["stroke-width"] = sw
    return {"tag": tag, "attrs": attrs}


def rect(x, y, w, h, fill, stroke=None, sw=None):
    return shape("rect", stroke, sw, x=x, y=y, width=w, height=h, fill=fill)


def circle(cx, cy, r, fill, stroke=None, sw=None):
    return shape("circle", stroke, sw, cx=cx, cy=cy, r=r, fill=fill)


def ellipse(cx, cy, rx, ry, fill, stroke=None, sw=None):
    return shape("ellipse", stroke, sw, cx=cx, cy=cy, rx=rx, ry=ry, fill=fill)


def polygon(points, fill, stroke=None, sw=None):
    return shape("polygon", stroke, sw, points=points, fill=fill)


# ---------------------------------------------------------------------------
# 取值表：六个图层，自下而上依次叠放。每个图层的第一个图形是底形，
# 底形的填充色与该图层带描边图形共用的描边宽度，就是 标注.json 里的取值。
# 贴着画布边缘的图形（远山、林地、路面）不描边，免得在画面四周留下亮线；
# 只有画布内部的图形（云带、月面、树冠、木屋、灯柱）带描边。
# ---------------------------------------------------------------------------
LAYERS = [
    {
        "id": "sky",
        "name": "天空",
        "fill": "#0b1936",
        "stroke_width": 2,
        "shapes": [
            rect(0, 0, 1200, 750, "#0b1936"),                                   # 夜空底
            circle(930, 250, 96, "#152a57"),                                    # 月晕
            circle(150, 96, 3, "#f5edc4"),                                      # 星
            circle(330, 60, 2, "#f5edc4"),
            circle(505, 150, 3, "#f5edc4"),
            circle(690, 70, 2, "#f5edc4"),
            circle(1110, 90, 4, "#f5edc4"),
            ellipse(330, 196, 170, 18, "#172b5a", "#2a4785", 2),                # 云带
        ],
    },
    {
        "id": "moon",
        "name": "月亮",
        "fill": "#f3e8b4",
        "stroke_width": 3,
        "shapes": [
            circle(930, 250, 62, "#f3e8b4", "#fff8dc", 3),                      # 月面
            circle(906, 228, 13, "#e0d193"),                                    # 环形山
            circle(944, 258, 8, "#e0d193"),
            circle(952, 222, 5, "#e0d193"),
        ],
    },
    {
        "id": "ridge",
        "name": "远山",
        "fill": "#21376a",
        "stroke_width": 0,
        "shapes": [
            polygon(
                "0,430 90,372 190,410 310,318 420,396 540,350 640,404 760,336 "
                "860,322 975,262 1085,326 1200,296 1200,750 0,750",
                "#21376a",
            ),                                                                 # 远峰
            polygon(
                "0,500 120,452 260,486 400,430 560,492 700,446 860,500 "
                "1020,452 1140,480 1200,462 1200,750 0,750",
                "#1a2b54",
            ),                                                                 # 中峰
            polygon(
                "0,560 160,520 330,556 520,512 700,548 900,508 1080,546 "
                "1200,520 1200,750 0,750",
                "#131f3f",
            ),                                                                 # 近峰
        ],
    },
    {
        "id": "pines",
        "name": "松林",
        "fill": "#0d2726",
        "stroke_width": 2,
        "shapes": [
            polygon(
                "0,600 140,588 300,598 470,584 640,596 820,582 980,594 "
                "1120,584 1200,590 1200,750 0,750",
                "#0d2726",
            ),                                                                 # 林地
            # 大松树：树干 + 下层 + 上层
            rect(142, 600, 16, 52, "#3a291e"),
            polygon("90,612 150,500 210,612", "#12403a", "#1c5c4f", 2),
            polygon("106,540 150,440 194,540", "#12403a", "#1c5c4f", 2),
            rect(303, 584, 14, 44, "#3a291e"),
            polygon("262,596 310,506 358,596", "#12403a", "#1c5c4f", 2),
            polygon("276,540 310,462 344,540", "#12403a", "#1c5c4f", 2),
            rect(1077, 588, 16, 54, "#3a291e"),
            polygon("1022,604 1085,492 1148,604", "#12403a", "#1c5c4f", 2),
            polygon("1038,536 1085,436 1132,536", "#12403a", "#1c5c4f", 2),
            # 小松树：树干 + 单层
            rect(47, 584, 10, 30, "#3a291e"),
            polygon("22,592 52,520 82,592", "#0f3833", "#1a5247", 2),
            rect(450, 576, 10, 30, "#3a291e"),
            polygon("426,584 455,516 484,584", "#0f3833", "#1a5247", 2),
            rect(960, 574, 10, 30, "#3a291e"),
            polygon("936,582 965,514 994,582", "#0f3833", "#1a5247", 2),
        ],
    },
    {
        "id": "cabin",
        "name": "木屋",
        "fill": "#5d3d28",
        "stroke_width": 3,
        "shapes": [
            rect(640, 520, 220, 110, "#5d3d28", "#1e130c", 3),                  # 墙
            rect(800, 428, 26, 72, "#4b352b", "#1e130c", 3),                    # 烟囱
            polygon("618,524 750,438 882,524", "#6f3a2b", "#1e130c", 3),        # 屋顶
            rect(734, 568, 38, 62, "#2a1a12", "#1e130c", 3),                    # 门
            rect(664, 548, 46, 40, "#f8cb6e", "#1e130c", 3),                    # 左窗
            rect(796, 548, 46, 40, "#f8cb6e", "#1e130c", 3),                    # 右窗
        ],
    },
    {
        "id": "path",
        "name": "小路",
        "fill": "#6c5b46",
        "stroke_width": 2,
        "shapes": [
            polygon(
                "736,630 722,662 696,700 630,750 830,750 778,700 792,662 772,630",
                "#6c5b46",
            ),                                                                 # 路面
            ellipse(748, 668, 14, 6, "#8f7f68"),                                # 踏脚石
            ellipse(742, 712, 20, 8, "#8f7f68"),
            rect(640, 660, 8, 62, "#2a1d16", "#1e130c", 2),                     # 灯柱
            rect(632, 636, 24, 26, "#f8cb6e", "#1e130c", 2),                    # 灯罩
        ],
    },
]


def shape_bbox(s):
    """单个图形的几何外接框 (x0, y0, x1, y1)，不含描边。"""
    a = s["attrs"]
    tag = s["tag"]
    if tag == "rect":
        return (a["x"], a["y"], a["x"] + a["width"], a["y"] + a["height"])
    if tag == "circle":
        return (a["cx"] - a["r"], a["cy"] - a["r"], a["cx"] + a["r"], a["cy"] + a["r"])
    if tag == "ellipse":
        return (a["cx"] - a["rx"], a["cy"] - a["ry"], a["cx"] + a["rx"], a["cy"] + a["ry"])
    if tag == "polygon":
        pts = [tuple(int(v) for v in p.split(",")) for p in a["points"].split()]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))
    raise ValueError("未知图形类型：" + tag)


def layer_bbox(shapes):
    boxes = [shape_bbox(s) for s in shapes]
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[2] for b in boxes)
    y1 = max(b[3] for b in boxes)
    return {"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0}


def validate():
    ids = [layer["id"] for layer in LAYERS]
    assert ids == EXPECTED_IDS, "图层顺序应为 " + " / ".join(EXPECTED_IDS)
    total = sum(len(layer["shapes"]) for layer in LAYERS)
    assert total == EXPECTED_TOTAL, "基本图形总数应为 %d，实际 %d" % (EXPECTED_TOTAL, total)
    for layer in LAYERS:
        base = layer["shapes"][0]
        assert base["attrs"].get("fill") == layer["fill"], layer["id"] + " 底形填充色与取值表不一致"
        widths = {s["attrs"].get("stroke-width") for s in layer["shapes"] if "stroke" in s["attrs"]}
        expected = {layer["stroke_width"]} if layer["stroke_width"] else set()
        assert widths == expected, layer["id"] + " 带描边图形应共用同一个描边宽度"
        for s in layer["shapes"]:
            assert all(isinstance(v, int) for v in s["attrs"].values() if not isinstance(v, str)), \
                layer["id"] + " 的数值取值应为整数"
            if "stroke" in s["attrs"]:
                assert "fill" in s["attrs"] or s["tag"] == "line"


def attrs_text(s):
    return " ".join('%s="%s"' % (k, v) for k, v in s["attrs"].items())


def build_svg():
    out = []
    out.append('<?xml version="1.0" encoding="UTF-8"?>')
    out.append(
        "<!-- 山谷驿站夜景 · 自绘分层设计稿 · 画布 1200×750 · 六个图层 %d 个基本图形 · "
        "由 tools/gen_design.py 按取值表生成，请勿手改 -->" % EXPECTED_TOTAL
    )
    out.append(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d">'
        % (CANVAS_W, CANVAS_H, CANVAS_W, CANVAS_H)
    )
    for layer in LAYERS:
        out.append('  <g id="%s">' % layer["id"])
        for s in layer["shapes"]:
            out.append("    <%s %s/>" % (s["tag"], attrs_text(s)))
        out.append("  </g>")
    out.append("</svg>")
    return "\n".join(out) + "\n"


def build_annotation():
    return {
        "canvas": {"width": CANVAS_W, "height": CANVAS_H},
        "layers": [
            {
                "id": layer["id"],
                "name": layer["name"],
                "bbox": layer_bbox(layer["shapes"]),
                "fill": layer["fill"],
                "stroke_width": layer["stroke_width"],
            }
            for layer in LAYERS
        ],
        "note": NOTE,
    }


def build_design_data():
    return {
        "canvas": {"width": CANVAS_W, "height": CANVAS_H},
        "layers": [
            {
                "id": layer["id"],
                "name": layer["name"],
                "bbox": layer_bbox(layer["shapes"]),
                "fill": layer["fill"],
                "stroke_width": layer["stroke_width"],
                "shapes": layer["shapes"],
            }
            for layer in LAYERS
        ],
    }


def write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def main():
    validate()
    svg_path = TASK_DIR / "02-inputs" / "设计稿-插画.svg"
    ann_path = TASK_DIR / "02-inputs" / "标注.json"
    data_path = TASK_DIR / "03-reference" / "src" / "design-data.js"

    write_text(svg_path, build_svg())
    write_text(ann_path, json.dumps(build_annotation(), ensure_ascii=False, indent=2) + "\n")
    data = build_design_data()
    write_text(
        data_path,
        "/* 山谷驿站夜景 · 设计稿数据 · 由 tools/gen_design.py 按取值表生成，请勿手改 */\n"
        "window.DESIGN_DATA = " + json.dumps(data, ensure_ascii=False, indent=2) + ";\n",
    )

    total = 0
    for layer in LAYERS:
        n = len(layer["shapes"])
        total += n
        bb = layer_bbox(layer["shapes"])
        print(
            "%-6s %s  图形 %2d  填充 %s  描边 %d  外接框 (%d, %d, %d, %d)"
            % (layer["id"], layer["name"], n, layer["fill"], layer["stroke_width"],
               bb["x"], bb["y"], bb["width"], bb["height"])
        )
    print("合计 %d 个基本图形，画布 %d×%d" % (total, CANVAS_W, CANVAS_H))
    for p in (svg_path, ann_path, data_path):
        print("已写出 " + p.relative_to(TASK_DIR).as_posix())


if __name__ == "__main__":
    main()
