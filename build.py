"""ukvisacenter.com fiyat sayfasini okur, GBP tutarlari USD'ye cevirir, site/index.html uretir."""
import html, json, os, re, sys, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

SOURCE = os.environ.get("SOURCE_URL", "https://ukvisacenter.com/en/prices.html")
RATE_URL = "https://api.frankfurter.dev/v1/latest?base=GBP&symbols=USD"

EXTRACT = """() => {
  const all = [...document.querySelectorAll('h1,h2,h3,h4,h5,p,ul,ol,table')];
  const start = all.findIndex(e => /UK visa fees and our prices/i.test(e.innerText));
  const out = [];
  let marker = null;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const after = start < 0 || (all[start].compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING);
    if (after && /Get\\s+your\\s+UK\\s+visa\\s+now/i.test(node.textContent)) { marker = node.parentElement; break; }
  }
  for (const e of all.slice(Math.max(start, 0))) {
    if (marker && (e.contains(marker) ||
        (marker.compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING))) continue;
    if (e.closest('nav,header nav,footer,script,style')) continue;
    if (e.parentElement.closest('table,ul,ol')) continue;
    const tag = e.tagName.toLowerCase();
    if (tag === 'table') {
      out.push({tag, rows: [...e.rows].map(r => [...r.cells].map(c =>
        ({text: c.innerText.trim(), head: c.tagName === 'TH', span: c.colSpan})))});
    } else if (tag === 'ul' || tag === 'ol') {
      out.push({tag, items: [...e.children].map(li => li.innerText.trim()).filter(Boolean)});
    } else if (e.innerText.trim()) {
      out.push({tag, text: e.innerText.trim()});
    }
  }
  return out;
}"""

GBP = re.compile(r"(?:£|GBP\s?)\s?(\d[\d,]*(?:\.\d+)?)|(\d[\d,]*(?:\.\d+)?)\s?(?:£|GBP\b)")

def to_usd(text, rate):
    def repl(m):
        amount = float((m.group(1) or m.group(2)).replace(",", ""))
        return f"${round(amount * rate):,}"
    return GBP.sub(repl, text)

UNAVAILABLE = re.compile(
    r"^[ \t]*(Settlement in the UK|Work in the UK|Treatment in the UK|"
    r"Transit[ \t]*\(fill in Embassy form only\))[ \t]*:?[ \t]*$", re.I | re.M)

def mark(text):
    return UNAVAILABLE.sub(
        lambda m: m.group(0) + ' <strong class="na">NOT AVAILABLE NOW</strong>', text)

def render(blocks, rate, rate_date):
    esc = lambda s: mark(html.escape(to_usd(s, rate))).replace("\n", "<br>")
    body = []
    for b in blocks:
        tag = b["tag"]
        if tag == "table":
            rows = ""
            for row in b["rows"]:
                cells = ""
                for c in row:
                    t = "th" if c["head"] else "td"
                    cells += f'<{t} colspan="{c["span"]}">{esc(c["text"])}</{t}>'
                rows += f"<tr>{cells}</tr>"
            body.append(f'<div class="t"><table>{rows}</table></div>')
        elif tag in ("ul", "ol"):
            items = "".join(f"<li>{esc(i)}</li>" for i in b["items"])
            body.append(f"<{tag}>{items}</{tag}>")
        else:
            body.append(f"<{tag}>{esc(b['text'])}</{tag}>")
    now = datetime.now(ZoneInfo("Europe/Istanbul")).strftime("%d.%m.%Y %H:%M")
    note = f"Last updated: {now} (Istanbul). "
    if rate_date:
        note += f"Exchange rate: 1 GBP = {rate:.4f} USD ({rate_date}, frankfurter.dev). "
    else:
        note += "Amounts are shown as published by the source. "
    note += f'Source: <a href="{SOURCE}">{SOURCE}</a>'
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>UK visa fees and our prices</title>
<style>
body{{font-family:system-ui,sans-serif;max-width:760px;margin:auto;padding:16px;line-height:1.5;color:#1b1f2a;background:#fff}}
h1,h2,h3{{color:#0b2a5b}}
.na{{color:#d00000;font-weight:bold;white-space:nowrap}}
.t{{overflow-x:auto}}
table{{border-collapse:collapse;width:100%;margin:8px 0 20px}}
th,td{{border:1px solid #ccd3df;padding:8px;text-align:left;vertical-align:top}}
th{{background:#eef2f8}}
footer{{font-size:13px;color:#596275;border-top:1px solid #ccd3df;margin-top:24px;padding-top:8px}}
</style></head><body>
{chr(10).join(body)}
<footer>{note}</footer>
</body></html>"""

def main():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(locale="en-GB", timezone_id="Europe/London")
        response = page.goto(SOURCE, wait_until="networkidle", timeout=90000)
        if response and response.status >= 400:
            sys.exit(f"Kaynak site hata verdi: HTTP {response.status}")
        blocks = page.evaluate(EXTRACT)
        browser.close()

    text = json.dumps(blocks, ensure_ascii=False)
    if not any(b["tag"] == "table" for b in blocks):
        sys.exit("Fiyat tablosu bulunamadi; eski sayfa yayinda kaliyor.")

    rate, rate_date = 1.0, None
    if GBP.search(text):
        req = urllib.request.Request(RATE_URL, headers={"User-Agent": "price-page"})
        data = json.load(urllib.request.urlopen(req, timeout=30))
        rate, rate_date = data["rates"]["USD"], data["date"]
    elif "$" not in text:
        sys.exit("Sayfada GBP ya da USD tutari bulunamadi.")
    else:
        print("::warning::Kaynak sayfa tutarlari USD gosteriyor; kur cevrimi yapilmadi.")

    os.makedirs("site", exist_ok=True)
    with open("site/index.html", "w", encoding="utf-8") as f:
        f.write(render(blocks, rate, rate_date))

if __name__ == "__main__":
    main()
