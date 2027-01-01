"""ukvisacenter.com fiyat sayfasini okur, GBP tutarlari USD'ye cevirir, site/index.html uretir."""
import html, json, os, re, shutil, sys, urllib.request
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

FLAG = (
    '<svg class="flag" viewBox="0 0 60 30" role="img" aria-label="United Kingdom flag">'
    '<clipPath id="t"><path d="M30,15h30v15zv15H0zH0V0zV0h30z"/></clipPath>'
    '<path d="M0,0v30h60V0z" fill="#012169"/>'
    '<path d="M0,0 60,30M60,0 0,30" stroke="#fff" stroke-width="6"/>'
    '<path d="M0,0 60,30M60,0 0,30" clip-path="url(#t)" stroke="#C8102E" stroke-width="4"/>'
    '<path d="M30,0v30M0,15h60" stroke="#fff" stroke-width="10"/>'
    '<path d="M30,0v30M0,15h60" stroke="#C8102E" stroke-width="6"/></svg>')

LOGO = "tether.png"
FEE_NOTE = ("Our services fee : *VFS Global Servis \u00fccreti, "
            "*D\u00f6k\u00fcman Y\u00fckleme Destek \u00d6demesi, "
            "*UKVI Hesap Olu\u015fturma Hizmeti \u00d6demesi, "
            "*Firmam\u0131z\u0131n Hizmet Bedeli'ni i\u00e7ermektedir.")

def tether_line():
    img = f'<img src="{LOGO}" alt="Tether">' if os.path.exists(LOGO) else ""
    return f'<p class="usdt">{img}<span>Tether (Kripto) \u00f6demeler i\u00e7in ge\u00e7erlidir.</span></p>'

def step_service_fee(rows, rate):
    """'Our services fee': ilk satir kaynaktaki tutar, sonraki her satir 100 USD fazlasi."""
    column = fee = None
    for row in rows:
        names = [" ".join(c["text"].split()).lower() for c in row]
        if "our services fee" in names:
            column, fee = names.index("our services fee"), None
        elif column is not None and column < len(row):
            m = re.search(r"\$\s?(\d[\d,]*)", to_usd(row[column]["text"], rate))
            if not m:
                continue
            fee = int(m.group(1).replace(",", "")) if fee is None else fee + 100
            row[column]["text"] = f"${fee}"

def render(blocks, rate, rate_date):
    esc = lambda s: html.escape(to_usd(s, rate)).replace("\n", "<br>")
    body = []
    tether_added = False
    for b in blocks:
        tag = b["tag"]
        if tag == "table":
            step_service_fee(b["rows"], rate)
            rows = ""
            for row in b["rows"]:
                cells = ""
                for c in row:
                    t = "th" if c["head"] else "td"
                    cells += f'<{t} colspan="{c["span"]}">{esc(c["text"])}</{t}>'
                rows += f"<tr>{cells}</tr>"
            body.append(f'<div class="t"><table>{rows}</table></div>')
            body.append(f'<p class="fee"><strong>Our services fee</strong>{html.escape(FEE_NOTE[len("Our services fee"):])}</p>')
        elif tag in ("ul", "ol"):
            items = "".join(f"<li>{esc(i)}</li>" for i in b["items"])
            body.append(f"<{tag}>{items}</{tag}>")
        else:
            body.append(f"<{tag}>{esc(b['text'])}</{tag}>")
            title = " ".join(b["text"].split()).lower()
            if not tether_added and title == "uk visa fees and our prices":
                body.append(tether_line())
                tether_added = True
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
.flag{{float:right;width:72px;height:auto;margin:4px 0 8px 12px;border:1px solid #ccd3df}}
.usdt{{color:#d00000;font-style:italic;display:flex;align-items:center;gap:8px}}
.usdt img{{width:24px;height:24px}}
.fee{{color:#d00000;font-style:italic;margin-top:-12px}}
.t{{overflow-x:auto}}
table{{border-collapse:collapse;width:100%;margin:8px 0 20px}}
th,td{{border:1px solid #ccd3df;padding:8px;text-align:left;vertical-align:top}}
th{{background:#eef2f8}}
footer{{font-size:13px;color:#596275;border-top:1px solid #ccd3df;margin-top:24px;padding-top:8px}}
</style></head><body>
{FLAG}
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
    if os.path.exists(LOGO):
        shutil.copy(LOGO, "site/" + LOGO)

if __name__ == "__main__":
    main()
