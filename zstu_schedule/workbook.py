from xlsxwriter import Workbook

from .pdf import MAX_PERIOD, WEEKDAYS, parse_pdfs_in_dir


DIAGNOSTIC_COLUMNS = ("文件", "页码", "表序", "星期", "文本前80字", "问题")


def make_weekly_sheets(pdf_dir=".", output="无课表.xlsx"):
    occupied, names, max_weeks, diagnostics = parse_pdfs_in_dir(pdf_dir)
    options = {"strings_to_formulas": False, "strings_to_urls": False}

    with Workbook(output, options) as workbook:
        for week in range(1, max_weeks + 1):
            sheet = workbook.add_worksheet(f"第{week}周")
            for index, day in enumerate(WEEKDAYS):
                col = index * 3
                sheet.set_column(col, col, 6)
                sheet.set_column(col + 1, col + 1, 20)
                sheet.write_row(0, col, ("节次", f"{day}无课同学"))
                for period in range(1, MAX_PERIOD + 1):
                    free = [
                        name for name in names
                        if week not in occupied[name][day].get(period, set())
                    ]
                    sheet.write_row(period, col, (period, ",".join(free)))

        if diagnostics:
            sheet = workbook.add_worksheet("解析诊断")
            sheet.write_row(0, 0, DIAGNOSTIC_COLUMNS)
            for row, diagnostic in enumerate(diagnostics, start=1):
                sheet.write_row(row, 0, [diagnostic.get(key) for key in DIAGNOSTIC_COLUMNS])

    return len(diagnostics)
