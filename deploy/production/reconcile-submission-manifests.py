#!/usr/bin/env python3
"""Reconcile form fingerprints or staged reporting rows using local manifests."""

import argparse
import csv
import hashlib
import json
import re
import shutil
from pathlib import Path
from xml.etree import ElementTree

HEADER = ["instance_id", "sha256"]
SHA256 = re.compile(r"[a-fA-F0-9]{64}")


def read_manifest(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, strict=True)
        if next(rows, None) != HEADER:
            raise ValueError(f"{path}: expected instance_id,sha256 header")
        manifest = {}
        for row in rows:
            if len(row) != 2 or not row[0] or row[0].strip() != row[0] or not SHA256.fullmatch(row[1]):
                raise ValueError(f"{path}: invalid instance ID or fingerprint at line {rows.line_num}")
            instance_id, fingerprint = row
            if instance_id in manifest:
                raise ValueError(f"{path}: duplicate instance ID at line {rows.line_num}")
            manifest[instance_id] = fingerprint.lower()
    return manifest


def read_raw_export(path):
    manifest = {}
    for form in path.iterdir():
        metadata = form / "metadata.json"
        if form.is_symlink() or not form.is_dir() or metadata.is_symlink() or not metadata.is_file():
            raise ValueError(f"{path}: each entry must be a form directory with metadata.json")
        data = json.loads(metadata.read_text(encoding="utf-8"))
        attachments = data.get("attachments") if isinstance(data, dict) else None
        if not isinstance(attachments, list) or any(
            not isinstance(name, str) or not name or Path(name).name != name
            or name in {".", "..", "metadata.json"} for name in attachments
        ):
            raise ValueError(f"{path}: invalid attachment list")
        names = set(attachments)
        if len(names) != len(attachments):
            raise ValueError(f"{path}: duplicate attachment name")
        names.add("form.xml")
        if {entry.name for entry in form.iterdir()} != names | {"metadata.json"}:
            raise ValueError(f"{path}: attachment or form XML inventory does not match metadata")

        fingerprints = {}
        for name in sorted(names):
            attachment = form / name
            if attachment.is_symlink() or not attachment.is_file():
                raise ValueError(f"{path}: form XML and attachments must be regular files")
            digest = hashlib.sha256()
            with attachment.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            fingerprints[name] = digest.hexdigest()
        fingerprint_json = json.dumps(fingerprints, separators=(",", ":"), sort_keys=True)
        manifest[form.name] = hashlib.sha256(fingerprint_json.encode()).hexdigest()
    return manifest


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate JSON field")
    return fields


def read_reporting_rows(path):
    manifest = {}
    with path.open(encoding="utf-8-sig") as stream:
        for line_number, line in enumerate(stream, 1):
            try:
                row = json.loads(line, object_pairs_hook=unique_fields)
            except ValueError:
                raise ValueError(f"{path}: invalid JSON object at line {line_number}") from None
            if not isinstance(row, dict) or row.keys() != {"key", "values"}:
                raise ValueError(f"{path}: expected key and values at line {line_number}")
            key, values = row["key"], row["values"]
            if not isinstance(key, list) or len(key) < 2 or not all(
                isinstance(part, str) and part and part.strip() == part for part in key
            ):
                raise ValueError(f"{path}: invalid logical key at line {line_number}")
            key = tuple(key)
            if key in manifest:
                raise ValueError(f"{path}: duplicate logical key at line {line_number}")
            if not isinstance(values, dict) or not values or not all(
                name and name.strip() == name and (value is None or type(value) in (str, int, bool))
                for name, value in values.items()
            ):
                raise ValueError(f"{path}: invalid reporting values at line {line_number}")
            # Canonical JSON preserves type and distinguishes null from empty text.
            canonical = json.dumps(values, sort_keys=True, separators=(",", ":"))
            manifest[key] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return manifest


