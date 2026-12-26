# 木作周末线上课程平台 · 一道 Visual Coding 网站开发题

本仓库是一道题（场景：在线教育平台；题型：Visual Coding 网站开发；难度：困难），题面、输入素材、参考成品与验收 rubric 都在 `task/` 下。品牌「木作周末」为虚构品牌，课程、讲师、班期与价格均为虚构示例数据。

## 目录

| 路径 | 内容 |
|---|---|
| `task/01-brief/需求原文.md` | 原始需求：版式规范、早鸟口径、R1–R9 |
| `task/02-inputs/` | 输入素材：`schedule.csv`（36 个班期）、18 张课程封面、列表页参考图 |
| `task/03-reference/` | 参考成品：零构建四页站点（课程列表、课程详情、报名、我的报名） |
| `task/04-rubric/` | 验收 rubric（视觉 3 / 功能 4 / 定量 3）与判定脚本 `check.py` |
| `task/05-licenses/来源与授权.md` | 逐文件来源与授权口径 |
| `task/tools/gen_woodshop_assets.py` | 素材与数据生成脚本（固定参数 + 固定种子） |

## 打开参考成品

1. 双击 `task/03-reference/index.html`；
2. 或在 `task/` 目录下执行 `python -m http.server 4173 --directory 03-reference`，再访问 `http://127.0.0.1:4173/`。

## 判定

在 `task/` 目录下执行：

```
python 04-rubric/check.py
```

脚本用两种打开方式各把四个页面打开一遍，再按 R1–R9 操作并断言，输出每条判据的 pass/fail 与实测值；全部通过时退出码为 0。判定需要 Python 3 与 Playwright 的 Chromium。

## 重新生成素材

在仓库根目录执行 `python task/tools/gen_woodshop_assets.py`（加 `--check` 只核对不写文件）。
