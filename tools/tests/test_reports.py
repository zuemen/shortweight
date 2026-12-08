"""Report reproducibility and build_report behaviour.

Every out-reports/*.raw.json, rebuilt with the current build_report.py, must equal the report committed in
web/reports/ (except registryTx, which is written after the local registry run), and index.json must carry the
same reportHash. Also covers: the output folder is created when missing; an x that was not replayed stops the build
with nothing written; the shortfall fields; the Q_risk basis switch; the market checks behind the cap.

Run: python -I -m unittest discover -s tools/tests -p "test_*.py"
"""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "tools" / "build_report.py"
MAKE_CONFIG = ROOT / "tools" / "make_config.py"
RAW_DIR = ROOT / "out-reports"
WEB_DIR = ROOT / "web" / "reports"
NVDA_RAW = RAW_DIR / "NVDA-127835253.raw.json"
WETH_RAW = RAW_DIR / "WETH-127838612.raw.json"

sys.path.insert(0, str(ROOT / "tools"))
import build_report  # noqa: E402

# Raw files that are deliberately not published in web/reports (give a reason; a new raw without a report fails the test)
NOT_PUBLISHED = {
    # An earlier NVDA fork block from the same day, kept only as evidence that the cached fork re-runs after the
    # public node prunes state (docs/sources.md section 1). The published report uses 127835253.
    "NVDA-127832692",
}


def run_build(raw: Path, outdir: Path, assumptions: Path | None = None) -> subprocess.CompletedProcess:
    cmd = [sys.executable, "-I", str(BUILD), str(raw), "--outdir", str(outdir)]
    if assumptions:
        cmd += ["--assumptions", str(assumptions)]
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", cwd=ROOT, timeout=120)


def build(raw: Path, outdir: Path) -> Path:
    p = run_build(raw, outdir)
    if p.returncode != 0:
        raise AssertionError(p.stderr)
    return outdir / (raw.name[: -len(".raw.json")] + ".json")