def reconcile(source, before, after=None):
    shared = source.keys() & before.keys()
    missing = source.keys() - before.keys()
    conflicts = {key for key in shared if source[key] != before[key]}
    details = {
        "source_only": sorted(missing),
        "equivalent": sorted(shared - conflicts),
        "conflicting": sorted(conflicts),
        "target_only": sorted(before.keys() - source.keys()),
    }

    if after is not None:
        expected = {**before, **{key: source[key] for key in missing}}
        details.update({
            "missing_after": sorted(expected.keys() - after.keys()),
            "unexpected_after": sorted(after.keys() - expected.keys()),
            "changed_after": sorted(key for key in expected.keys() & after.keys() if expected[key] != after[key]),
        })

    discrepancies = any(details.get(name) for name in ("missing_after", "unexpected_after", "changed_after"))
    return details, bool(conflicts or discrepancies)


def stage_source_only(source_path, target_path, destination, source, selected):
    if not selected:
        return 0
    destination_path = destination.resolve()
    if any(destination_path.is_relative_to(root.resolve()) for root in (source_path, target_path)):
        raise ValueError("staging directory must be outside both input inventories")

    destination.mkdir(mode=0o700)
    try:
        for instance_id in selected:
            shutil.copytree(source_path / instance_id, destination / instance_id, symlinks=True)
        if read_raw_export(destination) != {instance_id: source[instance_id] for instance_id in selected}:
            raise ValueError("staged XML or attachment fingerprints differ from the source inventory")
        for instance_id in selected:
            try:
                root = ElementTree.parse(destination / instance_id / "form.xml").getroot()
            except ElementTree.ParseError:
                raise ValueError("a staged form contains invalid XML") from None
            embedded_ids = [node.text for meta in root if meta.tag.rsplit("}", 1)[-1] == "meta"
                            for node in meta if node.tag.rsplit("}", 1)[-1] == "instanceID"]
            if len(embedded_ids) != 1 or not embedded_ids[0] or embedded_ids[0].removeprefix("uuid:") != instance_id:
                raise ValueError("a staged form's XML instance ID differs from its directory ID")
    except (OSError, ValueError):
        shutil.rmtree(destination)
        raise
    return len(selected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Approved source delta")
    parser.add_argument("before", type=Path, help="Complete target inventory at the start of the write window")
    parser.add_argument("--after", type=Path, help="Complete target inventory after the import")
    formats = parser.add_mutually_exclusive_group()
    formats.add_argument("--raw-exports", action="store_true", help="Compare directories from export_domain_forms_raw")
    formats.add_argument("--reporting-rows", action="store_true", help="Verify staged reporting row manifests (JSONL)")
    parser.add_argument("--include-ids", action="store_true", help="Include keys in the private report")
    parser.add_argument("--stage-source-only", type=Path, metavar="NEW_PRIVATE_DIRECTORY",
                        help="Copy source-only raw forms into a new private directory when the comparison is clean")
    args = parser.parse_args()
    if args.stage_source_only is not None and (not args.raw_exports or args.after is not None):
        parser.error("--stage-source-only requires --raw-exports without --after")
    read = read_raw_export if args.raw_exports else read_manifest
    if args.reporting_rows:
        if args.after is None:
            parser.error("--reporting-rows requires --after")
        read = read_reporting_rows
    try:
        source = read(args.source)
        before = read(args.before)
        after = read(args.after) if args.after else None
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(1, f"Invalid manifest: {error}\n")

    details, needs_review = reconcile(source, before, after)
    report = {"counts": {name: len(ids) for name, ids in details.items()}, "needs_review": needs_review}
    if args.stage_source_only is not None and not needs_review:
        try:
            report["staged_count"] = stage_source_only(
                args.source, args.before, args.stage_source_only, source, details["source_only"],
            )
        except (OSError, ValueError) as error:
            parser.exit(1, f"Staging failed: {error}\n")
    if args.include_ids:
        report["logical_keys" if args.reporting_rows else "instance_ids"] = details
    print(json.dumps(report, indent=2))
    return 2 if needs_review else 0


if __name__ == "__main__":
    raise SystemExit(main())
