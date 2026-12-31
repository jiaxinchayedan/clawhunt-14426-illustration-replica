# 山谷驿站夜景 · 参考成品

把自绘分层稿「山谷驿站夜景」复刻成打开即用的网页插画：六个图层（sky、moon、ridge、pines、cabin、path）用内联 SVG 重建，右侧面板带六个图层显隐开关、「叠加设计稿」对比开关与悬停标注。

## 构建

零构建：没有构建步骤，也不引入第三方运行时库。页面只引用 `assets/replica.css`、`assets/replica.js`、`src/design-data.js` 三个本地文件，不连外网。

## 打开

下面两条命令都在 `task/` 目录下执行：

- 双击 `03-reference/index.html`；
- 或执行 `python -m http.server 4173 --directory 03-reference`，然后访问 <http://127.0.0.1:4173/>。

## 判定

在 `task/` 下执行 `python 04-rubric/check.py`（在仓库根目录下执行 `python task/04-rubric/check.py` 效果相同）。脚本用 file:// 与本地服务各开一次页面，逐条打印结构检查与十条判据的 pass/fail 和实测值，全部通过时退出码为 0。判定脚本另需 Playwright（`pip install playwright`，再 `playwright install chromium`），缺少时以退出码 2 结束。

## 操作

- 取消勾选某个图层，插画里对应的 `<g>` 隐藏，其余五个图层不变；重新勾选即恢复。
- 勾选「叠加设计稿」，插画上叠加一层洋红轮廓，画出设计稿每个图形的边线；取消勾选即隐藏。
- 鼠标悬停在插画的某个图层上，面板「标注」区显示该图层的 id、外接框、填充色与描边宽度。

## 文件

| 文件 | 作用 |
|---|---|
| `index.html` | 页面与内联 SVG 六个图层 |
| `src/design-data.js` | 设计稿数据，由 `tools/gen_design.py` 生成；叠加层与悬停标注只读它 |
| `assets/replica.css` | 页面样式 |
| `assets/replica.js` | 图层开关、叠加设计稿、悬停标注 |

内联 SVG 的每个图形都与设计稿取值一一对应，由 rubric 的 Q2 逐个比对守护；改动取值表后要同步 `index.html`。
