"""Проверки на закреплённой редакции ТЕ 3.5.0 C. Изменяем только копии в памяти."""

import contextlib
import copy
import io
import json
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

import generate
import verify


class Registers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = generate.HERE.parents[1] / verify.SOURCE
        cls.source = cls.path.read_text(encoding="utf-8")
        cls.data = generate.build(cls.path.name, cls.source)
        cls.snapshot = generate.HERE / f"{cls.path.stem}_REGISTERS.json"

    def test_exact_snapshot(self):
        self.assertEqual(self.data["source"]["sha256"], verify.PIN_SHA256)
        self.assertEqual(generate.serialize(self.data), self.snapshot.read_bytes())
        with contextlib.redirect_stdout(io.StringIO()):
            verify.verify_register(self.source, json.loads(self.snapshot.read_bytes()))

    def test_inventory(self):
        records = self.data["records"]
        self.assertEqual(len(records), 125)
        self.assertEqual(sum(len(r["bases"]) for r in records), 339)
        self.assertEqual(sum(a.endswith("_RC") for r in records for a, _ in r["bases"]), 17)
        self.assertEqual(Counter(r["status"] for r in records), {"К": 71, "ПИ": 6, "И": 48})
        self.assertEqual(len({r["method"] for r in records}), 11)
        self.assertEqual(sum(not r["bases"] for r in records), 16)
        self.assertEqual({r["unit"]: r["status"] for r in records}["K-A4"], "И")
        self.assertEqual(len(self.data["anchors"]), 418)
        self.assertEqual(len(self.data["bottom_registers"]), 5)
        self.assertEqual(len(self.data["deviations"]), 18)
        self.assertEqual(len(self.data["application_register"]["rows"]), 5)
        self.assertEqual(len(self.data["sources"]["rows"]), 2)

    def test_names_and_aliases(self):
        names = {r["id"]: r for r in self.data["names"]}
        self.assertEqual(Counter(r["scope"] for r in names.values()),
                         {"register": 31, "proposal": 1, "withdrawn": 2})
        self.assertEqual({a["id"]: a["record"] for a in self.data["aliases"]},
                         {"N-01_RC": "РВ-077", "N-06": "РВ-072", "N-14": "РВ-010", "N-37_R": "РВ-008"})
        self.assertEqual((names["N-37_R"]["level"], names["N-37_R"]["status"]), (4, "И"))
        row = next(r for r in self.data["records"] if r["id"] == names["N-37_R"]["record"])
        self.assertEqual((row["level"], row["status"]), (1, "К"))
        self.assertEqual(names["N-12_R"]["title"], names["N-22_R"]["title"])
        self.assertIsNone(names["N-12_R"]["record"])
        self.assertIsNone(names["N-22_R"]["status"])
        self.assertNotIn("K-C01", {r["unit"] for r in self.data["records"]})

    def test_open_remainder(self):
        questions = self.data["questions"]
        self.assertEqual(len(questions), 10)
        partial = {q["id"]: q for q in questions if q["state"] == "частично закрыто"}
        self.assertEqual(set(partial), {"Q-17_R", "Q-20_R"})
        for i in range(1, 5):
            self.assertIn(f"\n{i}. ", partial["Q-20_R"]["detail"]["markdown"])
        self.assertIn("Q-20_R", self.data["question_impact"]["markdown"])

    def test_number_is_not_position(self):
        # У записи меняем только идентификатор со всеми его вхождениями.
        source = self.source.replace("РВ-007", "РВ-126").replace("rv-007", "rv-126")
        data = generate.build(self.path.name, source)
        self.assertEqual([r["id"] for r in data["records"][6:8]], ["РВ-126", "РВ-008"])
        with contextlib.redirect_stdout(io.StringIO()):
            verify.verify_register(source, data)

    def test_wrong_order(self):
        lines = self.source.splitlines()
        i = self.data["records"][6]["line"] - 1
        lines[i], lines[i+1] = lines[i+1], lines[i]
        with self.assertRaisesRegex(ValueError, "порядок основания"):
            generate.build(self.path.name, "\n".join(lines))

    def test_damaged_source(self):
        for old, new in [
            ("[K-D01 / РВ-007](#rv-007)", "[K-D02 / РВ-008](#rv-008)"),
            ("[K-D01 / РВ-007](#rv-007)", "[K-D01 / РВ-008](#rv-008)"),
            ("[K-D01 / РВ-007](#rv-007)", "[K-D01 / РВ-007](#rv-008)"),
            ("[N-01_RC / РВ-077]", "[N-01_R / РВ-077]"),
            ("[P4](#unit-p4)", "[P4](#unit-d1)"),
            ("Позиция<br>**К**", "Позиция<br>**?**"),
            ("Постулат | — | — |", "Постулат | [P4 / РВ-001](#rv-001) | — |"),
            ("Постулат | — | — |", "Постулат | — |"),
            ('<a id="rv-008"></a>', '<a id="rv-007"></a>'),
            ("| [N-01_RC](#unit-n-01)", "| [N-01_R](#unit-n-01)"),
            ("[РВ-077](#rv-077) |", "[РВ-008](#rv-008) |"),
            ("| N-21_R |", "| N-06 |"),
            ("| Q-11 |", "| Q-10 |"),
            ('<a id="bottom-beginning"></a>', ""),
            ("| Предмет | Изменение |", "| Предмет | Пояснение |"),
            ("339 пар непосредственных оснований", "338 пар непосредственных оснований"),
        ]:
            with self.subTest(old=old, new=new):
                self.assertIn(old, self.source)
                with self.assertRaises((ValueError, KeyError)):
                    generate.build(self.path.name, self.source.replace(old, new, 1))

    def test_corrupt_export(self):
        for key, field in [("records", "status"), ("aliases", "record"), ("names", "definition"),
                           ("deviations", "subject"), ("questions", "status")]:
            with self.subTest(field=field):
                data = copy.deepcopy(self.data)
                data[key][0][field] = "подмена"
                with self.assertRaises(ValueError), contextlib.redirect_stdout(io.StringIO()):
                    verify.verify_register(self.source, data)

    def test_read_only(self):
        with tempfile.TemporaryDirectory() as work:
            for file in ("source.md", "old.json"):
                dest = Path(work) / file
                dest.write_bytes(b"untouched")
                command = [sys.executable, "-B", str(generate.HERE / "generate.py"),
                           str(self.path), "--output", str(dest)]
                self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
                self.assertEqual(dest.read_bytes(), b"untouched")


if __name__ == "__main__":
    unittest.main()
