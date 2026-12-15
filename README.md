# 浙江理工大学无课表生成器

读取浙江理工大学教务系统导出的个人 PDF **课表**，生成按周分工作表的 Excel 无课表。每张表列出星期一至星期五第 1–12 节的空闲同学，支持单周、双周和跨页课表。

## 安装与运行

```bash
python -m pip install -r requirements.txt
python -m zstu_schedule --input-dir ./schedules --output 无课表.xlsx
```

1. 将教务系统导出的个人课表保存到同一个目录。例如，将同学的课表命名为 `张三.pdf` 或 `张三(课表).pdf`，程序从文件名提取姓名。
2. 将 `--input-dir` 指向该目录。省略参数时读取当前目录，并生成 `无课表.xlsx`。`python 1.0.py` 也可使用相同参数。
3. 打开 Excel 核对结果。如果有「解析诊断」工作表，请检查其中标出的页面和周次。

此工具按教务系统的表格格式提取文字和栏位。扫描版 PDF 或格式变化可能需要先转换或调整解析规则。课表和生成的 Excel 都可能含个人信息，请在本地处理后按需分享。

## 项目结构

- `zstu_schedule/pdf.py` 提取姓名、星期、节次和占用周次，并记录无法解析的单元格。重复姓名会提示调整文件名。
- `zstu_schedule/workbook.py` 根据占用记录创建每周无课名单与诊断页。
- `zstu_schedule/__main__.py` 负责命令行和错误提示。

原创代码和文档采用 [MIT License](LICENSE)。
