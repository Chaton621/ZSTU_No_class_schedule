import argparse

from pdfplumber.utils.exceptions import PdfminerException
from xlsxwriter.exceptions import FileCreateError

from .workbook import make_weekly_sheets


def main():
    parser = argparse.ArgumentParser(description="从教务系统导出的 PDF 课表生成逐周无课表")
    parser.add_argument("--input-dir", default=".", help="PDF 课表目录，默认当前目录")
    parser.add_argument("--output", default="无课表.xlsx", help="生成的 Excel 文件路径")
    args = parser.parse_args()
    try:
        diagnostic_count = make_weekly_sheets(pdf_dir=args.input_dir, output=args.output)
    except (OSError, ValueError, PdfminerException, FileCreateError) as error:
        parser.exit(1, f"生成失败：{error}\n")

    print(f"已生成无课表：{args.output}")
    if diagnostic_count:
        print(f"请查看「解析诊断」工作表中的 {diagnostic_count} 条记录。")


if __name__ == "__main__":
    main()
