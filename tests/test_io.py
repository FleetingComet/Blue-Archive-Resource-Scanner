from pathlib import Path

import pytest

from src.utils.data.io import (
    CorruptJSONError,
    read_json,
    read_json_or,
    update_count,
    write_json,
)


class TestIO:
    def test_read_write_roundtrip(self, tmp_path: Path):
        path = tmp_path / "test.json"
        data = {"a": 1, "b": [2, 3]}

        write_json(path, data)

        assert read_json(path) == data

    def test_read_missing_file_is_none(self, tmp_path: Path):
        assert read_json(tmp_path / "missing.json") is None

    def test_read_corrupt_file_raises(self, tmp_path: Path):
        path = tmp_path / "bad.json"
        path.write_text("{not json", encoding="utf-8")

        with pytest.raises(CorruptJSONError):
            read_json(path)

    def test_read_list_payload(self, tmp_path: Path):
        path = tmp_path / "list.json"
        write_json(path, [{"id": 1}, {"id": 2}])

        assert read_json(path) == [{"id": 1}, {"id": 2}]

    def test_read_json_or_defaults_only_when_missing(self, tmp_path: Path):
        assert read_json_or(tmp_path / "missing.json", []) == []

        path = tmp_path / "data.json"
        write_json(path, {"a": 1})
        assert read_json_or(path, {}) == {"a": 1}

    def test_read_json_or_still_raises_on_corrupt(self, tmp_path: Path):
        path = tmp_path / "bad.json"
        path.write_text("nope", encoding="utf-8")

        with pytest.raises(CorruptJSONError):
            read_json_or(path, {})

    def test_update_count(self, tmp_path: Path):
        path = tmp_path / "counts.json"
        update_count(path, "Item A", 10)
        update_count(path, "Item B", 5)

        data = read_json(path)
        assert data["Item A"] == 10
        assert data["Item B"] == 5

    def test_update_count_never_overwrites_corrupt_file(self, tmp_path: Path):
        path = tmp_path / "counts.json"
        path.write_text("{broken", encoding="utf-8")

        with pytest.raises(CorruptJSONError):
            update_count(path, "Item A", 10)

        assert path.read_text(encoding="utf-8") == "{broken"