def load(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def assumptions(**over) -> dict:
    asm = load(ROOT / "config" / "assumptions.json")
    asm.update(over)
    return asm


def write_assumptions(tmp: str, **over) -> Path:
    p = Path(tmp) / "assumptions.json"
    p.write_text(json.dumps(assumptions(**over)), encoding="utf-8")
    return p


class ReportsReproducible(unittest.TestCase):
    def test_raw_files_exist(self):
        self.assertTrue(sorted(RAW_DIR.glob("*.raw.json")))

    def test_every_raw_rebuilds_to_committed_report(self):
        index = {r["file"]: r for r in load(WEB_DIR / "index.json")["reports"]}
        checked = 0
        with tempfile.TemporaryDirectory() as tmp:
            for raw in sorted(RAW_DIR.glob("*.raw.json")):
                stem = raw.name[: -len(".raw.json")]
                with self.subTest(raw=raw.name):
                    committed = WEB_DIR / f"{stem}.json"
                    if stem in NOT_PUBLISHED:
                        self.assertFalse(committed.exists(), f"{stem} is published; remove it from NOT_PUBLISHED")
                        continue
                    self.assertTrue(committed.exists(), f"{raw.name} has no web/reports/{stem}.json")
                    new = load(build(raw, Path(tmp)))
                    old = load(committed)
                    new.pop("registryTx", None)
                    old.pop("registryTx", None)
                    self.assertEqual(new, old)
                    self.assertEqual(index[committed.name]["reportHash"], new["reportHash"])
                    checked += 1
        self.assertGreater(checked, 0)

    def test_index_lists_only_existing_reports(self):
        for r in load(WEB_DIR / "index.json")["reports"]:
            self.assertTrue((WEB_DIR / r["file"]).exists(), r["file"])


class BuildReportOutdir(unittest.TestCase):
    def test_creates_missing_outdir(self):
        with tempfile.TemporaryDirectory() as tmp:
            outdir = Path(tmp) / "swrep" / "nested"
            self.assertFalse(outdir.exists())
            out = build(WETH_RAW, outdir)
            self.assertTrue(out.exists())
            self.assertTrue((outdir / "index.json").exists())


class BurnScenarioSelection(unittest.TestCase):
    def test_x_not_replayed_fails_without_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            asm = write_assumptions(tmp, x="0.02")
            outdir = Path(tmp) / "out"
            p = run_build(NVDA_RAW, outdir, asm)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("x = 2% was not replayed (available: 0.1, 1, 5, 10)", p.stderr)
            self.assertIn("SW_BURN_BPS=200", p.stderr)
            self.assertFalse(outdir.exists() and any(outdir.iterdir()))

    def test_x_one_percent_picks_that_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            asm = write_assumptions(tmp, x="0.01")
            outdir = Path(tmp) / "out"
            p = run_build(NVDA_RAW, outdir, asm)
            self.assertEqual(p.returncode, 0, p.stderr)
            rep = load(outdir / "NVDA-127835253.json")
            self.assertEqual(rep["burnPct"], 1.0)
            self.assertEqual(rep["replay"]["burnPct"], 1.0)
            self.assertEqual(rep["shortfall"], rep["replays"][1]["shortfall"])

    def test_no_burn_reason_only_without_replays(self):
        rep = build_report.build(load(WETH_RAW), assumptions(), {})
        self.assertIn("no balance-reducing function", rep["supplyCapReason"])
        raw = load(NVDA_RAW)
        rep = build_report.build(raw, assumptions(x="0.001"), {})
        self.assertNotIn("no balance-reducing function", rep["supplyCapReason"])
        self.assertNotIn("no balance-reducing function", rep["maxLtvReason"])

    def test_bad_json_names_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "BAD-1.raw.json"
            bad.write_text("{not json", encoding="utf-8")
            p = run_build(bad, Path(tmp) / "out")
            self.assertEqual(p.returncode, 2)
            self.assertIn("BAD-1.raw.json", p.stderr)
            self.assertIn("cannot read JSON", p.stderr)


class Shortfall(unittest.TestCase):
    def test_values_from_raw_integers(self):
        rep = build_report.build(load(NVDA_RAW), assumptions(), {})
        by_pct = {r["burnPct"]: r for r in rep["replays"]}
        self.assertEqual(by_pct[5.0]["shortfall"], 224.507634)
        self.assertEqual(by_pct[0.1]["shortfall"], 0)
        self.assertEqual(rep["shortfall"], 224.507634)
        for rp in load(NVDA_RAW)["replays"]:
            expect = max(0, int(rp["ledger"]) - int(rp["balanceAfterBurn"])) / 10**18
            self.assertAlmostEqual(by_pct[rp["burnBps"] / 100]["shortfall"], expect, places=6)

    def test_usdg_value_uses_market_price(self):
        raw = load(NVDA_RAW)
        rep = build_report.build(raw, assumptions(), {})
        price = int(raw["f3"]["markets"][0]["oraclePrice"])
        sf = int(raw["replays"][2]["ledger"]) - int(raw["replays"][2]["balanceAfterBurn"])
        self.assertAlmostEqual(rep["shortfallUsdg"], sf * price / 10**36 / 10**6, places=2)

    def test_no_replay_means_no_shortfall(self):
        rep = build_report.build(load(WETH_RAW), assumptions(), {})
        self.assertIsNone(rep["shortfall"])
        self.assertIsNone(rep["shortfallUsdg"])


class CapBasis(unittest.TestCase):
    def test_default_basis_keeps_published_numbers(self):
        rep = build_report.build(load(NVDA_RAW), assumptions(), {})
        self.assertEqual(rep["supplyCapQBasis"], "stuck_ledger")
        self.assertEqual(rep["supplyCapUsdg"], 118125.72)
        self.assertEqual(rep["maxLtvPct"], 62.5)
        self.assertEqual(rep["supplyCapBoundBy"], "B_aff")
        self.assertEqual(rep["supplyCapByBasis"]["stuck_ledger"]["supplyCapUsdg"], 118125.72)

    def test_ledger_gap_basis_switches_headline(self):
        base = build_report.build(load(NVDA_RAW), assumptions(), {})
        gap = build_report.build(load(NVDA_RAW), assumptions(qBasis="ledger_gap"), {})
        self.assertEqual(gap["supplyCapUsdg"], base["supplyCapByBasis"]["ledger_gap"]["supplyCapUsdg"])
        self.assertEqual(gap["supplyCapBoundBy"], "Q_risk")
        self.assertEqual(gap["supplyCapByBasis"], base["supplyCapByBasis"])

    def test_unknown_basis_rejected(self):
        with self.assertRaises(build_report.ReportError):
            build_report.build(load(NVDA_RAW), assumptions(qBasis="other"), {})


class CapMarketChecks(unittest.TestCase):
    def test_largest_stuck_market_not_usdg(self):
        raw = load(NVDA_RAW)
        other = copy.deepcopy(raw["f3"]["markets"][0])
        other["id"] = "0x" + "11" * 32
        other["loanToken"] = "0x" + "22" * 20
        raw["f3"]["markets"].append(other)
        for rp in raw["replays"]:
            if rp["positionsStuck"]:
                rp["largestStuckMarket"] = other["id"]
                rp["stuckMarkets"] = [other["id"]]
        rep = build_report.build(raw, assumptions(), {})
        self.assertIsNone(rep["supplyCapUsdg"])
        self.assertIsNone(rep["maxLtvPct"])
        self.assertIsNone(rep["checkedMarket"])
        self.assertIn("other than USDG", rep["supplyCapReason"])
        self.assertIn("other than USDG", rep["maxLtvReason"])

    def test_stuck_in_several_markets_cap_unknown(self):
        raw = load(NVDA_RAW)
        for rp in raw["replays"]:
            if rp["positionsStuck"]:
                rp["stuckMarkets"] = rp["stuckMarkets"] + ["0x" + "33" * 32]
        rep = build_report.build(raw, assumptions(), {})
        self.assertIsNone(rep["supplyCapUsdg"])
        self.assertIn("span 2 markets", rep["supplyCapReason"])
        self.assertIsNone(rep["supplyCapByBasis"]["ledger_gap"]["supplyCapUsdg"])
        self.assertEqual(rep["maxLtvPct"], 62.5)


class MakeConfigSymbol(unittest.TestCase):
    def test_bad_symbol_rejected_before_network(self):
        p = subprocess.run([sys.executable, "-I", str(MAKE_CONFIG), "0x" + "00" * 19 + "01", 'A"B'],
                           capture_output=True, text=True, encoding="utf-8", cwd=ROOT, timeout=60)
        self.assertEqual(p.returncode, 2)
        self.assertIn("must match", p.stderr)


if __name__ == "__main__":
    unittest.main()
