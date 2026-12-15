import re
import unicodedata
from collections import defaultdict
from pathlib import Path
import pdfplumber

WEEKDAYS = ("星期一", "星期二", "星期三", "星期四", "星期五")
MAX_PERIOD = 12  # 1~12节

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
    txt = unicodedata.normalize("NFKC", txt)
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
        if "节次" in _normalize(row_text) and "星期一" in _normalize(row_text):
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
        if not name or name in names:
            raise ValueError(f"无法从课表文件名得到唯一姓名：{pdf_path.name}")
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
                        header = [_normalize(cell) for cell in table[header_idx]]
                        # 明确“节次”列
                        try:
                            sec_col = header.index("节次")
                        except ValueError:
                            # 表头异常，跳过该表
                            continue
                        days = {
                            i: cell for i, cell in enumerate(header) if cell in WEEKDAYS
                        }
                        if not days:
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
                        period_label = _normalize(row[active_sec_col])
                        if re.fullmatch(r"\d+(?:-\d+)?", period_label):
                            period_label += "节"
                        row_periods = extract_periods(period_label)
                        for cell_idx, day in active_days.items():
                            if cell_idx >= len(row):
                                continue
                            cell = (row[cell_idx] or "").strip()
                            if not cell:
                                continue

                            periods = extract_periods(cell) or row_periods
                            weeks = extract_weeks(cell)

                            if not periods or not weeks:
                                diag_rows.append({
                                    "文件": pdf_path.name,
                                    "页码": page_no,
                                    "表序": tbl_idx,
                                    "星期": day,
                                    "文本前80字": _normalize(cell)[:80],
                                    "问题": "有课程内容但未识别出节次或周次"
                                })
                                continue

                            for p in periods:
                                if 1 <= p <= MAX_PERIOD:
                                    occupied[name][day][p].update(weeks)
                                    if weeks:
                                        max_week_seen = max(max_week_seen, max(weeks))

        if active_sec_col is None:
            raise ValueError(f"无法识别课表表头：{pdf_path.name}。请使用教务系统导出的 PDF。")

    return occupied, sorted(names), (max_week_seen if max_week_seen > 0 else 18), diag_rows
