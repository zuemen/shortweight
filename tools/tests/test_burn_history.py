"""The arithmetic of burn_history.py, without the network.

Run: python -I -m unittest discover -s tools/tests -p "test_*.py"
"""
import importlib.util
import json
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("burn_history", ROOT / "tools" / "burn_history.py")
bh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bh)


class BurnHistory(unittest.TestCase):
    def test_a_burn_without_an_event_is_found(self):
        self.assertEqual(bh.balance({"a": 100, "b": 50}, {"a": 30}, {"a": 70, "b": 49}), ["b"])

    def test_second_look_needs_an_earlier_market_and_a_change_between(self):
        self.assertEqual(bh.second_looks({"x": [10, 30, 40], "y": [30], "z": [5, 6]}, [20]), 1)
        self.assertEqual(bh.second_looks({"x": [30, 10]}, [30]), 1, "a change in the same block counts")
        self.assertEqual(bh.second_looks({"x": [10, 30]}, []), 0)

    def test_a_refused_range_is_halved_and_nothing_is_lost_or_read_twice(self):
        def node(method, params):
            low, high = int(params[0]["fromBlock"], 16), int(params[0]["toBlock"], 16)
            if high - low > 2:
                raise bh.Refused("too many")
            return list(range(low, high + 1))
        with mock.patch.object(bh, "ask", node):
            self.assertEqual(list(bh.logs("t", [], 0, 20)), list(range(21)))

    def test_the_committed_record_is_complete(self):
        d = json.loads((ROOT / "web" / "burn-history.json").read_text())
        self.assertEqual(sum(r["burns"] for r in d["burnedFrom"]), d["burns"])
        self.assertEqual(len(d["burnedFrom"]), d["distinctAddressesBurnedFrom"])
        self.assertEqual(d["burnedFromMorpho"], 0)


if __name__ == "__main__":
    unittest.main()
