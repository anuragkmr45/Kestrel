"""An offline visual comparison aid for K28 and K30 reviewers. No adapter, login, publication or dynamic inputs."""
from hashlib import sha256
import os

from . import gpu_kit, runtime_log, tile_review
from .coordination import require


def vertical(bars):
    chart = []
    for tick in range(0, 101, 20):
        y = 256 - tick * 2
        chart.append(f'<text x="28" y="{y+4}" text-anchor="end">{tick}</text>'
                     f'<line x1="40" x2="540" y1="{y}" y2="{y}" stroke="#dce4e7"/>')
    for i, (product, current, previous) in enumerate(bars["rows"]):
        center = 90 + 100 * i
        chart.append(f'<text class="product" x="{center}" y="281">{product}</text>')
        for offset, value, color in ((-25, current, "current"), (3, previous, "previous")):
            h = 2 * int(value.split(".")[0])
            chart.append(f'<rect class="{color}" x="{center + offset}" y="{256-h}" width="22" height="{h}" rx="3"/>'
                         f'<text class="amount" x="{center + offset+11}" y="{249-h}">{h//2}</text>')
    return chart


def horizontal(bars):
    chart = []
    for tick in range(0, 101, 20):
        x = 44 + tick * 5
        chart.append(f'<text x="{x}" y="22" text-anchor="middle">{tick}</text>'
                     f'<line x1="{x}" x2="{x}" y1="32" y2="356" stroke="#dce4e7"/>')
    for i, (product, current, previous) in enumerate(bars["rows"]):
        center = 64 + i * 65
        chart.append(f'<text class="product" x="18" y="{center+5}">{product}</text>')
        for offset, value, color in ((-22, current, "current"), (3, previous, "previous")):
            amount = int(value.split(".")[0])
            width = amount * 5
            chart.append(f'<g class="series-{color}"><rect class="{color}" x="44" y="{center+offset}"'
                         f' width="{width}" height="18" rx="3"/>'
                         f'<text class="amount" x="{52+width}" y="{center+offset+15}">{amount}</text></g>')
    return chart


FILTER = """
<div role="group" class="switch" aria-label="Visible years">
<input type="radio" name="year" id="both" checked="checked"/><label for="both">Both years</label>
<input type="radio" name="year" id="prior"/><label for="prior">2024 only</label>
</div>"""
STYLE = """
.switch {display:inline-flex;margin-top:22px;background:#dfebea;border-radius:10px;padding:4px;gap:3px}
.switch input {position:absolute;width:1px;height:1px;clip-path:inset(100%)}
.switch label {border-radius:7px;font-size:14px;padding:7px 15px;color:#2f5055;cursor:pointer;font-weight:600}
.switch input:checked+label {background:#fff;color:#075548;box-shadow:0 1px 3px #11384422}
.switch input:focus-visible+label {outline:3px solid #41558d}
section {margin-top:14px}
.amount {text-anchor:start}
main:has(#prior:checked) :is(.series-current,b:first-child,tr>:nth-child(2)) {display:none}
main:has(#prior:checked) .series-previous {transform:translateY(-12px)}
@media (max-width:520px) {
  svg {font-size:20px}
  header {gap:4px;letter-spacing:0;flex-direction:column;align-items:start}
  header span {font-weight:500;color:#425f6d}
  h1 {text-wrap:balance;margin-top:21px}
  figcaption {row-gap:8px}
  figcaption span {white-space:nowrap}
}
"""


def render(*, edited=False):
    """Render the fixed references without network content or browser scripts."""
    report = tile_review.reference()
    bars, table = report["tiles"]
    chart = horizontal(bars) if edited else vertical(bars)
    rows = []
    style, switch = (STYLE, FILTER) if edited else ("", "")
    label = "K30 · Revision 2" if edited else "K28"
    viewbox = 'viewBox="0 0 560 368"' if edited else 'viewBox="0 0 560 298"'
    for product, current, previous in table["rows"]:
        rows.append(f'<tr><th scope="row">{product}</th><td>{current}</td><td>{previous}</td></tr>')
    total, prior = table["totals"]
    body = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"/>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Kestrel · Synthetic sales comparison</title>
