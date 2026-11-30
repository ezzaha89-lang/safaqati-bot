import re
import json
import urllib.request
from datetime import datetime, timedelta
from bs4 import BeautifulSoup

API_URL = "https://lovable.app"
BOT_SECRET = "SAFAQATI_BOT_2026"

def guess_category(text):
    t = text.lower()
    if any(k in t for k in ["travaux", "construction", "aménagement", "route", "bâtiment", "réhabilitation", "أشغال", "بناء", "تهيئة"]):
        return "travaux"
    if any(k in t for k in ["fourniture", "achat", "acquisition", "matériel", "équipement", "توريد", "شراء", "اقتناء"]):
        return "fournitures"
    return "services"

def fetch_tenders():
    tenders = []
    url = "https://marchespublics.gov.ma"
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
        "Accept-Language": "fr-FR,fr;q=0.9"
    })
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
        soup = BeautifulSoup(html, "html.parser")
        rows = soup.select("table tr")
        default_deadline = (datetime.utcnow() + timedelta(days=21)).strftime("%Y-%m-%d")

        for row in rows:
            cols = [c.get_text(" ", strip=True) for c in row.find_all("td")]
            if len(cols) >= 4:
                row_text = " ".join(cols)
                ref_match = re.search(r"([A-Z0-9\-/]{4,40})", row_text)
                ref = ref_match.group(1) if ref_match else f"AO-{abs(hash(row_text)) % 100000}"
                objet = max(cols, key=len)
                mo = cols[2] if len(cols) > 2 and cols[2] else "Administration Publique"
                ville = cols[3] if len(cols) > 3 and cols[3] else "Maroc"
                source = "bc" if ("bc" in row_text.lower() or "bon" in objet.lower()) else "pmmp"

                date_match = re.search(r"(\d{2})/(\d{2})/(\d{4})", row_text)
                deadline = f"{date_match.group(3)}-{date_match.group(2)}-{date_match.group(1)}" if date_match else default_deadline

                if len(objet) > 10:
                    tenders.append({
                        "reference": ref[:120],
                        "objet": objet[:1900],
                        "maitre_ouvrage": mo[:290],
                        "ville": ville[:100],
                        "category": guess_category(objet),
                        "source": source,
                        "estimation_mad": None,
                        "deadline_date": deadline
                    })
    except Exception as e:
        print("Scraping error:", e)

    return tenders[:50]

def push_to_safaqati(tenders):
    if not tenders:
        print("No tenders found in this run.")
        return
    payload = json.dumps({"tenders": tenders}).encode("utf-8")
    req = urllib.request.Request(API_URL, data=payload, method="POST", headers={
        "Content-Type": "application/json",
        "x-bot-secret": BOT_SECRET
    })
    with urllib.request.urlopen(req, timeout=20) as resp:
        print("Response:", resp.status, resp.read().decode("utf-8"))

items = fetch_tenders()
print("Fetched tenders:", len(items))
push_to_safaqati(items)
