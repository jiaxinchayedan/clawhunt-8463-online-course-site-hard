#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""木作周末（虚构品牌）判定脚本。

在 task/ 目录下执行：

    python 04-rubric/check.py

做的事：
  1. 结构断言 S1–S7：目录与文件清单、R1–R9 与判据双向覆盖、rubric 结构、许可登记、
     选题段一致、零外链与 icon、生成物可复现；
  2. 用 file:// 与自起的静态服务（端口由系统分配）各把四个页面打开一遍，断言无 console error、
     无对外请求、36 个班期与页面数据逐行吻合，再按 R1–R9 操作并断言；
  3. 输出每条判据的 pass/fail 与实测值，全部通过时退出码为 0。

输出里不打印端口、绝对路径、浏览器版本、耗时或时间戳：同样的文件在任何机器上跑，输出逐字节相同。
页面打不开或操作异常时，把该方式的相关断言记 FAIL 后继续，不整个崩掉。
"""
from __future__ import annotations

import csv
import hashlib
import io
import os
import re
import subprocess
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TASK = Path(__file__).resolve().parent.parent
REPO = TASK.parent
REF = TASK / "03-reference"
INPUTS = TASK / "02-inputs"
BRIEF = TASK / "01-brief" / "需求原文.md"
RUBRIC = TASK / "04-rubric" / "rubric.md"
LICENSE = TASK / "05-licenses" / "来源与授权.md"
TOOL = TASK / "tools" / "gen_woodshop_assets.py"
CSV_PATH = INPUTS / "schedule.csv"

FIELDS = [
    "course_id",
    "title",
    "track",
    "session",
    "start_date",
    "price_cents",
    "seats",
    "enrolled",
    "early_bird",
    "outline",
]
SESSIONS = ["周末班", "平日班"]

R_TITLES = {
    1: "列表筛选与命中门数",
    2: "排序",
    3: "班期联动与早鸟学费",
    4: "售罄班期不可选",
    5: "报名表单校验",
    6: "报名后三处状态",
    7: "重复报名被拒",
    8: "两个空状态",
    9: "构建与启动说明",
}

ORDER = [
    "S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9",
    "V1", "V2", "V3",
    "F1", "F2", "F3", "F4",
    "Q1", "Q2", "Q3",
]

NAMES = {
    "S1": "目录与文件清单",
    "S2": "R1–R9 与判据双向覆盖",
    "S3": "rubric 结构 3/4/3",
    "S4": "许可登记",
    "S5": "选题段与四页标题一致",
    "S6": "零外链与 icon",
    "S7": "生成物可复现",
    "S8": "需求原文文首声明",
    "S9": "18 张封面两两不同",
    "V1": "列表页版式与横向溢出",
    "V2": "班期选项版式",
    "V3": "报名页与我的报名页版式",
    "F1": "筛选、命中门数与排序",
    "F2": "班期联动与售罄不可选",
    "F3": "报名校验、三处状态与重复拦截",
    "F4": "两个空状态与两种打开方式",
    "Q1": "命中门数与排序键数值",
    "Q2": "余位与早鸟学费",
    "Q3": "报名前后三处数值",
}

CRITERIA = ["V1", "V2", "V3", "F1", "F2", "F3", "F4", "Q1", "Q2", "Q3"]

VIEWPORT = {"width": 1440, "height": 900}
TOL = 0.5
SHELL_W = 1152
CARD_W = 352
GAP = 24
COLS = 3
OPTION_LH = "24px"
ICON_LINK = '<link rel="icon" href="data:,">'

PAGES = ["index.html", "course.html", "enroll.html", "my.html"]


# --------------------------------------------------------------------------
# 数据口径（与 03-reference/src/enroll_store.js 各自独立实现一遍）
# --------------------------------------------------------------------------
def early_price(cents: int) -> int:
    return (cents * 85 + 50) // 100


def eff_price(row: dict) -> int:
    if row["session"] == "周末班" and row["early_bird"] == 1:
        return early_price(row["price_cents"])
    return row["price_cents"]


def remain(row: dict) -> int:
    return row["seats"] - row["enrolled"]


def yuan(cents: int) -> str:
    return "¥%.2f" % (cents / 100.0)


def load_rows() -> list[dict]:
    text = CSV_PATH.read_text(encoding="utf-8")
    rows = []
    for raw in csv.DictReader(io.StringIO(text)):
        row = dict(raw)
        for key in ("price_cents", "seats", "enrolled", "early_bird"):
            row[key] = int(row[key])
        rows.append(row)
    return rows


def build_courses(rows: list[dict]) -> list[dict]:
    order: list[str] = []
    by: dict[str, dict] = {}
    for row in rows:
        cid = row["course_id"]
        if cid not in by:
            by[cid] = {
                "course_id": cid,
                "title": row["title"],
                "track": row["track"],
                "sessions": [],
            }
            order.append(cid)
        by[cid]["sessions"].append(row)
    out = []
    for cid in order:
        course = by[cid]
        course["earliest"] = min(s["start_date"] for s in course["sessions"])
        course["total"] = sum(remain(s) for s in course["sessions"])
        course["has_seat"] = any(remain(s) > 0 for s in course["sessions"])
        out.append(course)
    return out


def find_row(rows: list[dict], course_id: str, session: str) -> dict:
    for row in rows:
        if row["course_id"] == course_id and row["session"] == session:
            return row
    raise KeyError(course_id + session)


# --------------------------------------------------------------------------
# 报告
# --------------------------------------------------------------------------
class Report:
    def __init__(self) -> None:
        self.parts: dict[str, list[tuple[str, bool, str]]] = {cid: [] for cid in ORDER}

    def add(self, cid: str, label: str, ok: bool, detail: str) -> None:
        self.parts[cid].append((label, bool(ok), detail))

    def lines(self) -> list[str]:
        out = []
        for cid in ORDER:
            parts = self.parts[cid]
            if not parts:
                ok, detail = False, "未执行"
            else:
                ok = all(p[1] for p in parts)
                details = [p[2] for p in parts]
                if len(parts) > 1 and len(set(details)) == 1:
                    detail = "两种打开方式实测一致：" + details[0]
                else:
                    chunks = []
                    for label, part_ok, text in parts:
                        prefix = (label + "：") if label else ""
                        chunks.append("%s%s%s" % ("" if part_ok else "FAIL ", prefix, text))
                    detail = "；".join(chunks)
            out.append("[%s] %s：%s | %s" % (cid, NAMES[cid], "PASS" if ok else "FAIL", detail))
        return out

    def counts(self) -> tuple[int, int, int]:
        total = len(ORDER)
        passed = sum(1 for cid in ORDER if self.parts[cid] and all(p[1] for p in self.parts[cid]))
        return total, passed, total - passed


# --------------------------------------------------------------------------
# 结构断言 S1–S7
# --------------------------------------------------------------------------
def parse_rubric(text: str) -> list[dict]:
    criteria = []
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 5:
            continue
        if not re.fullmatch(r"[VFQ]\d", cells[0]):
            continue
        criteria.append(
            {
                "id": cells[0],
                "kind": cells[1],
                "needs": sorted({int(n) for n in re.findall(r"R(\d)", cells[2])}),
                "how": cells[3],
                "pass": cells[4],
            }
        )
    return criteria


def parse_requirements(text: str) -> dict[int, str]:
    found: dict[int, str] = {}
    for line in text.splitlines():
        match = re.match(r"^###\s+R(\d)\s+(.+?)\s*$", line)
        if match:
            found[int(match.group(1))] = match.group(2)
    return found


def struct_s1(report: Report, rows: list[dict], courses: list[dict]) -> None:
    # ---- S1 目录与文件清单 ----
    fails = []
    for name in ["01-brief", "02-inputs", "03-reference", "04-rubric", "05-licenses", "tools"]:
        if not (TASK / name).is_dir():
            fails.append("缺目录 " + name)
    required = [
        "01-brief/需求原文.md",
        "02-inputs/schedule.csv",
        "02-inputs/参考图-列表页.svg",
        "03-reference/index.html",
        "03-reference/course.html",
        "03-reference/enroll.html",
        "03-reference/my.html",
        "03-reference/assets/woodshop.css",
        "03-reference/src/schedule_data.js",
        "03-reference/src/enroll_store.js",
        "03-reference/README.md",
        "04-rubric/rubric.md",
        "04-rubric/check.py",
        "05-licenses/来源与授权.md",
        "tools/gen_woodshop_assets.py",
    ]
    for rel in required:
        if not (TASK / rel).is_file():
            fails.append("缺文件 " + rel)
    covers = sorted(p.name for p in (INPUTS / "images").glob("*.svg"))
    if len(covers) != 18:
        fails.append("封面 %d 张" % len(covers))
    if len(rows) != 36:
        fails.append("班期 %d 行" % len(rows))
    if rows and list(rows[0].keys()) != FIELDS:
        fails.append("CSV 字段不符")
    if len(courses) != 18:
        fails.append("课程 %d 门" % len(courses))
    for course in courses:
        if [s["session"] for s in course["sessions"]] != SESSIONS:
            fails.append("课程 %s 班期不是周末班+平日班" % course["course_id"])
            break
    if not (REPO / "README.md").is_file():
        fails.append("缺仓库根 README.md")
    attr_path = REPO / ".gitattributes"
    if not attr_path.is_file():
        fails.append("缺仓库根 .gitattributes")
    else:
        attr = attr_path.read_text(encoding="utf-8").strip()
        if attr != "* text=auto eol=lf":
            fails.append(".gitattributes 内容不是一行 * text=auto eol=lf")
    expected_files = set(required) | {"02-inputs/images/MW-%02d.svg" % i for i in range(1, 19)}
    actual_files = {p.relative_to(TASK).as_posix() for p in TASK.rglob("*") if p.is_file()}
    extra_files = sorted(actual_files - expected_files)
    missing_files = sorted(expected_files - actual_files)
    if extra_files:
        fails.append("task/ 下多了清单外文件：" + "、".join(extra_files[:3]))
    if missing_files:
        fails.append("task/ 下缺清单文件：" + "、".join(missing_files[:3]))
    root_extra = sorted(
        {p.name for p in REPO.iterdir()} - {"README.md", ".gitattributes", ".git", "task"}
    )
    if root_extra:
        fails.append("仓库根多了清单外条目：" + "、".join(root_extra[:3]))
    if fails:
        report.add("S1", "", False, "；".join(fails))
    else:
        report.add(
            "S1",
            "",
            True,
            "四部分与 05-licenses、tools 齐全；班期 %d 行、字段 %d 个；课程 %d 门；封面 %d 张；"
            "task/ 下恰好 %d 个文件、仓库根恰好 README.md 与 .gitattributes，无清单外文件"
            % (len(rows), len(FIELDS), len(courses), len(covers), len(actual_files)),
        )

def struct_s2(report: Report) -> None:
    # ---- S2 双向覆盖 ----
    brief_text = BRIEF.read_text(encoding="utf-8")
    rubric_text = RUBRIC.read_text(encoding="utf-8")
    reqs = parse_requirements(brief_text)
    criteria = parse_rubric(rubric_text)
    fails = []
    if sorted(reqs) != list(range(1, 10)):
        fails.append("需求原文 R 序号不是 R1–R9")
    for num, title in R_TITLES.items():
        if reqs.get(num) != title:
            fails.append("R%d 标题不是「%s」" % (num, title))
    covered: set[int] = set()
    for item in criteria:
        if not item["needs"]:
            fails.append("判据 %s 没有对应需求" % item["id"])
        for num in item["needs"]:
            if num not in R_TITLES:
                fails.append("判据 %s 引用了不存在的 R%d" % (item["id"], num))
            covered.add(num)
    for num in range(1, 10):
        if num not in covered:
            fails.append("R%d 没有任何判据覆盖" % num)
    if fails:
        report.add("S2", "", False, "；".join(fails))
    else:
        mapping = "、".join(
            "%s→R%s" % (item["id"], "/R".join(str(n) for n in item["needs"])) for item in criteria
        )
        report.add("S2", "", True, "R1–R9 标题齐全且双向覆盖；判据映射 %s" % mapping)

def struct_s3(report: Report) -> None:
    # ---- S3 rubric 结构 ----
    criteria = parse_rubric(RUBRIC.read_text(encoding="utf-8"))
    fails = []
    kinds = {"视觉": 0, "功能": 0, "定量": 0}
    for item in criteria:
        if item["kind"] not in kinds:
            fails.append("判据 %s 类别不是视觉/功能/定量" % item["id"])
            continue
        kinds[item["kind"]] += 1
        if not item["how"] or not item["pass"]:
            fails.append("判据 %s 缺判定办法或达标条件" % item["id"])
    if len(criteria) != 10:
        fails.append("判据 %d 条" % len(criteria))
    if kinds != {"视觉": 3, "功能": 4, "定量": 3}:
        fails.append("类别分布 %s" % "/".join(str(kinds[k]) for k in ("视觉", "功能", "定量")))
    if fails:
        report.add("S3", "", False, "；".join(fails))
    else:
        report.add(
            "S3",
            "",
            True,
            "判据 %d 条：视觉 %d、功能 %d、定量 %d，每条都有判定办法与达标条件"
            % (len(criteria), kinds["视觉"], kinds["功能"], kinds["定量"]),
        )

def struct_s4(report: Report) -> None:
    # ---- S4 许可登记 ----
    license_text = LICENSE.read_text(encoding="utf-8")
    files = []
    for root in (INPUTS, REF):
        for path in sorted(root.rglob("*")):
            if path.is_file():
                files.append(path.relative_to(TASK).as_posix())
    missing = [rel for rel in files if rel not in license_text]
    fails = []
    if missing:
        fails.append("缺 %d 个条目：%s" % (len(missing), "、".join(missing[:3])))
    if "本单样本许可" not in license_text:
        fails.append("没有写「本单样本许可」")
    if re.search(r"CC[\s-]?BY", license_text, re.IGNORECASE):
        fails.append("出现了 CC BY 字样")
    if fails:
        report.add(
            "S4",
            "",
            False,
            "来源与授权.md " + "；".join(fails),
        )
    else:
        report.add(
            "S4",
            "",
            True,
            "02-inputs 与 03-reference 下 %d 个文件都有条目；写明「本单样本许可」；全文无 CC BY" % len(files),
        )

def struct_s5(report: Report) -> None:
    # ---- S5 选题一致 ----
    brief_text = BRIEF.read_text(encoding="utf-8")
    fails = []
    scene = re.search(r"【本单场景】([^；]+)；", brief_text)
    level = re.search(r"难度：([^。]+)。", brief_text)
    kind = re.search(r"题型：([^。]+)。", brief_text)
    tokens = {
        "场景": scene.group(1) if scene else "",
        "难度": level.group(1) if level else "",
        "题型": kind.group(1) if kind else "",
    }
    expected = {"场景": "在线教育平台", "难度": "困难", "题型": "Visual Coding 网站开发"}
    for key, value in expected.items():
        if tokens[key] != value:
            fails.append("需求原文%s是「%s」" % (key, tokens[key]))
    for page in PAGES:
        html = (REF / page).read_text(encoding="utf-8")
        match = re.search(r"<title>(.*?)</title>", html, re.S)
        title = match.group(1).strip() if match else ""
        for key, value in expected.items():
            if value not in title:
                fails.append("%s 标题缺%s「%s」" % (page, key, value))
    if fails:
        report.add("S5", "", False, "；".join(fails))
    else:
        report.add(
            "S5",
            "",
            True,
            "需求原文选题段与四页标题的场景「%s」、题型「%s」、难度「%s」三处一致"
            % (expected["场景"], expected["题型"], expected["难度"]),
        )

def struct_s6(report: Report) -> None:
    # ---- S6 零外链与 icon ----
    fails = []
    scan_files = [REF / page for page in PAGES] + [
        REF / "assets" / "woodshop.css",
        REF / "src" / "schedule_data.js",
        REF / "src" / "enroll_store.js",
    ]
    for path in scan_files:
        text = path.read_text(encoding="utf-8")
        values = re.findall(r'(?:src|href)\s*=\s*"([^"]*)"', text) + re.findall(
            r"url\(\s*['\"]?([^'\")]+)", text
        )
        for value in values:
            if value.startswith("http://") or value.startswith("https://") or value.startswith("//"):
                fails.append("%s 有对外地址" % path.name)
                break
        if "@import" in text:
            fails.append("%s 用了 @import" % path.name)
    for page in PAGES:
        html = (REF / page).read_text(encoding="utf-8")
        if ICON_LINK not in html:
            fails.append("%s 缺 icon link" % page)
    if fails:
        report.add("S6", "", False, "；".join(fails))
    else:
        report.add("S6", "", True, "四页与样式、脚本无对外地址；四页都带 icon link")

def struct_s7(report: Report) -> None:
    # ---- S7 生成物可复现 ----
    try:
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        proc = subprocess.run(
            [sys.executable, str(TOOL), "--check"],
            cwd=str(TASK),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=300,
        )
        stdout = proc.stdout or ""
        summary = ""
        for line in stdout.splitlines():
            if line.startswith("SUMMARY"):
                summary = line
        if proc.returncode != 0 or not summary:
            bad = [line for line in stdout.splitlines() if line.startswith(("MISMATCH", "MISSING"))]
            if bad:
                report.add("S7", "", False, "脚本重生成与磁盘文件不一致：" + "、".join(bad[:3]))
            else:
                report.add("S7", "", False, "脚本 --check 退出码 %d" % proc.returncode)
        else:
            numbers = dict(re.findall(r"(\w+)=(\d+)", summary))
            report.add(
                "S7",
                "",
                True,
                "脚本重生成结果与磁盘文件逐字节一致（班期 %s 行、封面 %s 张、参考图 %s 张、数据脚本 %s 个、差异 %s 处）"
                % (
                    numbers.get("rows", "?"),
                    numbers.get("covers", "?"),
                    numbers.get("ref", "?"),
                    numbers.get("data", "?"),
                    numbers.get("mismatches", "?"),
                ),
            )
    except Exception as exc:  # noqa: BLE001
        report.add("S7", "", False, "脚本 --check 未能执行（%s）" % type(exc).__name__)


def struct_s8(report: Report) -> None:
    # ---- S8 需求原文文首如实声明 ----
    head = "\n".join(BRIEF.read_text(encoding="utf-8").splitlines()[:10])
    if "自拟委托，不是真实委托脱敏" in head:
        report.add("S8", "", True, "需求原文文首写明「本需求为自拟委托，不是真实委托脱敏」")
    else:
        report.add("S8", "", False, "需求原文文首没有「自拟委托，不是真实委托脱敏」声明")


def struct_s9(report: Report) -> None:
    # ---- S9 18 张封面两两不同 ----
    fails = []
    cover_paths = sorted((INPUTS / "images").glob("*.svg"))
    by_hash: dict[str, list[str]] = {}
    for path in cover_paths:
        by_hash.setdefault(hashlib.sha256(path.read_bytes()).hexdigest(), []).append(path.name)
    if len(cover_paths) != 18:
        fails.append("封面文件 %d 张" % len(cover_paths))
    dupes = [names for names in by_hash.values() if len(names) > 1]
    if dupes:
        fails.append("封面文件内容重复：" + "、".join("=".join(names) for names in dupes[:3]))
    data_text = (REF / "src" / "schedule_data.js").read_text(encoding="utf-8")
    uris = re.findall(r"data:image/svg\+xml;base64,[A-Za-z0-9+/=]+", data_text)
    if len(uris) != 18:
        fails.append("数据脚本里内嵌封面 %d 个" % len(uris))
    elif len(set(uris)) != len(uris):
        fails.append("数据脚本里有重复的内嵌封面")
    if fails:
        report.add("S9", "", False, "；".join(fails))
    else:
        report.add(
            "S9",
            "",
            True,
            "18 张封面文件内容两两不同；数据脚本里 18 个内嵌 data URI 两两不同",
        )


def check_structure(report: Report, rows: list[dict], courses: list[dict]) -> None:
    """逐条跑结构断言：某一条读不到文件时只把这一条记 FAIL，不连累其它条目。"""
    for cid, fn in (
        ("S1", lambda: struct_s1(report, rows, courses)),
        ("S2", lambda: struct_s2(report)),
        ("S3", lambda: struct_s3(report)),
        ("S4", lambda: struct_s4(report)),
        ("S5", lambda: struct_s5(report)),
        ("S6", lambda: struct_s6(report)),
        ("S7", lambda: struct_s7(report)),
        ("S8", lambda: struct_s8(report)),
        ("S9", lambda: struct_s9(report)),
    ):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            report.add(cid, "", False, "结构检查异常（%s）" % type(exc).__name__)


# --------------------------------------------------------------------------
# 页面内脚本片段
# --------------------------------------------------------------------------
JS_LAYOUT = """
() => {
  const de = document.documentElement;
  const shell = document.querySelector('.shell');
  const cards = Array.from(document.querySelectorAll('.course-card')).map((c) => {
    const r = c.getBoundingClientRect();
    return {id: c.getAttribute('data-course-id'), x: r.x, y: r.y, w: r.width, h: r.height,
            sh: c.scrollHeight, ch: c.clientHeight};
  });
  return {sw: de.scrollWidth, cw: de.clientWidth,
          shellW: shell ? shell.getBoundingClientRect().width : null,
          cards: cards};
}
"""

JS_CARDS = """
() => {
  const cards = Array.from(document.querySelectorAll('.course-card')).map((c) => ({
    id: c.getAttribute('data-course-id'),
    title: c.querySelector('.card-title').textContent,
    track: c.querySelector('.tag').textContent,
    metas: Array.from(c.querySelectorAll('.card-meta')).map((m) => m.textContent),
    chips: Array.from(c.querySelectorAll('.chip')).map((m) => m.textContent)
  }));
  return {
    cards: cards,
    hit: document.getElementById('hit-count').textContent,
    gridHidden: document.getElementById('card-grid').hidden,
    emptyHidden: document.getElementById('list-empty').hidden
  };
}
"""

JS_OPTIONS = """
() => Array.from(document.querySelectorAll('.session-option')).map((o) => {
  const box = o.getBoundingClientRect();
  const texts = Array.from(o.querySelectorAll('*'))
    .filter((e) => e.children.length === 0 && e.textContent.trim() !== '')
    .map((e) => {
      const r = e.getBoundingClientRect();
      return {text: e.textContent, x: r.x, y: r.y, w: r.width, h: r.height,
              lh: getComputedStyle(e).lineHeight};
    });
  return {
    session: o.getAttribute('data-session'),
    disabled: o.disabled,
    checked: o.getAttribute('aria-checked'),
    opacity: parseFloat(getComputedStyle(o).opacity),
    lh: getComputedStyle(o).lineHeight,
    box: {x: box.x, y: box.y, w: box.width, h: box.height},
    texts: texts
  };
})
"""

JS_PANEL = """
() => ({
  date: document.getElementById('current-date').textContent,
  price: document.getElementById('current-price').textContent,
  seats: document.getElementById('current-seats').textContent,
  linkText: document.getElementById('enroll-link').textContent,
  linkHref: document.getElementById('enroll-link').getAttribute('href'),
  linkClass: document.getElementById('enroll-link').className,
  title: document.getElementById('detail-title').textContent,
  outline: Array.from(document.querySelectorAll('#outline-list li')).map((li) => li.textContent)
})
"""

JS_ENROLL_OPTIONS = """
() => {
  const out = [];
  document.querySelectorAll('#field-session optgroup').forEach((g) => {
    g.querySelectorAll('option').forEach((o) => {
      out.push({group: g.label, value: o.value, text: o.textContent, disabled: o.disabled});
    });
  });
  return out;
}
"""

JS_BADGE = """
() => {
  const el = document.getElementById('enroll-count');
  if (!el) return null;
  const badge = el.closest('.badge');
  const a = el.getBoundingClientRect();
  const b = badge.getBoundingClientRect();
  return {text: el.textContent, x: a.x, y: a.y, w: a.width, h: a.height,
          bx: b.x, by: b.y, bw: b.width, bh: b.height};
}
"""

JS_ERRORS = """
() => [['err-name','field-name'],['err-phone','field-phone'],
      ['err-session','field-session'],['err-level','field-level']].map((pair) => {
  const err = document.getElementById(pair[0]);
  const input = document.getElementById(pair[1]);
  const field = err.parentElement;
  const er = err.getBoundingClientRect();
  const ir = input.getBoundingClientRect();
  const fr = field.getBoundingClientRect();
  return {
    id: pair[0], hidden: err.hidden, text: err.textContent,
    err: {x: er.x, y: er.y, w: er.width, h: er.height},
    input: {x: ir.x, y: ir.y, w: ir.width, h: ir.height},
    field: {x: fr.x, y: fr.y, w: fr.width, h: fr.height}
  };
})
"""

JS_NOTICE = """
() => {
  const n = document.getElementById('form-notice');
  const t = document.getElementById('notice-text');
  const nr = n.getBoundingClientRect();
  const tr = t.getBoundingClientRect();
  return {hidden: n.hidden, cls: n.className, text: t.textContent,
          n: {x: nr.x, y: nr.y, w: nr.width, h: nr.height},
          t: {x: tr.x, y: tr.y, w: tr.width, h: tr.height}};
}
"""

JS_EMPTY = """
(selector) => {
  const root = document.querySelector(selector);
  if (!root || root.hidden) return null;
  const box = root.getBoundingClientRect();
  return {
    box: {x: box.x, y: box.y, w: box.width, h: box.height},
    inks: Array.from(root.querySelectorAll('.empty-ink')).map((e) => {
      const r = e.getBoundingClientRect();
      return {text: e.textContent, x: r.x, y: r.y, w: r.width, h: r.height};
    }),
    actions: Array.from(root.querySelectorAll('button, a')).map((b) => b.textContent)
  };
}
"""

JS_MY = """
() => ({
  emptyHidden: document.getElementById('my-empty').hidden,
  recordsHidden: document.getElementById('my-records').hidden,
  rows: Array.from(document.querySelectorAll('#record-body tr')).map((tr) =>
    Array.from(tr.children).map((td) => td.textContent))
})
"""

JS_INFO = "() => document.getElementById('session-info').textContent"
JS_COUNT = "() => window.WoodshopStore.count()"
JS_DATA_ROWS = "() => window.WOODSHOP_DATA.rows"
JS_STORE_ADD = "(payload) => window.WoodshopStore.add(payload)"


def rects_overlap(a: dict, b: dict) -> bool:
    return (
        a["x"] < b["x"] + b["w"] - TOL
        and b["x"] < a["x"] + a["w"] - TOL
        and a["y"] < b["y"] + b["h"] - TOL
        and b["y"] < a["y"] + a["h"] - TOL
    )


def inside(inner: dict, outer: dict) -> bool:
    return (
        inner["x"] >= outer["x"] - TOL
        and inner["y"] >= outer["y"] - TOL
        and inner["x"] + inner["w"] <= outer["x"] + outer["w"] + TOL
        and inner["y"] + inner["h"] <= outer["y"] + outer["h"] + TOL
    )


# --------------------------------------------------------------------------
# 浏览器流程
# --------------------------------------------------------------------------
class ModeRun:
    def __init__(self, mode: str, base: str, rows: list[dict], courses: list[dict]) -> None:
        self.mode = mode
        self.label = "file://" if mode == "file" else "静态服务"
        self.base = base
        self.rows = rows
        self.courses = courses
        self.fails: dict[str, list[str]] = {cid: [] for cid in CRITERIA}
        self.m: dict = {}
        self.errors: list[str] = []
        self.requests: list[str] = []
        self.page = None

    def fail(self, cid: str, message: str) -> None:
        self.fails[cid].append(message)

    def check(self, cid: str, ok: bool, message: str) -> bool:
        if not ok:
            self.fail(cid, message)
        return ok

    def url(self, name: str, query: str = "") -> str:
        if self.mode == "file":
            target = (REF / name).as_uri()
        else:
            target = self.base + "/" + name
        return target + ("?" + query if query else "")

    def open(self, name: str, query: str = "") -> None:
        self.page.goto(self.url(name, query), timeout=60000)
        self.page.wait_for_timeout(60)

    def attach(self, page) -> None:
        self.page = page
        page.set_default_timeout(60000)
        page.on(
            "console",
            lambda msg: self.errors.append("console") if msg.type == "error" else None,
        )
        page.on("pageerror", lambda exc: self.errors.append("pageerror"))
        page.on("request", lambda req: self.requests.append(req.url))

    def allowed(self, url: str) -> bool:
        if url.startswith("data:"):
            return True
        if self.mode == "file":
            return url.startswith("file://")
        return url.startswith(self.base)

    # ---- 阶段 A：四个页面各打开一次 ----
    def phase_a(self) -> None:
        page = self.page
        self.open("index.html")
        self.m["index_layout"] = page.evaluate(JS_LAYOUT)
        self.m["index_cards"] = page.evaluate(JS_CARDS)
        self.m["data_rows"] = page.evaluate(JS_DATA_ROWS)
        self.m["badges_a"] = {"index": page.evaluate(JS_BADGE)}

        self.open("course.html", "course=MW-01")
        self.m["c1_layout"] = page.evaluate(JS_LAYOUT)
        self.m["c1_options"] = page.evaluate(JS_OPTIONS)
        self.m["c1_panel"] = page.evaluate(JS_PANEL)
        self.m["badges_a"]["course"] = page.evaluate(JS_BADGE)

        self.open("enroll.html")
        self.m["enroll_layout"] = page.evaluate(JS_LAYOUT)
        self.m["enroll_options"] = page.evaluate(JS_ENROLL_OPTIONS)
        self.m["badges_a"]["enroll"] = page.evaluate(JS_BADGE)

        self.open("my.html")
        self.m["my_layout"] = page.evaluate(JS_LAYOUT)
        self.m["my_state"] = page.evaluate(JS_MY)
        self.m["my_empty"] = page.evaluate(JS_EMPTY, "#my-empty")
        self.m["badges_a"]["my"] = page.evaluate(JS_BADGE)

    # ---- 阶段 B：R1 筛选与命中门数、R2 排序、R8 列表空状态 ----
    def phase_b(self) -> None:
        page = self.page
        self.open("index.html")
        combos = []
        for track, available in [
            ("", False),
            ("家具制作", False),
            ("", True),
            ("雕刻装饰", True),
            ("修缮翻新", True),
        ]:
            page.select_option("#filter-track", track)
            if available:
                page.check("#filter-available")
            else:
                page.uncheck("#filter-available")
            page.wait_for_timeout(60)
            combos.append((track, available, page.evaluate(JS_CARDS)))
        self.m["combos"] = combos
        self.m["list_empty"] = page.evaluate(JS_EMPTY, "#list-empty")

        page.select_option("#filter-track", "")
        page.uncheck("#filter-available")
        page.select_option("#sort-by", "start")
        page.wait_for_timeout(60)
        self.m["sort_start"] = page.evaluate(JS_CARDS)
        page.select_option("#sort-by", "seats")
        page.wait_for_timeout(60)
        self.m["sort_seats"] = page.evaluate(JS_CARDS)
        page.select_option("#sort-by", "default")
        page.wait_for_timeout(60)

    # ---- 阶段 C：R3 班期联动、R4 售罄不可选 ----
    def phase_c(self) -> None:
        page = self.page
        self.open("course.html", "course=MW-01")
        self.m["c1_before"] = page.evaluate(JS_PANEL)
        page.click("#opt-weekday")
        page.wait_for_timeout(60)
        self.m["c1_weekday"] = page.evaluate(JS_PANEL)
        page.click("#opt-weekend")
        page.wait_for_timeout(60)
        self.m["c1_weekend"] = page.evaluate(JS_PANEL)

        self.open("course.html", "course=MW-02")
        self.m["c2_options"] = page.evaluate(JS_OPTIONS)
        self.m["c2_panel"] = page.evaluate(JS_PANEL)
        page.evaluate("() => document.getElementById('opt-weekday').click()")
        page.wait_for_timeout(60)
        self.m["c2_options_after"] = page.evaluate(JS_OPTIONS)
        self.m["c2_panel_after"] = page.evaluate(JS_PANEL)

        before = page.evaluate(JS_COUNT)
        result = page.evaluate(
            JS_STORE_ADD,
            {
                "name": "接口测试",
                "phone": "13700137000",
                "courseId": "MW-02",
                "session": "平日班",
                "level": "零基础",
            },
        )
        after = page.evaluate(JS_COUNT)
        self.m["sold_out_api"] = {"result": result, "before": before, "after": after}

        # 两个班期都售罄的课程：选项全灰、面板留空、报名入口不可点
        self.open("course.html", "course=MW-15")
        self.m["c15_options"] = page.evaluate(JS_OPTIONS)
        self.m["c15_panel"] = page.evaluate(JS_PANEL)

    # ---- 阶段 D：R5 校验、R6 三处状态、R7 重复被拒 ----
    def phase_d(self) -> None:
        page = self.page
        self.open("enroll.html")

        page.click("#submit-btn")
        page.wait_for_timeout(60)
        self.m["err_empty"] = page.evaluate(JS_ERRORS)
        self.m["count_after_empty"] = page.evaluate(JS_COUNT)

        page.fill("#field-name", "林小满2")
        page.fill("#field-phone", "12345")
        page.select_option("#field-session", "MW-01|周末班")
        page.select_option("#field-level", "零基础")
        page.click("#submit-btn")
        page.wait_for_timeout(60)
        self.m["err_mixed"] = page.evaluate(JS_ERRORS)

        # 姓名含全角数字：与半角同样被拦，提示文案一致
        page.fill("#field-name", "林小满１")
        page.click("#submit-btn")
        page.wait_for_timeout(60)
        self.m["err_wide"] = page.evaluate(JS_ERRORS)
        self.m["count_after_wide"] = page.evaluate(JS_COUNT)

        page.fill("#field-name", "林小满")
        page.click("#submit-btn")
        page.wait_for_timeout(60)
        self.m["err_phone"] = page.evaluate(JS_ERRORS)

        page.fill("#field-phone", "13800138000")
        page.select_option("#field-level", "")
        page.click("#submit-btn")
        page.wait_for_timeout(60)
        self.m["err_level"] = page.evaluate(JS_ERRORS)
        self.m["count_after_invalid"] = page.evaluate(JS_COUNT)

        page.select_option("#field-level", "零基础")
        page.click("#submit-btn")
        page.wait_for_timeout(60)
        self.m["ok1_notice"] = page.evaluate(JS_NOTICE)
        self.m["ok1_info"] = page.evaluate(JS_INFO)
        self.m["ok1_badge"] = page.evaluate(JS_BADGE)
        self.m["ok1_count"] = page.evaluate(JS_COUNT)

        self.open("course.html", "course=MW-01")
        self.m["ok1_panel"] = page.evaluate(JS_PANEL)
        self.m["ok1_options"] = page.evaluate(JS_OPTIONS)
        self.open("my.html")
        self.m["ok1_my"] = page.evaluate(JS_MY)

        self.open("enroll.html")
        page.fill("#field-name", "林小满")
        page.fill("#field-phone", "13800138000")
        page.select_option("#field-session", "MW-01|周末班")
        page.select_option("#field-level", "零基础")
        page.click("#submit-btn")
        page.wait_for_timeout(60)
        self.m["dup_notice"] = page.evaluate(JS_NOTICE)
        self.m["dup_count"] = page.evaluate(JS_COUNT)
        self.m["dup_badge"] = page.evaluate(JS_BADGE)
        self.open("course.html", "course=MW-01")
        self.m["dup_panel"] = page.evaluate(JS_PANEL)
        self.open("my.html")
        self.m["dup_my"] = page.evaluate(JS_MY)

        self.open("enroll.html")
        page.fill("#field-name", "周一木")
        page.fill("#field-phone", "13900139000")
        page.select_option("#field-session", "MW-01|周末班")
        page.select_option("#field-level", "做过简单手工")
        page.click("#submit-btn")
        page.wait_for_timeout(60)
        self.m["ok2_notice"] = page.evaluate(JS_NOTICE)
        self.m["ok2_count"] = page.evaluate(JS_COUNT)
        self.m["ok2_badge"] = page.evaluate(JS_BADGE)
        self.open("course.html", "course=MW-01")
        self.m["ok2_options"] = page.evaluate(JS_OPTIONS)
        self.m["ok2_panel"] = page.evaluate(JS_PANEL)

        # 该班期已报满时，同一手机号再提交：按重复报名处理，而不是售罄
        full_before = page.evaluate(JS_COUNT)
        full_result = page.evaluate(
            JS_STORE_ADD,
            {
                "name": "林小满",
                "phone": "13800138000",
                "courseId": "MW-01",
                "session": "周末班",
                "level": "零基础",
            },
        )
        full_after = page.evaluate(JS_COUNT)
        self.m["full_dup"] = {"result": full_result, "before": full_before, "after": full_after}

        self.open("enroll.html")
        page.fill("#field-name", "林小满")
        page.fill("#field-phone", "13800138000")
        page.select_option("#field-session", "MW-01|平日班")
        page.select_option("#field-level", "零基础")
        page.click("#submit-btn")
        page.wait_for_timeout(60)
        self.m["ok3_notice"] = page.evaluate(JS_NOTICE)
        self.m["ok3_count"] = page.evaluate(JS_COUNT)

    # ---- 阶段 E：收尾再打开四页 ----
    def phase_e(self) -> None:
        page = self.page
        badges = {}
        self.open("index.html")
        badges["index"] = page.evaluate(JS_BADGE)
        self.open("course.html", "course=MW-01")
        badges["course"] = page.evaluate(JS_BADGE)
        self.open("enroll.html")
        badges["enroll"] = page.evaluate(JS_BADGE)
        self.open("my.html")
        badges["my"] = page.evaluate(JS_BADGE)
        self.m["badges_e"] = badges
        self.m["final_my"] = page.evaluate(JS_MY)
        self.m["my_layout_records"] = page.evaluate(JS_LAYOUT)


# --------------------------------------------------------------------------
# 判据评估（每条判据一个函数，异常只影响它自己）
# --------------------------------------------------------------------------
def evaluate(run: ModeRun) -> None:
    rows = run.rows
    courses = run.courses
    m = run.m

    def v1() -> None:
        layouts = {
            "index": m["index_layout"],
            "course": m["c1_layout"],
            "enroll": m["enroll_layout"],
            "my": m["my_layout"],
            "my-有记录": m["my_layout_records"],
        }
        sws = []
        cws = []
        shell_widths = []
        for name, layout in layouts.items():
            sws.append(layout["sw"])
            cws.append(layout["cw"])
            shell_widths.append(layout["shellW"] or 0)
            run.check("V1", layout["sw"] <= layout["cw"], "%s 页横向溢出" % name)
            run.check(
                "V1",
                layout["shellW"] is not None and abs(layout["shellW"] - SHELL_W) <= TOL,
                "%s 页内容区宽度不是 %d" % (name, SHELL_W),
            )
        cards = m["index_layout"]["cards"]
        run.check("V1", len(cards) == 18, "列表页卡片 %d 张" % len(cards))
        for i in range(len(cards)):
            for j in range(i + 1, len(cards)):
                if rects_overlap(cards[i], cards[j]):
                    run.fail("V1", "卡片 %s 与 %s 相交" % (cards[i]["id"], cards[j]["id"]))
        for card in cards:
            run.check("V1", abs(card["w"] - CARD_W) <= TOL, "卡片 %s 宽度不是 %d" % (card["id"], CARD_W))
            run.check("V1", card["sh"] <= card["ch"], "卡片 %s 内容溢出" % card["id"])
        ordered = sorted(cards, key=lambda c: (round(c["y"], 1), round(c["x"], 1)))
        grid_rows = [ordered[i : i + COLS] for i in range(0, len(ordered), COLS)]
        for group in grid_rows:
            run.check("V1", len(group) == COLS, "有一行不是 %d 张卡片" % COLS)
            for card in group:
                run.check("V1", abs(card["y"] - group[0]["y"]) <= TOL, "同一行顶边不齐")
            for k in range(len(group) - 1):
                gap = group[k + 1]["x"] - (group[k]["x"] + group[k]["w"])
                run.check("V1", abs(gap - GAP) <= TOL, "列间距不是 %d" % GAP)
        for k in range(len(grid_rows) - 1):
            upper = grid_rows[k]
            lower = grid_rows[k + 1]
            gap = lower[0]["y"] - (upper[0]["y"] + upper[0]["h"])
            run.check("V1", abs(gap - GAP) <= TOL, "行间距不是 %d" % GAP)
            m["v1_gap_y"] = gap
        if grid_rows and len(grid_rows[0]) > 1:
            m["v1_gap_x"] = grid_rows[0][1]["x"] - (grid_rows[0][0]["x"] + grid_rows[0][0]["w"])
        m["v1_shell"] = max(shell_widths) if shell_widths else 0
        m["v1_card_w"] = cards[0]["w"] if cards else 0
        m["v1_cols"] = len(grid_rows[0]) if grid_rows else 0
        m["v1_cards"] = len(cards)
        m["v1_my_sw"] = m["my_layout_records"]["sw"]
        m["v1_my_cw"] = m["my_layout_records"]["cw"]
        m["v1_sw"] = max(sws)
        m["v1_cw"] = max(cws)
        m["v1_rows"] = len(grid_rows)

    def v2() -> None:
        option_sets = [("MW-01", m["c1_options"]), ("MW-02", m["c2_options"])]
        option_count = 0
        sold_out_seen = 0
        opacity = None
        for code, options in option_sets:
            for option in options:
                option_count += 1
                for text in option["texts"]:
                    run.check(
                        "V2",
                        inside(text, option["box"]),
                        "%s %s 选项文字溢出选项框" % (code, option["session"]),
                    )
                    run.check(
                        "V2",
                        text["lh"] == OPTION_LH,
                        "%s %s 选项文字行高不是 %s" % (code, option["session"], OPTION_LH),
                    )
                run.check(
                    "V2",
                    option["lh"] == OPTION_LH,
                    "%s %s 选项行高不是 %s" % (code, option["session"], OPTION_LH),
                )
                if option["disabled"]:
                    sold_out_seen += 1
                    opacity = option["opacity"]
                    run.check("V2", option["opacity"] < 1, "%s %s 售罄选项没有灰显" % (code, option["session"]))
        run.check("V2", option_count == 4, "详情页选项 %d 个" % option_count)
        run.check("V2", sold_out_seen >= 1, "没有量到售罄选项")
        m["v2_options"] = option_count
        m["v2_soldout"] = sold_out_seen
        m["v2_opacity"] = opacity if opacity is not None else 0.0

    def v3() -> None:
        badge_count = 0
        for group in ("badges_a", "badges_e"):
            for name, badge in m[group].items():
                badge_count += 1
                if not badge:
                    run.fail("V3", "%s 页没有计数徽标" % name)
                    continue
                inner = {"x": badge["x"], "y": badge["y"], "w": badge["w"], "h": badge["h"]}
                outer = {"x": badge["bx"], "y": badge["by"], "w": badge["bw"], "h": badge["bh"]}
                run.check("V3", inside(inner, outer), "%s 页徽标文字超出徽标框" % name)
        m["v3_badges"] = badge_count

        error_checks = 0
        for entry in m["err_empty"]:
            if entry["hidden"]:
                run.fail("V3", "%s 错误提示没有显示" % entry["id"])
                continue
            error_checks += 1
            run.check("V3", inside(entry["err"], entry["field"]), "%s 错误提示超出字段容器" % entry["id"])
            run.check("V3", not rects_overlap(entry["err"], entry["input"]), "%s 错误提示压住输入框" % entry["id"])
        m["v3_errors"] = error_checks

        notice = m["ok1_notice"]
        run.check("V3", not notice["hidden"], "成功提示条没有显示")
        run.check("V3", inside(notice["t"], notice["n"]), "提示条文字超出提示条框")

        empty_checks = 0
        max_offset = 0.0
        for label, state in (("我的报名", m["my_empty"]), ("列表", m["list_empty"])):
            if not state:
                run.fail("V3", "%s 空状态没有显示" % label)
                continue
            empty_checks += 1
            box = state["box"]
            for ink in state["inks"]:
                run.check("V3", inside(ink, box), "%s 空状态文字超出容器" % label)
                offset = abs((ink["x"] + ink["w"] / 2) - (box["x"] + box["w"] / 2))
                max_offset = max(max_offset, offset)
                run.check("V3", offset <= 1.0, "%s 空状态文字没有水平居中" % label)
        m["v3_empty"] = empty_checks
        m["v3_offset"] = max_offset

    def f1() -> None:
        for track, available, state in m["combos"]:
            expected = [
                c["course_id"]
                for c in courses
                if (not track or c["track"] == track) and (not available or c["has_seat"])
            ]
            got = [card["id"] for card in state["cards"]]
            label = "%s+%s" % (track or "全部方向", "有余位" if available else "不限余位")
            run.check("F1", got == expected, "筛选「%s」卡片集合不符" % label)
            run.check("F1", state["hit"] == "命中 %d 门课" % len(expected), "筛选「%s」命中门数不符" % label)
        expected_start = [
            c["course_id"] for c in sorted(courses, key=lambda c: (c["earliest"], c["course_id"]))
        ]
        expected_seats = [
            c["course_id"] for c in sorted(courses, key=lambda c: (-c["total"], c["course_id"]))
        ]
        got_start = [card["id"] for card in m["sort_start"]["cards"]]
        got_seats = [card["id"] for card in m["sort_seats"]["cards"]]
        run.check("F1", got_start == expected_start, "按开课日排序后的顺序不符")
        run.check("F1", got_seats == expected_seats, "按余位排序后的顺序不符")
        run.check("F1", m["sort_start"]["hit"] == "命中 18 门课", "排序后命中门数变了")
        m["f1_combos"] = len(m["combos"])

    def f2() -> None:
        weekend = find_row(rows, "MW-01", "周末班")
        weekday = find_row(rows, "MW-01", "平日班")
        for key, row in (("c1_weekday", weekday), ("c1_weekend", weekend)):
            panel = m[key]
            run.check("F2", panel["date"] == row["start_date"], "%s 面板开课日不符" % row["session"])
            run.check("F2", panel["price"] == yuan(eff_price(row)), "%s 面板学费不符" % row["session"])
            run.check("F2", panel["seats"] == str(remain(row)), "%s 面板余位不符" % row["session"])
        run.check(
            "F2",
            m["c1_weekday"]["price"] != m["c1_weekend"]["price"]
            and m["c1_weekday"]["seats"] != m["c1_weekend"]["seats"],
            "切换班期后面板取值没有变化",
        )
        run.check("F2", m["c1_before"]["seats"] == m["c1_weekend"]["seats"], "默认选中的班期不是周末班")
        run.check("F2", m["c1_before"]["outline"] == weekend["outline"].split("|"), "详情页大纲与 CSV 不符")

        sold = [o for o in m["c2_options"] if o["session"] == "平日班"][0]
        after = [o for o in m["c2_options_after"] if o["session"] == "平日班"][0]
        kept = [o for o in m["c2_options_after"] if o["session"] == "周末班"][0]
        run.check("F2", sold["disabled"], "售罄的平日班选项没有 disabled")
        run.check(
            "F2",
            after["checked"] == "false" and kept["checked"] == "true",
            "点击售罄选项后选中状态变了",
        )
        run.check("F2", m["c2_panel_after"] == m["c2_panel"], "点击售罄选项后面板取值变了")
        run.check(
            "F2",
            m["c2_panel"]["seats"] == str(remain(find_row(rows, "MW-02", "周末班"))),
            "MW-02 面板余位不符",
        )

        api = m["sold_out_api"]
        run.check("F2", api["result"].get("ok") is False, "接口报名售罄班期没有被拒绝")
        run.check("F2", api["result"].get("code") == "SOLD_OUT", "接口报名售罄班期返回码不是 SOLD_OUT")
        run.check("F2", api["before"] == api["after"], "接口报名售罄班期后记录条数变了")

        full = [o for o in m["ok2_options"] if o["session"] == "周末班"][0]
        run.check("F2", full["disabled"], "报满后周末班选项没有变成 disabled")

        sold_all = m["c15_options"]
        panel15 = m["c15_panel"]
        run.check("F2", len(sold_all) == 2, "MW-15 班期选项不是 2 个")
        run.check("F2", all(o["disabled"] for o in sold_all), "MW-15 两个班期没有都 disabled")
        run.check(
            "F2",
            panel15["date"] == "—" and panel15["price"] == "—" and panel15["seats"] == "—",
            "MW-15 面板三处不是「—」",
        )
        run.check(
            "F2",
            panel15["linkHref"] is None and panel15["linkText"] == "本期已满",
            "MW-15 报名入口不是「本期已满」或仍可点",
        )
        run.check("F2", "is-disabled" in panel15["linkClass"], "MW-15 报名入口没有禁用样式")
        m["f2"] = {
            "weekend": m["c1_weekend"],
            "weekday": m["c1_weekday"],
            "sold_disabled": sold["disabled"],
            "api_code": m["sold_out_api"]["result"].get("code"),
            "full_disabled": full["disabled"],
            "c15_disabled": all(o["disabled"] for o in sold_all),
            "c15_panel": (panel15["date"], panel15["price"], panel15["seats"]),
            "c15_link": panel15["linkText"],
            "c15_href": panel15["linkHref"],
        }

    def f3() -> None:
        def error_map(entries):
            return {e["id"]: (not e["hidden"]) for e in entries}

        keywords = {"err-name": "姓名", "err-phone": "手机号", "err-session": "班期", "err-level": "基础程度"}

        def check_texts(entries):
            for entry in entries:
                if entry["hidden"]:
                    continue
                keyword = keywords[entry["id"]]
                run.check(
                    "F3",
                    keyword in entry["text"],
                    "%s 提示文案不含「%s」" % (entry["id"], keyword),
                )

        for snapshot in ("err_empty", "err_mixed", "err_wide", "err_phone", "err_level"):
            check_texts(m[snapshot])

        empty_map = error_map(m["err_empty"])
        run.check(
            "F3",
            empty_map == {"err-name": True, "err-phone": True, "err-session": True, "err-level": True},
            "空表单提交没有四栏都报错",
        )
        run.check("F3", m["count_after_empty"] == 0, "空表单提交后记录条数变了")
        mixed_map = error_map(m["err_mixed"])
        run.check(
            "F3",
            mixed_map == {"err-name": True, "err-phone": True, "err-session": False, "err-level": False},
            "姓名含数字、手机号错误时提示不符",
        )
        wide_map = error_map(m["err_wide"])
        run.check(
            "F3",
            wide_map == {"err-name": True, "err-phone": True, "err-session": False, "err-level": False},
            "姓名含全角数字、手机号错误时提示不符",
        )
        half_text = [e["text"] for e in m["err_mixed"] if e["id"] == "err-name"][0]
        wide_text = [e["text"] for e in m["err_wide"] if e["id"] == "err-name"][0]
        run.check("F3", wide_text == half_text, "姓名含全角数字时的提示文案与半角不一致")
        run.check("F3", m["count_after_wide"] == 0, "姓名含全角数字提交后记录条数变了")
        phone_map = error_map(m["err_phone"])
        run.check(
            "F3",
            phone_map == {"err-name": False, "err-phone": True, "err-session": False, "err-level": False},
            "只错手机号时提示不符",
        )
        level_map = error_map(m["err_level"])
        run.check(
            "F3",
            level_map == {"err-name": False, "err-phone": False, "err-session": False, "err-level": True},
            "只漏基础程度时提示不符",
        )
        run.check("F3", m["count_after_invalid"] == 0, "不合规提交后记录条数变了")

        weekend = find_row(rows, "MW-01", "周末班")
        run.check("F3", m["ok1_notice"]["cls"] == "notice is-ok", "合法提交没有成功提示")
        run.check("F3", "报名成功" in m["ok1_notice"]["text"], "成功提示文案不符")
        run.check("F3", m["ok1_badge"]["text"] == "1", "报名后页头计数不是 1")
        run.check("F3", m["ok1_count"] == 1, "报名后记录条数不是 1")
        run.check("F3", "余位 %d" % (remain(weekend) - 1) in m["ok1_info"], "报名页说明行余位没有减一")
        run.check("F3", m["ok1_panel"]["seats"] == str(remain(weekend) - 1), "详情页余位没有减一")
        record = m["ok1_my"]["rows"][0] if m["ok1_my"]["rows"] else []
        run.check(
            "F3",
            record[:8]
            == [
                "1",
                weekend["title"],
                "周末班",
                weekend["start_date"],
                yuan(eff_price(weekend)),
                "林小满",
                "13800138000",
                "零基础",
            ],
            "我的报名记录字段不符",
        )
        run.check("F3", m["ok1_my"]["emptyHidden"] is True, "有记录时空状态仍然显示")
        run.check("F3", m["ok1_my"]["recordsHidden"] is False, "有记录时记录表没有显示")

        run.check("F3", m["dup_notice"]["cls"] == "notice is-error", "重复报名没有错误提示")
        run.check("F3", "已报名本班期" in m["dup_notice"]["text"], "重复报名提示文案不符")
        run.check("F3", m["dup_count"] == 1 and m["dup_badge"]["text"] == "1", "重复报名后计数变了")
        run.check("F3", m["dup_panel"]["seats"] == m["ok1_panel"]["seats"], "重复报名后余位变了")
        run.check("F3", len(m["dup_my"]["rows"]) == 1, "重复报名后记录条数变了")

        run.check("F3", m["ok2_notice"]["cls"] == "notice is-ok", "另一手机号报同一班期失败")
        run.check("F3", m["ok2_count"] == 2, "另一手机号报名后记录条数不是 2")
        run.check("F3", m["ok3_notice"]["cls"] == "notice is-ok", "同一手机号报另一班期失败")
        run.check("F3", m["ok3_count"] == 3, "同一手机号报另一班期后记录条数不是 3")

        full_dup = m["full_dup"]
        run.check(
            "F3",
            full_dup["result"].get("code") == "DUPLICATE",
            "报满后同一手机号再提交没有按重复报名处理",
        )
        run.check(
            "F3",
            "已报名本班期" in full_dup["result"].get("message", ""),
            "报满后重复提交的提示文案不符",
        )
        run.check("F3", full_dup["before"] == full_dup["after"], "报满后重复提交改了记录条数")
        m["f3"] = {
            "empty": sum(1 for e in m["err_empty"] if not e["hidden"]),
            "mixed": sum(1 for e in m["err_mixed"] if not e["hidden"]),
            "phone": sum(1 for e in m["err_phone"] if not e["hidden"]),
            "level": sum(1 for e in m["err_level"] if not e["hidden"]),
            "ok1": (m["ok1_badge"]["text"], m["ok1_panel"]["seats"], m["ok1_count"]),
            "dup": (m["dup_badge"]["text"], m["dup_panel"]["seats"], m["dup_count"]),
            "ok2": m["ok2_count"],
            "ok3": m["ok3_count"],
            "full_code": full_dup["result"].get("code"),
        }

    def f4() -> None:
        for track, available, state in m["combos"]:
            if track == "修缮翻新" and available:
                run.check("F4", state["gridHidden"] is True, "命中 0 门时卡片栅格没有隐藏")
                run.check("F4", state["emptyHidden"] is False, "命中 0 门时空状态没有显示")
                run.check("F4", len(state["cards"]) == 0, "命中 0 门时仍有卡片")
        empty_state = m["list_empty"]
        run.check("F4", bool(empty_state), "列表页空状态没有量到")
        if empty_state:
            run.check("F4", "重置筛选" in empty_state["actions"], "列表空状态没有重置筛选按钮")
        my_state = m["my_state"]
        run.check("F4", my_state["emptyHidden"] is False, "我的报名空状态没有显示")
        run.check("F4", my_state["recordsHidden"] is True, "无记录时记录表没有隐藏")
        run.check("F4", len(my_state["rows"]) == 0, "无记录时记录表有行")
        my_empty = m["my_empty"]
        run.check("F4", bool(my_empty), "我的报名空状态没有量到")
        if my_empty:
            run.check(
                "F4",
                "去课程列表" in my_empty["actions"],
                "我的报名空状态没有「去课程列表」入口",
            )
        m["f4_errors"] = len(run.errors)
        m["f4_requests"] = len(run.requests)
        external = [u for u in run.requests if not run.allowed(u)]
        m["f4_external"] = len(external)
        run.check("F4", not run.errors, "有 %d 个 console error 或页面异常" % len(run.errors))
        run.check("F4", not external, "有 %d 个对外请求" % len(external))

    def q1() -> None:
        card_state = m["index_cards"]
        run.check("Q1", len(card_state["cards"]) == 18, "默认列表不是 18 张卡片")
        by_id = {c["course_id"]: c for c in courses}
        matched = 0
        for card in card_state["cards"]:
            course = by_id.get(card["id"])
            if not course:
                run.fail("Q1", "卡片 %s 不在 CSV 里" % card["id"])
                continue
            run.check("Q1", card["title"] == course["title"], "卡片 %s 标题不符" % card["id"])
            run.check("Q1", card["track"] == course["track"], "卡片 %s 方向不符" % card["id"])
            run.check(
                "Q1",
                card["metas"][0] == "最早开课日 " + course["earliest"],
                "卡片 %s 最早开课日不符" % card["id"],
            )
            run.check(
                "Q1",
                card["metas"][1] == "余位合计 %d" % course["total"],
                "卡片 %s 余位合计不符" % card["id"],
            )
            expected_chips = ["%s 余 %d" % (s["session"], remain(s)) for s in course["sessions"]]
            run.check("Q1", card["chips"] == expected_chips, "卡片 %s 班期余位不符" % card["id"])
            if (
                card["title"] == course["title"]
                and card["track"] == course["track"]
                and card["metas"][0] == "最早开课日 " + course["earliest"]
                and card["metas"][1] == "余位合计 %d" % course["total"]
                and card["chips"] == expected_chips
            ):
                matched += 1
        for _track, _available, state in m["combos"]:
            run.check("Q1", state["hit"] == "命中 %d 门课" % len(state["cards"]), "命中门数与卡片张数不一致")
        start_dates = [card["metas"][0].replace("最早开课日 ", "") for card in m["sort_start"]["cards"]]
        totals = [int(card["metas"][1].replace("余位合计 ", "")) for card in m["sort_seats"]["cards"]]
        run.check("Q1", start_dates == sorted(start_dates), "按开课日排序后日期序列不是非降")
        run.check("Q1", totals == sorted(totals, reverse=True), "按余位排序后余位序列不是非增")
        m["q1"] = {
            "cards": len(card_state["cards"]),
            "matched": matched,
            "combos": len(m["combos"]),
            "start_first": start_dates[0] if start_dates else "",
            "start_last": start_dates[-1] if start_dates else "",
            "total_first": totals[0] if totals else 0,
            "total_last": totals[-1] if totals else 0,
        }

    def q2() -> None:
        data_rows = m["data_rows"]
        run.check("Q2", len(data_rows) == 36, "页面数据 %d 行" % len(data_rows))
        for index, row in enumerate(rows):
            if index >= len(data_rows):
                break
            page_row = data_rows[index]
            for key in FIELDS:
                if page_row.get(key) != row[key]:
                    run.fail("Q2", "页面数据第 %d 行 %s 与 CSV 不符" % (index + 1, key))
                    break

        options = m["enroll_options"]
        run.check("Q2", len(options) == 36, "报名页班期选项 %d 个" % len(options))
        early_bird_checked = 0
        sold_out_checked = 0
        for option in options:
            parts = option["value"].split("|")
            if len(parts) != 2:
                run.fail("Q2", "选项值 %s 无法解析" % option["value"])
                continue
            row = find_row(rows, parts[0], parts[1])
            left = remain(row)
            price = eff_price(row)
            expected_group = "%s（%s）" % (row["title"], row["track"])
            expected_text = "%s｜%s｜%s｜余位 %d" % (
                row["session"],
                row["start_date"],
                yuan(price),
                left,
            )
            run.check("Q2", option["group"] == expected_group, "选项分组标题不符：%s" % row["title"])
            run.check(
                "Q2",
                option["text"] == expected_text,
                "选项文本不符：%s %s" % (row["title"], row["session"]),
            )
            run.check(
                "Q2",
                option["disabled"] == (left == 0),
                "选项禁用状态不符：%s %s" % (row["title"], row["session"]),
            )
            if row["session"] == "周末班" and row["early_bird"] == 1:
                early_bird_checked += 1
                run.check("Q2", price == early_price(row["price_cents"]), "早鸟学费不符：%s" % row["title"])
                run.check("Q2", price != row["price_cents"], "早鸟学费没有打折：%s" % row["title"])
            else:
                run.check("Q2", price == row["price_cents"], "非早鸟学费不符：%s" % row["title"])
            if left == 0:
                sold_out_checked += 1
        run.check("Q2", early_bird_checked == 8, "早鸟班期 %d 个" % early_bird_checked)
        run.check("Q2", sold_out_checked == 11, "售罄班期 %d 个" % sold_out_checked)

        for code, key in (("MW-01", "c1_options"), ("MW-02", "c2_options")):
            for option in m[key]:
                row = find_row(rows, code, option["session"])
                left = remain(row)
                run.check(
                    "Q2",
                    option["disabled"] == (left == 0),
                    "%s %s 详情页选项禁用状态不符" % (code, option["session"]),
                )
                price_text = [t["text"] for t in option["texts"] if t["text"].startswith("¥")]
                run.check(
                    "Q2",
                    price_text == [yuan(eff_price(row))],
                    "%s %s 详情页选项学费不符" % (code, option["session"]),
                )
                seats_text = [t["text"] for t in option["texts"] if t["text"].startswith("余位")]
                run.check(
                    "Q2",
                    seats_text == ["余位 %d" % left],
                    "%s %s 详情页选项余位不符" % (code, option["session"]),
                )
        m["q2_early"] = early_bird_checked
        m["q2_soldout"] = sold_out_checked

    def q3() -> None:
        weekend = find_row(rows, "MW-01", "周末班")
        before = (
            m["c1_before"]["seats"],
            len(m["my_state"]["rows"]),
            m["badges_a"]["course"]["text"],
        )
        after = (
            m["ok1_panel"]["seats"],
            len(m["ok1_my"]["rows"]),
            m["ok1_badge"]["text"],
        )
        dup = (
            m["dup_panel"]["seats"],
            len(m["dup_my"]["rows"]),
            m["dup_badge"]["text"],
        )
        ok2_option = [o for o in m["ok2_options"] if o["session"] == "周末班"][0]
        ok2_seats = [t["text"] for t in ok2_option["texts"] if t["text"].startswith("余位")][0]
        ok2 = (ok2_seats.replace("余位 ", ""), m["ok2_count"], m["ok2_badge"]["text"])

        run.check("Q3", before[0] == str(remain(weekend)), "报名前余位不是 seats 减 enrolled")
        run.check("Q3", before[1] == 0 and before[2] == "0", "报名前记录与计数不是 0")
        run.check("Q3", after[0] == str(remain(weekend) - 1), "报名一次后余位没有减一")
        run.check("Q3", after[1] == 1 and after[2] == "1", "报名一次后记录或计数不是 1")
        run.check("Q3", dup == after, "重复报名被拒后三处数值变了")
        run.check("Q3", ok2[0] == str(remain(weekend) - 2), "第二人报名后余位没有再减一")
        run.check("Q3", ok2[1] == 2 and ok2[2] == "2", "第二人报名后记录或计数不是 2")
        m["q3"] = {"before": before, "after": after, "dup": dup, "ok2": ok2}

    for cid, fn in (
        ("V1", v1),
        ("V2", v2),
        ("V3", v3),
        ("F1", f1),
        ("F2", f2),
        ("F3", f3),
        ("F4", f4),
        ("Q1", q1),
        ("Q2", q2),
        ("Q3", q3),
    ):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            run.fail(cid, "评估中断（%s）" % type(exc).__name__)


def summarize(run: ModeRun) -> dict[str, tuple[bool, str]]:
    m = run.m

    def build(cid: str, text: str) -> tuple[bool, str]:
        if run.fails[cid]:
            return False, "；".join(run.fails[cid][:3])
        return True, text

    out: dict[str, tuple[bool, str]] = {}
    out["V1"] = build(
        "V1",
        "四页 scrollWidth 最大 %d、clientWidth 最大 %d；我的报名有记录时 scrollWidth=%d、clientWidth=%d；"
        "内容区宽实测 %.0f；卡片 %d 张两两不相交，%d 行 × %d 列，列宽实测 %.0f、列间距实测 %.0f、行间距实测 %.0f；卡片内容无溢出"
        % (
            m.get("v1_sw", -1),
            m.get("v1_cw", -1),
            m.get("v1_my_sw", -1),
            m.get("v1_my_cw", -1),
            m.get("v1_shell", 0),
            m.get("v1_cards", 0),
            m.get("v1_rows", 0),
            m.get("v1_cols", 0),
            m.get("v1_card_w", 0),
            m.get("v1_gap_x", 0),
            m.get("v1_gap_y", 0),
        ),
    )
    out["V2"] = build(
        "V2",
        "选项 %d 个：文字全部落在选项框内，行高均为 %s；售罄选项 disabled 且 opacity=%.2f"
        % (m.get("v2_options", 0), OPTION_LH, m.get("v2_opacity", 0.0)),
    )
    out["V3"] = build(
        "V3",
        "徽标 %d 处文字在徽标框内；错误提示 %d 条在字段容器内且不压输入框；提示条文字在框内；空状态 %d 处文字居中（最大偏差 %.2fpx）"
        % (
            m.get("v3_badges", 0),
            m.get("v3_errors", 0),
            m.get("v3_empty", 0),
            m.get("v3_offset", 0.0),
        ),
    )
    out["F1"] = build(
        "F1",
        "筛选 %d 组卡片集合与命中门数都与 CSV 重算一致；按开课日、按余位排序后的顺序正确，命中门数不变"
        % m.get("f1_combos", 0),
    )
    f2 = m.get("f2")
    if f2:
        out["F2"] = build(
            "F2",
            "周末班 开课日=%s 学费=%s 余位=%s；平日班 开课日=%s 学费=%s 余位=%s；售罄平日班 disabled=%s、脚本点击后选中不变；"
            "接口报名售罄班期返回 %s；报满后周末班 disabled=%s；MW-15 两个班期 disabled=%s、面板 %s/%s/%s、报名入口「%s」href=%s"
            % (
                f2["weekend"]["date"],
                f2["weekend"]["price"],
                f2["weekend"]["seats"],
                f2["weekday"]["date"],
                f2["weekday"]["price"],
                f2["weekday"]["seats"],
                str(f2["sold_disabled"]).lower(),
                f2["api_code"],
                str(f2["full_disabled"]).lower(),
                str(f2["c15_disabled"]).lower(),
                f2["c15_panel"][0],
                f2["c15_panel"][1],
                f2["c15_panel"][2],
                f2["c15_link"],
                "无" if f2["c15_href"] is None else f2["c15_href"],
            ),
        )
    else:
        out["F2"] = build("F2", "未取得班期联动的实测值")
    f3 = m.get("f3")
    if f3:
        out["F3"] = build(
            "F3",
            "空表单 %d 栏报错、姓名含数字加手机号错误 %d 栏、只错手机号 %d 栏、只漏基础程度 %d 栏（文案均含对应字段名）；"
            "报名后计数=%s 余位=%s 记录=%d；重复被拒后计数=%s 余位=%s 记录=%d；另一手机号同班期后记录=%d；"
            "同一手机号另一班期后记录=%d；报满后同一手机号再提交返回 %s"
            % (
                f3["empty"],
                f3["mixed"],
                f3["phone"],
                f3["level"],
                f3["ok1"][0],
                f3["ok1"][1],
                f3["ok1"][2],
                f3["dup"][0],
                f3["dup"][1],
                f3["dup"][2],
                f3["ok2"],
                f3["ok3"],
                f3["full_code"],
            ),
        )
    else:
        out["F3"] = build("F3", "未取得报名流程的实测值")
    out["F4"] = build(
        "F4",
        "列表命中 0 门时空状态可见并带重置按钮；我的报名无记录时空状态可见并带「去课程列表」入口；"
        "console error %d 个、对外请求 %d 个"
        % (m.get("f4_errors", 0), m.get("f4_external", 0)),
    )
    q1 = m.get("q1")
    if q1:
        out["Q1"] = build(
            "Q1",
            "卡片 %d 张，其中 %d 张的最早开课日、余位合计、班期余位与 CSV 一致；%d 组筛选命中门数与卡片张数一致；"
            "按开课日排序后日期 %s…%s 非降；按余位排序后余位合计 %d…%d 非增"
            % (
                q1["cards"],
                q1["matched"],
                q1["combos"],
                q1["start_first"],
                q1["start_last"],
                q1["total_first"],
                q1["total_last"],
            ),
        )
    else:
        out["Q1"] = build("Q1", "未取得列表页的实测值")
    out["Q2"] = build(
        "Q2",
        "页面数据 36 行与 CSV 逐行一致；36 个班期选项的课程、班期、开课日、学费、余位与 CSV 逐行一致；早鸟 %d 个班期按 85%% 四舍五入到分；售罄 %d 个班期禁用且显示余位 0"
        % (m.get("q2_early", 0), m.get("q2_soldout", 0)),
    )
    q3 = m.get("q3")
    if q3:
        out["Q3"] = build(
            "Q3",
            "报名前余位 %s、记录 %d、计数 %s；报名一次后余位 %s、记录 %d、计数 %s；重复被拒后余位 %s、记录 %d、计数 %s；第二人报名后余位 %s、记录 %d、计数 %s"
            % (
                q3["before"][0], q3["before"][1], q3["before"][2],
                q3["after"][0], q3["after"][1], q3["after"][2],
                q3["dup"][0], q3["dup"][1], q3["dup"][2],
                q3["ok2"][0], q3["ok2"][1], q3["ok2"][2],
            ),
        )
    else:
        out["Q3"] = build("Q3", "未取得报名前后的数值")
    return out


def run_mode(browser, mode: str, base: str, rows: list[dict], courses: list[dict], report: Report) -> None:
    run = ModeRun(mode, base, rows, courses)
    context = browser.new_context(viewport=VIEWPORT)
    page = context.new_page()
    run.attach(page)
    try:
        for phase in (run.phase_a, run.phase_b, run.phase_c, run.phase_d, run.phase_e):
            try:
                phase()
            except Exception as exc:  # noqa: BLE001
                for cid in CRITERIA:
                    run.fail(cid, "流程在 %s 阶段中断（%s）" % (phase.__name__, type(exc).__name__))
                break
        evaluate(run)
        results = summarize(run)
    except Exception as exc:  # noqa: BLE001
        results = {
            cid: (False, "流程异常（%s）" % type(exc).__name__) for cid in CRITERIA
        }
    finally:
        context.close()
    for cid in CRITERIA:
        ok, text = results[cid]
        report.add(cid, run.label, ok, text)


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002
        return


def start_server() -> tuple[ThreadingHTTPServer, str]:
    handler = partial(QuietHandler, directory=str(REF))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[0], server.server_address[1]
    return server, "http://%s:%d" % (host, port)


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    except Exception:  # noqa: BLE001
        pass

    report = Report()
    try:
        rows = load_rows()
        courses = build_courses(rows)
    except Exception as exc:  # noqa: BLE001
        print("读不到 02-inputs/schedule.csv（%s），无法判定。" % type(exc).__name__)
        return 1

    try:
        check_structure(report, rows, courses)
    except Exception as exc:  # noqa: BLE001
        for cid in ("S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9"):
            report.add(cid, "", False, "结构检查异常（%s）" % type(exc).__name__)

    try:
        from playwright.sync_api import sync_playwright

        playwright_ok = True
    except Exception:  # noqa: BLE001
        playwright_ok = False

    if not playwright_ok:
        for cid in CRITERIA:
            report.add(cid, "未执行", False, "未检测到 Playwright，浏览器流程未执行")
    else:
        server = None
        try:
            server, base = start_server()
            with sync_playwright() as play:
                browser = play.chromium.launch(headless=True)
                try:
                    run_mode(browser, "file", "", rows, courses, report)
                    run_mode(browser, "static", base, rows, courses, report)
                finally:
                    browser.close()
        except Exception as exc:  # noqa: BLE001
            for cid in CRITERIA:
                report.add(cid, "浏览器", False, "浏览器流程异常（%s）" % type(exc).__name__)
        finally:
            if server is not None:
                server.shutdown()
                server.server_close()

    print("木作周末 · 判定输出（判据 10 条：视觉 3 / 功能 4 / 定量 3；结构断言 9 条）")
    for line in report.lines():
        print(line)
    total, passed, failed = report.counts()
    print("汇总：断言 %d 条，PASS %d，FAIL %d" % (total, passed, failed))
    print("RESULT: %s" % ("PASS" if failed == 0 else "FAIL"))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
