"""Đổi file Excel của BTC thành các CSV mà app đọc, giữ nguyên tên cột.

Chạy: python -m app.import_xlsx "data/raw/<file>.xlsm" data/real
"""
import csv
import sys
from datetime import datetime
from pathlib import Path

import openpyxl

TABLES = ("Films", "Episodes", "Schedule_History", "Knowledge", "QA", "Brand_Policy")


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    text = str(value)
    return text[:-2] if text.endswith(".0") and text[:-2].isdigit() else text


def convert(source, target) -> dict[str, int]:
    out = Path(target)
    out.mkdir(parents=True, exist_ok=True)
    book = openpyxl.load_workbook(source, read_only=True, data_only=True)   # không chạy macro
    counts = {}
    for name in TABLES:
        rows = [r for r in book[name].iter_rows(values_only=True) if any(c is not None for c in r)]
        with (out / f"{name.lower()}.csv").open("w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows([_cell(c) for c in r] for r in rows)
        counts[name] = len(rows) - 1
    book.close()
    return counts


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(convert(sys.argv[1], sys.argv[2]))