<style>
* {box-sizing:border-box}
body {margin:0;background:#f2f6f6;color:#122e3f;font:16px/1.5 system-ui,sans-serif}
main {max-width:1150px;margin:5vh auto;padding:0 4%}
header {display:flex;justify-content:space-between;align-items:center;padding-bottom:14px;
  border-bottom:1px solid #bccdd0;font-size:13px;font-weight:650;letter-spacing:.05em}
header strong {color:#07695c}
h1 {font-size:clamp(26px,4vw,40px);line-height:1.2;margin:32px 0 8px;letter-spacing:-.03em}
p {margin:0;color:#425f6d}
section {display:grid;grid-template-columns:1.65fr 1fr;gap:20px;margin:25px 0 20px}
figure,article {margin:0;min-width:0;border:1px solid #dde4e6;background:#fff;border-radius:14px;padding:20px}
figcaption,caption {font-weight:650;text-align:left;letter-spacing:-.02em;font-size:18px}
figcaption {display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap}
span {font-size:13px;letter-spacing:0}
b {margin-left:12px}
b::before {display:inline-block;width:11px;height:11px;margin-right:5px;content:"";background:#007967;border-radius:2px}
b+b::before {background:#41558d}
svg {width:100%;display:block;fill:#486673;font-size:13px}
.current {fill:#007967}
.previous {fill:#41558d}
.amount,.product {text-anchor:middle;fill:#163748;font-weight:600}
table {width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
caption {padding-bottom:16px}
th,td {font-size:15px;padding:9px 6px;border-bottom:1px solid #e3eaec;text-align:right}
th:first-child {text-align:left}
thead th {font-size:13px;color:#4b6572}
tfoot {font-weight:700;background:#e7f5f1}
aside {padding:6px 0 6px 15px;border-left:3px solid #ce7f36}
footer {margin-top:24px;font-size:13px;color:#486673}
@media (max-width:800px) {section {grid-template-columns:1fr} main {margin-top:18px} header {gap:14px}}
@media (max-width:520px) {svg {font-size:19px} figure,article {padding:15px} figcaption {row-gap:8px}}
""" + style + """</style></head><body><main>
<header><strong>KESTREL · """ + label + """</strong><span>Synthetic reference only · Offline</span></header>
<h1>India’s top five products of 2025</h1>
<p>Net revenue in INR for the 2025 and 2024 calendar years. Both series use the 2025 ranking.</p>""" + switch + """
<section><figure><figcaption>Revenue by product <span><b>2025</b><b>2024</b></span></figcaption>
<svg xmlns="http://www.w3.org/2000/svg" """ + viewbox + """ role="img" aria-labelledby="desc">
<title id="desc">Annual net revenue in INR for products A to E. The table gives the exact values.</title>
""" + "".join(chart) + """</svg></figure>
<article><table><caption>Retained products · INR</caption>
<thead><tr><th scope="col">Product</th><th scope="col">2025</th><th scope="col">2024</th></tr></thead>
<tbody>""" + "".join(rows) + f"""</tbody><tfoot><tr><th scope="row">Total</th>
<td>{total}</td><td>{prior}</td></tr></tfoot></table></article></section>
<aside><strong>Why the 2024 total is INR 180</strong>
<p>A fresh ranking would replace E with F and raise the total to INR 270. The saved group keeps E.</p></aside>
<footer>net_revenue@5 · T3 membership · T4 comparison · No Superset session, model call or publication.</footer>
</main></body></html>
"""
    return body.encode("utf8")


def write(*, edited=False):
    raw = render(edited=edited)
    name = ("k30-reference-" if edited else "k28-reference-") + sha256(raw).hexdigest()[:16] + ".html"
    path = runtime_log.evidence() / name
    if not path.exists():
        with path.open("xb") as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
    gpu_kit.regular(path)
    require(path.stat().st_size == len(raw) and path.read_bytes() == raw, "preview_mismatch")
    return name
