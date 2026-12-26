"""Black-box CLI tests with independent expectations."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
SAMPLE = HERE / "sample.csv"
HEADER = "actual,A,B\n"


class ForecastTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "input.csv"

    def cli(self, *args, invalid=False):
        result = subprocess.run([sys.executable, HERE / "forecast_compare.py", *args],
                                capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 2 if invalid else 0, result)
        if invalid:
            self.assertEqual(result.stdout, b"")
            self.assertTrue(result.stderr.strip())
            self.assertNotIn(b"Traceback", result.stderr)
        else:
            self.assertEqual(result.stderr, b"")
            return result.stdout

    def test_sample_bytes_and_unit_weight(self):
        expected = (HERE / "expected.json").read_bytes()
        self.assertEqual(self.cli(SAMPLE), expected)
        self.assertEqual(self.cli(SAMPLE, "--multiplier", "2"), expected)
        unit = json.loads(expected)
        unit["multiplier"] = "1"
        for key, a, b in [("full", "14", "19"), ("first_half", "6", "9"),
                          ("second_half", "8", "10")]:
            unit[key]["A"]["penalty"] = a
            unit[key]["B"]["penalty"] = b
            unit[key]["winner_penalty"] = "A"
        self.assertEqual(json.loads(self.cli(SAMPLE, "--multiplier", "1")), unit)

    def test_thresholds_both_directions(self):
        # Rows, U/O pairs, type, intersection, below, above, constant winner.
        cases = [
            ("10,9,9\n10,11,11", ("1","1"), ("1","1"), "all_tie", None, None, None, "tie"),
            ("10,9,9\n10,11,12", ("1","1"), ("1","2"), "no_tie", None, None, None, "A"),
            ("10,9,8\n10,11,12", ("1","1"), ("2","2"), "no_tie", None, None, None, "A"),
            ("10,9,8\n10,11,11", ("1","1"), ("2","1"), "threshold", "0", None, "A", None),
            ("0.1,0,0.3\n0.2,0,0.3", ("3/10","0"), ("0","3/10"), "threshold", "1", "A", "B", None),
        ]
        for data, a, b, kind, m, low, high, constant in cases:
            for reverse in (False, True):
                with self.subTest(data=data, reverse=reverse):
                    names = {"A": "B", "B": "A"} if reverse else {}
                    rows = [line.split(",") for line in data.splitlines()]
                    if reverse:
                        rows = [[x, z, y] for x, y, z in rows]
                    self.path.write_text(HEADER + "\n".join(map(",".join, rows)))
                    for weight, win in [("0", low or constant or "tie"),
                                        ("1", constant or ("tie" if m == "1" else high)),
                                        ("2", constant or high)]:
                        report = json.loads(self.cli(self.path, "--multiplier", weight))
                        self.assertEqual(report["threshold"], dict(
                            type=kind, m=m, below=names.get(low, low),
                            above=names.get(high, high), winner_all_m=names.get(constant, constant)))
                        full = report["full"]
                        self.assertEqual(full["winner_penalty"], names.get(win, win))
                        for name, pair in zip("AB", (a, b)):
                            stats = full[names.get(name, name)]
                            self.assertEqual((stats["U"], stats["O"]), pair)

    def test_odd_order_and_numeric_limits(self):
        self.path.write_bytes(b'\xef\xbb\xbf"actual",A,B\r\n".5",+1.,-0\r\n'
                              b'2e0,1e-100,1e100\r\n4,0,' + b'0' * 100)
        report = json.loads(self.cli(self.path, "--multiplier", "-0"))
        self.assertEqual(report["multiplier"], "0")
        for key, n, total in [("first_half", 1, "1/2"), ("second_half", 2, "6")]:
            self.assertEqual(report[key]["rows"], n)
            self.assertEqual(report[key]["actual_total"], total)

    def test_invalid_csv(self):
        rows = "1,2,3\n4,5,6\n"
        for data in ["", HEADER, HEADER+"1,2,3", rows, "A,actual,B\n"+rows,
                     "actual,A\n"+rows, "actual,A,B,C\n"+rows, " "+HEADER+rows,
                     "\ufeff\ufeff"+HEADER+rows, HEADER+rows.replace("\n", "\r"),
                     *[HEADER+rows+tail for tail in
                       ["\n", "1,2", "1,2,3,4", "1,,2", '1,"2"x,3', '1,2,"3', '1,2,3"']]]:
            with self.subTest(data=data):
                self.path.write_bytes(data.encode())
                self.cli(self.path, invalid=True)
        self.path.write_bytes(SAMPLE.read_bytes() + b"\xff")
        self.cli(self.path, invalid=True)

    def test_invalid_numbers(self):
        for token in ["", " 1", "1 ", "NaN", "inf", "-Infinity", "-.01", "19/14",
                      "1_0", "１", ".", "1e", "1e101", "1e-101", "0"*101]:
            with self.subTest(token=token):
                self.path.write_text(HEADER + f"1,2,3\n{token},1,2")
                self.cli(self.path, invalid=True)
                self.cli(SAMPLE, "--multiplier", token, invalid=True)
        for row in ["1,-1,0", "1,0,-1"]:
            self.path.write_text(HEADER + "1,2,3\n" + row)
            self.cli(self.path, invalid=True)

    def test_files_and_usage(self):
        for args in [(), (self.path,), (self.path.parent,), (SAMPLE, SAMPLE),
                     (SAMPLE, "--multiplier"), (SAMPLE, "--mult", "1"),
                     (SAMPLE, "--multiplier", "1", "--multiplier", "2")]:
            self.cli(*args, invalid=True)
        self.assertIn(b"INPUT.csv", self.cli("--help"))


if __name__ == "__main__":
    unittest.main()
