import re
import json
import urllib.request
import urllib.error
from datetime import datetime, timedelta
from bs4 import BeautifulSoup

SUPABASE_URL = "https://supabase.co"
SUPABASE_KEY = "sb_publishable_1Bsb_8TprfIKUTfo_9k15g_1sv4B8VP"

MONTHS_FR = {
    "janv": "01", "jan": "01", "févr": "02", "fév": "02", "mars": "03", "mar": "03",
    "avr": "04", "mai": "05", "juin": "06", "juil": "07", "août": "08", "aout": "08",
    "sept": "09", "sep": "09", "oct": "10", "nov": "11", "déc": "12", "dec": "12"
}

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
    sources = [
        ("https://appeldoffres.ma", "travaux"),
        ("https://appeldoffres.ma", "fournitures"),
        ("https://appeldoffres.ma", "services"),
    ]
    for url, cat in sources:
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
                "Accept-Language": "fr-FR,fr;q=0.9"
            })
            with urllib.request.urlopen(req, timeout=25) as resp:
                html = resp.read().decode("utf-8", errors="ignore")
            soup = BeautifulSoup(html, "html.parser")

            for a in soup.find_all("a", href=True):
                href = a["href"]
                if "/marche/" not in href and "/appel-doffres/" not in href and "/consultation/" not in href:
                    continue
                objet = a.get_text(" ", strip=True)
                if len(objet) < 18:
                    continue
                card = a.parent.parent if (a.parent and a.parent.parent) else a.parent
                card_text = card.get_text(" | ", strip=True) if card else objet

                slug = href.rstrip("/").split("/")[-1]
                ref_m = re.search(r"([a-z0-9\-]{4,35})", slug, re.I)
                ref = ref_m.group(1).upper() if ref_m else f"AO-{abs(hash(objet)) % 900000 + 100000}"

                est_m = re.search(r"Estimation\s*:?\s*([\d\s.,]+)\s*(?:MAD|DH)", card_text, re.I)
                estimation = None
                if est_m:
                    num_clean = re.sub(r"[^\d]", "", est_m.group(1))
                    if num_clean:
                        estimation = int(num_clean)

                ville = "Maroc"
                for v in ["Casablanca", "Rabat", "Berrechid", "Settat", "Marrakech", "Fès", "Tanger", "Agadir", "Meknès", "Oujda", "Kénitra", "Salé", "El Jadida", "Béni Mellal", "Nador", "Errachidia", "Safi", "Mohammedia", "Tétouan", "Laâyoune"]:
                    if v.lower() in card_text.lower():
                        ville = v
                        break

                mo = "Établissement Public"
                for p in card_text.split("|"):
                    p_clean = p.strip()
                    if p_clean != objet and 5 < len(p_clean) < 140 and any(k in p_clean.upper() for k in ["MINIST", "COMMUNE", "PROVINCE", "SOCIETE", "OFFICE", "ONCF", "ONEE", "DIRECTION", "AGENCE", "UNIVERSIT", "CHU", "SRM", "REGION", "FACULTE", "ECOLE", "ANP", "ADM"]):
                        mo = p_clean
                        break

                tenders.append({
                    "reference": ref[:120],
                    "objet": objet[:1900],
                    "maitre_ouvrage": mo,
                    "ville": ville,
                    "category": cat,
                    "source": "bc" if "bon de commande" in card_text.lower() else "pmmp",
                    "estimation_mad": estimation,
                    "deadline_date": parse_fr_date(card_text)
                })
        except Exception as e:
            print("Fetch error on", url, ":", e)

    seen = set()
    unique = []
    for t in tenders:
        if t["reference"] not in seen and t["objet"] not in seen:
            seen.add(t["reference"])
            seen.add(t["objet"])
            unique.append(t)
    return unique[:45]

def send_post(url, payload, headers):
    req = urllib.request.Request(url, data=payload, method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            print("DB Insert Success! Status:", resp.status)
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 307, 308) and e.headers.get("Location"):
            new_url = e.headers.get("Location")
            print("Redirecting to:", new_url)
            send_post(new_url, payload, headers)
        else:
            print("DB HTTP Error:", e.code, e.read().decode("utf-8", errors="ignore"))
    except Exception as e:
        print("DB Error:", e)

def push_to_supabase(tenders):
    print("Total fetched tenders:", len(tenders))
    if not tenders:
        return
    endpoint = f"{SUPABASE_URL}/rest/v1/tenders?on_conflict=reference"
    payload = json.dumps(tenders).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "apikey": SUPABASE_KEY,
        "Prefer": "resolution=ignore-duplicates,return=minimal",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    }
    send_post(endpoint, payload, headers)

push_to_supabase(fetch_tenders())
