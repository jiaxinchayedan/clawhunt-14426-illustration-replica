#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""04-rubric/check.py —— 「山谷驿站夜景」分层插画复刻 自动判定。

用法（任意目录下执行均可，路径按脚本所在位置解析）：
    python 04-rubric/check.py              # 在 task/ 下
    python task/04-rubric/check.py         # 在仓库根目录下
    python 04-rubric/check.py --port 5000  # 指定本地服务端口（默认取系统分配的空闲端口）

脚本先做静态结构检查，再用 file:// 与本地服务各开一次页面（视口 1440×900），
逐条打印结构检查与十条判据的 pass/fail 和实测值。两种打开方式都通过才算一条通过。

退出码：0 全部通过；1 有检查或判据不通过；2 缺少 Playwright 或 Chromium，无法判定。
"""
import argparse
import base64
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path


def _fix_stream(stream):
    try:
        stream.reconfigure(encoding="utf-8", newline="\n")
    except Exception:
        pass


_fix_stream(sys.stdout)
_fix_stream(sys.stderr)
os.environ["PYTHONIOENCODING"] = "utf-8"

HERE = Path(__file__).resolve().parent
TASK = HERE.parent
REF = TASK / "03-reference"
INPUTS = TASK / "02-inputs"
BRIEF = TASK / "01-brief" / "需求原文.md"
RUBRIC = HERE / "rubric.md"
LICENSES = TASK / "05-licenses" / "来源与授权.md"
DESIGN_SVG = INPUTS / "设计稿-插画.svg"
ANNOTATION = INPUTS / "标注.json"
README = REF / "README.md"
CSS = REF / "assets" / "replica.css"

LAYER_IDS = ["sky", "moon", "ridge", "pines", "cabin", "path"]
BASIC_TAGS = ["rect", "circle", "ellipse", "polygon", "polyline", "line"]
GEOM_ATTRS = ("x", "y", "width", "height", "cx", "cy", "r", "rx", "ry", "points", "x1", "y1", "x2", "y2")
VIEWPORT = {"width": 1440, "height": 900}
TOTAL_SHAPES = 42
OVERLAY_DIFF_MIN = 2000
BASE_COLOR_MIN_PIXELS = 200

LICENSE_LINE = (
    "本单样本许可：授权委托方将本仓库的全部内容用于 AI 模型训练与评测，允许改写与再创作；"
    "样本仅供委托方评测与训练，不转售、不再分发。"
)
SELF_LINE = "需求原文是自拟委托，不是真实委托脱敏"
SELF_PHRASE = "自拟委托，不是真实委托脱敏"

REQUIRED_DIRS = ["01-brief", "02-inputs", "03-reference", "04-rubric"]
REQUIRED_FILES = [
    "01-brief/需求原文.md",
    "02-inputs/设计稿-插画.svg",
    "02-inputs/标注.json",
    "03-reference/index.html",
    "03-reference/src/design-data.js",
    "03-reference/assets/replica.css",
    "03-reference/assets/replica.js",
    "03-reference/README.md",
    "04-rubric/rubric.md",
    "04-rubric/check.py",
    "05-licenses/来源与授权.md",
    "tools/gen_design.py",
]

# 判据登记表：id、分组、标题（与 rubric.md 的小标题逐字相同）、主判据、覆盖的需求。
# 主判据为 None 的是补充判据：它覆盖的需求由别的主判据负责。
CRITERIA = [
    ("V1", "视觉", "1440×900 视口内无横向滚动条，插画与图层面板同屏可见、互不压盖", None, ["R1"]),
    ("V2", "视觉", "默认画面：六个图层按 sky→moon→ridge→pines→cabin→path 自下而上叠放且全部可见", "R2", ["R2", "R1"]),
    ("V3", "视觉", "叠加设计稿的呈现：轮廓可见、不遮挡插画、关闭后画面复原", "R4", ["R4"]),
    ("F1", "功能", "取消勾选 pines 后该 <g> 的 display 变为 none，其余五个图层不变", "R3", ["R3"]),
    ("F2", "功能", "六个图层开关与六个 <g id> 一一对应，逐个开关只切换对应图层", None, ["R3"]),
    ("F3", "功能", "「叠加设计稿」开关：叠加层由 src/design-data.js 生成，与复刻层重合，运行时只读 03-reference", None, ["R4", "R6"]),
    ("F4", "功能", "鼠标悬停图层时面板显示它的 id 与标注取值", "R5", ["R5"]),
    ("Q1", "定量", "六个图层的外接框与标注.json 的偏差在 1 像素以内，填充色的计算值与标注取值相等", "R6", ["R6", "R2"]),
    ("Q2", "定量", "画布 1200×750、42 个基本图形，每个图形的造型与配色取值都与设计稿和标注一致", "R1", ["R1", "R2"]),
    ("Q3", "定量", "构建与启动说明齐备，页面零构建、零外链，两种打开方式都能加载", "R7", ["R7"]),
]
CRITERION_IDS = [c[0] for c in CRITERIA]
STRUCTURAL_IDS = ["S1", "S2", "S3", "S4", "S5"]
STRUCTURAL_TITLES = {
    "S1": "四部分目录与合同点名的文件齐全",
    "S2": "需求原文 R1–R7 与 rubric 判据一一对应，取值表、标注、设计稿与 design-data.js 一致",
    "S3": "页面在 file:// 与本地服务下打开：无 error、无外部请求、无 02-inputs 请求、无位图、插画与面板同屏",
    "S4": "来源与授权覆盖 02-inputs/ 与 03-reference/ 下每个文件",
    "S5": "需求原文选题段的场景、题型、难度与页面标题一致",
}
PAGE_CHECK_IDS = ["S3", "S5"] + CRITERION_IDS
MODES = ["file://", "http://"]

# ---------------------------------------------------------------------------
# 页面里执行的脚本
# ---------------------------------------------------------------------------

READY_JS = (
    "!!(window.DESIGN_DATA && document.getElementById('replica')"
    " && document.getElementById('design-overlay')"
    " && document.getElementById('design-overlay').children.length === 6)"
)

JS_SNAPSHOT = r"""
() => {
  const svg = document.getElementById('replica');
  const panel = document.getElementById('panel');
  const overlay = document.getElementById('design-overlay');
  const overlayBox = document.getElementById('toggle-overlay');
  const hint = document.getElementById('ann-hint');
  const values = document.getElementById('ann-values');
  const BASIC = ['rect', 'circle', 'ellipse', 'polygon', 'polyline', 'line'];
  const toHex = (rgb) => {
    const m = /^rgba?\((\d+),\s*(\d+),\s*(\d+)/.exec(rgb || '');
    return m ? '#' + [m[1], m[2], m[3]].map((v) => (+v).toString(16).padStart(2, '0')).join('') : rgb;
  };
  const rectOf = (r) => ({x: r.left, y: r.top, width: r.width, height: r.height});
  const text = (id) => { const el = document.getElementById(id); return el ? el.textContent.trim() : null; };

  const layers = [];
  for (const g of svg.children) {
    if (!g.classList.contains('layer')) continue;
    const shapes = [];
    let nonBasic = 0;
    for (const el of g.children) {
      const tag = el.tagName.toLowerCase();
      if (!BASIC.includes(tag)) { nonBasic++; continue; }
      const cs = getComputedStyle(el);
      const attrs = {};
      for (const name of el.getAttributeNames()) attrs[name] = el.getAttribute(name);
      shapes.push({
        tag: tag,
        attrs: attrs,
        fill: toHex(cs.fill),
        stroke: toHex(cs.stroke),
        strokeNone: cs.stroke === 'none',
        strokeWidth: cs.strokeWidth
      });
    }
    const rec = {id: g.id, display: getComputedStyle(g).display, shapes: shapes, nonBasic: nonBasic, bbox: null, screen: null};
    try {
      const bb = g.getBBox();
      const m = g.getScreenCTM();
      rec.bbox = {x: bb.x, y: bb.y, width: bb.width, height: bb.height};
      if (m) {
        const p1 = new DOMPoint(bb.x, bb.y).matrixTransform(m);
        const p2 = new DOMPoint(bb.x + bb.width, bb.y + bb.height).matrixTransform(m);
        rec.screen = {x: p1.x, y: p1.y, width: p2.x - p1.x, height: p2.y - p1.y};
      }
    } catch (e) { /* 读不到外接框就留空 */ }
    layers.push(rec);
  }

  const groups = [];
  let dataMatch = !!window.DESIGN_DATA;
  const data = window.DESIGN_DATA;
  if (data && overlay.children.length !== data.layers.length) dataMatch = false;
  for (let i = 0; i < overlay.children.length; i++) {
    const g = overlay.children[i];
    let bbox = null;
    let screen = null;
    try {
      const b = g.getBBox();
      const m = g.getScreenCTM();
      bbox = {x: b.x, y: b.y, width: b.width, height: b.height};
      if (m) {
        const p1 = new DOMPoint(b.x, b.y).matrixTransform(m);
        const p2 = new DOMPoint(b.x + b.width, b.y + b.height).matrixTransform(m);
        screen = {x: p1.x, y: p1.y, width: p2.x - p1.x, height: p2.y - p1.y};
      }
    } catch (e) { /* 留空 */ }
    groups.push({
      id: g.id,
      shapeCount: g.children.length,
      bbox: bbox,
      screen: screen,
      baseFill: g.firstElementChild ? g.firstElementChild.getAttribute('fill') : null
    });
    if (!data || !data.layers[i]) { dataMatch = false; continue; }
    const layer = data.layers[i];
    if (g.id !== 'design-' + layer.id || g.children.length !== layer.shapes.length) { dataMatch = false; continue; }
    for (let j = 0; j < layer.shapes.length; j++) {
      const el = g.children[j];
      const shape = layer.shapes[j];
      const keys = Object.keys(shape.attrs);
      if (el.tagName.toLowerCase() !== shape.tag || el.getAttributeNames().length !== keys.length) { dataMatch = false; continue; }
      for (const k of keys) {
        if (el.getAttribute(k) !== String(shape.attrs[k])) dataMatch = false;
      }
    }
  }

  const toggles = Array.from(document.querySelectorAll('.layer-list input[type="checkbox"]'))
    .map((b) => ({id: b.id, dataLayer: b.getAttribute('data-layer'), checked: b.checked}));

  let bitmapElements = document.querySelectorAll('img, image, picture, canvas, video, embed, object, iframe').length;
  let bgImages = 0;
  const externalRefs = [];
  for (const el of document.querySelectorAll('*')) {
    const bg = getComputedStyle(el).backgroundImage;
    if (bg && bg.indexOf('url(') >= 0) bgImages++;
    for (const name of ['src', 'href', 'srcset', 'data', 'poster', 'action']) {
      const v = el.getAttribute(name);
      if (v && /^(https?:)?\/\//i.test(v.trim())) externalRefs.push(name + '=' + v.trim());
    }
  }
  const dataImage = /data:image\//i.test(document.documentElement.outerHTML);

  let strayShapes = 0;
  for (const el of svg.querySelectorAll(BASIC.join(','))) {
    if (!el.closest('g.layer') && !el.closest('#design-overlay')) strayShapes++;
  }

  return {
    title: document.title,
    viewBox: svg.getAttribute('viewBox'),
    layerOrder: layers.map((l) => l.id),
    layers: layers,
    overlay: {display: getComputedStyle(overlay).display, groups: groups, dataMatch: dataMatch},
    toggles: toggles,
    overlayToggle: {id: overlayBox.id, checked: overlayBox.checked},
    annotation: {
      hintHidden: hint.hidden,
      valuesHidden: values.hidden,
      valuesVisible: getComputedStyle(values).display !== 'none',
      id: text('ann-id'), x: text('ann-x'), y: text('ann-y'), w: text('ann-w'), h: text('ann-h'),
      fill: text('ann-fill'), stroke: text('ann-stroke')
    },
    svgRect: rectOf(svg.getBoundingClientRect()),
    panelRect: rectOf(panel.getBoundingClientRect()),
    scroll: {
      width: document.documentElement.scrollWidth,
      height: document.documentElement.scrollHeight,
      innerWidth: window.innerWidth,
      innerHeight: window.innerHeight
    },
    bitmapElements: bitmapElements,
    bgImages: bgImages,
    dataImage: dataImage,
    externalRefs: externalRefs,
    strayShapes: strayShapes
  };
}
"""

# 在指定图层露在外面的区域里找一个取样点：四周 margin 像素处必须是同一个图形，
# 这样取到的点不在抗锯齿边缘上。within 给出时只在那个圆（SVG 用户坐标）里找。
JS_FIND_POINT = r"""
(payload) => {
  const svg = document.getElementById('replica');
  const r = svg.getBoundingClientRect();
  const s = r.width / 1200;
  const toHex = (rgb) => {
    const m = /^rgba?\((\d+),\s*(\d+),\s*(\d+)/.exec(rgb || '');
    return m ? '#' + [m[1], m[2], m[3]].map((v) => (+v).toString(16).padStart(2, '0')).join('') : rgb;
  };
  const at = (x, y) => document.elementFromPoint(r.left + x * s, r.top + y * s);
  const layer = document.getElementById(payload.id);
  if (!layer) return null;
  const bb = layer.getBBox();
  const margin = payload.margin || 4;
  const within = payload.within || null;
  for (let y = bb.y + margin; y <= bb.y + bb.height - margin; y += 3) {
    for (let x = bb.x + margin; x <= bb.x + bb.width - margin; x += 3) {
      if (within && Math.hypot(x - within.cx, y - within.cy) > within.r - margin) continue;
      const el = at(x, y);
      const g = el && el.closest ? el.closest('g.layer') : null;
      if (!g || g.id !== payload.id) continue;
      let same = true;
      for (const d of [[margin, 0], [-margin, 0], [0, margin], [0, -margin]]) {
        if (at(x + d[0], y + d[1]) !== el) { same = false; break; }
      }
      if (!same) continue;
      return {x: r.left + x * s, y: r.top + y * s, ux: x, uy: y, fill: toHex(getComputedStyle(el).fill), layer: g.id};
    }
  }
  return null;
}
"""

# 在辅助页里把截图解码成像素：取样点颜色、指定颜色出现的像素数、两张图之间的差异像素数。
JS_PIXELS = r"""
async (payload) => {
  const load = async (b64) => {
    const img = new Image();
    img.src = 'data:image/png;base64,' + b64;
    await img.decode();
    const c = document.createElement('canvas');
    c.width = img.naturalWidth;
    c.height = img.naturalHeight;
    const g = c.getContext('2d', {willReadFrequently: true});
    g.drawImage(img, 0, 0);
    return g.getImageData(0, 0, c.width, c.height);
  };
  const hex = (d, i) => '#' + [d[i], d[i + 1], d[i + 2]].map((v) => v.toString(16).padStart(2, '0')).join('');
  const sample = (d, pts) => pts.map((p) => hex(d.data, (Math.round(p.y) * d.width + Math.round(p.x)) * 4));
  const diff = (d1, d2) => {
    let n = 0;
    for (let i = 0; i < d1.data.length; i += 4) {
      if (d1.data[i] !== d2.data[i] || d1.data[i + 1] !== d2.data[i + 1] || d1.data[i + 2] !== d2.data[i + 2]) n++;
    }
    return n;
  };
  const pts = payload.points || [];
  const a = await load(payload.a);
  const out = {samplesA: sample(a, pts), counts: {}};
  for (const c of payload.colors || []) {
    const r = parseInt(c.slice(1, 3), 16), g = parseInt(c.slice(3, 5), 16), b = parseInt(c.slice(5, 7), 16);
    let n = 0;
    for (let i = 0; i < a.data.length; i += 4) {
      if (a.data[i] === r && a.data[i + 1] === g && a.data[i + 2] === b) n++;
    }
    out.counts[c] = n;
  }
  if (payload.b) {
    const b = await load(payload.b);
    out.samplesB = sample(b, pts);
    out.diffAB = diff(a, b);
  }
  if (payload.c) {
    const c = await load(payload.c);
    out.diffAC = diff(a, c);
  }
  return out;
}
"""


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------

def num(v):
    """数值转成最短的十进制写法（最多两位小数）。"""
    if isinstance(v, int):
        return str(v)
    text = "%.2f" % float(v)
    text = text.rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def rect_text(r):
    return "(%s,%s,%s×%s)" % (num(r["x"]), num(r["y"]), num(r["width"]), num(r["height"]))


def same_rect(a, b, tol=0.01):
    return all(abs(a[k] - b[k]) <= tol for k in ("x", "y", "width", "height"))


def inside_viewport(r):
    return (
        r["x"] >= -0.01 and r["y"] >= -0.01
        and r["x"] + r["width"] <= VIEWPORT["width"] + 0.01
        and r["y"] + r["height"] <= VIEWPORT["height"] + 0.01
    )


def rects_intersect(a, b):
    return (
        a["x"] < b["x"] + b["width"] and b["x"] < a["x"] + a["width"]
        and a["y"] < b["y"] + b["height"] and b["y"] < a["y"] + a["height"]
    )


def by_id(layers):
    return {layer["id"]: layer for layer in layers}


def read_text(path):
    return path.read_text(encoding="utf-8")


def clip_of(r):
    return {"x": r["x"], "y": r["y"], "width": r["width"], "height": r["height"]}


def to_b64(png):
    return base64.b64encode(png).decode("ascii")


def attempt(fn):
    """跑一步操作：成功返回 (True, 结果)，失败返回 (False, 异常文本)。"""
    try:
        return True, fn()
    except Exception as exc:  # 页面缺陷、环境问题都记成文字，不往上抛
        return False, "%s" % exc


def safe_check(cid, fn):
    """跑一项检查：返回 (实测值, 问题列表)；过程出意外时记成 FAIL，不抛异常。"""
    try:
        return fn()
    except Exception as exc:
        return "判定过程异常", ["%s 判定过程异常：%s" % (cid, exc)]


def is_junk(path):
    """系统杂文件：隐藏文件、__pycache__、编辑器备份等，不算交付文件。"""
    if any(part == "__pycache__" or part.startswith(".") for part in path.parts):
        return True
    name = path.name.lower()
    if name in ("thumbs.db", "desktop.ini") or name.endswith("~"):
        return True
    return path.suffix.lower() in (".bak", ".orig", ".tmp", ".swp", ".pyc", ".pyo")


def classify_requests(urls, port):
    """把请求分成（外部请求，对 02-inputs 的请求）。"""
    external = []
    inputs = []
    ref_root = REF.resolve()
    for url in urls:
        if "02-inputs" in url or "设计稿-插画.svg" in urllib.parse.unquote(url) or "标注.json" in urllib.parse.unquote(url):
            inputs.append(url)
        if url.startswith("file://"):
            local = Path(urllib.request.url2pathname(urllib.parse.urlparse(url).path))
            try:
                local = local.resolve()
            except Exception:
                external.append(url)
                continue
            if ref_root not in local.parents and local != ref_root:
                external.append(url)
        elif url.startswith("http://") or url.startswith("https://"):
            if not url.startswith("http://127.0.0.1:%d/" % port):
                external.append(url)
        elif url.startswith("data:") or url.startswith("about:"):
            continue
        else:
            external.append(url)
    return external, inputs


def same_value(a, b):
    """两个属性值是否相同：能当数字就按数字比，否则按字符串比。"""
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a) == str(b)


def parse_design():
    """读设计稿：<g id> 顺序、每层基本图形数、每层图形的标签与属性。"""
    root = ET.parse(DESIGN_SVG).getroot()
    ns = "{http://www.w3.org/2000/svg}"
    basic = {ns + tag for tag in BASIC_TAGS}
    ids = []
    counts = {}
    shapes = {}
    for g in root.findall(ns + "g"):
        gid = g.get("id")
        ids.append(gid)
        items = []
        for child in g:
            if child.tag in basic:
                items.append({"tag": child.tag[len(ns):], "attrs": dict(child.attrib)})
        counts[gid] = len(items)
        shapes[gid] = items
    return ids, counts, shapes


def parse_design_data():
    """读 src/design-data.js 里的 window.DESIGN_DATA。"""
    text = read_text(REF / "src" / "design-data.js")
    m = re.search(r"window\.DESIGN_DATA\s*=\s*(\{.*\})\s*;\s*$", text, re.S)
    if not m:
        raise ValueError("design-data.js 里找不到 window.DESIGN_DATA")
    return json.loads(m.group(1))


def shape_box(tag, a):
    """单个图形的几何外接框 (x0, y0, x1, y1)，不含描边。"""
    def f(name):
        return float(a[name])

    if tag == "rect":
        return (f("x"), f("y"), f("x") + f("width"), f("y") + f("height"))
    if tag == "circle":
        return (f("cx") - f("r"), f("cy") - f("r"), f("cx") + f("r"), f("cy") + f("r"))
    if tag == "ellipse":
        return (f("cx") - f("rx"), f("cy") - f("ry"), f("cx") + f("rx"), f("cy") + f("ry"))
    if tag in ("polygon", "polyline"):
        pts = [tuple(float(v) for v in p.split(",")) for p in a["points"].split()]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))
    if tag == "line":
        return (min(f("x1"), f("x2")), min(f("y1"), f("y2")), max(f("x1"), f("x2")), max(f("y1"), f("y2")))
    raise ValueError("未知图形类型：" + tag)


def measure_layer(items):
    """按设计稿的图形算出标注取值：外接框、底形填充色、描边宽度。"""
    boxes = [shape_box(s["tag"], s["attrs"]) for s in items]
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[2] for b in boxes)
    y1 = max(b[3] for b in boxes)
    widths = {float(s["attrs"]["stroke-width"]) for s in items if "stroke" in s["attrs"]}
    if not widths:
        stroke = 0.0
    elif len(widths) == 1:
        stroke = widths.pop()
    else:
        stroke = -1.0
    return {"bbox": (x0, y0, x1 - x0, y1 - y0), "fill": items[0]["attrs"].get("fill", "").lower(), "stroke_width": stroke}


# ---------------------------------------------------------------------------
# 静态结构检查
# ---------------------------------------------------------------------------

def check_s1():
    problems = []
    dirs = [d for d in REQUIRED_DIRS if (TASK / d).is_dir()]
    if len(dirs) != len(REQUIRED_DIRS):
        problems.append("缺目录：" + "、".join(d for d in REQUIRED_DIRS if d not in dirs))
    files = [f for f in REQUIRED_FILES if (TASK / f).is_file()]
    if len(files) != len(REQUIRED_FILES):
        problems.append("缺文件：" + "、".join(f for f in REQUIRED_FILES if f not in files))
    ids = []
    try:
        ids, _, _ = parse_design()
    except Exception as exc:
        problems.append("设计稿读不出来：%s" % exc)
    if ids != LAYER_IDS:
        problems.append("设计稿的 <g id> 应依次为 %s，实际 %s" % (" / ".join(LAYER_IDS), " / ".join(ids)))
    measured = "目录 %d/%d；文件 %d/%d；设计稿 <g id> 依次为 %s" % (
        len(dirs), len(REQUIRED_DIRS), len(files), len(REQUIRED_FILES), "、".join(ids) or "（无）"
    )
    return measured, problems


def parse_rubric(text):
    """把 rubric.md 解析成 {判据 id: {group, title, covers, primary, method, goal}}。"""
    lines = text.splitlines()
    groups = {}
    criteria = {}
    current_group = None
    for i, line in enumerate(lines):
        m = re.match(r"^## (.+?)（(\d+) 条）\s*$", line)
        if m:
            current_group = m.group(1)
            groups[current_group] = {"declared": int(m.group(2)), "ids": []}
            continue
        m = re.match(r"^### ([VFQ]\d) (.+?)\s*$", line)
        if not m:
            continue
        cid, title = m.group(1), m.group(2)
        body = []
        j = i + 1
        while j < len(lines) and not lines[j].startswith("#"):
            body.append(lines[j])
            j += 1
        body_text = "\n".join(body)

        def field(name):
            fm = re.search(r"^- %s：(.+)$" % re.escape(name), body_text, re.M)
            return fm.group(1).strip() if fm else None

        cover_line = field("覆盖需求") or ""
        covers = re.findall(r"R\d", cover_line)
        pm = re.search(r"(R\d)（主）", cover_line)
        criteria[cid] = {
            "group": current_group,
            "title": title,
            "covers": covers,
            "primary": pm.group(1) if pm else None,
            "method": field("判定办法"),
            "goal": field("达标条件"),
        }
        if current_group in groups:
            groups[current_group]["ids"].append(cid)
    return groups, criteria


def parse_brief_table(text):
    """需求原文 R2 取值表：{图层 id: (名称, 图形数, 填充色, 描边宽度, (x, y, 宽, 高))}。"""
    rows = {}
    pattern = re.compile(
        r"^\|\s*([a-z]+)\s*\|\s*(\S+)\s*\|\s*(\d+)\s*\|\s*(#[0-9a-fA-F]{6})\s*\|\s*(\d+)\s*\|"
        r"\s*\((-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+)\)\s*\|\s*$"
    )
    for line in text.splitlines():
        m = pattern.match(line)
        if m:
            rows[m.group(1)] = (
                m.group(2), int(m.group(3)), m.group(4).lower(), int(m.group(5)),
                (int(m.group(6)), int(m.group(7)), int(m.group(8)), int(m.group(9))),
            )
    return rows


def check_s2(ann, design):
    _, design_counts, design_shapes = design
    problems = []
    try:
        brief = read_text(BRIEF)
    except Exception as exc:
        return "需求原文读不出来", ["需求原文读不出来：%s" % exc]
    try:
        rubric = read_text(RUBRIC)
    except Exception as exc:
        return "rubric.md 读不出来", ["rubric.md 读不出来：%s" % exc]

    rs = re.findall(r"^### (R\d)\s+\S", brief, re.M)
    if rs != ["R%d" % i for i in range(1, 8)]:
        problems.append("需求原文的 R 编号应为 R1–R7 各一条，实际 %s" % "、".join(rs))
    opening = [line for line in brief.splitlines() if line.strip()][:5]
    if not any(SELF_PHRASE in line for line in opening):
        problems.append("需求原文开头没有写明「%s」" % SELF_PHRASE)

    groups, criteria = parse_rubric(rubric)
    expected_groups = {"视觉": 3, "功能": 4, "定量": 3}
    for name, count in expected_groups.items():
        g = groups.get(name)
        if not g:
            problems.append("rubric 缺「%s」分组" % name)
        elif g["declared"] != count or len(g["ids"]) != count:
            problems.append("rubric「%s」组应为 %d 条，实际声明 %d 条、列出 %d 条" % (name, count, g["declared"], len(g["ids"])))
    for name in groups:
        if name not in expected_groups:
            problems.append("rubric 多出分组「%s」" % name)

    registry = {c[0]: c for c in CRITERIA}
    if set(criteria) != set(registry):
        problems.append("rubric 的判据编号 %s 与判定脚本登记的 %s 不一致" % ("、".join(sorted(criteria)), "、".join(registry)))
    for cid, (cid2, group, title, primary, covers) in registry.items():
        c = criteria.get(cid)
        if not c:
            continue
        if c["title"] != title:
            problems.append("%s 标题与判定脚本登记不一致：%s" % (cid, c["title"]))
        if c["group"] != group:
            problems.append("%s 分组应为 %s，实际 %s" % (cid, group, c["group"]))
        if c["covers"] != covers:
            problems.append("%s 覆盖需求应为 %s，实际 %s" % (cid, "、".join(covers), "、".join(c["covers"])))
        if c["primary"] != primary:
            problems.append("%s 主判据应为 %s，实际 %s" % (cid, primary, c["primary"]))
        if not c["method"] or not c["goal"]:
            problems.append("%s 缺判定办法或达标条件" % cid)

    primaries = [c["primary"] for c in criteria.values() if c["primary"]]
    all_r = ["R%d" % i for i in range(1, 8)]
    if sorted(primaries) != all_r:
        problems.append("R1–R7 应各有且只有一条主判据，实际主判据为 %s" % "、".join(sorted(primaries)))
    covered = sorted({r for c in criteria.values() for r in c["covers"]})
    if covered != all_r:
        problems.append("判据覆盖的需求应为 R1–R7，实际 %s" % "、".join(covered))

    table = parse_brief_table(brief)
    ann_by_id = by_id(ann["layers"]) if ann else {}
    ok_rows = 0
    for lid in LAYER_IDS:
        row = table.get(lid)
        a = ann_by_id.get(lid)
        if not row or not a:
            problems.append("需求原文取值表缺 %s 行，或标注缺 %s" % (lid, lid))
            continue
        name, count, fill, stroke, bbox = row
        want = (a["name"], design_counts.get(lid), a["fill"].lower(), a["stroke_width"],
                (a["bbox"]["x"], a["bbox"]["y"], a["bbox"]["width"], a["bbox"]["height"]))
        if (name, count, fill, stroke, bbox) != want:
            problems.append("需求原文取值表 %s 行与标注不一致：%s" % (lid, row))
        else:
            ok_rows += 1

    # 标注.json 的取值应等于按设计稿算出的取值
    ann_ok = 0
    if ann and design_shapes:
        for a in ann.get("layers", []):
            items = design_shapes.get(a["id"])
            if not items:
                problems.append("设计稿里没有图层 %s" % a["id"])
                continue
            want = measure_layer(items)
            got_box = (a["bbox"]["x"], a["bbox"]["y"], a["bbox"]["width"], a["bbox"]["height"])
            want_box = want["bbox"]
            box_same = len(got_box) == len(want_box) and all(same_value(x, y) for x, y in zip(got_box, want_box))
            if not (box_same and same_value(a["fill"].lower(), want["fill"]) and same_value(a["stroke_width"], want["stroke_width"])):
                problems.append("标注.json 的 %s 取值（外接框 %s、填充色 %s、描边宽度 %s）与设计稿算出的（外接框 %s、填充色 %s、描边宽度 %s）不一致" % (
                    a["id"],
                    "(%s)" % ", ".join(num(v) for v in got_box), a["fill"].lower(), a["stroke_width"],
                    "(%s)" % ", ".join(num(v) for v in want_box), want["fill"], num(want["stroke_width"]),
                ))
            else:
                ann_ok += 1

    # design-data.js 的图形应与设计稿逐个相同
    data_ok = 0
    try:
        dd_layers = parse_design_data().get("layers", [])
        if [layer.get("id") for layer in dd_layers] != LAYER_IDS:
            problems.append("design-data.js 的图层不是依次 %s" % " / ".join(LAYER_IDS))
        else:
            for layer in dd_layers:
                items = design_shapes.get(layer["id"], [])
                ds = layer.get("shapes", [])
                if len(ds) != len(items):
                    problems.append("design-data.js 的 %s 图形数 %d 与设计稿 %d 不一致" % (layer["id"], len(ds), len(items)))
                    continue
                bad = False
                for d, s in zip(ds, items):
                    attrs = d.get("attrs", {})
                    if d.get("tag") != s["tag"] or set(attrs) != set(s["attrs"]):
                        bad = True
                        break
                    if any(not same_value(attrs[k], s["attrs"][k]) for k in s["attrs"]):
                        bad = True
                        break
                if bad:
                    problems.append("design-data.js 的 %s 图形取值与设计稿不一致" % layer["id"])
                else:
                    data_ok += 1
    except Exception as exc:
        problems.append("design-data.js 读不出来：%s" % exc)

    mapping = "、".join(
        "%s→%s" % (r, next((cid for cid, c in criteria.items() if c["primary"] == r), "？"))
        for r in all_r
    )
    measured = "需求 R1–R7 共 %d 条；判据 视觉 %d / 功能 %d / 定量 %d；主判据 %s；取值表 %d/6 层、标注 %d/6 层、design-data.js %d/6 层与设计稿一致" % (
        len(rs),
        len(groups.get("视觉", {}).get("ids", [])),
        len(groups.get("功能", {}).get("ids", [])),
        len(groups.get("定量", {}).get("ids", [])),
        mapping,
        ok_rows,
        ann_ok,
        data_ok,
    )
    return measured, problems


def check_s4():
    problems = []
    try:
        text = read_text(LICENSES)
    except Exception as exc:
        return "来源与授权.md 读不出来", ["来源与授权.md 读不出来：%s" % exc]
    files = []
    for folder in (INPUTS, REF):
        if folder.is_dir():
            for path in sorted(folder.rglob("*")):
                if path.is_file() and not is_junk(path.relative_to(TASK)):
                    files.append(path.relative_to(TASK).as_posix())
    missing = [f for f in files if f not in text]
    if missing:
        problems.append("来源与授权.md 里没有条目：" + "、".join(missing))
    if LICENSE_LINE not in text:
        problems.append("来源与授权.md 缺逐字的授权段")
    if SELF_LINE not in text:
        problems.append("来源与授权.md 缺「%s」一句" % SELF_LINE)
    if "自绘" not in text or "不涉及真实品牌标识与摄影素材" not in text:
        problems.append("来源与授权.md 没有写明设计稿与标注为自绘、不涉及真实品牌标识与摄影素材")
    measured = "%d/%d 个文件有条目；授权段与自拟声明逐字存在" % (len(files) - len(missing), len(files))
    return measured, problems


# ---------------------------------------------------------------------------
# 页面检查（每种打开方式各跑一遍）
# ---------------------------------------------------------------------------

def check_s3(s0, log, port):
    problems = []
    external, inputs = classify_requests(log["requests"], port)
    errors = log["console"] + log["pageerror"]
    if errors:
        problems.append("控制台 error %d 条：%s" % (len(errors), errors[0][:160]))
    if log["failed"]:
        problems.append("失败请求 %d 个：%s" % (len(log["failed"]), log["failed"][0]))
    if log["bad"]:
        problems.append("HTTP 4xx/5xx 响应 %d 个：%s" % (len(log["bad"]), log["bad"][0]))
    if external:
        problems.append("外部请求 %d 个：%s" % (len(external), external[0]))
    if inputs:
        problems.append("对 02-inputs 的请求 %d 个：%s" % (len(inputs), inputs[0]))
    if s0["bitmapElements"] or s0["bgImages"] or s0["dataImage"]:
        problems.append("页面里有位图：img/image/canvas 等元素 %d 个，背景图 %d 处，data:image 引用 %s" % (
            s0["bitmapElements"], s0["bgImages"], "有" if s0["dataImage"] else "无"))
    if s0["layerOrder"] != LAYER_IDS:
        problems.append("插画里的图层应为 %s，实际 %s" % (" / ".join(LAYER_IDS), " / ".join(s0["layerOrder"])))
    if not inside_viewport(s0["svgRect"]):
        problems.append("插画外接矩形 %s 没有完整落在视口内" % rect_text(s0["svgRect"]))
    if not inside_viewport(s0["panelRect"]):
        problems.append("图层面板外接矩形 %s 没有完整落在视口内" % rect_text(s0["panelRect"]))
    measured = "控制台 error %d；外部请求 %d；02-inputs 请求 %d；位图元素 %d；插画 %s 与面板 %s 同屏可见" % (
        len(errors), len(external), len(inputs), s0["bitmapElements"],
        rect_text(s0["svgRect"]), rect_text(s0["panelRect"]),
    )
    return measured, problems


def check_v1(s0):
    problems = []
    sc = s0["scroll"]
    svg = s0["svgRect"]
    panel = s0["panelRect"]
    if sc["width"] > VIEWPORT["width"] or sc["width"] > sc["innerWidth"]:
        problems.append("文档 scrollWidth=%s，超过视口宽度 %d" % (num(sc["width"]), VIEWPORT["width"]))
    if not inside_viewport(svg):
        problems.append("插画外接矩形 %s 没有完整落在视口内" % rect_text(svg))
    if not inside_viewport(panel):
        problems.append("图层面板外接矩形 %s 没有完整落在视口内" % rect_text(panel))
    if rects_intersect(svg, panel):
        problems.append("插画与图层面板的外接矩形相交")
    gap = panel["x"] - (svg["x"] + svg["width"])
    measured = "scrollWidth=%s；插画 %s；图层面板 %s；两者水平间距 %s px" % (
        num(sc["width"]), rect_text(svg), rect_text(panel), num(gap)
    )
    return measured, problems


def check_v2(page, helper, s0, ann, art):
    problems = []
    if s0["layerOrder"] != LAYER_IDS:
        problems.append("六个 <g> 的 DOM 顺序应为 %s，实际 %s" % ("→".join(LAYER_IDS), "→".join(s0["layerOrder"])))
    hidden = [layer["id"] for layer in s0["layers"] if layer["display"] == "none"]
    if hidden:
        problems.append("默认状态下图层 %s 不可见" % "、".join(hidden))

    points = []
    for lid in LAYER_IDS:
        p = page.evaluate(JS_FIND_POINT, {"id": lid, "margin": 4})
        if not p:
            problems.append("图层 %s 没有露在外面的取样点" % lid)
            continue
        points.append(p)

    moon = by_id(ann["layers"])["moon"]["bbox"]
    overlap = page.evaluate(JS_FIND_POINT, {
        "id": "ridge", "margin": 4,
        "within": {"cx": moon["x"] + moon["width"] / 2, "cy": moon["y"] + moon["height"] / 2, "r": moon["width"] / 2},
    })
    if not overlap:
        problems.append("月亮与远山没有重叠处可取样")

    svg = s0["svgRect"]
    shot_a = page.screenshot(clip=clip_of(svg))
    local = [{"x": p["x"] - svg["x"], "y": p["y"] - svg["y"]} for p in points]
    colors = [layer["fill"].lower() for layer in ann["layers"]]
    out = helper.evaluate(JS_PIXELS, {"a": to_b64(shot_a), "points": local, "colors": colors})

    same = 0
    for p, got in zip(points, out["samplesA"]):
        if got == p["fill"]:
            same += 1
        else:
            problems.append("图层 %s 取样点像素 %s 与最上层图形填充色 %s 不一致" % (p["layer"], got, p["fill"]))
    if overlap:
        got = helper.evaluate(JS_PIXELS, {
            "a": to_b64(shot_a),
            "points": [{"x": overlap["x"] - svg["x"], "y": overlap["y"] - svg["y"]}],
        })["samplesA"][0]
        moon_fill = by_id(ann["layers"])["moon"]["fill"].lower()
        if got != overlap["fill"] or got == moon_fill:
            problems.append("月亮与远山重叠处像素为 %s，应为远山填充色 %s" % (got, overlap["fill"]))
    least = None
    for layer in ann["layers"]:
        color = layer["fill"].lower()
        n = out["counts"].get(color, 0)
        least = n if least is None else min(least, n)
        if n < BASE_COLOR_MIN_PIXELS:
            problems.append("图层 %s 的底形填充色 %s 在截图里只出现 %d 个像素" % (layer["id"], color, n))
    if least is None:
        least = 0

    art["shot_a"] = shot_a
    art["points"] = points
    art["local"] = local
    measured = "DOM 顺序 %s，六个图层均可见；%d/%d 个取样点像素等于最上层图形填充色；月亮与远山重叠处像素为 %s（远山）；六种底形填充色都出现，最少 %d 个像素" % (
        "→".join(s0["layerOrder"]), same, len(points),
        (overlap["fill"] if overlap else "（无取样点）"), least,
    )
    return measured, problems


def check_v3(helper, s0, s_ov, s_ov_off, shot_b, shot_c, art):
    problems = []
    if "shot_a" not in art or "points" not in art:
        raise RuntimeError("没有默认状态的截图或取样点（见 V2）")
    out = helper.evaluate(JS_PIXELS, {
        "a": to_b64(art["shot_a"]), "b": to_b64(shot_b), "c": to_b64(shot_c),
        "points": art["local"],
    })
    diff_ab = out["diffAB"]
    diff_ac = out["diffAC"]
    if diff_ab < OVERLAY_DIFF_MIN:
        problems.append("勾选后插画区域只有 %d 个像素变化，少于 %d 个，叠加层不可见" % (diff_ab, OVERLAY_DIFF_MIN))
    keep = 0
    for p, got in zip(art["points"], out["samplesB"]):
        if got == p["fill"]:
            keep += 1
        else:
            problems.append("叠加后图层 %s 取样点像素变成 %s，原填充色是 %s" % (p["layer"], got, p["fill"]))
    if not same_rect(s0["svgRect"], s_ov["svgRect"]) or not same_rect(s0["svgRect"], s_ov_off["svgRect"]):
        problems.append("叠加或取消叠加后插画外接矩形发生变化")
    if diff_ac != 0:
        problems.append("取消勾选后与默认状态还有 %d 个像素不同" % diff_ac)
    measured = "勾选后与默认状态相差 %d 个像素；叠加后 %d/%d 个取样点仍是原填充色；插画外接矩形 %s 不变；取消勾选后与默认状态相差 %d 个像素" % (
        diff_ab, keep, len(art["points"]), rect_text(s_ov["svgRect"]), diff_ac,
    )
    return measured, problems


def check_f1(s0, s_off, s_on):
    problems = []
    base = by_id(s0["layers"])
    off = by_id(s_off["layers"])
    on = by_id(s_on["layers"])
    if off["pines"]["display"] != "none":
        problems.append("取消勾选后 pines 的 display 为 %s，应为 none" % off["pines"]["display"])
    changed = []
    for lid in LAYER_IDS:
        if lid == "pines":
            continue
        if off[lid]["display"] != base[lid]["display"] or off[lid]["bbox"] != base[lid]["bbox"] or off[lid]["screen"] != base[lid]["screen"]:
            changed.append(lid)
    if changed:
        problems.append("取消勾选 pines 后图层 %s 发生了变化" % "、".join(changed))
    if on["pines"]["display"] != base["pines"]["display"] or on["pines"]["bbox"] != base["pines"]["bbox"]:
        problems.append("重新勾选后 pines 没有恢复（display=%s）" % on["pines"]["display"])
    others = sorted({off[lid]["display"] for lid in LAYER_IDS if lid != "pines"})
    measured = "取消勾选后 pines display=%s；其余五层 display=%s、外接框不变；重新勾选后 pines display=%s" % (
        off["pines"]["display"], "/".join(others), on["pines"]["display"],
    )
    return measured, problems


def check_f2(s0, toggled):
    problems = []
    boxes = s0["toggles"]
    if [b["id"] for b in boxes] != ["toggle-" + lid for lid in LAYER_IDS]:
        problems.append("六个开关的 id 应依次为 toggle-sky … toggle-path，实际 %s" % "、".join(b["id"] for b in boxes))
    if [b["dataLayer"] for b in boxes] != LAYER_IDS:
        problems.append("六个开关的 data-layer 应依次为 %s，实际 %s" % ("、".join(LAYER_IDS), "、".join(str(b["dataLayer"]) for b in boxes)))
    if not all(b["checked"] for b in boxes):
        problems.append("默认状态下有开关未勾选")
    base = by_id(s0["layers"])
    good = 0
    for lid in LAYER_IDS:
        if lid not in toggled:
            problems.append("开关 toggle-%s 没有操作记录" % lid)
            continue
        off, on = toggled[lid]
        off_by = by_id(off["layers"])
        on_by = by_id(on["layers"])
        ok = True
        if off_by[lid]["display"] != "none":
            problems.append("取消勾选 toggle-%s 后 %s 的 display 为 %s，应为 none" % (lid, lid, off_by[lid]["display"]))
            ok = False
        for other in LAYER_IDS:
            if other == lid:
                continue
            if off_by[other]["display"] != base[other]["display"] or off_by[other]["bbox"] != base[other]["bbox"]:
                problems.append("取消勾选 toggle-%s 后图层 %s 发生了变化" % (lid, other))
                ok = False
        if on_by[lid]["display"] != base[lid]["display"] or on_by[lid]["bbox"] != base[lid]["bbox"]:
            problems.append("重新勾选 toggle-%s 后 %s 没有恢复" % (lid, lid))
            ok = False
        if ok:
            good += 1
    measured = "%d/6 个开关各自只切换对应图层（toggle-sky→sky … toggle-path→path），默认全部勾选" % good
    return measured, problems


def check_f3(s0, s_ov, s_ov_off, log, port, ann, design_counts):
    problems = []
    if s0["overlayToggle"]["id"] != "toggle-overlay":
        problems.append("找不到 id 为 toggle-overlay 的开关")
    if s0["overlayToggle"]["checked"] or s0["overlay"]["display"] != "none":
        problems.append("默认状态下叠加层应隐藏且开关未勾选（checked=%s，display=%s）" % (
            s0["overlayToggle"]["checked"], s0["overlay"]["display"]))
    if s_ov["overlay"]["display"] == "none":
        problems.append("勾选后叠加层仍不可见")
    groups = s_ov["overlay"]["groups"]
    if [g["id"] for g in groups] != ["design-" + lid for lid in LAYER_IDS]:
        problems.append("叠加层的子图层应为 design-sky … design-path，实际 %s" % "、".join(g["id"] for g in groups))
    total = sum(g["shapeCount"] for g in groups)
    if total != TOTAL_SHAPES:
        problems.append("叠加层共 %d 个图形，应为 %d 个" % (total, TOTAL_SHAPES))
    worst = 0.0
    fill_ok = 0
    svg = s_ov["svgRect"]
    scale = svg["width"] / 1200.0
    for g, a in zip(groups, ann["layers"]):
        if g["shapeCount"] != design_counts.get(a["id"]):
            problems.append("叠加层 %s 的图形数 %d 与设计稿 %d 不一致" % (g["id"], g["shapeCount"], design_counts.get(a["id"], 0)))
        if not g["bbox"] or not g["screen"]:
            problems.append("叠加层 %s 读不到外接框" % g["id"])
        else:
            for k in ("x", "y", "width", "height"):
                worst = max(worst, abs(g["bbox"][k] - a["bbox"][k]))
                expected = svg[k] + a["bbox"][k] * scale if k in ("x", "y") else a["bbox"][k] * scale
                worst = max(worst, abs(g["screen"][k] - expected))
        if (g["baseFill"] or "").lower() == a["fill"].lower():
            fill_ok += 1
        else:
            problems.append("叠加层 %s 底形 fill 属性为 %s，与标注填充色 %s 不相等" % (g["id"], g["baseFill"], a["fill"]))
    if worst > 1:
        problems.append("叠加层外接框与标注的最大偏差为 %s 像素，超过 1 像素" % num(worst))
    if not s_ov["overlay"]["dataMatch"]:
        problems.append("叠加层图形与 src/design-data.js 的数据不一致")
    if s_ov_off["overlay"]["display"] != "none":
        problems.append("取消勾选后叠加层 display 为 %s，应为 none" % s_ov_off["overlay"]["display"])
    _, inputs = classify_requests(log["requests"], port)
    if inputs:
        problems.append("运行中对 02-inputs 的请求 %d 个：%s" % (len(inputs), inputs[0]))
    measured = "默认隐藏；勾选后 display=%s，%d 个子图层共 %d 个图形，外接框（getBBox 与屏幕坐标）与标注最大偏差 %s px，底形 fill %d/6 与标注相等；取消勾选后 display=%s；对 02-inputs 的请求 %d 个" % (
        s_ov["overlay"]["display"], len(groups), total, num(worst), fill_ok, s_ov_off["overlay"]["display"], len(inputs),
    )
    return measured, problems


def check_f4(page, ann):
    problems = []
    ann_by = by_id(ann["layers"])
    good = 0
    sample_text = ""
    for lid in LAYER_IDS:
        p = page.evaluate(JS_FIND_POINT, {"id": lid, "margin": 4})
        if not p:
            problems.append("图层 %s 没有可悬停的点" % lid)
            continue
        page.mouse.move(p["x"], p["y"])
        # 等悬停处理完（最多 2 秒）；没等到就按读到的内容判
        try:
            page.wait_for_function(
                "() => document.getElementById('ann-hint').hidden || document.getElementById('ann-values').hidden",
                timeout=2000,
            )
        except Exception:
            pass
        a = page.evaluate(JS_SNAPSHOT)["annotation"]
        want = ann_by[lid]
        if a["valuesHidden"] or not a["hintHidden"] or not a["valuesVisible"]:
            problems.append("悬停 %s 时标注区没有显示取值" % lid)
            continue
        nums = {}
        for key in ("x", "y", "w", "h"):
            m = re.search(r"-?\d+", a[key] or "")
            nums[key] = int(m.group(0)) if m else None
        bbox = want["bbox"]
        if a["id"] != lid:
            problems.append("悬停 %s 时标注区显示的 id 是 %s" % (lid, a["id"]))
        elif (nums["x"], nums["y"], nums["w"], nums["h"]) != (bbox["x"], bbox["y"], bbox["width"], bbox["height"]):
            problems.append("悬停 %s 时标注区显示的外接框是 x %s、y %s、宽 %s、高 %s，标注是 (%d, %d, %d, %d)" % (
                lid, nums["x"], nums["y"], nums["w"], nums["h"], bbox["x"], bbox["y"], bbox["width"], bbox["height"]))
        elif (a["fill"] or "").lower() != want["fill"].lower():
            problems.append("悬停 %s 时标注区显示的填充色是 %s，标注是 %s" % (lid, a["fill"], want["fill"]))
        elif (a["stroke"] or "") != str(want["stroke_width"]):
            problems.append("悬停 %s 时标注区显示的描边宽度是 %s，标注是 %d" % (lid, a["stroke"], want["stroke_width"]))
        else:
            good += 1
            if lid == "cabin":
                sample_text = "%s：x %s、y %s、宽 %s、高 %s、%s、描边 %s" % (
                    a["id"], nums["x"], nums["y"], nums["w"], nums["h"], a["fill"], a["stroke"])
    page.mouse.move(2, 2)
    a = page.evaluate(JS_SNAPSHOT)["annotation"]
    leftover = [key for key in ("id", "x", "y", "w", "h", "fill", "stroke") if (a[key] or "").strip()]
    if not a["valuesHidden"] or a["hintHidden"] or a["valuesVisible"]:
        problems.append("鼠标移出插画后标注区没有回到提示文字")
    elif leftover:
        problems.append("鼠标移出插画后标注区还留着取值：%s" % "、".join("%s=%s" % (key, a[key]) for key in leftover))
    measured = "%d/6 个图层悬停后显示的 id、外接框、填充色、描边宽度都与标注一致（%s）；鼠标移出后回到提示文字，取值文本已清空" % (good, sample_text or "无")
    return measured, problems


def check_q1(s0, ann):
    problems = []
    svg = s0["svgRect"]
    if abs(svg["width"] - 1200) > 0.01 or abs(svg["height"] - 750) > 0.01:
        problems.append("插画显示为 %s×%s 像素，不是 1200×750" % (num(svg["width"]), num(svg["height"])))
    scale = svg["width"] / 1200.0
    d_bbox = 0.0
    d_screen = 0.0
    fill_ok = 0
    fills = []
    ann_by = by_id(ann["layers"])
    for layer in s0["layers"]:
        a = ann_by.get(layer["id"])
        if not a:
            problems.append("标注.json 里没有图层 %s" % layer["id"])
            continue
        if not layer["bbox"] or not layer["screen"]:
            problems.append("图层 %s 读不到外接框" % layer["id"])
            continue
        for k in ("x", "y", "width", "height"):
            d_bbox = max(d_bbox, abs(layer["bbox"][k] - a["bbox"][k]))
            expected = svg[k] + a["bbox"][k] * scale if k in ("x", "y") else a["bbox"][k] * scale
            d_screen = max(d_screen, abs(layer["screen"][k] - expected))
        got = layer["shapes"][0]["fill"] if layer["shapes"] else None
        if got == a["fill"].lower():
            fill_ok += 1
        else:
            problems.append("图层 %s 底形填充色的计算值 %s 与标注 %s 不相等" % (layer["id"], got, a["fill"]))
        fills.append("%s %s" % (layer["id"], got))
    missing = [lid for lid in LAYER_IDS if lid not in {layer["id"] for layer in s0["layers"]}]
    if missing:
        problems.append("插画里没有图层 %s" % "、".join(missing))
    if d_bbox > 1 or d_screen > 1:
        problems.append("外接框与标注的最大偏差：getBBox %s px、屏幕坐标 %s px，超过 1 像素" % (num(d_bbox), num(d_screen)))
    measured = "插画显示 %s×%s 像素；getBBox 最大偏差 %s px、屏幕坐标最大偏差 %s px（6 层）；填充色 %d/6 相等（%s）" % (
        num(svg["width"]), num(svg["height"]), num(d_bbox), num(d_screen), fill_ok, "、".join(fills),
    )
    return measured, problems


def check_q2(s0, ann, design_counts, design_shapes):
    problems = []
    if s0["viewBox"] != "0 0 1200 750":
        problems.append("viewBox 为 %s，应为 0 0 1200 750" % s0["viewBox"])
    counts = {layer["id"]: len(layer["shapes"]) for layer in s0["layers"]}
    total = sum(counts.values())
    if counts != {lid: design_counts.get(lid) for lid in LAYER_IDS}:
        problems.append("各图层图形数 %s 与设计稿 %s 不一致" % (counts, {lid: design_counts.get(lid) for lid in LAYER_IDS}))
    if total != TOTAL_SHAPES:
        problems.append("基本图形合计 %d 个，应为 %d 个" % (total, TOTAL_SHAPES))

    # 逐个图形与设计稿比较：标签、几何属性、计算填充色、描边色与描边宽度
    same = 0
    mismatched = []
    for layer in s0["layers"]:
        want = design_shapes.get(layer["id"], [])
        for i in range(min(len(want), len(layer["shapes"]))):
            w = want[i]
            g = layer["shapes"][i]
            where = "%s 第 %d 个图形" % (layer["id"], i + 1)
            if g["tag"] != w["tag"]:
                mismatched.append("%s 标签为 %s，设计稿是 %s" % (where, g["tag"], w["tag"]))
                continue
            bad = []
            for name in GEOM_ATTRS:
                if name in w["attrs"] or name in g["attrs"]:
                    if name not in w["attrs"] or name not in g["attrs"] or not same_value(g["attrs"][name], w["attrs"][name]):
                        bad.append("%s=%s，设计稿是 %s" % (name, g["attrs"].get(name), w["attrs"].get(name)))
            if g["fill"] != w["attrs"].get("fill", "").lower():
                bad.append("填充色 %s，设计稿是 %s" % (g["fill"], w["attrs"].get("fill")))
            if "stroke" in w["attrs"]:
                if g["strokeNone"] or g["stroke"] != w["attrs"]["stroke"].lower():
                    bad.append("描边色 %s，设计稿是 %s" % ("none" if g["strokeNone"] else g["stroke"], w["attrs"]["stroke"]))
                if not same_value(g["strokeWidth"].removesuffix("px"), w["attrs"]["stroke-width"]):
                    bad.append("描边宽度 %s，设计稿是 %spx" % (g["strokeWidth"], w["attrs"]["stroke-width"]))
            elif not g["strokeNone"]:
                bad.append("设计稿没有描边，页面有描边色 %s" % g["stroke"])
            if bad:
                mismatched.append("%s：%s" % (where, "、".join(bad)))
            else:
                same += 1
    if mismatched:
        problems.append("有 %d 个图形与设计稿不一致：%s" % (len(mismatched), "；".join(mismatched[:3])))

    ann_by = by_id(ann["layers"])
    for layer in s0["layers"]:
        a = ann_by.get(layer["id"])
        if not a:
            problems.append("标注.json 里没有图层 %s" % layer["id"])
            continue
        if layer["nonBasic"]:
            problems.append("图层 %s 里有 %d 个非基本图形元素" % (layer["id"], layer["nonBasic"]))
        widths = sorted({shape["strokeWidth"] for shape in layer["shapes"] if not shape["strokeNone"]})
        expected = [] if a["stroke_width"] == 0 else ["%dpx" % a["stroke_width"]]
        if widths != expected:
            problems.append("图层 %s 带描边图形的描边宽度为 %s，标注为 %d" % (layer["id"], "/".join(widths) or "（无）", a["stroke_width"]))
    if s0["strayShapes"]:
        problems.append("有 %d 个基本图形落在六个图层之外" % s0["strayShapes"])
    measured = "viewBox %s；图形数 %s = %d；%d/%d 个图形的标签、几何属性、填充色、描边与设计稿相同；各层带描边图形的描边宽度与标注相等；图层外基本图形 %d 个" % (
        s0["viewBox"], " / ".join("%s %d" % (lid, counts.get(lid, 0)) for lid in LAYER_IDS), total,
        same, total, s0["strayShapes"],
    )
    return measured, problems


def check_q3(s0, log, readme, css, label):
    problems = []
    required = [
        "零构建",
        "双击",
        "03-reference/index.html",
        "python -m http.server 4173 --directory 03-reference",
        "python 04-rubric/check.py",
    ]
    missing = [s for s in required if s not in readme]
    if missing:
        problems.append("README 缺少：" + "、".join(missing))
    if not re.search(r"在\s*`?task/`?\s*目录下执行", readme):
        problems.append("README 没有写明命令在 task/ 目录下执行")
    if s0["externalRefs"]:
        problems.append("页面有外链资源引用：%s" % "；".join(s0["externalRefs"][:3]))
    css_urls = css.count("url(") + css.count("@import")
    if css_urls:
        problems.append("样式表里有 %d 处 url() 或 @import" % css_urls)
    errors = log["console"] + log["pageerror"]
    if errors:
        problems.append("%s 打开时有控制台 error：%s" % (label, errors[0][:160]))
    measured = "README 写明零构建、双击、本地服务与判定四条说明；页面外链资源引用 %d 个；样式表 url()/@import %d 处；页面加载成功、控制台 error %d 条" % (
        len(s0["externalRefs"]), css_urls, len(errors),
    )
    return measured, problems


def check_s5(brief, title, label):
    problems = []
    expected = {"场景": "插画复刻", "题型": "Visual Coding 参考设计复刻", "难度": "中等"}
    found = {}
    for key in expected:
        m = re.search(r"^-\s*%s[:：]\s*(.+?)\s*$" % key, brief, re.M)
        found[key] = m.group(1) if m else None
        if found[key] != expected[key]:
            problems.append("需求原文选题段的%s为 %s，应为 %s" % (key, found[key], expected[key]))
        elif expected[key] not in title:
            problems.append("%s 打开时页面标题「%s」里没有%s「%s」" % (label, title, key, expected[key]))
    measured = "场景=%s、题型=%s、难度=%s；页面标题「%s」" % (
        found["场景"], found["题型"], found["难度"], title,
    )
    return measured, problems


def run_mode(pw, url, label, port, data):
    """在一种打开方式下跑完全部页面检查，返回 {检查 id: (实测值, 问题列表)}。"""
    results = {}

    def record(cid, measured, problems):
        results[cid] = (measured, list(problems))

    def step(cid, fn):
        try:
            measured, problems = fn()
            record(cid, measured, problems)
        except Exception as exc:  # 页面缺陷记 FAIL，不抛异常
            record(cid, "判定过程异常", ["%s 判定过程异常：%s" % (cid, exc)])

    browser = pw.chromium.launch()
    try:
        context = browser.new_context(viewport=dict(VIEWPORT), device_scale_factor=1)
        page = context.new_page()
        page.set_default_timeout(8000)
        helper = context.new_page()
        helper.goto("about:blank")
        log = {"console": [], "pageerror": [], "requests": [], "failed": [], "bad": []}
        page.on("console", lambda m: log["console"].append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: log["pageerror"].append(str(e)))
        page.on("request", lambda r: log["requests"].append(r.url))
        page.on("requestfailed", lambda r: log["failed"].append(r.url))
        page.on("response", lambda r: log["bad"].append("%d %s" % (r.status, r.url)) if r.status >= 400 else None)

        def load():
            page.goto(url, wait_until="load")
            page.wait_for_function(READY_JS)
            page.mouse.move(2, 2)
            return page.evaluate(JS_SNAPSHOT)

        ok, s0 = attempt(load)
        if not ok:
            for cid in PAGE_CHECK_IDS:
                record(cid, "页面未能加载", ["页面未能加载：%s" % s0])
            return results

        ann = data["ann"]
        counts = data["design_counts"]
        shapes = data["design_shapes"]
        step("S3", lambda: check_s3(s0, log, port))
        step("V1", lambda: check_v1(s0))
        step("Q1", lambda: check_q1(s0, ann))
        step("Q2", lambda: check_q2(s0, ann, counts, shapes))

        art = {}
        step("V2", lambda: check_v2(page, helper, s0, ann, art))

        # 叠加设计稿：勾选 → 快照 → 截图；取消勾选 → 快照 → 截图（各步快照单独存）
        ok, ov = attempt(lambda: (page.check("#toggle-overlay"), page.evaluate(JS_SNAPSHOT))[1])
        s_ov = ov if ok else None
        ok, shot_b = attempt(lambda: page.screenshot(clip=clip_of(s_ov["svgRect"]))) if ok else (False, "没有勾选后的快照")
        ok, off = attempt(lambda: (page.uncheck("#toggle-overlay"), page.mouse.move(2, 2), page.evaluate(JS_SNAPSHOT))[2])
        s_ov_off = off if ok else None
        ok, shot_c = attempt(lambda: page.screenshot(clip=clip_of(s_ov_off["svgRect"]))) if ok else (False, "没有取消勾选后的快照")

        if s_ov is None or s_ov_off is None or not isinstance(shot_b, bytes) or not isinstance(shot_c, bytes):
            why = "勾选或取消勾选「叠加设计稿」没有完成"
            record("V3", why, [why])
            record("F3", why, [why])
        else:
            step("V3", lambda: check_v3(helper, s0, s_ov, s_ov_off, shot_b, shot_c, art))
            step("F3", lambda: check_f3(s0, s_ov, s_ov_off, log, port, ann, counts))

        # pines 开关：取消勾选 → 快照；重新勾选 → 快照
        ok, off = attempt(lambda: (page.uncheck("#toggle-pines"), page.evaluate(JS_SNAPSHOT))[1])
        s_pines_off = off if ok else None
        ok, on = attempt(lambda: (page.check("#toggle-pines"), page.evaluate(JS_SNAPSHOT))[1])
        s_pines_on = on if ok else None
        if s_pines_off is None or s_pines_on is None:
            why = "操作 toggle-pines 没有完成"
            record("F1", why, [why])
        else:
            step("F1", lambda: check_f1(s0, s_pines_off, s_pines_on))

        # 六个开关逐个操作
        toggled = {}
        for lid in LAYER_IDS:
            ok1, off = attempt(lambda: (page.uncheck("#toggle-" + lid), page.evaluate(JS_SNAPSHOT))[1])
            ok2, on = attempt(lambda: (page.check("#toggle-" + lid), page.evaluate(JS_SNAPSHOT))[1])
            if ok1 and ok2:
                toggled[lid] = (off, on)
        step("F2", lambda: check_f2(s0, toggled))

        step("F4", lambda: check_f4(page, ann))
        step("Q3", lambda: check_q3(s0, log, data["readme"], data["css"], label))
        step("S5", lambda: check_s5(data["brief"], s0["title"], label))
    except Exception as exc:  # 浏览器层面的意外也记成 FAIL
        for cid in PAGE_CHECK_IDS:
            results.setdefault(cid, ("判定过程异常", ["浏览器层面异常：%s" % exc]))
    finally:
        browser.close()
    return results


# ---------------------------------------------------------------------------
# 本地服务与主流程
# ---------------------------------------------------------------------------

def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def start_server(port):
    cmd = [sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1", "--directory", str(REF)]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=dict(os.environ))
    deadline = time.time() + 15
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError("本地服务启动后立即退出（退出码 %s）" % proc.returncode)
        try:
            with urllib.request.urlopen("http://127.0.0.1:%d/index.html" % port, timeout=1) as resp:
                if resp.status == 200:
                    return proc
        except Exception:
            time.sleep(0.1)
    proc.terminate()
    raise RuntimeError("本地服务未在 15 秒内就绪")


def stop_server(proc):
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def load_static():
    data = {"ann": None, "design": ((), {}, {}), "design_counts": {}, "design_shapes": {}, "readme": "", "css": "", "brief": ""}
    ok, value = attempt(lambda: json.loads(read_text(ANNOTATION)))
    data["ann"] = value if ok else None
    ok, value = attempt(parse_design)
    if ok:
        data["design"] = value
        _, data["design_counts"], data["design_shapes"] = value
    ok, value = attempt(lambda: read_text(README))
    data["readme"] = value if ok else ""
    ok, value = attempt(lambda: read_text(CSS))
    data["css"] = value if ok else ""
    ok, value = attempt(lambda: read_text(BRIEF))
    data["brief"] = value if ok else ""
    return data


def fmt_line(cid, title, measured, problems):
    status = "PASS" if not problems else "FAIL"
    line = "%s %s %s — %s" % (status, cid, title, measured)
    if problems:
        line += "；问题：" + "；".join(problems)
    return line


def main():
    parser = argparse.ArgumentParser(description="「山谷驿站夜景」分层插画复刻 自动判定")
    parser.add_argument("--port", type=int, default=0, help="本地服务端口（默认取系统分配的空闲端口）")
    args = parser.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        print("无法判定：缺少 Playwright（%s）。请先执行 pip install playwright 与 playwright install chromium。" % exc)
        return 2

    pw = sync_playwright().start()
    try:
        try:
            pw.chromium.launch().close()
        except Exception as exc:
            print("无法判定：Playwright 已安装，但 Chromium 启动失败（%s）。请执行 playwright install chromium。" % exc)
            return 2

        data = load_static()
        static = {}
        static["S1"] = safe_check("S1", check_s1)
        static["S2"] = safe_check("S2", lambda: check_s2(data["ann"], data["design"]))
        static["S4"] = safe_check("S4", check_s4)

        port = args.port or free_port()
        try:
            server = start_server(port)
        except Exception as exc:
            print("无法判定：本地服务起不来（%s）。可换一个端口重试：python 04-rubric/check.py --port 5000" % exc)
            return 2
        try:
            urls = {"file://": (REF / "index.html").as_uri(), "http://": "http://127.0.0.1:%d/" % port}
            modes = {}
            for label in MODES:
                ok, value = attempt(lambda: run_mode(pw, urls[label], label, port, data))
                if ok:
                    modes[label] = value
                else:
                    modes[label] = {cid: ("浏览器层面异常", ["浏览器层面异常：%s" % value]) for cid in PAGE_CHECK_IDS}
        finally:
            stop_server(server)
    finally:
        pw.stop()

    # S3、S5 与十条判据：两种打开方式都通过才算通过
    for cid in PAGE_CHECK_IDS:
        measured = []
        problems = []
        for label in MODES:
            m, p = modes[label].get(cid, ("没有结果", ["%s 打开方式下没有结果" % label]))
            measured.append((label, m))
            problems.extend("%s：%s" % (label, item) for item in p)
        if len(measured) == 2 and measured[0][1] == measured[1][1]:
            text = "%s（file:// 与 http:// 实测一致）" % measured[0][1]
        else:
            text = "；".join("%s：%s" % (label, m) for label, m in measured)
        static[cid] = (text, problems)

    titles = dict((c[0], c[2]) for c in CRITERIA)
    titles.update(STRUCTURAL_TITLES)
    lines = [
        "ClawHunt 14426 · 山谷驿站夜景分层插画复刻 · 自动判定",
        "判定脚本：04-rubric/check.py；视口 1440×900；打开方式：file:// 与本地服务各一次",
        "",
        "== 结构检查 ==",
    ]
    for cid in STRUCTURAL_IDS:
        measured, problems = static[cid]
        lines.append(fmt_line(cid, titles[cid], measured, problems))
    lines.append("")
    lines.append("== 判据 ==")
    for cid in CRITERION_IDS:
        measured, problems = static[cid]
        lines.append(fmt_line(cid, titles[cid], measured, problems))
    s_pass = sum(1 for cid in STRUCTURAL_IDS if not static[cid][1])
    c_pass = sum(1 for cid in CRITERION_IDS if not static[cid][1])
    lines.append("")
    lines.append("合计：结构 %d/%d 通过；判据 %d/%d 通过" % (s_pass, len(STRUCTURAL_IDS), c_pass, len(CRITERION_IDS)))
    print("\n".join(lines))
    return 0 if s_pass == len(STRUCTURAL_IDS) and c_pass == len(CRITERION_IDS) else 1


if __name__ == "__main__":
    sys.exit(main())
