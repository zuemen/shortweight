"""報告可重現測試：每份 out-reports/*.raw.json 用現在的 build_report.py 重產後，
除了 registryTx（本機登錄後才寫入）以外，必須和 web/reports/ 裡 commit 的報告完全相同；
index.json 的 reportHash 也要對得上。另測 build_report.py 會自己建立不存在的輸出資料夾。

跑法：python -I -m unittest discover -s tools/tests -p "test_*.py"
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "tools" / "build_report.py"
RAW_DIR = ROOT / "out-reports"
WEB_DIR = ROOT / "web" / "reports"

# 有 raw、但刻意不放進 web/reports 的檔案（要寫理由；新增 raw 而沒有報告會讓測試失敗）
NOT_PUBLISHED = {
    # 同一天較早的 NVDA 分叉區塊，只當「公開節點過期後用快取重跑」的證據（docs/sources.md 第 1 節）；
    # 對外報告用 127835253。
    "NVDA-127832692",
}


def build(raw: Path, outdir: Path) -> Path:
    subprocess.run([sys.executable, "-I", str(BUILD), str(raw), "--outdir", str(outdir)],
                   check=True, capture_output=True, cwd=ROOT)
    return outdir / (raw.name[: -len(".raw.json")] + ".json")


def load(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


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
                        self.assertFalse(committed.exists(), f"{stem} 已發布，請從 NOT_PUBLISHED 拿掉")
                        continue
                    self.assertTrue(committed.exists(), f"{raw.name} 沒有對應的 web/reports/{stem}.json")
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
        raw = RAW_DIR / "WETH-127838612.raw.json"
        with tempfile.TemporaryDirectory() as tmp:
            outdir = Path(tmp) / "swrep" / "nested"
            self.assertFalse(outdir.exists())
            out = build(raw, outdir)
            self.assertTrue(out.exists())
            self.assertTrue((outdir / "index.json").exists())


if __name__ == "__main__":
    unittest.main()
