import argparse
import re
from collections import defaultdict
from pathlib import Path
import pdfplumber
import pandas as pd

WEEKDAYS = ["星期一","星期二","星期三","星期四","星期五"]
MAX_PERIOD = 12  # 1~12节

# 列映射（起始列号，从0开始）
COL_MAP = {
    "星期一": 0,   # A-B
    "星期二": 3,   # D-E
    "星期三": 6,   # G-H
    "星期四": 9,   # J-K
    "星期五": 12,  # M-N
}

# pdfplumber 表格解析参数（按线条定位，容差适当放宽，适配跨页续表）
TABLE_SETTINGS = {
    "vertical_strategy": "lines",
    "horizontal_strategy": "lines",
    "snap_tolerance": 3,
    "join_tolerance": 3,
    "edge_min_length": 5,
    "intersection_tolerance": 5,
    "min_words_vertical": 1,
    "min_words_horizontal": 1,
    "text_tolerance": 3,
}

# 文本规范化与正则
def _normalize(txt: str) -> str:
    """去换行并归一化连字符为半角 '-'。"""
    if not txt:
        return ""
    txt = txt.replace("\n", "")
    # 把各种连字符替换为半角 -
    txt = re.sub(r"[–—−－~～]", "-", txt)
    # 去除多余空格（避免 '10 - 12节' 情况）
    txt = re.sub(r"\s+", "", txt)
    return txt

def extract_periods(cell_text: str):
    """
    提取节次并展开成单节集合
      - 1-2节、10-12节
      - 兼容 10–12/10—12/10－12/10～12 和跨行
      - 单独一节: 8节
    """
    periods = set()
    text = _normalize(cell_text)
    for m in re.finditer(r"(\d+)(?:-(\d+))?节", text):
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) else a
        for p in range(a, b + 1):
            periods.add(p)
    return periods

def extract_weeks(cell_text: str):
    """
    提取周次，支持：
      - 1-16周、13-16周(单)、4-18周(双)、17周
      - 兼容各种连字符与跨行
    """
    weeks = set()
    text = _normalize(cell_text)
    for m in re.finditer(r"(\d+)(?:-(\d+))?周(?:\((单|双)\))?", text):
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) else a
        week_type = m.group(3)  # "单" / "双" / None
        for w in range(a, b + 1):
            if week_type == "单" and w % 2 == 0:  # 只要奇数周
                continue
            if week_type == "双" and w % 2 == 1:  # 只要偶数周
                continue
            weeks.add(w)
    return weeks

# 表头定位
def find_header_idx(table_rows):
    """
    在给定表格行中查找表头行索引：包含 '节次' 且包含 '星期一' 的行为表头。
    找不到则返回 None。
    """
    if not table_rows:
        return None
    for idx, row in enumerate(table_rows):
        if not row:
            continue
        row_text = "".join([c or "" for c in row])
        if "节次" in row_text and "星期一" in row_text:
            return idx
    return None

