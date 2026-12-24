"""Process UTF-8 capstone sample records using only the Python standard library."""

import csv
import os


RECORD_FIELDS = {
    "employees.txt": ("employee_id", "name", "department"),
    "assets.txt": ("asset_id", "name", "category"),
    "tickets.txt": ("ticket_id", "title", "status"),
}


def read_text(path: str | os.PathLike) -> str:
    """Read UTF-8 text while preserving the original line endings."""
    with open(path, encoding="utf-8", newline="") as source:
        return source.read()


def write_text(path: str | os.PathLike, content: str) -> None:
    """Write UTF-8 text, replacing the previous content."""
    with open(path, "w", encoding="utf-8", newline="") as destination:
        destination.write(content)


def append_text(path: str | os.PathLike, content: str) -> None:
    """Append UTF-8 text exactly as supplied."""
    with open(path, "a", encoding="utf-8", newline="") as destination:
        destination.write(content)


def count_text(path: str | os.PathLike) -> dict[str, int]:
    """Count logical lines, whitespace-delimited words and Unicode characters."""
    content = read_text(path)
    return {"lines": len(content.splitlines()), "words": len(content.split()),
            "characters": len(content)}


def parse_records(path: str | os.PathLike) -> list[dict[str, str]]:
    """Parse a supported CSV text file, keeping the first record for each ID."""
    fields = RECORD_FIELDS[os.path.basename(path)]
    records = {}
    with open(path, encoding="utf-8", newline="") as source:
        reader = csv.reader(source, strict=True)
        if tuple(next(reader, ())) != fields:
            raise ValueError("Unexpected record header.")
        for row in reader:
            if not row:
                continue
            values = [value.strip() for value in row]
            if len(values) != len(fields) or not all(values):
                raise ValueError(f"Invalid record at line {reader.line_num}.")
            records.setdefault(values[0], dict(zip(fields, values)))
    return list(records.values())


def process_files(directory: str | os.PathLike) -> dict[str, list[dict[str, str]]]:
    """Parse known inputs and archive successful files without overwriting archives."""
    archive = os.path.join(directory, "archive")
    filenames = sorted(set(os.listdir(directory)) & RECORD_FIELDS.keys())
    processed = {}
    for filename in filenames:
        source = os.path.join(directory, filename)
        processed[filename] = parse_records(source)
        destination = os.path.join(archive, filename)
        if os.path.exists(destination):
            raise FileExistsError(destination)
    if processed:
        os.makedirs(archive, exist_ok=True)
        for filename in processed:
            os.replace(os.path.join(directory, filename), os.path.join(archive, filename))
    return processed
