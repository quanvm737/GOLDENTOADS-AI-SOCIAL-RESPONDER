"""CSV integrity checks evaluated with Evidently's data quality tests."""
from __future__ import annotations

import csv
import re
from pathlib import Path

import pandas as pd
from evidently.legacy.test_suite import TestSuite
from evidently.legacy.tests import TestColumnValueMin
from evidently.legacy.pipeline.column_mapping import ColumnMapping


TABLES = {
    "films": {"required": ("film_id", "title"), "keys": ("film_id",), "codes": {"film_id": r"FILM\d+"}},
    "episodes": {"required": ("episode_id", "film_id"), "keys": ("episode_id",), "codes": {"episode_id": r"EP\d+"}},
    "knowledge": {"required": ("content", "valid_from"), "keys": (), "codes": {}},
    "schedule_history": {"required": ("film_id", "announced_at"), "keys": (), "codes": {}},
    "qa": {"required": (), "keys": (), "codes": {}},
    "brand_policy": {"required": ("rule",), "keys": ("policy_id",), "codes": {"policy_id": r"BP\d+"}},
}
DATE_COLUMNS = ("valid_from", "valid_to", "announced_at", "air_at", "scheduled_release_at", "available_from", "release_at")


def _read(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def _check(name: str, table: str, failures: list[str]) -> dict:
    """Use an Evidently TestSuite threshold to make every outcome pass/fail."""
    values = [0] * len(failures) if failures else [1]
    frame = pd.DataFrame({"valid": values})
    suite = TestSuite(tests=[TestColumnValueMin("valid", gte=1)])
    suite.run(reference_data=None, current_data=frame,
              column_mapping=ColumnMapping(numerical_features=["valid"]))
    result = suite.as_dict()["tests"][0]
    return {
        "name": name,
        "table": table,
        "passed": result["status"] == "SUCCESS",
        "failed_count": len(failures),
        "detail": "; ".join(failures[:5]) if failures else result["description"],
    }


def validate_data(data_dir: str | Path) -> dict:
    """Validate known LumaPlay CSV tables without changing input data."""
    root = Path(data_dir)
    # The existing app validator covers the organizer's canonical CSV schema.
    # Reuse its findings for that layout; the mock fixtures use a smaller schema,
    # so those continue through the Evidently-backed checks below.
    films_path, episodes_path = root / "films.csv", root / "episodes.csv"
    if films_path.exists() and episodes_path.exists():
        film_headers, _ = _read(films_path)
        episode_headers, _ = _read(episodes_path)
        if {"content_type", "access_tier"}.issubset(film_headers) and "episode_number" in episode_headers:
            from app.validate import validate as validate_canonical

            checks = []
            for finding in validate_canonical(root):
                examples = finding.get("examples", [])
                failures = [str(value) for value in examples]
                failures.extend([finding["check"]] * max(0, int(finding.get("count", 0)) - len(failures)))
                checks.append(_check(finding["check"], finding["table"],
                                     failures or [finding["check"]]))
            return {"passed": all(item["passed"] for item in checks),
                    "failed": sum(not item["passed"] for item in checks), "checks": checks,
                    "validator": "app.validate + Evidently thresholds"}

    tables: dict[str, tuple[list[str], list[dict[str, str]]]] = {}
    checks: list[dict] = []
    for table, spec in TABLES.items():
        path = root / f"{table}.csv"
        if not path.exists():
            checks.append(_check("required_file", table, [f"Missing {path.name}"]))
            continue
        try:
            headers, rows = _read(path)
            tables[table] = headers, rows
        except (OSError, csv.Error, UnicodeError) as error:
            checks.append(_check("csv_readable", table, [f"{type(error).__name__}: {error}"]))
            continue

        missing_headers = [column for column in spec["required"] if column not in headers]
        if table == "knowledge" and not ({"knowledge_id", "source_id"} & set(headers)):
            missing_headers.append("knowledge_id/source_id")
        if table == "schedule_history" and not ({"schedule_id", "source_id"} & set(headers)):
            missing_headers.append("schedule_id/source_id")
        checks.append(_check("required_columns", table, [f"Missing column {name}" for name in missing_headers]))

        required_values = list(spec["required"])
        if table in {"knowledge", "schedule_history"}:
            key = "knowledge_id" if table == "knowledge" else "schedule_id"
            key = key if key in headers else "source_id"
            required_values += [key]
        nulls = [f"row {index}: {column}" for index, row in enumerate(rows, 2)
                 for column in required_values if column in headers and not (row.get(column) or "").strip()]
        checks.append(_check("required_values", table, nulls))

        keys = list(spec["keys"])
        for candidate in (("knowledge_id" if "knowledge_id" in headers else "source_id",)
                          if table == "knowledge" else
                          ("schedule_id" if "schedule_id" in headers else "source_id",)
                          if table == "schedule_history" else ()):
            keys.extend(candidate)
        duplicate_failures = []
        for key in keys:
            if key not in headers:
                continue
            seen: set[str] = set()
            for index, row in enumerate(rows, 2):
                value = (row.get(key) or "").strip()
                if value and value in seen:
                    duplicate_failures.append(f"row {index}: duplicate {key}={value}")
                seen.add(value)
        checks.append(_check("unique_keys", table, duplicate_failures))

        format_failures = []
        for column in DATE_COLUMNS:
            if column not in headers:
                continue
            for index, row in enumerate(rows, 2):
                value = (row.get(column) or "").strip()
                if value:
                    try:
                        pd.to_datetime(value, errors="raise")
                    except (ValueError, TypeError, OverflowError):
                        format_failures.append(f"row {index}: {column}={value!r} is not a date")
        code_patterns = dict(spec["codes"])
        if table == "knowledge":
            code_key = "source_id" if "source_id" in headers else "knowledge_id"
            if code_key in headers:
                code_patterns[code_key] = r"KN\d+"
        if table == "schedule_history":
            code_key = "source_id" if "source_id" in headers else "schedule_id"
            if code_key in headers:
                code_patterns[code_key] = r"SCH\d+"
        for column, pattern in code_patterns.items():
            if column not in headers:
                continue
            format_failures.extend(f"row {index}: {column}={row.get(column)!r} does not match {pattern}"
                                   for index, row in enumerate(rows, 2)
                                   if row.get(column) and not re.fullmatch(pattern, row[column].strip()))
        checks.append(_check("formats", table, format_failures))

        range_failures = []
        if "valid_from" in headers and "valid_to" in headers:
            for index, row in enumerate(rows, 2):
                start, end = (row.get("valid_from") or "").strip(), (row.get("valid_to") or "").strip()
                if start and end:
                    try:
                        if pd.to_datetime(start) > pd.to_datetime(end):
                            range_failures.append(f"row {index}: valid_to precedes valid_from")
                    except (ValueError, TypeError, OverflowError):
                        pass  # Invalid date format is reported by the format check.
        checks.append(_check("validity_window", table, range_failures))

    film_ids = {row.get("film_id", "").strip() for row in tables.get("films", ([], []))[1]}
    for table in ("episodes", "schedule_history"):
        rows = tables.get(table, ([], []))[1]
        failures = [f"row {index}: film_id={row.get('film_id')!r} not found in films"
                    for index, row in enumerate(rows, 2)
                    if row.get("film_id", "").strip() and row["film_id"].strip() not in film_ids]
        checks.append(_check("film_reference", table, failures))

    return {"passed": all(item["passed"] for item in checks), "failed": sum(not item["passed"] for item in checks),
            "checks": checks}