# 解析 PDF（跨页续用表头）
def parse_pdfs_in_dir(pdf_dir="."):
    """
    返回：
      occupied[name][day][period] = set(weeks)
      names_sorted
      max_weeks (若未识别到周次，默认18)
      diag_rows: 诊断信息（可选，用于排查）
    """
    occupied = defaultdict(lambda: defaultdict(lambda: defaultdict(set)))
    names = set()
    max_week_seen = 0
    diag_rows = []

    pdf_files = sorted(
        path for path in Path(pdf_dir).iterdir()
        if path.is_file() and path.suffix.lower() == ".pdf"
    )
    if not pdf_files:
        raise ValueError(f"目录中没有 PDF：{pdf_dir}")

    for pdf_path in pdf_files:
        name = re.split(r"[(（]", pdf_path.stem, maxsplit=1)[0].strip()
        names.add(name)

        # 记录“当前有效表头”（供跨页续表使用）
        active_sec_col = None
        active_days = None

        with pdfplumber.open(pdf_path) as pdf:
            for page_no, page in enumerate(pdf.pages, start=1):
                # 取本页所有表（有的页可能1个，有的多个；第二页可能不被默认extract_table识别）
                tables = page.extract_tables(TABLE_SETTINGS) or []
                # 兼容退路：如果按设置没识别到，再尝试默认 extract_table()
                if not tables:
                    one = page.extract_table()
                    if one:
                        tables = [one]

                if not tables:
                    # 无表格，跳过
                    continue

                for tbl_idx, table in enumerate(tables, start=1):
                    if not table or not any(table):
                        continue

                    header_idx = find_header_idx(table)
                    if header_idx is not None:
                        header = table[header_idx]
                        # 明确“节次”列
                        try:
                            sec_col = header.index("节次")
                        except ValueError:
                            # 表头异常，跳过该表
                            continue
                        # 星期列从 sec_col+1 开始连续7列
                        days = header[sec_col + 1: sec_col + 1 + len(WEEKDAYS)]
                        # 验证星期列
                        if not days or days[0] not in WEEKDAYS:
                            continue
                        active_sec_col = sec_col
                        active_days = days
                        data_rows = table[header_idx + 1:]
                    else:
                        # 没表头：使用上一张表（可能在上一页）的表头与列位
                        if active_sec_col is None or not active_days:
                            # 诊断：没有可继承的表头
                            diag_rows.append({
                                "文件": pdf_path.name,
                                "页码": page_no,
                                "表序": tbl_idx,
                                "问题": "无表头且无可继承表头，跳过此表"
                            })
                            continue
                        data_rows = table  # 整张表都当数据行

                    # 解析数据行
                    for row in data_rows:
                        if not row or len(row) <= active_sec_col:
                            continue
                        # 遍历星期列
                        for i, day in enumerate(active_days):
                            cell_idx = active_sec_col + 1 + i
                            if cell_idx >= len(row):
                                continue
                            cell = (row[cell_idx] or "").strip()
                            if not cell:
                                continue

                            periods = extract_periods(cell)
                            weeks = extract_weeks(cell)

                            # 诊断：有 “节/周” 字样但没识别出周次
                            if ("节" in cell or "周" in cell) and not weeks:
                                diag_rows.append({
                                    "文件": pdf_path.name,
                                    "页码": page_no,
                                    "表序": tbl_idx,
                                    "星期": day,
                                    "文本前80字": _normalize(cell)[:80],
                                    "问题": "包含节/周但未识别出周次"
                                })

                            if not periods or not weeks:
                                continue

                            for p in periods:
                                if 1 <= p <= MAX_PERIOD:
                                    occupied[name][day][p].update(weeks)
                                    if weeks:
                                        max_week_seen = max(max_week_seen, max(weeks))

        if active_sec_col is None:
            raise ValueError(f"无法识别课表表头：{pdf_path.name}。请使用教务系统导出的 PDF。")

    return occupied, sorted(names), (max_week_seen if max_week_seen > 0 else 18), diag_rows

# ---------------- 导出：每周分 sheet ----------------
def make_weekly_sheets(pdf_dir=".", output="无课表.xlsx"):
    occupied, names, max_weeks, diag_rows = parse_pdfs_in_dir(pdf_dir)

    with pd.ExcelWriter(
        output, engine="xlsxwriter",
        engine_kwargs={"options": {"strings_to_formulas": False, "strings_to_urls": False}},
    ) as writer:
        workbook = writer.book

        # 逐周写 sheet
        for week in range(1, max_weeks + 1):
            sheet_name = f"第{week}周"
            worksheet = workbook.add_worksheet(sheet_name)
            writer.sheets[sheet_name] = worksheet

            # 设置列宽
            for day, col in COL_MAP.items():
                worksheet.set_column(col, col, 6)          # 节次列
                worksheet.set_column(col + 1, col + 1, 20) # 无课同学列

            # 写表头 + 数据
            for day, col in COL_MAP.items():
                worksheet.write(0, col, "节次")
                worksheet.write(0, col + 1, f"{day}无课同学")
                for row_idx, p in enumerate(range(1, MAX_PERIOD + 1), start=1):
                    free_people = [n for n in names if week not in occupied[n][day].get(p, set())]
                    worksheet.write(row_idx, col, p)
                    worksheet.write(row_idx, col + 1, ",".join(free_people) if free_people else "")

        # 附加“解析诊断”sheet，方便排查第二页等异常
        if diag_rows:
            diag_df = pd.DataFrame(diag_rows, columns=["文件","页码","表序","星期","文本前80字","问题"])
            diag_df.to_excel(writer, index=False, sheet_name="解析诊断")

    print(f"✅ 已生成逐周分sheet的无课表：{output}")

# ---------------- 主入口 ----------------
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="从教务系统导出的 PDF 课表生成逐周无课表")
    parser.add_argument("--input-dir", default=".", help="PDF 课表目录，默认当前目录")
    parser.add_argument("--output", default="无课表.xlsx", help="生成的 Excel 文件路径")
    args = parser.parse_args()
    try:
        make_weekly_sheets(pdf_dir=args.input_dir, output=args.output)
    except (OSError, ValueError) as error:
        parser.exit(1, f"生成失败：{error}\n")
