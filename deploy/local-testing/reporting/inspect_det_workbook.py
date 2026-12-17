#!/usr/bin/env python3
"""Inventory an Excel Data Export Tool query locally without running the export."""

import argparse
import hashlib
import io
import json
import sys
from pathlib import Path

from commcare_export import __version__, builtin_queries, excel_query
from openpyxl import load_workbook


def inventory(workbook_path, with_organization=False, value_or_root=False):
    if workbook_path.suffix.lower() != ".xlsx":
        raise ValueError("an .xlsx query workbook is required")
    contents = workbook_path.read_bytes()
    workbook = load_workbook(io.BytesIO(contents), keep_links=False)
    try:
        try:
            mappings = excel_query.compile_mappings(workbook["Mappings"]) if "Mappings" in workbook else None
        except Exception:
            raise ValueError("the Mappings worksheet could not be parsed") from None
        enforcer = builtin_queries.ColumnEnforcer() if with_organization else None
        tables = []
        for number, sheet in enumerate(workbook.worksheets, 1):
            if sheet.title == "Mappings":
                continue
            try:
                parsed = excel_query.parse_sheet(sheet, mappings, enforcer, value_or_root)
                excel_query.check_columns([parsed], ["id"])
                excel_query.check_field_length([parsed], 128)  # SQL Server identifier limit.
                expressions = parsed.body.to_jvalue()["List"]
                columns = parsed.columns
                if (len(columns) != len(expressions) or len(set(columns)) != len(expressions)
                        or any(not isinstance(column, str) or not column.strip() for column in columns)):
                    raise ValueError("invalid output columns")
                if not isinstance(parsed.name, str) or not parsed.name.strip() or len(parsed.name) > 128:
                    raise ValueError("invalid output table")
            except Exception:
                # DET may skip a worksheet it cannot parse. The inventory must
                # stop instead of issuing a partial mapping as if it were complete.
                raise ValueError(f"worksheet {number} is not a valid DET SQL output sheet") from None
            tables.append({
                "worksheet": sheet.title,
                "output_table": parsed.name,
                "api_resource": parsed.data_source,
                "api_selection": parsed.source.to_jvalue(),
                "repeat_expression": parsed.root_expr.to_jvalue() if parsed.root_expr else None,
                "fields": [
                    {
                        "output_column": column,
                        "declared_type": parsed.data_types[index].v if index < len(parsed.data_types) else None,
                        "expression": expressions[index],
                    }
                    for index, column in enumerate(columns)
                ],
            })
        if not tables:
            raise ValueError("no DET SQL output sheets found")
        return {
            "workbook_sha256": hashlib.sha256(contents).hexdigest(),
            "det_version": __version__,
            "with_organization": with_organization,
            "export_root_if_no_subdocument": value_or_root,
            "tables": tables,
        }
    finally:
        workbook.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--with-organization", action="store_true")
    parser.add_argument("--export-root-if-no-subdocument", action="store_true")
    args = parser.parse_args()
    try:
        result = inventory(args.workbook, args.with_organization, args.export_root_if_no_subdocument)
        output = json.dumps(result, indent=2, default=str)
    except ValueError as error:
        parser.exit(1, str(error) + "\n")
    except Exception:
        parser.exit(1, "The DET workbook could not be read.\n")
    print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
