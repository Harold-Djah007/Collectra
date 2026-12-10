"""Exercise workbook inventory using synthetic DET sheets."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("commcare_export")
from openpyxl import Workbook

from inspect_det_workbook import inventory


def workbook_fixture(tmp_path):
    workbook = Workbook()
    forms = workbook.active
    forms.title = "Form Sheet"
    forms.append(["Data Source", "Table Name", "Field", "Source Field", "Data Type",
                  "Filter Name", "Filter Value", "Alternate Source Fields"])
    forms.append(["form", "fixture_forms", "id", "id", None, "xmlns.exact", "urn:fixture:v1"])
    forms.append([None, None, "recorded_site", "form.meta.collectra_location_id", "text",
                  "xmlns.exact", "urn:fixture:v2", "form.site"])
    repeats = workbook.create_sheet("fixture_repeats")
    repeats.append(["Data Source", "Field", "Source Field"])
    repeats.append(["form[*].form.readings", "id", "reading_id"])
    repeats.append([None, "units", "units"])
    path = tmp_path / "synthetic.xlsx"
    return workbook, path


def test_inventory_preserves_filters_fields_and_repeat_grain(tmp_path):
    workbook, path = workbook_fixture(tmp_path)
    workbook.save(path)
    result = inventory(path)
    assert result["workbook_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    forms, repeats = result["tables"]
    assert forms["worksheet"] == "Form Sheet"
    assert forms["output_table"] == "fixture_forms"
    assert forms["api_resource"] == "form"
    assert forms["api_selection"]["Apply"]["args"][-1] == {
        "Lit": {"xmlns.exact": ["urn:fixture:v1", "urn:fixture:v2"]},
    }
    assert forms["fields"][1]["output_column"] == "recorded_site"
    assert forms["fields"][1]["declared_type"] == "text"
    compiled_expression = json.dumps(forms["fields"][1]["expression"])
    assert "form.meta.collectra_location_id" in compiled_expression
    assert "form.site" in compiled_expression
    assert repeats["output_table"] == "fixture_repeats"
    assert repeats["repeat_expression"] == {"Ref": "form.readings"}


def test_inventory_applies_job_options_to_workbook_outputs(tmp_path):
    workbook, path = workbook_fixture(tmp_path)
    workbook.save(path)
    result = inventory(path, with_organization=True, value_or_root=True)
    forms, repeats = result["tables"]
    assert forms["fields"][-1] == {
        "output_column": "commcare_userid",
        "declared_type": None,
        "expression": {"Ref": "$.metadata.userID"},
    }
    assert repeats["repeat_expression"]["Apply"]["fn"] == {"Ref": "_or_raw"}


@pytest.mark.parametrize("bad_sheet", ["malformed", "missing-id"])
def test_inventory_cli_holds_a_partial_workbook(tmp_path, bad_sheet):
    workbook, path = workbook_fixture(tmp_path)
    sheet = workbook.create_sheet("Incomplete")
    sheet.append(["Data Source", "Field", "Source Field"])
    if bad_sheet == "missing-id":
        sheet.append(["form", "units", "form.units"])
    else:
        sheet.append(["form[", "id", "id"])
    workbook.save(path)
    cli = Path(__file__).with_name("inspect_det_workbook.py")
    result = subprocess.run([sys.executable, cli, path], capture_output=True, text=True, check=False)
    assert result.returncode == 1
    assert not result.stdout
    assert "worksheet 3" in result.stderr
