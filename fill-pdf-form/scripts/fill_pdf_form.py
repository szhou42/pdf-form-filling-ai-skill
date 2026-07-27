#!/usr/bin/env python3
"""List or fill AcroForm fields with pypdf."""

from __future__ import annotations

import argparse
import importlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, NoReturn

PYPI_PACKAGE = "pypdf>=6.4,<7"
DEPENDENCY_DIR = Path(__file__).resolve().parents[1] / ".deps"


def fail(message: str) -> NoReturn:
    print(f"Error: {message}", file=sys.stderr)
    raise SystemExit(2)


def load_pypdf() -> tuple[Any, Any]:
    """Load pypdf, installing it into the skill folder on first use."""
    sys.path.insert(0, str(DEPENDENCY_DIR))
    try:
        module = importlib.import_module("pypdf")
    except ImportError:
        print("First-time setup: preparing the PDF form filler...", flush=True)
        try:
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "install",
                    "--disable-pip-version-check",
                    "--no-input",
                    "--target",
                    str(DEPENDENCY_DIR),
                    PYPI_PACKAGE,
                ],
                check=True,
            )
            importlib.invalidate_caches()
            module = importlib.import_module("pypdf")
        except (OSError, subprocess.CalledProcessError, ImportError) as exc:
            fail(
                "automatic setup failed. Check the internet connection and allow "
                f"Python package installation, then try again ({exc})"
            )
    return module.PdfReader, module.PdfWriter


def json_value(value: Any) -> Any:
    """Convert pypdf values into JSON-friendly primitives."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (list, tuple)):
        return [json_value(item) for item in value]
    return str(value)


def field_summary(fields: dict[str, Any]) -> list[dict[str, Any]]:
    summaries: list[dict[str, Any]] = []
    for name, field in sorted(fields.items()):
        item: dict[str, Any] = {
            "name": name,
            "type": json_value(field.get("/FT")),
            "value": json_value(field.get("/V")),
        }
        states = field.get("/_States_")
        options = field.get("/Opt")
        if states is not None:
            item["states"] = json_value(states)
        if options is not None:
            item["options"] = json_value(options)
        summaries.append(item)
    return summaries


def read_values(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        fail(f"values file not found: {path}")
    except json.JSONDecodeError as exc:
        fail(f"invalid JSON in {path}: {exc}")
    if not isinstance(data, dict):
        fail("values JSON must be an object of field-name/value pairs")
    return data


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="List or fill editable AcroForm PDF fields."
    )
    parser.add_argument("input_pdf", type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument(
        "--list-fields", action="store_true", help="print fields as JSON"
    )
    action.add_argument("--values", type=Path, help="JSON object of field values")
    parser.add_argument("--output", type=Path, help="new PDF path (required with --values)")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not args.input_pdf.is_file():
        fail(f"input PDF not found: {args.input_pdf}")
    PdfReader, PdfWriter = load_pypdf()

    try:
        reader = PdfReader(args.input_pdf)
        fields = reader.get_fields() or {}
    except Exception as exc:
        fail(f"could not read PDF: {exc}")

    if not fields:
        fail("no AcroForm fields found; the PDF may be scanned, flattened, or XFA-based")

    if args.list_fields:
        print(json.dumps(field_summary(fields), indent=2, ensure_ascii=False))
        return

    if args.output is None:
        fail("--output is required with --values")
    if args.input_pdf.resolve() == args.output.resolve():
        fail("output must be different from the input PDF")
    if args.output.exists():
        fail(f"output already exists: {args.output}")

    values = read_values(args.values)
    unknown = sorted(set(values) - set(fields))
    if unknown:
        fail("unknown field name(s): " + ", ".join(unknown))
    if not values:
        fail("values JSON is empty")

    try:
        writer = PdfWriter()
        writer.append(reader)
        for page in writer.pages:
            writer.update_page_form_field_values(
                page, values, auto_regenerate=False
            )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        writer.write(args.output)
    except Exception as exc:
        fail(f"could not fill PDF: {exc}")

    unfilled = sorted(set(fields) - set(values))
    print(f"Wrote {args.output}")
    print(f"Filled {len(values)} field(s); {len(unfilled)} field(s) not supplied.")
    if unfilled:
        print("Unfilled: " + ", ".join(unfilled))


if __name__ == "__main__":
    main()
