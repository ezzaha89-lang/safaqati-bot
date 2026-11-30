import re
import json
import urllib.request
from datetime import datetime, timedelta
from bs4 import BeautifulSoup

API_URL = "https://lovable.app"
BOT_SECRET = "SAFAQATI_BOT_2026"

MONTHS_FR = {
    "janv": "01", "jan": "01", "févr": "02", "fév": "02", "mars": "03", "mar": "03",
    "avr": "04", "mai": "05", "juin": "06", "juil": "07", "août": "08", "aout": "08",
    "sept": "09", "sep": "09", "oct": "10", "nov": "11", "déc": "12", "dec": "12"
}

def guess_category(text):
    t = text.lower()
    if any(k in t for k in ["travaux", "construction", "aménagement", "route", "bâtiment", "réhabilitation", "voirie", "assainissement"]):
        return "travaux"
    if any(k in t for k in ["fourniture", "achat", "acquisition", "matériel", "équipement", "vehicule", "informatique"]):
        return "fournitures"
    return "services"

def parse_fr_date(text):
    m = re.search(r"(\d{1,2})\s+([a-zéû]+)\.?\s+(\d{4})", text.lower())
    if m:
        day = m.group(1).zfill(2)
        mon_str = m.group(2)[:4]
        for k, v in MONTHS_FR.items():
            if mon_str.startswith(k):
                return f"{m.group(3)}-{v}-{day}"
    return (datetime.utcnow() + timedelta(days=20)).strftime("%Y-%m-%d")

def fetch_tenders():
    tenders = []
    urls = [
        "https://appeldoffres.ma/",
        "https://appeldoffres.ma"
    ]
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
                "Accept-Language": "fr-FR,fr;q=0.9"
            })
            with urllib.request.urlopen(req, timeout=25) as resp:
                html = resp.read().decode("utf-8", errors="ignore")
            soup = BeautifulSoup(html, "html.parser")

            for h4 in soup.find_all(["h3", "h4"]):
                objet = h4.get_text(" ", strip=True)
                if len(objet) < 18 or "appels d'offres" in objet.lower():
                    continue
                parent = h4.parent
                block_text = parent.get_text(" | ", strip=True) if parent else objet
                grand_text = parent.parent.get_text(" | ", strip=True) if (parent and parent.parent) else block_text

                link_tag = h4.find("a") or (parent.find("a") if parent else None)
                href = link_tag["href"] if (link_tag and link_tag.has_attr("href")) else ""
                ref_m = re.search(r"([A-Z0-9\-/]{4,30})", href.split("/")[-1].upper())
                ref = ref_m.group(1) if ref_m else f"AO-{abs(hash(objet)) % 900000 + 100000}"

                est_m = re.search(r"Estimation\s*:?\s*([\d\s.,]+)\s*DH", grand_text, re.I)
                estimation = None
                if est_m:
                    num_clean = re.sub(r"[^\d]", "", est_m.group(1))
                    if num_clean:
                        estimation = int(num_clean)

                ville = "Maroc"
                for v in ["Casablanca", "Rabat", "Berrechid", "Settat", "Marrakech", "Fès", "Tanger", "Agadir", "Meknès", "Oujda", "Kénitra", "Salé", "El Jadida", "Béni Mellal", "Nador", "Errachidia", "Safi", "Mohammedia", "Tétouan", "Laâyoune"]:
                    if v.lower() in grand_text.lower():
                        ville = v
                        break

                mo = "Administration / Établissement Public"
                parts = [p.strip() for p in block_text.split("|") if p.strip() and p.strip() != objet]
                for p in parts:
                    if any(k in p.upper() for k in ["MINIST", "COMMUNE", "PROVINCE", "SOCIETE", "OFFICE", "ONCF", "ONEE", "DIRECTION", "AGENCE", "UNIVERSIT", "CHU", "SRM", "REGION"]):
                        mo = p[:250]
                        break

                tenders.append({
                    "reference": ref[:120],
                    "objet": objet[:1900],
                    "maitre_ouvrage": mo,
                    "ville": ville,
                    "category": guess_category(objet),
                    "source": "bc" if "bon de commande" in grand_text.lower() else "pmmp",
                    "estimation_mad": estimation,
                    "deadline_date": parse_fr_date(grand_text)
                })
        except Exception as e:
            print("Fetch error on", url, ":", e)

    seen = set()
    unique = []
    for t in tenders:
        if t["objet"] not in seen:
            seen.add(t["objet"])
            unique.append(t)
    return unique[:40]

def push_to_safaqati(tenders):
    if not tenders:
        print("No tenders found.")
        return
    payload = json.dumps({"tenders": tenders}).encode("utf-8")
    req = urllib.request.Request(API_URL, data=payload, method="POST", headers={
        "Content-Type": "application/json",
        "x-bot-secret": BOT_SECRET
    })
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            print("API Success:", resp.status, resp.read().decode("utf-8"))
    except Exception as e:
        print("API Error:", e)

items = fetch_tenders()
print("Total fetched tenders:", len(items))
push_to_safaqati(items)
