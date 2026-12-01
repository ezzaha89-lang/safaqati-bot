import re, json, urllib.request
from datetime import datetime, timedelta
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

MONTHS = {"janv":"01","jan":"01","févr":"02","fév":"02","mars":"03","mar":"03","avr":"04","mai":"05","juin":"06","juil":"07","août":"08","aout":"08","sept":"09","sep":"09","oct":"10","nov":"11","déc":"12","dec":"12"}

def parse_date(text):
    m = re.search(r"(\d{1,2})\s+([a-zéû]+)\.?\s+(\d{4})", text.lower())
    if m:
        for k, v in MONTHS.items():
            if m.group(2)[:4].startswith(k): return f"{m.group(3)}-{v}-{m.group(1).zfill(2)}"
    return (datetime.utcnow() + timedelta(days=20)).strftime("%Y-%m-%d")

def parse_num(text):
    m = re.search(r"([\d\s.,]+)\s*(?:MAD|DH|Dhs)?", text)
    if m:
        d = re.sub(r"[^\d.]", "", m.group(1).replace(" ", "").replace(",", "."))
        try: return float(d)
        except: return None
    return None

def fetch_tenders():
    tenders, seen = [], set()
    for url, cat in [("https://appeldoffres.ma","travaux"),("https://appeldoffres.ma","fournitures"),("https://appeldoffres.ma","services")]:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            soup = BeautifulSoup(urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "ignore"), "html.parser")
            for idx, a in enumerate(soup.find_all("a", href=True)):
                if not any(x in a["href"] for x in ["/marche/", "/appel-doffres/", "/consultation/"]): continue
                objet = a.get_text(" ", strip=True)
                if len(objet) < 18 or objet in seen: continue
                seen.add(objet)
                txt = (a.parent.parent or a.parent).get_text(" | ", strip=True)
                slug = a["href"].rstrip("/").split("/")[-1].upper()
                ref_m = re.search(r"([A-Z0-9\-]{4,35})", slug)
                ref = ref_m.group(1) if ref_m else f"AO-{abs(hash(objet))%900000+100000}"
                est_m = re.search(r"Estimation\s*:?\s*([\d\s.,]+)\s*(?:MAD|DH)", txt, re.I)
                est = int(re.sub(r"[^\d]", "", est_m.group(1))) if est_m and re.sub(r"[^\d]", "", est_m.group(1)) else None
                ville = next((v for v in ["Casablanca","Rabat","Berrechid","Settat","Marrakech","Fès","Tanger","Agadir","Meknès","Oujda","Kénitra","Salé","El Jadida","Béni Mellal","Nador","Safi","Mohammedia","Tétouan"] if v.lower() in txt.lower()), "Maroc")
                mo = next((p.strip() for p in txt.split("|") if p.strip() != objet and 5 < len(p.strip()) < 140 and any(k in p.upper() for k in ["MINIST","COMMUNE","PROVINCE","SOCIETE","OFFICE","ONCF","ONEE","DIRECTION","AGENCE","UNIVERSIT","CHU","SRM","REGION"])), "Établissement Public")
                tenders.append({"id":f"auto-{idx}-{abs(hash(objet))%100000}","reference":ref[:120],"objet":objet[:1900],"maitre_ouvrage":mo,"ville":ville,"category":cat,"source":"bc" if "bon de commande" in txt.lower() else "pmmp","estimation_mad":est,"deadline_date":parse_date(txt),"created_at":datetime.utcnow().isoformat()+"Z"})
        except Exception as e: print("Tender err:", e)
    return tenders[:45]

def fetch_results():
    results = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            ctx = browser.new_context(ignore_https_errors=True, user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/122.0.0.0")
            page = ctx.new_page()
            page.goto("https://marchespublics.gov.ma", timeout=45000, wait_until="domcontentloaded")
            page.wait_for_timeout(3000)
            btn = page.locator("input[type='submit'][value*='Rechercher'], button:has-text('Rechercher')").first
            if btn.count() > 0:
                btn.click()
                page.wait_for_timeout(4000)
            links = []
            for i in range(min(page.locator("table tbody tr").count(), 12)):
                row = page.locator("table tbody tr").nth(i)
                a = row.locator("a").first
                href = a.get_attribute("href") if a.count() > 0 else ""
                if href and not href.startswith("http"): href = "https://marchespublics.gov.ma" + href.lstrip("/")
                if "www.marchespublics.gov.ma" in href: links.append((href, row.inner_text()))
            for idx, (url, summ) in enumerate(links):
                try:
                    page.goto(url, timeout=30000, wait_until="domcontentloaded")
                    page.wait_for_timeout(2000)
                    body = page.locator("body").inner_text()
                    ref = (re.search(r"Référence\s*:?\s*([^\n\r]+)", body, re.I) or [None, f"RES-{idx+1}"]).strip()
                    obj = (re.search(r"Objet\s*:?\s*([^\n\r]+)", body, re.I) or [None, summ.split("\n")]).strip()
                    mo = (re.search(r"(?:Organisme|Acheteur public)\s*:?\s*([^\n\r]+)", body, re.I) or [None, "Administration Publique"]).strip()
                    attr = (re.search(r"(?:Attributaire|Titulaire|Entreprise retenue)\s*:?\s*([^\n\r]+)", body, re.I) or [None, ""]).strip()
                    mnt_m = re.search(r"(?:Montant attribué|Montant TTC|Montant)\s*:?\s*([\d\s.,]+\s*(?:MAD|DH)?)", body, re.I)
                    mnt = parse_num(mnt_m.group(1)) if mnt_m else None
                    classement = []
                    for t in range(page.locator("table").count()):
                        tbl = page.locator("table").nth(t)
                        if any(k in tbl.inner_text().lower() for k in ["concurrent","soumissionnaire","entreprise","offre","classement"]):
                            for r in range(1, min(tbl.locator("tr").count(), 15)):
                                cells = [c.strip() for c in tbl.locator("tr").nth(r).locator("td, th").all_inner_texts() if c.strip()]
                                if len(cells) >= 2:
                                    comp = max(cells, key=lambda x: len(x) if not re.match(r"^[\d\s.,]+$", x) else 0)
                                    val = next((parse_num(c) for c in cells if re.search(r"\d{3,}", c) and parse_num(c)), None)
                                    if len(comp) > 2: classement.append({"rang":len(classement)+1,"entreprise":comp[:150],"montant":val,"statut":"فائز" if not classement else "مشارك"})
                            if classement: break
                    if not attr and classement:
                        attr, mnt = classement["entreprise"], mnt or classement["montant"]
                    results.append({"id":f"res-{idx}-{abs(hash(ref+obj))%100000}","reference":ref[:120],"objet":obj[:1900],"maitre_ouvrage":mo[:250],"ville":"Maroc","attributaire":attr[:200] or "قيد التحديث","montant_attribue":mnt,"date_attribution":datetime.utcnow().strftime("%Y-%m-%d"),"classement":classement,"source_url":url})
                except Exception as e: print("Detail err:", e)
            browser.close()
    except Exception as e: print("Results err:", e)
    return results

t = fetch_tenders()
print("Saved tenders:", len(t))
json.dump(t, open("tenders.json","w",encoding="utf-8"), ensure_ascii=False, indent=2)

r = fetch_results()
print("Saved results:", len(r))
json.dump(r, open("results.json","w",encoding="utf-8"), ensure_ascii=False, indent=2)
