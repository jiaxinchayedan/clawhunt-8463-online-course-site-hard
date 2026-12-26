#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""木作周末（虚构品牌）素材与数据生成器。

本脚本按固定参数表 + 固定种子生成：

    task/02-inputs/schedule.csv            36 个数据行（18 门课 × 周末班/平日班）
    task/02-inputs/images/MW-XX.svg        18 张课程封面，每门课一个专属主体图案
    task/02-inputs/参考图-列表页.svg        列表页设计参考图（自绘，版式与成品一致）
    task/03-reference/src/schedule_data.js 由上面这份 CSV 与这些封面生成

全部课程、讲师、价格、班期均为虚构，不含真实机构、真实人物、商标或凭证。
不联网、不依赖第三方库；同一份代码在任意机器上产出逐字节相同的文件。

用法（在仓库根目录）：

    python task/tools/gen_woodshop_assets.py            # 全量重新生成
    python task/tools/gen_woodshop_assets.py --data-only # 只从磁盘上的 CSV 与封面重新生成 schedule_data.js
    python task/tools/gen_woodshop_assets.py --check     # 不写文件，核对磁盘文件与脚本输出是否逐字节一致
"""
from __future__ import annotations

import argparse
import base64
import csv
import io
import json
import random
import sys
from datetime import date, timedelta
from pathlib import Path

SEED = 20261226
TASK_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = TASK_DIR.parent
CSV_REL = "02-inputs/schedule.csv"
IMG_REL_DIR = "02-inputs/images"
REF_REL = "02-inputs/参考图-列表页.svg"
DATA_JS_REL = "03-reference/src/schedule_data.js"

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

# 基准周六：所有周末班从这一天起按周偏移，平日班取同一周的周三（早 3 天）。
BASE_SATURDAY = date(2027, 2, 6)

# 固定参数表：18 门课。price_cents 单位是分。
# sold_out 里的班期直接报满（enrolled = seats）；其余班期的 enrolled 由固定种子生成。
COURSES = [
    dict(
        code="MW-01", title="榫卯小凳三日成", track="家具制作",
        weekday_price=128000, weekend_price=156000, weekday_seats=12, weekend_seats=10,
        sold_out=(), early_bird=True, offset_weeks=5,
        outline="第1课 图纸放样与木料配比|第2课 锯切与直角基准|第3课 榫头划线与凿削|第4课 试装调整与胶合|第5课 打磨上蜡与成品检查",
    ),
    dict(
        code="MW-02", title="实木书架从零搭", track="家具制作",
        weekday_price=158000, weekend_price=188000, weekday_seats=10, weekend_seats=10,
        sold_out=("平日班",), early_bird=False, offset_weeks=0,
        outline="第1课 承重计算与层板定位|第2课 立柱开槽与横档榫|第3课 背板开槽与防晃|第4课 整体组装与校平|第5课 木蜡油两遍涂装",
    ),
    dict(
        code="MW-03", title="餐边柜的门与抽屉", track="家具制作",
        weekday_price=218000, weekend_price=258000, weekday_seats=8, weekend_seats=8,
        sold_out=(), early_bird=True, offset_weeks=11,
        outline="第1课 柜体框架与门缝预留|第2课 平板门拼板与防变形|第3课 抽屉滑轨与面板对缝|第4课 合页安装与门板调平|第5课 试装验收与收边",
    ),
    dict(
        code="MW-04", title="床头柜的圆角与收边", track="家具制作",
        weekday_price=98000, weekend_price=118000, weekday_seats=12, weekend_seats=12,
        sold_out=(), early_bird=False, offset_weeks=2,
        outline="第1课 板材裁切与圆角放样|第2课 曲线锯切与修边|第3课 抽屉盒制作|第4课 砂光与封边处理|第5课 五金安装与总装",
    ),
    dict(
        code="MW-05", title="折叠桌的合页与定位", track="家具制作",
        weekday_price=138000, weekend_price=168000, weekday_seats=10, weekend_seats=8,
        sold_out=(), early_bird=True, offset_weeks=14,
        outline="第1课 桌面拼板与平整度|第2课 折叠腿结构与受力点|第3课 合页开孔与定位销|第4课 支撑连杆与限位|第5课 展开收起全流程测试",
    ),
    dict(
        code="MW-06", title="手锯与凿子入门", track="入门基础",
        weekday_price=68000, weekend_price=82550, weekday_seats=16, weekend_seats=14,
        sold_out=(), early_bird=True, offset_weeks=7,
        outline="第1课 锯齿种类与握锯姿势|第2课 顺纹与横纹锯切|第3课 凿子研磨与持凿|第4课 榫眼开凿与清底|第5课 维护与安全习惯",
    ),
    dict(
        code="MW-07", title="板材认识与开料", track="入门基础",
        weekday_price=78000, weekend_price=96000, weekday_seats=16, weekend_seats=16,
        sold_out=(), early_bird=False, offset_weeks=1,
        outline="第1课 常见树种与纹理识别|第2课 板材等级与含水率|第3课 开料排样与余料利用|第4课 手锯与电圆锯开料|第5课 划线与基准面建立",
    ),
    dict(
        code="MW-08", title="胶合与夹具实战", track="入门基础",
        weekday_price=88000, weekend_price=108000, weekday_seats=14, weekend_seats=12,
        sold_out=("平日班",), early_bird=True, offset_weeks=9,
        outline="第1课 胶水种类与适用场景|第2课 拼板胶合与夹具排布|第3课 加压时间与卸夹检查|第4课 榫接胶合与填缝|第5课 胶痕清理与修整",
    ),
    dict(
        code="MW-09", title="打磨与表面处理", track="入门基础",
        weekday_price=72000, weekend_price=88000, weekday_seats=18, weekend_seats=16,
        sold_out=(), early_bird=False, offset_weeks=4,
        outline="第1课 砂纸目数与打磨顺序|第2课 手工与机器打磨配合|第3课 填孔与底漆|第4课 木蜡油与清漆对比|第5课 抛光与日常保养",
    ),
    dict(
        code="MW-10", title="手工工具养护课", track="入门基础",
        weekday_price=58000, weekend_price=72000, weekday_seats=20, weekend_seats=18,
        sold_out=(), early_bird=True, offset_weeks=12,
        outline="第1课 凿子与刨刀研磨|第2课 锯片整齿与拨料|第3课 手柄修补与紧固|第4课 防锈与存放环境|第5课 工具墙与取用习惯",
    ),
    dict(
        code="MW-11", title="浮雕花板入门", track="雕刻装饰",
        weekday_price=118000, weekend_price=142000, weekday_seats=10, weekend_seats=10,
        sold_out=(), early_bird=True, offset_weeks=6,
        outline="第1课 图案转印与层次划分|第2课 留边与底面铲平|第3课 浅浮雕刀法与走向|第4课 细节修整与砂光|第5课 着色与做旧",
    ),
    dict(
        code="MW-12", title="木勺雕刻", track="雕刻装饰",
        weekday_price=88000, weekend_price=106000, weekday_seats=14, weekend_seats=12,
        sold_out=("周末班",), early_bird=False, offset_weeks=3,
        outline="第1课 勺型设计与木料选择|第2课 锯出轮廓与粗坯|第3课 勺窝挖凿与深浅控制|第4课 柄部修形与握感|第5课 抛光与食品级涂装",
    ),
    dict(
        code="MW-13", title="烙画与纹样", track="雕刻装饰",
        weekday_price=96000, weekend_price=116950, weekday_seats=12, weekend_seats=12,
        sold_out=(), early_bird=True, offset_weeks=10,
        outline="第1课 烙笔温度与笔触练习|第2课 传统纹样临摹|第3课 板材预处理与防焦|第4课 纹样排布与留白|第5课 封釉与装裱",
    ),
    dict(
        code="MW-14", title="镶嵌与拼花", track="雕刻装饰",
        weekday_price=168000, weekend_price=198000, weekday_seats=8, weekend_seats=8,
        sold_out=(), early_bird=False, offset_weeks=8,
        outline="第1课 拼花图案与配色|第2课 薄木裁切与厚度控制|第3课 镶拼对缝与胶合|第4课 拼缝打磨与填缝|第5课 表面涂装与抛光",
    ),
    dict(
        code="MW-15", title="旧椅加固与翻新", track="修缮翻新",
        weekday_price=148000, weekend_price=178000, weekday_seats=8, weekend_seats=8,
        sold_out=("周末班", "平日班"), early_bird=False, offset_weeks=13,
        outline="第1课 结构检查与松动定位|第2课 拆解与旧胶清理|第3课 榫头补强与重新胶合|第4课 缺失部件补配|第5课 表面翻新与上蜡",
    ),
    dict(
        code="MW-16", title="门窗变形校正", track="修缮翻新",
        weekday_price=128000, weekend_price=152000, weekday_seats=10, weekend_seats=10,
        sold_out=("周末班", "平日班"), early_bird=False, offset_weeks=15,
        outline="第1课 变形原因与测量|第2课 轻微翘曲的加压校正|第3课 合页与锁具调整|第4课 缝隙填补与密封|第5课 防腐处理与复查",
    ),
    dict(
        code="MW-17", title="地板划痕修复", track="修缮翻新",
        weekday_price=98000, weekend_price=118000, weekday_seats=12, weekend_seats=12,
        sold_out=("周末班", "平日班"), early_bird=False, offset_weeks=16,
        outline="第1课 划痕深浅判断|第2课 浅划痕打磨与补色|第3课 深划痕填补补木|第4课 局部重涂与过渡|第5课 日常防护建议",
    ),
    dict(
        code="MW-18", title="木器漆面修补", track="修缮翻新",
        weekday_price=88000, weekend_price=106000, weekday_seats=12, weekend_seats=10,
        sold_out=("周末班", "平日班"), early_bird=False, offset_weeks=17,
        outline="第1课 漆面类型识别|第2课 起皮与开裂处理|第3课 打磨与底漆封闭|第4课 面漆调色与喷涂|第5课 抛光与验收",
    ),
]

# 固定覆盖：MW-05 周末班只剩 1 个余位，用来验证「报满即售罄」的边界。
SEAT_OVERRIDES = {("MW-05", "周末班"): 1}

TRACK_ORDER = ["家具制作", "入门基础", "雕刻装饰", "修缮翻新"]

# 每个方向一套封面配色：背景渐变两色、图案浅色、图案深色。
PALETTES = {
    "家具制作": ("#7A4A21", "#B07A45", "#FFF4E2", "#3E2713"),
    "入门基础": ("#2F5D50", "#4E8C76", "#F3FBF6", "#16362C"),
    "雕刻装饰": ("#6B3A5B", "#A8628E", "#FDF1F8", "#3A1B30"),
    "修缮翻新": ("#3C4A6B", "#6379A8", "#F1F5FD", "#1C2740"),
}

# 版式规范里与参考图共用的常量（与 assets/woodshop.css 一致）
SHELL_MAX = 1152
SHELL_PAD = 24
GRID_COLS = 3
CARD_W = 352
GRID_GAP = 24
COVER_H = 198
CARD_H = 422
CARD_RADIUS = 12
FONT_STACK = "'Microsoft YaHei','PingFang SC','Hiragino Sans GB','Noto Sans CJK SC',sans-serif"


# --------------------------------------------------------------------------
# 数据
# --------------------------------------------------------------------------
def build_rows() -> list[dict]:
    """按固定参数表 + 固定种子生成 36 个班期行（顺序：课程序 × 周末班、平日班）。"""
    rng = random.Random(SEED)
    rows: list[dict] = []
    for course in COURSES:
        saturday = BASE_SATURDAY + timedelta(days=7 * course["offset_weeks"])
        wednesday = saturday - timedelta(days=3)
        for session, price, seats, start in (
            ("周末班", course["weekend_price"], course["weekend_seats"], saturday),
            ("平日班", course["weekday_price"], course["weekday_seats"], wednesday),
        ):
            ratio = rng.uniform(0.40, 0.85)
            enrolled = max(1, min(seats - 1, round(seats * ratio)))
            if session in course["sold_out"]:
                enrolled = seats
            key = (course["code"], session)
            if key in SEAT_OVERRIDES:
                enrolled = seats - SEAT_OVERRIDES[key]
            rows.append(
                {
                    "course_id": course["code"],
                    "title": course["title"],
                    "track": course["track"],
                    "session": session,
                    "start_date": start.isoformat(),
                    "price_cents": price,
                    "seats": seats,
                    "enrolled": enrolled,
                    "early_bird": 1 if (session == "周末班" and course["early_bird"]) else 0,
                    "outline": course["outline"],
                }
            )
    return rows


def rows_to_csv(rows: list[dict]) -> str:
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buf.getvalue()


def parse_csv(text: str) -> list[dict]:
    """把 CSV 文本解析回行；数值列转成 int，供生成 schedule_data.js 使用。"""
    out: list[dict] = []
    for raw in csv.DictReader(io.StringIO(text)):
        row = dict(raw)
        for key in ("price_cents", "seats", "enrolled", "early_bird"):
            row[key] = int(row[key])
        out.append(row)
    return out


def early_bird_price(price_cents: int) -> int:
    """早鸟学费：price_cents 的 85%，四舍五入到分。"""
    return (price_cents * 85 + 50) // 100


def effective_price(row: dict) -> int:
    if row["session"] == "周末班" and row["early_bird"] == 1:
        return early_bird_price(row["price_cents"])
    return row["price_cents"]


def remaining(row: dict) -> int:
    return row["seats"] - row["enrolled"]


def yuan(cents: int) -> str:
    return "¥%.2f" % (cents / 100.0)


# --------------------------------------------------------------------------
# 封面：18 门课各一个专属主体图案
# --------------------------------------------------------------------------
def _motifs(light: str, dark: str) -> dict[str, str]:
    """每门课一个主体图案，画在 704×396 的封面画布上（中心约 352,198）。

    图案按课程主题自拟：家具方向画凳、书架、柜、床头柜、折叠桌；入门方向画锯、板材、
    夹具、打磨、凿与磨石；雕刻方向画雕花、木勺、烙画、拼花；修缮方向画椅、门窗、地板、漆面。
    """
    L, D = light, dark
    motifs = {
        # 家具制作
        "MW-01": (  # 小凳：座面、两条腿、一根横枨
            '<rect x="232" y="150" width="240" height="26" rx="6" fill="{L}"/>'
            '<rect x="262" y="176" width="24" height="120" rx="4" fill="{L}"/>'
            '<rect x="418" y="176" width="24" height="120" rx="4" fill="{L}"/>'
            '<rect x="286" y="236" width="132" height="16" rx="4" fill="{D}"/>'
        ),
        "MW-02": (  # 书架：外框、两层搁板、几本书
            '<rect x="222" y="92" width="260" height="212" rx="8" fill="none" stroke="{L}" stroke-width="12"/>'
            '<rect x="234" y="162" width="236" height="10" fill="{L}"/>'
            '<rect x="234" y="232" width="236" height="10" fill="{L}"/>'
            '<rect x="252" y="118" width="18" height="44" fill="{D}"/>'
            '<rect x="276" y="128" width="14" height="34" fill="{D}"/>'
            '<rect x="396" y="114" width="20" height="48" fill="{D}"/>'
            '<rect x="300" y="188" width="16" height="44" fill="{D}"/>'
            '<rect x="322" y="196" width="12" height="36" fill="{D}"/>'
            '<rect x="412" y="182" width="22" height="50" fill="{D}"/>'
        ),
        "MW-03": (  # 餐边柜：柜体、两抽屉、两门、柜脚
            '<rect x="192" y="112" width="320" height="172" rx="8" fill="none" stroke="{L}" stroke-width="12"/>'
            '<line x1="352" y1="118" x2="352" y2="278" stroke="{L}" stroke-width="8"/>'
            '<rect x="214" y="134" width="116" height="52" rx="4" fill="{D}" opacity="0.55"/>'
            '<rect x="374" y="134" width="116" height="52" rx="4" fill="{D}" opacity="0.55"/>'
            '<circle cx="272" cy="160" r="8" fill="{L}"/>'
            '<circle cx="432" cy="160" r="8" fill="{L}"/>'
            '<rect x="214" y="204" width="116" height="58" rx="4" fill="{L}" opacity="0.35"/>'
            '<rect x="374" y="204" width="116" height="58" rx="4" fill="{L}" opacity="0.35"/>'
            '<rect x="212" y="284" width="18" height="22" rx="4" fill="{L}"/>'
            '<rect x="474" y="284" width="18" height="22" rx="4" fill="{L}"/>'
        ),
        "MW-04": (  # 床头柜：圆角柜体、抽屉、柜脚、台灯
            '<rect x="252" y="136" width="200" height="140" rx="18" fill="none" stroke="{L}" stroke-width="12"/>'
            '<rect x="276" y="164" width="152" height="44" rx="6" fill="{D}" opacity="0.55"/>'
            '<circle cx="352" cy="186" r="8" fill="{L}"/>'
            '<rect x="272" y="276" width="18" height="36" rx="4" fill="{L}"/>'
            '<rect x="414" y="276" width="18" height="36" rx="4" fill="{L}"/>'
            '<circle cx="352" cy="96" r="22" fill="{L}"/>'
            '<rect x="346" y="112" width="12" height="24" rx="4" fill="{L}"/>'
        ),
        "MW-05": (  # 折叠桌：桌面、交叉桌腿、合页
            '<rect x="192" y="128" width="320" height="24" rx="6" fill="{L}"/>'
            '<line x1="252" y1="152" x2="396" y2="302" stroke="{L}" stroke-width="14" stroke-linecap="round"/>'
            '<line x1="452" y1="152" x2="308" y2="302" stroke="{L}" stroke-width="14" stroke-linecap="round"/>'
            '<circle cx="352" cy="227" r="13" fill="{D}"/>'
        ),
        # 入门基础
        "MW-06": (  # 手锯：锯身、锯齿、手柄
            '<polygon points="150,214 520,152 520,192 150,254" fill="{L}"/>'
            '<rect x="520" y="140" width="84" height="72" rx="12" fill="{D}"/>'
            "{teeth}"
        ),
        "MW-07": (  # 板材：三块叠放的板、一条开料线
            '<polygon points="176,262 476,262 516,222 216,222" fill="{L}" opacity="0.9"/>'
            '<polygon points="196,218 496,218 536,178 236,178" fill="{L}" opacity="0.6"/>'
            '<polygon points="216,174 516,174 556,134 256,134" fill="{L}" opacity="0.35"/>'
            '<line x1="352" y1="108" x2="352" y2="296" stroke="{D}" stroke-width="6" stroke-dasharray="14 10"/>'
        ),
        "MW-08": (  # 夹具：两块板、两个 C 形夹、一滴胶
            '<rect x="252" y="150" width="200" height="34" rx="4" fill="{L}"/>'
            '<rect x="252" y="184" width="200" height="34" rx="4" fill="{L}" opacity="0.7"/>'
            '<path d="M226 128 L226 250 L262 250" fill="none" stroke="{D}" stroke-width="12" '
            'stroke-linecap="round" stroke-linejoin="round"/>'
            '<path d="M478 128 L478 250 L442 250" fill="none" stroke="{D}" stroke-width="12" '
            'stroke-linecap="round" stroke-linejoin="round"/>'
            '<path d="M352 96 Q370 122 352 136 Q334 122 352 96 Z" fill="{D}"/>'
        ),
        "MW-09": (  # 打磨：弧形表面、打磨块、几道磨痕
            '<path d="M176 268 Q352 176 528 268" fill="none" stroke="{L}" stroke-width="12" stroke-linecap="round"/>'
            '<rect x="262" y="168" width="180" height="44" rx="10" fill="{D}"/>'
            '<rect x="286" y="148" width="132" height="22" rx="10" fill="{L}"/>'
            '<line x1="206" y1="196" x2="236" y2="184" stroke="{L}" stroke-width="6" stroke-linecap="round"/>'
            '<line x1="468" y1="184" x2="498" y2="196" stroke="{L}" stroke-width="6" stroke-linecap="round"/>'
            '<line x1="352" y1="128" x2="352" y2="104" stroke="{L}" stroke-width="6" stroke-linecap="round"/>'
        ),
        "MW-10": (  # 凿子与磨石：磨石、凿身、凿刃、凿柄
            '<rect x="212" y="228" width="280" height="48" rx="8" fill="{L}"/>'
            '<rect x="212" y="228" width="280" height="14" rx="6" fill="{D}" opacity="0.45"/>'
            '<rect x="300" y="112" width="26" height="116" rx="4" fill="{L}"/>'
            '<polygon points="300,228 326,228 313,250" fill="{L}"/>'
            '<rect x="292" y="84" width="42" height="32" rx="8" fill="{D}"/>'
        ),
        # 雕刻装饰
        "MW-11": (  # 雕花：外圈、八瓣、花心
            '<circle cx="352" cy="198" r="82" fill="none" stroke="{L}" stroke-width="10"/>'
            "{petals}"
            '<circle cx="352" cy="198" r="24" fill="{D}"/>'
        ),
        "MW-12": (  # 木勺：勺头、勺柄、勺窝
            '<ellipse cx="286" cy="176" rx="88" ry="64" fill="{L}"/>'
            '<rect x="356" y="162" width="178" height="28" rx="14" fill="{L}"/>'
            '<ellipse cx="286" cy="176" rx="56" ry="36" fill="{D}" opacity="0.35"/>'
        ),
        "MW-13": (  # 烙画：三道同心纹、烙笔
            '<circle cx="352" cy="232" r="78" fill="none" stroke="{L}" stroke-width="8"/>'
            '<circle cx="352" cy="232" r="52" fill="none" stroke="{L}" stroke-width="8"/>'
            '<circle cx="352" cy="232" r="26" fill="none" stroke="{L}" stroke-width="8"/>'
            '<rect x="344" y="66" width="16" height="112" rx="6" fill="{D}"/>'
            '<polygon points="344,178 360,178 352,204" fill="{D}"/>'
        ),
        "MW-14": (  # 拼花：外框、菱形、两侧短边
            '<rect x="212" y="98" width="280" height="200" rx="6" fill="none" stroke="{L}" stroke-width="10"/>'
            '<polygon points="352,118 452,198 352,278 252,198" fill="{L}" opacity="0.85"/>'
            '<polygon points="352,148 412,198 352,248 292,198" fill="{D}" opacity="0.55"/>'
            '<line x1="212" y1="198" x2="252" y2="198" stroke="{L}" stroke-width="8"/>'
            '<line x1="452" y1="198" x2="492" y2="198" stroke="{L}" stroke-width="8"/>'
        ),
        # 修缮翻新
        "MW-15": (  # 旧椅：靠背两根立柱、两道横档、座面、四条腿
            '<rect x="262" y="92" width="20" height="124" rx="4" fill="{L}"/>'
            '<rect x="422" y="92" width="20" height="124" rx="4" fill="{L}"/>'
            '<rect x="262" y="108" width="180" height="16" rx="4" fill="{L}"/>'
            '<rect x="262" y="146" width="180" height="16" rx="4" fill="{L}"/>'
            '<rect x="242" y="216" width="220" height="22" rx="6" fill="{L}"/>'
            '<rect x="252" y="238" width="20" height="68" rx="4" fill="{L}"/>'
            '<rect x="432" y="238" width="20" height="68" rx="4" fill="{L}"/>'
        ),
        "MW-16": (  # 门窗：窗框、十字窗棂、一道校正斜线
            '<rect x="212" y="88" width="280" height="220" rx="8" fill="none" stroke="{L}" stroke-width="12"/>'
            '<line x1="352" y1="94" x2="352" y2="302" stroke="{L}" stroke-width="8"/>'
            '<line x1="218" y1="198" x2="486" y2="198" stroke="{L}" stroke-width="8"/>'
            '<line x1="232" y1="288" x2="472" y2="108" stroke="{D}" stroke-width="8" stroke-dasharray="16 10"/>'
        ),
        "MW-17": (  # 地板：四条地板、接缝、一道划痕、一块补丁
            '<line x1="172" y1="118" x2="532" y2="118" stroke="{L}" stroke-width="10"/>'
            '<line x1="172" y1="174" x2="532" y2="174" stroke="{L}" stroke-width="10"/>'
            '<line x1="172" y1="230" x2="532" y2="230" stroke="{L}" stroke-width="10"/>'
            '<line x1="172" y1="286" x2="532" y2="286" stroke="{L}" stroke-width="10"/>'
            '<line x1="252" y1="118" x2="252" y2="174" stroke="{L}" stroke-width="6"/>'
            '<line x1="412" y1="174" x2="412" y2="230" stroke="{L}" stroke-width="6"/>'
            '<line x1="312" y1="230" x2="312" y2="286" stroke="{L}" stroke-width="6"/>'
            '<path d="M292 138 L372 210" stroke="{D}" stroke-width="8" stroke-linecap="round"/>'
            '<rect x="342" y="196" width="62" height="24" rx="6" fill="{D}" opacity="0.6"/>'
        ),
        "MW-18": (  # 漆面：一块面板、上半已刷、漆刷、两道流挂
            '<rect x="192" y="156" width="320" height="148" rx="8" fill="{L}" opacity="0.35"/>'
            '<rect x="192" y="156" width="320" height="44" rx="8" fill="{L}" opacity="0.8"/>'
            '<rect x="372" y="84" width="26" height="106" rx="6" fill="{D}"/>'
            '<rect x="356" y="190" width="58" height="32" rx="6" fill="{D}"/>'
            '<path d="M362 222 v42 a10 10 0 0 0 20 0 v-42 z" fill="{L}"/>'
            '<path d="M394 222 v58 a10 10 0 0 0 20 0 v-58 z" fill="{L}"/>'
        ),
    }
    teeth = "".join(
        '<polygon points="%.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="%s"/>'
        % (168 + i * 28, 254 - (168 + i * 28 - 150) * (62.0 / 370.0), 182 + i * 28,
           254 - (182 + i * 28 - 150) * (62.0 / 370.0) - 2.3, 175 + i * 28,
           254 - (175 + i * 28 - 150) * (62.0 / 370.0) + 12, L)
        for i in range(12)
    )
    petals = "".join(
        '<ellipse cx="352" cy="198" rx="62" ry="17" transform="rotate(%d 352 198)" fill="%s" opacity="0.55"/>'
        % (k * 45, L)
        for k in range(8)
    )
    return {
        code: svg.replace("{L}", L).replace("{D}", D).replace("{teeth}", teeth).replace("{petals}", petals)
        for code, svg in motifs.items()
    }


def cover_body(course: dict, index: int, gid: str = "bg") -> str:
    """封面内部内容（不含 <svg> 外壳），供单张封面与参考图复用。"""
    rng = random.Random(SEED + 1000 + index)
    c0, c1, light, dark = PALETTES[course["track"]]
    grain = []
    for i in range(7):
        y = 40 + i * 52 + rng.uniform(-10, 10)
        cy = y + rng.uniform(-46, 46)
        y2 = y + rng.uniform(-24, 24)
        grain.append(
            '<path d="M0,%.1f Q352,%.1f 704,%.1f" fill="none" stroke="%s" stroke-width="2" '
            'opacity="0.16"/>' % (y, cy, y2, light)
        )
    motif = _motifs(light, dark)[course["code"]]
    return (
        "<defs><linearGradient id=\"%s\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\">"
        '<stop offset="0" stop-color="%s"/><stop offset="1" stop-color="%s"/>'
        "</linearGradient></defs>"
        '<rect width="704" height="396" fill="url(#%s)"/>'
        "%s"
        "%s"
        '<rect x="24" y="24" width="112" height="40" rx="20" fill="#000000" opacity="0.28"/>'
        '<text x="80" y="51" font-family="sans-serif" font-size="20" fill="#FFFFFF" '
        'text-anchor="middle">%s</text>'
        % (gid, c0, c1, gid, "".join(grain), motif, course["code"])
    )


def cover_svg(course: dict, index: int) -> str:
    """16:9 课程封面，704×396；每门课一个专属主体图案，木纹由固定种子派生。"""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="704" height="396" viewBox="0 0 704 396" '
        'role="img" aria-label="%s %s">%s</svg>\n'
        % (course["code"], course["title"], cover_body(course, index))
    )


# --------------------------------------------------------------------------
# 列表页参考图
# --------------------------------------------------------------------------
def reference_svg(rows: list[dict]) -> str:
    """自绘的列表页设计参考图。

    页面级坐标取成品在 1440×900 视口下的实测值（成品与参考图都由本脚本产出，改版式时两边一起改）：
      页头高 64；品牌 (168,20)；导航 1028 / 1116 / 1172；计数徽标 (1244,18) 28×28；
      页面标题 (168,96) 28px/36px；工具栏 (168,156) 1104×74；
      方向下拉 (229,173) 102×40、复选框 (351,186.5) 13×13、排序下拉 (497,173) 172×40、
      重置筛选 (685,173) 106×40、命中门数右对齐到 x=1247；
      卡片栅格首行 y=254，卡片 352×422，封面 352×198 只圆上两角。
    """
    left = (1440 - SHELL_MAX) // 2 + SHELL_PAD  # 168
    by_course: dict[str, list[dict]] = {}
    for row in rows:
        by_course.setdefault(row["course_id"], []).append(row)
    cards = []
    y0 = 254
    for i, (code, pair) in enumerate(list(by_course.items())[:6]):
        col = i % GRID_COLS
        row_i = i // GRID_COLS
        x = left + col * (CARD_W + GRID_GAP)
        y = y0 + row_i * (CARD_H + GRID_GAP)
        weekend = next(r for r in pair if r["session"] == "周末班")
        weekday = next(r for r in pair if r["session"] == "平日班")
        earliest = min(r["start_date"] for r in pair)
        total = sum(remaining(r) for r in pair)
        course = next(c for c in COURSES if c["code"] == code)
        clip_id = "cover-clip-%d" % (i + 1)
        body_y = y + COVER_H + 16
        cards.append(
            "<g>"
            '<clipPath id="%s"><path d="M%d,%d a%d,%d 0 0 1 %d,-%d h%d a%d,%d 0 0 1 %d,%d v%d h-%d z"/></clipPath>'
            '<rect x="%d" y="%d" width="%d" height="%d" rx="%d" fill="#FFFFFF"/>'
            '<rect x="%d" y="%d" width="%d" height="%d" rx="%d" fill="none" stroke="#E2D7C8"/>'
            '<g clip-path="url(#%s)">'
            '<svg x="%d" y="%d" width="%d" height="%d" viewBox="0 0 704 396">%s</svg>'
            "</g>"
            '<rect x="%d" y="%d" width="76" height="24" rx="12" fill="#7A4A21"/>'
            '<text x="%d" y="%d" font-family="%s" font-size="14" fill="#FFFFFF" text-anchor="middle">%s</text>'
            '<text x="%d" y="%d" font-family="%s" font-size="20" fill="#2B2118">%s</text>'
            '<text x="%d" y="%d" font-family="%s" font-size="14" fill="#6E5D4E">最早开课日 %s</text>'
            '<text x="%d" y="%d" font-family="%s" font-size="14" fill="#6E5D4E">余位合计 %d</text>'
            '<rect x="%d" y="%d" width="96" height="24" rx="12" fill="%s"/>'
            '<text x="%d" y="%d" font-family="%s" font-size="14" fill="%s" text-anchor="middle">周末班 余 %d</text>'
            '<rect x="%d" y="%d" width="96" height="24" rx="12" fill="%s"/>'
            '<text x="%d" y="%d" font-family="%s" font-size="14" fill="%s" text-anchor="middle">平日班 余 %d</text>'
            '<text x="%d" y="%d" font-family="%s" font-size="14" fill="#B3541E">查看详情</text>'
            "</g>"
            % (
                clip_id, x, y + CARD_RADIUS, CARD_RADIUS, CARD_RADIUS, CARD_RADIUS, CARD_RADIUS,
                CARD_W - 2 * CARD_RADIUS, CARD_RADIUS, CARD_RADIUS, CARD_RADIUS, CARD_RADIUS,
                COVER_H - CARD_RADIUS, CARD_W,
                x, y, CARD_W, CARD_H, CARD_RADIUS,
                x, y, CARD_W, CARD_H, CARD_RADIUS,
                clip_id,
                x, y, CARD_W, COVER_H, cover_body(course, i, "ref-bg-%d" % (i + 1)),
                x + 16, body_y,
                x + 54, body_y + 17, FONT_STACK, weekend["track"],
                x + 16, body_y + 53, FONT_STACK, weekend["title"],
                x + 16, body_y + 85, FONT_STACK, earliest,
                x + 16, body_y + 117, FONT_STACK, total,
                x + 16, body_y + 132, "#F0E4D4" if remaining(weekend) > 0 else "#EFE9E1",
                x + 64, body_y + 149, FONT_STACK, "#7A4A21" if remaining(weekend) > 0 else "#6E5D4E",
                remaining(weekend),
                x + 120, body_y + 132, "#F0E4D4" if remaining(weekday) > 0 else "#EFE9E1",
                x + 168, body_y + 149, FONT_STACK, "#7A4A21" if remaining(weekday) > 0 else "#6E5D4E",
                remaining(weekday),
                x + 16, body_y + 185, FONT_STACK,
            )
        )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="1440" height="1190" viewBox="0 0 1440 1190" '
        'role="img" aria-label="木作周末 课程列表页设计参考图">'
        '<rect width="1440" height="1190" fill="#F6F1EA"/>'
        '<rect width="1440" height="64" fill="#FFFFFF"/>'
        '<line x1="0" y1="64" x2="1440" y2="64" stroke="#E2D7C8"/>'
        '<text x="%d" y="39" font-family="%s" font-size="20" font-weight="bold" fill="#7A4A21">木作周末</text>'
        '<text x="1028" y="37" font-family="%s" font-size="16" font-weight="bold" fill="#7A4A21">课程列表</text>'
        '<text x="1116" y="37" font-family="%s" font-size="16" fill="#2B2118">报名</text>'
        '<text x="1172" y="37" font-family="%s" font-size="16" fill="#2B2118">我的报名</text>'
        '<rect x="1244" y="18" width="28" height="28" rx="14" fill="#7A4A21"/>'
        '<text x="1258" y="37" font-family="%s" font-size="14" fill="#FFFFFF" text-anchor="middle">0</text>'
        '<text x="%d" y="124" font-family="%s" font-size="28" font-weight="bold" fill="#2B2118">课程列表</text>'
        '<rect x="%d" y="156" width="1104" height="74" rx="12" fill="#FFFFFF" stroke="#E2D7C8"/>'
        '<text x="193" y="198" font-family="%s" font-size="14" fill="#6E5D4E">方向</text>'
        '<rect x="229" y="173" width="102" height="40" rx="8" fill="#FFFFFF" stroke="#E2D7C8"/>'
        '<text x="241" y="198" font-family="%s" font-size="14" fill="#2B2118">全部方向</text>'
        '<rect x="351" y="186.5" width="13" height="13" rx="3" fill="#FFFFFF" stroke="#E2D7C8"/>'
        '<text x="372" y="198" font-family="%s" font-size="14" fill="#6E5D4E">只看有余位</text>'
        '<text x="461" y="198" font-family="%s" font-size="14" fill="#6E5D4E">排序</text>'
        '<rect x="497" y="173" width="172" height="40" rx="8" fill="#FFFFFF" stroke="#E2D7C8"/>'
        '<text x="509" y="198" font-family="%s" font-size="14" fill="#2B2118">默认顺序</text>'
        '<rect x="685" y="173" width="106" height="40" rx="8" fill="#FFFFFF" stroke="#E2D7C8"/>'
        '<text x="738" y="198" font-family="%s" font-size="14" fill="#2B2118" text-anchor="middle">重置筛选</text>'
        '<text x="1247" y="198" font-family="%s" font-size="16" fill="#2B2118" text-anchor="end">命中 %d 门课</text>'
        "%s"
        '<text x="%d" y="1160" font-family="%s" font-size="14" fill="#6E5D4E">'
        "参考图：列表页版式（页面级坐标取成品 1440×900 实测值；内容区 1152px，3 列 × 352px，间距 24px，"
        "卡片高 422px，封面 352×198 只圆上两角；数据取自本单 schedule.csv 前 6 门课）"
        "</text>"
        "</svg>\n"
        % (
            left, FONT_STACK,
            FONT_STACK, FONT_STACK, FONT_STACK, FONT_STACK,
            left, FONT_STACK,
            left,
            FONT_STACK, FONT_STACK, FONT_STACK, FONT_STACK, FONT_STACK,
            FONT_STACK, FONT_STACK,
            len(by_course),
            "".join(cards),
            left, FONT_STACK,
        )
    )


# --------------------------------------------------------------------------
# schedule_data.js
# --------------------------------------------------------------------------
def js_str(value: str) -> str:
    return json.dumps(value, ensure_ascii=False).replace("\u2028", "\\u2028").replace(
        "\u2029", "\\u2029"
    )


def data_js(csv_text: str, covers: dict[str, str]) -> str:
    """由 CSV 文本 + 封面文本生成 schedule_data.js（成品页面唯一的数据来源）。"""
    rows = parse_csv(csv_text)
    tracks: list[str] = []
    for row in rows:
        if row["track"] not in tracks:
            tracks.append(row["track"])
    row_lines = []
    for row in rows:
        parts = [
            "course_id: %s" % js_str(row["course_id"]),
            "title: %s" % js_str(row["title"]),
            "track: %s" % js_str(row["track"]),
            "session: %s" % js_str(row["session"]),
            "start_date: %s" % js_str(row["start_date"]),
            "price_cents: %d" % row["price_cents"],
            "seats: %d" % row["seats"],
            "enrolled: %d" % row["enrolled"],
            "early_bird: %d" % row["early_bird"],
            "outline: %s" % js_str(row["outline"]),
        ]
        row_lines.append("    {" + ", ".join(parts) + "}")
    cover_lines = []
    for code in sorted(covers):
        uri = "data:image/svg+xml;base64," + base64.b64encode(
            covers[code].encode("utf-8")
        ).decode("ascii")
        cover_lines.append("    %s: %s" % (js_str(code), js_str(uri)))
    track_line = ", ".join(js_str(t) for t in tracks)
    return (
        "/* 本文件由 tools/gen_woodshop_assets.py 生成，请勿手改。\n"
        "   rows 来自 02-inputs/schedule.csv，covers 与 02-inputs/images/*.svg 逐字节相同。 */\n"
        "(function (global) {\n"
        "  'use strict';\n"
        "  var rows = [\n"
        + ",\n".join(row_lines)
        + "\n  ];\n"
        "  var covers = {\n"
        + ",\n".join(cover_lines)
        + "\n  };\n"
        "  var tracks = [" + track_line + "];\n"
        "  global.WOODSHOP_DATA = { rows: rows, covers: covers, tracks: tracks };\n"
        "})(window);\n"
    )


# --------------------------------------------------------------------------
# 产出与落盘
# --------------------------------------------------------------------------
def build_artifacts() -> dict[str, str]:
    """全量生成：返回 {相对 task/ 的 posix 路径: 文件文本}。"""
    rows = build_rows()
    csv_text = rows_to_csv(rows)
    covers = {
        course["code"]: cover_svg(course, index) for index, course in enumerate(COURSES)
    }
    artifacts = {CSV_REL: csv_text, REF_REL: reference_svg(rows)}
    for code, svg in covers.items():
        artifacts["%s/%s.svg" % (IMG_REL_DIR, code)] = svg
    artifacts[DATA_JS_REL] = data_js(csv_text, covers)
    return artifacts


def build_data_only() -> dict[str, str]:
    """只从磁盘上的 CSV 与封面生成 schedule_data.js（改了 CSV 之后用）。"""
    csv_text = (TASK_DIR / CSV_REL).read_text(encoding="utf-8", newline="")
    covers: dict[str, str] = {}
    for course in COURSES:
        path = TASK_DIR / IMG_REL_DIR / ("%s.svg" % course["code"])
        covers[course["code"]] = path.read_text(encoding="utf-8", newline="")
    return {DATA_JS_REL: data_js(csv_text, covers)}


def write_artifacts(artifacts: dict[str, str]) -> None:
    for rel, text in artifacts.items():
        path = TASK_DIR / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)


def main() -> int:
    parser = argparse.ArgumentParser(description="生成木作周末（虚构品牌）素材与数据")
    parser.add_argument("--data-only", action="store_true", help="只从磁盘 CSV 与封面重生成 schedule_data.js")
    parser.add_argument("--check", action="store_true", help="不写文件，核对磁盘文件与脚本输出是否一致")
    args = parser.parse_args()

    if args.data_only:
        write_artifacts(build_data_only())
        print("DATA-ONLY 已重新生成 %s" % DATA_JS_REL)
        return 0

    artifacts = build_artifacts()
    if args.check:
        mismatches = []
        for rel, text in artifacts.items():
            path = TASK_DIR / rel
            if not path.exists():
                mismatches.append("MISSING %s" % rel)
                continue
            with open(path, "r", encoding="utf-8", newline="") as fh:
                if fh.read() != text:
                    mismatches.append("MISMATCH %s" % rel)
        for line in mismatches:
            print(line)
        rows = parse_csv(artifacts[CSV_REL])
        print(
            "SUMMARY rows=%d covers=%d ref=%d data=%d mismatches=%d"
            % (len(rows), len(COURSES), 1, 1, len(mismatches))
        )
        return 1 if mismatches else 0

    write_artifacts(artifacts)
    rows = parse_csv(artifacts[CSV_REL])
    print("已生成：%d 行班期、%d 张封面、1 张参考图、1 个数据脚本" % (len(rows), len(COURSES)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
