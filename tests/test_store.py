"""Tests for state persistence."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from roofz_watch import store


class StoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "seen.json"
        self.addCleanup(self._tmp.cleanup)

    def test_load_returns_empty_dict_when_file_missing(self) -> None:
        self.assertEqual(store.load(self.path), {})

    def test_saved_state_round_trips(self) -> None:
        state = {"12906689": "available", "12906690": "option"}

        store.save(self.path, state)

        self.assertEqual(store.load(self.path), state)

    def test_load_returns_empty_dict_when_file_is_corrupt(self) -> None:
        self.path.write_text("{not valid json", encoding="utf-8")

        self.assertEqual(store.load(self.path), {})

    def test_save_creates_missing_parent_directories(self) -> None:
        nested = Path(self._tmp.name) / "a" / "b" / "seen.json"

        store.save(nested, {"1": "available"})

        self.assertEqual(store.load(nested), {"1": "available"})

    def test_save_leaves_no_temp_files_behind(self) -> None:
        store.save(self.path, {"1": "available"})

        self.assertEqual(
            [p.name for p in Path(self._tmp.name).iterdir()], ["seen.json"]
        )

    def test_save_does_not_truncate_existing_state_when_serialization_fails(self) -> None:
        """An unserializable value must not destroy previously good state.

        A plain `open(path, 'w')` truncates before the write fails, leaving an
        empty file — which would make every listing look new and fire a burst of
        duplicate alerts. Writing to a temp file and renaming prevents that.
        """
        store.save(self.path, {"1": "available"})

        with self.assertRaises(TypeError):
            store.save(self.path, {"2": object()})

        self.assertEqual(store.load(self.path), {"1": "available"})


if __name__ == "__main__":
    unittest.main()
