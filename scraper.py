import re
import json
import urllib.request
from datetime import datetime, timedelta
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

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

            for idx, a in enumerate(soup.find_all("a", href=True)):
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
                    "id": f"auto-{idx}-{abs(hash(objet)) % 100000}",
                    "reference": ref[:120],
                    "objet": objet[:1900],
                    "maitre_ouvrage": mo,
                    "ville": ville,
                    "category": cat,
                    "source": "bc" if "bon de commande" in card_text.lower() else "pmmp",
                    "estimation_mad": estimation,
                    "deadline_date": parse_fr_date(card_text),
                    "created_at": datetime.utcnow().isoformat() + "Z"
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

def parse_amount(text):
    m = re.search(r"([\d\s.,]+)\s*(?:MAD|DH|Dhs)?", text)
    if m:
        digits = re.sub(r"[^\d.]", "", m.group(1).replace(" ", "").replace(",", "."))
        try:
            return float(digits)
        except Exception:
            return None
    return None

def fetch_results():
    results = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
                locale="fr-FR"
            )
            page = context.new_page()
            page.goto("https://marchespublics.gov.ma", timeout=45000, wait_until="domcontentloaded")
            page.wait_for_timeout(3000)

            # محاولة الضغط على زر البحث إذا كان موجوداً
            search_btn = page.locator("input[type='submit'][value*='Rechercher'], button:has-text('Rechercher')").first
            if search_btn.count() > 0:
                search_btn.click()
                page.wait_for_timeout(4000)

            rows = page.locator("table tbody tr")
            count = min(rows.count(), 15)
            detail_urls = []

            for i in range(count):
                row = rows.nth(i)
                text = row.inner_text()
                link = row.locator("a[href*='Detail'], a[href*='Resultat'], a").first
                href = link.get_attribute("href") if link.count() > 0 else ""
                if href and not href.startswith("http"):
                    href = "https://marchespublics.gov.ma" + href.lstrip("/")
                if href and "marchespublics.gov.ma" in href:
                    detail_urls.append((href, text))

            for idx, (d_url, summary_text) in enumerate(detail_urls[:12]):
                try:
                    page.goto(d_url, timeout=30000, wait_until="domcontentloaded")
                    page.wait_for_timeout(2000)
                    body_text = page.locator("body").inner_text()

                    ref_m = re.search(r"Référence\s*:?\s*([^\n\r]+)", body_text, re.I)
                    ref = ref_m.group(1).strip() if ref_m else f"RES-{idx+1}-{datetime.utcnow().strftime('%Y%m%d')}"

                    obj_m = re.search(r"Objet\s*:?\s*([^\n\r]+)", body_text, re.I)
                    objet = obj_m.group(1).strip() if obj_m else summary_text.split("\n")[:200]

                    mo_m = re.search(r"(?:Organisme|Acheteur public|Maître d'ouvrage)\s*:?\s*([^\n\r]+)", body_text, re.I)
                    mo = mo_m.group(1).strip() if mo_m else "Administration Publique"

                    attr_m = re.search(r"(?:Attributaire|Titulaire|Entreprise retenue)\s*:?\s*([^\n\r]+)", body_text, re.I)
                    attributaire = attr_m.group(1).strip() if attr_m else ""

                    montant_m = re.search(r"(?:Montant attribué|Montant TTC|Montant de l'offre retenue|Montant)\s*:?\s*([\d\s.,]+\s*(?:MAD|DH|Dhs)?)", body_text, re.I)
                    montant = parse_amount(montant_m.group(1)) if montant_m else None

                    # استخراج ترتيب الشركات المشاركة من الجداول الموجودة في صفحة النتيجة
                    classement = []
                    tables = page.locator("table")
                    for t_idx in range(tables.count()):
                        t_text = tables.nth(t_idx).inner_text()
                        if any(k in t_text.lower() for k in ["concurrent", "soumissionnaire", "entreprise", "montant", "offre", "classement"]):
                            t_rows = tables.nth(t_idx).locator("tr")
                            for r_idx in range(1, min(t_rows.count(), 15)):
                                cells = [c.strip() for c in t_rows.nth(r_idx).locator("td, th").all_inner_texts() if c.strip()]
                                if len(cells) >= 2:
                                    company = max(cells, key=lambda x: len(x) if not re.match(r"^[\d\s.,]+$", x) else 0)
                                    offer_val = None
                                    for c in cells:
                                        if re.search(r"\d{3,}", c):
                                            offer_val = parse_amount(c)
                                            if offer_val and offer_val > 100:
                                                break
                                    if company and len(company) > 2:
                                        classement.append({
                                            "rang": len(classement) + 1,
                                            "entreprise": company[:150],
                                            "montant": offer_val,
                                            "statut": "Fائز" if len(classement) == 0 else "مشارك"
                                        })
                            if classement:
                                break

                    if not attributaire and classement:
                        attributaire = classement["entreprise"]
                        if not montant:
                            montant = classement["montant"]

                    if attributaire or len(objet) > 10:
                        results.append({
                            "id": f"res-{idx}-{abs(hash(ref + objet)) % 100000}",
                            "reference": ref[:120],
                            "objet": objet[:1900],
