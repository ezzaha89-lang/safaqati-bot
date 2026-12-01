import re, json, urllib.request
from datetime import datetime, timedelta
from bs4 import BeautifulSoup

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
    results, seen = [], set()
    sources = [
        "https://avismaroc.com",
        "https://avismaroc.com",
        "https://marches-publics.info"
    ]
    for url in sources:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/122.0.0.0"})
            html = urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "ignore")
            soup = BeautifulSoup(html, "html.parser")
            for idx, item in enumerate(soup.select("article, .post, .item, tr, .entry")):
                txt = item.get_text(" | ", strip=True)
                if len(txt) < 40 or not any(k in txt.lower() for k in ["attributaire", "résultat", "attribution", "adjudicataire", "retenu", "ouvert"]):
                    continue
                title_el = item.find(["h2", "h3", "h4", "a"])
                objet = title_el.get_text(" ", strip=True) if title_el else txt[:180]
                if len(objet) < 15 or objet in seen:
                    continue
                seen.add(objet)

                ref_m = re.search(r"(?:N°|Réf|AO)\s*:?\s*([A-Z0-9\-/]{3,30})", txt, re.I)
                ref = ref_m.group(1) if ref_m else f"RES-{abs(hash(objet))%900000+100000}"

                attr_m = re.search(r"(?:Attributaire|Titulaire|Entreprise|Société)\s*:?\s*([^|\n\r]{3,120})", txt, re.I)
                attr = attr_m.group(1).strip() if attr_m else "Voir détail PV"

                mnt_m = re.search(r"(?:Montant|Prix|Offre)\s*:?\s*([\d\s.,]+\s*(?:MAD|DH|Dhs)?)", txt, re.I)
                mnt = parse_num(mnt_m.group(1)) if mnt_m else None

                ville = next((v for v in ["Casablanca","Rabat","Berrechid","Settat","Marrakech","Fès","Tanger","Agadir","Meknès","Oujda","Kénitra","Salé","El Jadida","Béni Mellal","Nador","Safi","Mohammedia","Tétouan"] if v.lower() in txt.lower()), "Maroc")
                link_el = item.find("a", href=True)
                src_url = link_el["href"] if link_el else url

                results.append({
                    "id": f"res-{idx}-{abs(hash(objet))%100000}",
                    "reference": ref[:120],
                    "objet": objet[:1900],
                    "maitre_ouvrage": "Administration / Établissement Public",
                    "ville": ville,
                    "attributaire": attr[:200],
                    "montant_attribue": mnt,
                    "date_attribution": datetime.utcnow().strftime("%Y-%m-%d"),
                    "classement": [{"rang": 1, "entreprise": attr[:150], "montant": mnt, "statut": "فائز"}] if attr != "Voir détail PV" else [],
                    "source_url": src_url
                })
        except Exception as e:
            print("Source err on", url, ":", e)
    return results[:30]

t = fetch_tenders()
print("Saved tenders:", len(t))
json.dump(t, open("tenders.json","w",encoding="utf-8"), ensure_ascii=False, indent=2)

r = fetch_results()
print("Saved results:", len(r))
json.dump(r, open("results.json","w",encoding="utf-8"), ensure_ascii=False, indent=2)
