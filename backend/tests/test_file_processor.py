"""Verify the standalone file processor with isolated UTF-8 inputs."""

import pytest

from app.services.file_processor import (
    RECORD_FIELDS, append_text, count_text, parse_records, process_files, read_text, write_text,
)


def test_text_io_and_counts(tmp_path):
    path = tmp_path / "notes.txt"
    write_text(path, "Café test\n")
    append_text(path, "Second line")
    assert read_text(path) == "Café test\nSecond line"
    assert count_text(path) == {"lines": 2, "words": 4, "characters": 21}
    write_text(path, "")
    assert count_text(path) == {"lines": 0, "words": 0, "characters": 0}
    with pytest.raises(FileNotFoundError):
        read_text(tmp_path / "missing.txt")


@pytest.mark.parametrize("filename", RECORD_FIELDS)
def test_parse_and_deduplicate(tmp_path, filename):
    path = tmp_path / filename
    fields = RECORD_FIELDS[filename]
    write_text(path, ",".join(fields) + '\n1,"Café, test",A\n2,Other,B\n1,Duplicate,C\n')
    assert parse_records(path) == [dict(zip(fields, ("1", "Café, test", "A"))),
                                   dict(zip(fields, ("2", "Other", "B")))]


def test_process_and_archive(tmp_path):
    for filename, fields in RECORD_FIELDS.items():
        write_text(tmp_path / filename, ",".join(fields) + "\n1,Example,A\n")
    write_text(tmp_path / "unrelated.txt", "unrelated")
    result = process_files(tmp_path)
    assert list(result) == sorted(RECORD_FIELDS)
    assert sorted(path.name for path in (tmp_path / "archive").iterdir()) == sorted(RECORD_FIELDS)
    assert all(parse_records(tmp_path / "archive" / name) == result[name] for name in result)
    assert sorted(path.name for path in tmp_path.iterdir()) == ["archive", "unrelated.txt"]
    assert process_files(tmp_path) == {}


def test_invalid_input_and_archive_collision(tmp_path):
    path = tmp_path / "assets.txt"
    write_text(path, "asset_id,name,category\n1,Example\n")
    with pytest.raises(ValueError):
        process_files(tmp_path)
    assert path.exists()
    assert not (tmp_path / "archive").exists()
    write_text(path, "asset_id,name,category\n1,Example,A\n")
    process_files(tmp_path)
    write_text(path, "asset_id,name,category\n2,Another,B\n")
    with pytest.raises(FileExistsError):
        process_files(tmp_path)
    assert path.exists()
    assert parse_records(tmp_path / "archive" / path.name)[0]["asset_id"] == "1"
