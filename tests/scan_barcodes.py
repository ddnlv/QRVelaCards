"""Round-trip the generated app's 1D bars at native resolution, without Vela.

After generating MyCardsWalletV2/src, run from the project root:
    python -m pip install --target MyCardsWalletV2/scan-deps zxing-cpp
    python tests/scan_barcodes.py
"""

import json
from pathlib import Path
import re
import subprocess
import sys

from PIL import Image

PROJECT = Path(__file__).resolve().parents[1] / "MyCardsWalletV2"
SRC = PROJECT / "src"
sys.path.insert(0, str(PROJECT / "scan-deps"))
import zxingcpp


CASES = [
    ("CODE128", "9000123456789012345 12345678", zxingcpp.BarcodeFormat.Code128),
    ("EAN13", "4607025392415", zxingcpp.BarcodeFormat.EAN13),
    ("EAN8", "96385074", zxingcpp.BarcodeFormat.EAN8),
    ("CODE39", "VELA-1024", zxingcpp.BarcodeFormat.Code39),
    ("INT2OF5", "001234567890", zxingcpp.BarcodeFormat.ITF),
]

# Resolve the same extensionless local imports as the Vela bundler.
NODE_RUNNER = """
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {resolve} from 'node:path'
import {SourceTextModule} from 'node:vm'

const modules = new Map()
function load(file) {
  if (!modules.has(file)) {
    modules.set(file, new SourceTextModule(readFileSync(file, 'utf8'), {identifier: file}))
  }
  return modules.get(file)
}
const entry = load(resolve('utils/barcode_gen.js'))
await entry.link((name, parent) => load(createRequire(parent.identifier).resolve(name)))
await entry.evaluate()
const cases = JSON.parse(readFileSync(0, 'utf8'))
console.log(JSON.stringify(cases.map(([fmt, value]) => entry.namespace.build1DBarRuns(fmt, value))))
"""


def main():
    manifest = json.loads((SRC / "manifest.json").read_text(encoding="utf-8"))
    width = manifest["config"]["designWidth"]
    height = {212: 520, 336: 480}[width]
    detail = (SRC / "pages/detail/detail.ux").read_text(encoding="utf-8")
    bar_width = int(re.findall(r"\.bc-bar\s*\{[^}]*\bwidth:\s*(\d+)px", detail)[-1])
    encoded = subprocess.check_output(
        ["node", "--experimental-vm-modules", "--input-type=module", "-e", NODE_RUNNER],
        cwd=SRC,
        input=json.dumps([(fmt, value) for fmt, value, _ in CASES]),
        encoding="utf-8",
    )
    for (fmt, value, decoder), result in zip(CASES, json.loads(encoded), strict=True):
        size = result["totalH"]
        if not 0 < size <= height or not 0 < bar_width <= width:
            raise AssertionError(f"{fmt}: {bar_width}x{size} exceeds {width}x{height}")
        frame = Image.new("L", (width, height), 255)
        left, top = (width - bar_width) // 2, (height - size) // 2
        for bar in result["bars"]:
            y, h = bar["y"], bar["h"]
            if not 0 <= y < y + h <= size:
                raise AssertionError(f"{fmt}: bar outside the container: {bar}")
            frame.paste(0, (left, top + y, left + bar_width, top + y + h))
        scan = zxingcpp.read_barcode(frame, formats=decoder)
        if scan is None or scan.text != value:
            raise AssertionError(f"{fmt}: expected {value!r}, scanned {scan and scan.text!r}")
        print(f"PASS {fmt} ({width}x{height}, {size}px): {scan.text}")


if __name__ == "__main__":
    main()
