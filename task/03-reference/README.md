# 参考成品 · 木作周末四页站点

零构建、零外链、零第三方库：普通 HTML + 一个 CSS + 两个经典脚本，数据来自 `src/schedule_data.js`。
「木作周末」是虚构品牌，课程、讲师、班期与价格均为虚构示例数据。

## 打开

两种方式任选，四个页面都要能正常显示：

1. 双击 `index.html`（`file://` 直接打开）；
2. 在 `task/` 目录下执行：

   ```
   python -m http.server 4173 --directory 03-reference
   ```

   然后访问 `http://127.0.0.1:4173/`。

四个页面：`index.html` 课程列表、`course.html` 课程详情（`?course=MW-01`）、`enroll.html` 报名、`my.html` 我的报名。

## 判定

在 `task/` 目录下执行（需要 Python 3 与 Playwright 的 Chromium）：

```
python 04-rubric/check.py
```

脚本用 `file://` 与自起的静态服务各把四个页面打开一遍，再按 R1–R9 操作并断言，输出每条判据的 pass/fail 与实测值；全部通过时退出码为 0。

## 文件

| 文件 | 作用 |
|---|---|
| `index.html` | 列表页：方向 + 只看有余位筛选、命中门数、三种排序、无结果空状态 |
| `course.html` | 详情页：课程大纲、两个班期、选班期后余位与学费联动、售罄班期不可选 |
| `enroll.html` | 报名页：四栏校验、提交后三处状态、重复报名被拒 |
| `my.html` | 我的报名：记录表、空状态 |
| `assets/woodshop.css` | 四页共用样式，常量与 `01-brief/需求原文.md` 的「版式规范」一致 |
| `src/schedule_data.js` | 由 `tools/gen_woodshop_assets.py` 从 `02-inputs/schedule.csv` 与封面生成，不要手改 |
| `src/enroll_store.js` | 报名记录的存取，以及余位、早鸟学费、页头计数的唯一实现 |

封面为什么内嵌在 `src/schedule_data.js` 里：启动命令 `python -m http.server 4173 --directory 03-reference` 只服务 `03-reference/` 这一个目录，页面里写 `../02-inputs/images/MW-01.svg` 会 404；把 18 张 SVG 复制进 `03-reference/` 又会多出 18 个合同清单外的文件。所以生成脚本把封面以 data URI 写进数据脚本，内容与 `02-inputs/images/*.svg` 逐字节相同（`tools/gen_woodshop_assets.py --check` 会核对这一点）。

## 报名记录存在哪里

优先 `localStorage`（键 `woodshop.enrollments.v1`），不可用时退到 `window.name`（前缀 `woodshop:`，同标签页内跨页保留）。没有后端。
余位不单独存，按 `seats − enrolled − 本地已报该班期的人数` 现算。
