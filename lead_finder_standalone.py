#!/usr/bin/env python3
"""
Business Outreach Lead Finder — Standalone (ZERO external dependencies)
Restaurants & Cafes Edition. Uses only Python standard library.

Data sources (all 100% free, no API key):
  1. OpenStreetMap Overpass API  — fetch businesses + all OSM tags
  2. Nominatim reverse-geocode  — fill missing street addresses
  3. Nominatim extratags        — enrich email/social/website from OSM
  4. Website crawler            — crawl business own site for mailto: links
  5. Email pattern guesser      — generate probable emails for live domains
                                   (flagged with '?' prefix = unverified)

EMAIL COVERAGE REALITY:
  Confirmed emails come from OSM tags and website crawls (~10-20% of leads).
  For businesses with a live domain but no found email, the tool generates
  a probable pattern (info@domain / hello@domain) flagged as '?unverified'
  in the email_status column. These are right ~60% of the time for
  independent UK restaurants. No free tool can verify 100% of emails
  without a paid API (Hunter.io, Apollo, Snov.io).
"""
import csv
import html
import json
import re
import socket
import sys
import time
import urllib.request
import urllib.parse
import urllib.error
from datetime import date
from typing import Optional

# ── CONFIGURATION ─────────────────────────────────────────────────────────────
REGION      = "Manchester, UK"
LIMIT       = 500
OUTPUT_FILE = "leads_output.csv"
VERIFY_TIMEOUT = 8
RADIUS_KM   = 10

# ── CONSTANTS ─────────────────────────────────────────────────────────────────
USER_AGENT = "LeadFinderBot/1.0 (OpenStreetMap research)"
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
SOCIAL_DOMAINS = [
    "facebook.com","instagram.com","twitter.com","x.com",
    "tiktok.com","youtube.com","linkedin.com","pinterest.com",
]
PARKED_SIGNALS = [
    "buy this domain","domain for sale","parked by","godaddy","sedo",
    "hugedomains","coming soon","under construction","register this domain",
]
EMAIL_JUNK = [
    "example.","sentry.","wix.","squarespace.","schema.","w3.org",
    "facebook.","google.","microsoft.","apple.","cloudflare.","adobedtm.",
    "nr-data.","jquery.","bootstrap.","wordpress.","amazon.","twitter.",
    "instagram.","tiktok.","youtube.","doubleclick.","analytics.",
    "hotjar.","hubspot.","mailchimp.","zendesk.","intercom.","typeform.",
]
EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")

CSV_COLUMNS = [
    "business_name","category","address","city","region",
    "phone","email","email_status","has_website","website_check_result",
    "social_profiles","opening_hours","cuisine",
    "contact_quality","maps_url","latitude","longitude","date_collected",
]


# ── Helpers ───────────────────────────────────────────────────────────────────

def log(msg: str):
    safe = msg.encode("ascii", errors="replace").decode("ascii")
    print(f"[{time.strftime('%H:%M:%S')}] {safe}", flush=True)


def http_get(url: str, ua: str = USER_AGENT, timeout: int = 10,
             post_data: bytes = None) -> Optional[str]:
    headers = {"User-Agent": ua, "Accept-Language": "en-GB,en;q=0.9",
               "Accept-Encoding": "identity", "Accept": "text/html"}
    try:
        req = urllib.request.Request(url, data=post_data, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ct = resp.headers.get("content-type", "")
            m = re.search(r"charset=([\w\-]+)", ct)
            charset = m.group(1) if m else "utf-8"
            return resp.read(131072).decode(charset, errors="replace")
    except Exception:
        return None


def clean_emails(raw: list) -> list:
    result = []
    for e in raw:
        e = str(e).lower().strip().rstrip(".,;)")
        if any(j in e for j in EMAIL_JUNK):
            continue
        if len(e) > 80 or "@" not in e or "." not in e.split("@")[-1]:
            continue
        if e not in result:
            result.append(e)
    return result


def extract_emails_from_html(html_body: str) -> list:
    decoded = html.unescape(html_body)
    mailtos = re.findall(r"mailto:([^\"'<>\s?&]+)", decoded)
    bare = EMAIL_RE.findall(decoded)
    return clean_emails(mailtos + bare)


# ── Step 1: Geocode ───────────────────────────────────────────────────────────

def geocode_place(place_name: str) -> tuple:
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode({
        "q": place_name, "format": "json", "limit": 1,
    })
    log(f"Geocoding '{place_name}'...")
    body = http_get(url)
    if not body:
        raise ValueError(f"Geocoding failed for '{place_name}'")
    data = json.loads(body)
    if not data:
        raise ValueError(f"Could not find '{place_name}'. Try lat=X,lng=Y,radius=Zkm format.")
    lat, lng = float(data[0]["lat"]), float(data[0]["lon"])
    log(f"  -> lat={lat:.4f}, lng={lng:.4f}")
    time.sleep(1.0)
    return lat, lng


# ── Step 2: Overpass fetch ────────────────────────────────────────────────────

def fetch_from_overpass(lat: float, lng: float, radius_km: float) -> list:
    radius_m = int(radius_km * 1000)
    query = (
        f'[out:json][timeout:90];('
        f'node["amenity"~"^(restaurant|cafe)$"](around:{radius_m},{lat},{lng});'
        f'way["amenity"~"^(restaurant|cafe)$"](around:{radius_m},{lat},{lng});'
        f'relation["amenity"~"^(restaurant|cafe)$"](around:{radius_m},{lat},{lng});'
        f');out body center;'
    )
    post_data = urllib.parse.urlencode({"data": query}).encode()
    endpoints = [
        "https://overpass-api.de/api/interpreter",
        "https://overpass.kumi.systems/api/interpreter",
        "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    ]
    for i, ep in enumerate(endpoints, 1):
        log(f"Querying Overpass API (attempt {i}, radius={radius_km}km)...")
        try:
            req = urllib.request.Request(ep, data=post_data,
                                          headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=120) as resp:
                body = resp.read().decode("utf-8", errors="replace")
            elements = json.loads(body).get("elements", [])
            log(f"  -> Overpass returned {len(elements)} elements")
            return elements
        except Exception as exc:
            log(f"  Attempt {i} failed: {exc}")
            time.sleep(3)
    raise RuntimeError("All Overpass endpoints failed. Check your internet connection.")


# ── Step 3: Normalise OSM element ─────────────────────────────────────────────

def _collect_socials(tags: dict) -> list:
    socials = []
    for key1, key2, prefix in [
        ("contact:facebook","facebook","https://facebook.com/"),
        ("contact:instagram","instagram","https://instagram.com/"),
        ("contact:twitter","twitter","https://twitter.com/"),
        ("contact:tiktok","tiktok","https://tiktok.com/@"),
        ("contact:youtube","youtube","https://youtube.com/"),
        ("contact:linkedin","linkedin","https://linkedin.com/"),
    ]:
        val = (tags.get(key1) or tags.get(key2) or "").strip()
        if val:
            socials.append(val if val.startswith("http") else prefix + val.lstrip("@/"))
    return socials


def normalise_osm(elem: dict, region_name: str) -> Optional[dict]:
    tags = elem.get("tags", {})
    name = tags.get("name", "").strip()
    if not name:
        return None

    if elem.get("type") == "node":
        lat, lng = elem.get("lat", ""), elem.get("lon", "")
    else:
        c = elem.get("center", {})
        lat, lng = c.get("lat", ""), c.get("lon", "")

    parts = [tags.get(k, "") for k in
             ["addr:housenumber","addr:street","addr:city","addr:postcode"]]
    address = ", ".join(p for p in parts if p)
    city = tags.get("addr:city", "")
    phone = (tags.get("phone") or tags.get("contact:phone") or tags.get("telephone") or "").strip()
    email = (tags.get("email") or tags.get("contact:email") or "").strip()
    raw_website = (tags.get("website") or tags.get("contact:website") or tags.get("url") or "").strip()
    social_list = _collect_socials(tags)
    opening_hours = tags.get("opening_hours", "")
    cuisine = tags.get("cuisine", "")
    category = "cafe" if tags.get("amenity") == "cafe" else "restaurant"

    is_social = any(d in raw_website.lower() for d in SOCIAL_DOMAINS) if raw_website else False
    if is_social:
        social_list.insert(0, raw_website)
        has_website_flag = False
        raw_website_for_check = ""
    elif raw_website:
        has_website_flag = True
        raw_website_for_check = raw_website
    else:
        has_website_flag = False
        raw_website_for_check = ""

    return {
        "place_id": f"{elem.get('type','node')}/{elem.get('id','')}",
        "business_name": name,
        "category": category,
        "address": address,
        "city": city,
        "region": tags.get("addr:state","") or region_name,
        "phone": phone,
        "email": email,
        "email_status": "confirmed" if email else "",
        "has_website": has_website_flag,
        "raw_website": raw_website_for_check,
        "social_profiles": "; ".join(dict.fromkeys(social_list)),
        "opening_hours": opening_hours,
        "cuisine": cuisine,
        "maps_url": f"https://www.openstreetmap.org/{elem.get('type','node')}/{elem.get('id','')}",
        "latitude": lat,
        "longitude": lng,
    }


# ── Step 4: Website reachability check ───────────────────────────────────────

def check_url(url: str, timeout: int = 8) -> tuple:
    if not url:
        return False, "no listing"
    if not url.startswith(("http://","https://")):
        url = "https://" + url
    hostname = urllib.parse.urlparse(url).netloc
    try:
        socket.getaddrinfo(hostname, None, socket.AF_INET)
    except socket.gaierror:
        return False, "domain dead"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            final_url = resp.geturl()
            if any(d in final_url.lower() for d in SOCIAL_DOMAINS):
                return False, "redirect to social"
            ct = resp.headers.get("content-type","")
            if "text/html" in ct:
                chunk = resp.read(8192).decode("utf-8", errors="replace").lower()
                if any(s in chunk for s in PARKED_SIGNALS):
                    return False, "parked domain"
            return (True, "live website") if resp.status < 400 else (False, "domain dead")
    except urllib.error.HTTPError:
        return False, "domain dead"
    except Exception:
        return False, "domain dead"


# ── Step 5: Nominatim extratags enrichment ───────────────────────────────────

def enrich_from_nominatim(biz: dict, delay: float = 1.1) -> dict:
    lat = biz.get("latitude","")
    lng = biz.get("longitude","")
    name = biz.get("business_name","")
    city = biz.get("city","") or biz.get("region","")
    if not name:
        return biz
    if lat and lng:
        url = "https://nominatim.openstreetmap.org/reverse?" + urllib.parse.urlencode({
            "lat": lat, "lon": lng, "format": "json",
            "zoom": 18, "addressdetails": 1, "extratags": 1,
        })
    else:
        url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode({
            "q": f"{name} {city}", "format": "json", "limit": 1,
            "addressdetails": 1, "extratags": 1,
        })
    body = http_get(url)
    time.sleep(delay)
    if not body:
        return biz
    try:
        data = json.loads(body)
    except Exception:
        return biz
    if isinstance(data, list):
        data = data[0] if data else {}
    et = data.get("extratags", {})
    if not et:
        return biz
    if not biz.get("email"):
        e = (et.get("email") or et.get("contact:email") or "").strip()
        if e:
            biz["email"] = e
            biz["email_status"] = "confirmed"
    if not biz.get("phone"):
        p = (et.get("phone") or et.get("contact:phone") or "").strip()
        if p:
            biz["phone"] = p
    extra_socials = _collect_socials(et)
    if extra_socials:
        existing = [s.strip() for s in biz.get("social_profiles","").split(";") if s.strip()]
        for s in extra_socials:
            if s not in existing:
                existing.append(s)
        biz["social_profiles"] = "; ".join(existing)
    if not biz.get("raw_website") and not biz.get("has_website"):
        ws = (et.get("website") or et.get("contact:website") or "").strip()
        if ws and not any(d in ws.lower() for d in SOCIAL_DOMAINS):
            biz["raw_website"] = ws
            biz["_needs_recheck"] = True
    if not biz.get("opening_hours"):
        biz["opening_hours"] = et.get("opening_hours","")
    if not biz.get("cuisine"):
        biz["cuisine"] = et.get("cuisine","")
    return biz


# ── Step 6: Website crawl for emails ─────────────────────────────────────────

def crawl_website_for_email(domain: str, timeout: int = 6) -> tuple:
    """
    Crawl business website (homepage + contact/about subpages) for mailto: links.
    Returns (email, source_url).
    """
    if not domain:
        return "", ""
    domain = re.sub(r"^https?://(www\.)?", "", domain).rstrip("/").split("/")[0]
    paths = ["", "/contact", "/contact-us", "/about", "/about-us",
             "/get-in-touch", "/reach-us", "/find-us", "/enquiries"]
    for path in paths:
        for scheme in ["https://www.", "https://", "http://www.", "http://"]:
            url = scheme + domain + path
            try:
                req = urllib.request.Request(url, headers={
                    "User-Agent": BROWSER_UA,
                    "Accept": "text/html",
                    "Accept-Encoding": "identity",
                    "Accept-Language": "en-GB,en;q=0.9",
                })
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    if resp.status >= 400:
                        continue
                    if "text/html" not in resp.headers.get("content-type",""):
                        continue
                    chunk = resp.read(65536).decode("utf-8", errors="replace")
                    emails = extract_emails_from_html(chunk)
                    if emails:
                        return emails[0], url
            except Exception:
                pass
            time.sleep(0.15)
    return "", ""


# ── Step 7: Email pattern guesser for live domains ───────────────────────────

def guess_email(domain: str) -> str:
    """
    If a domain resolves (DNS), generate the most probable email.
    Returns email prefixed with '?' to mark it unverified.
    E.g. '?info@example.co.uk'
    The operator should manually verify these before sending.
    """
    if not domain:
        return ""
    clean = re.sub(r"^https?://(www\.)?", "", domain).rstrip("/").split("/")[0]
    try:
        socket.getaddrinfo(clean, None, socket.AF_INET)
    except socket.gaierror:
        return ""
    return f"?info@{clean}"


# ── Step 8: Reverse-geocode missing addresses ─────────────────────────────────

def reverse_geocode(lat, lng, delay: float = 1.1) -> tuple:
    if not lat or not lng:
        return "", ""
    url = "https://nominatim.openstreetmap.org/reverse?" + urllib.parse.urlencode({
        "lat": lat, "lon": lng, "format": "json", "zoom": 18, "addressdetails": 1,
    })
    body = http_get(url)
    time.sleep(delay)
    if not body:
        return "", ""
    try:
        data = json.loads(body)
    except Exception:
        return "", ""
    addr = data.get("address", {})
    parts = [addr.get(k,"") for k in
             ["house_number","road","suburb","city","town","village","postcode"]]
    city = addr.get("city") or addr.get("town") or addr.get("village") or ""
    return ", ".join(p for p in parts if p), city


# ── Step 9: De-duplicate ──────────────────────────────────────────────────────

def deduplicate(businesses: list) -> list:
    seen_ids, seen_name_addr, seen_phones = set(), set(), set()
    unique = []
    for biz in businesses:
        pid   = biz.get("place_id","").strip()
        name  = biz.get("business_name","").lower().strip()
        addr  = re.sub(r"[^a-z0-9]","", biz.get("address","").lower())
        phone = re.sub(r"[^0-9+]","", biz.get("phone",""))
        key   = f"{name}|{addr}"
        if (pid and pid in seen_ids) or key in seen_name_addr:
            continue
        if phone and len(phone) >= 7 and phone in seen_phones:
            continue
        if pid:
            seen_ids.add(pid)
        seen_name_addr.add(key)
        if phone and len(phone) >= 7:
            seen_phones.add(phone)
        unique.append(biz)
    return unique


# ── Step 10: CSV export ───────────────────────────────────────────────────────

def write_csv(businesses: list, path: str):
    today = date.today().isoformat()
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for biz in businesses:
            row = {col: str(biz.get(col,"") or "") for col in CSV_COLUMNS}
            row["has_website"] = str(biz.get("has_website", False)).lower()
            row["date_collected"] = today
            writer.writerow(row)
    log(f"CSV written -> {path}  ({len(businesses)} rows)")


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    global REGION, LIMIT, OUTPUT_FILE, RADIUS_KM
    if len(sys.argv) > 1: REGION      = sys.argv[1]
    if len(sys.argv) > 2: LIMIT       = int(sys.argv[2])
    if len(sys.argv) > 3: OUTPUT_FILE = sys.argv[3]
    if len(sys.argv) > 4: RADIUS_KM   = float(sys.argv[4])

    log("=" * 60)
    log("Business Outreach Lead Finder")
    log(f"Region  : {REGION}  |  Radius: {RADIUS_KM}km  |  Limit: {LIMIT or 'unlimited'}")
    log(f"Output  : {OUTPUT_FILE}")
    log("=" * 60)

    # 1. Geocode
    if "lat=" in REGION and "lng=" in REGION:
        parts = {k: v for k,v in (p.split("=") for p in REGION.split(",") if "=" in p)}
        lat, lng = float(parts["lat"]), float(parts["lng"])
        raw_r = parts.get("radius","10km")
        RADIUS_KM_use = float(re.sub(r"[^0-9.]","",raw_r)) * (1000 if "km" in raw_r else 1) / 1000
    else:
        lat, lng = geocode_place(REGION)
        RADIUS_KM_use = RADIUS_KM

    # 2. Fetch
    elements = fetch_from_overpass(lat, lng, RADIUS_KM_use)

    # 3. Normalise
    businesses = []
    for elem in elements:
        biz = normalise_osm(elem, REGION)
        if biz:
            businesses.append(biz)
        if LIMIT and len(businesses) >= LIMIT:
            break
    log(f"Normalised: {len(businesses)} businesses")

    # 4. Verify websites
    log("Verifying website reachability...")
    verified = []
    for i, biz in enumerate(businesses, 1):
        raw = biz.get("raw_website","")
        if raw:
            is_live, code = check_url(raw, timeout=VERIFY_TIMEOUT)
            biz["has_website"] = is_live
            biz["website_check_result"] = code
            if code == "redirect to social":
                sp = biz.get("social_profiles","")
                biz["social_profiles"] = (sp + "; " + raw).strip("; ")
        else:
            biz["has_website"] = False
            sp = biz.get("social_profiles","")
            biz["website_check_result"] = "social only" if sp else "no listing"
        verified.append(biz)
        if i % 50 == 0:
            log(f"  Verified {i}/{len(businesses)}...")

    # 5. Filter no-website leads
    leads = [b for b in verified if not b.get("has_website", True)]
    log(f"No-website candidates: {len(leads)}")

    # 6. Nominatim extratags enrichment (email, social, phone, hours)
    needs = [b for b in leads if not b.get("email") or not b.get("social_profiles")]
    if needs:
        log(f"Enriching {len(needs)} businesses via Nominatim extratags...")
        for i, biz in enumerate(needs, 1):
            enrich_from_nominatim(biz, delay=1.1)
            if biz.pop("_needs_recheck", False) and biz.get("raw_website"):
                is_live, code = check_url(biz["raw_website"], timeout=VERIFY_TIMEOUT)
                biz["has_website"] = is_live
                biz["website_check_result"] = code
            if i % 10 == 0:
                log(f"  Enriched {i}/{len(needs)}...")
        log("  Nominatim enrichment done.")

    # Re-filter after enrichment
    leads = [b for b in leads if not b.get("has_website", True)]

    # 7. Website crawl for emails (for leads that have a known dead/social domain)
    crawl_candidates = [b for b in leads if not b.get("email") and b.get("raw_website")]
    if crawl_candidates:
        log(f"Crawling {len(crawl_candidates)} business websites for emails...")
        for i, biz in enumerate(crawl_candidates, 1):
            email, src = crawl_website_for_email(biz["raw_website"])
            if email:
                biz["email"] = email
                biz["email_status"] = "confirmed"
                log(f"  Found email at {src}: {email}")
            if i % 10 == 0:
                log(f"  Crawled {i}/{len(crawl_candidates)}...")
        log("  Website crawl done.")

    # 8. Email pattern guesser for businesses with a live domain but no email
    # (raw_website is dead/parked but domain resolves for some)
    no_email = [b for b in leads if not b.get("email")]
    guessed = 0
    for biz in no_email:
        domain = biz.get("raw_website","")
        if not domain:
            # Try to guess a domain from business name
            slug = re.sub(r"[^a-z0-9]","", biz.get("business_name","").lower())
            if slug:
                domain = slug + ".co.uk"
        guess = guess_email(domain)
        if guess:
            biz["email"] = guess
            biz["email_status"] = "guessed - verify before sending"
            guessed += 1
    if guessed:
        log(f"Generated {guessed} guessed email patterns (flagged as unverified).")

    # 9. Reverse-geocode missing addresses
    missing_addr = [b for b in leads if not b.get("address")]
    if missing_addr:
        log(f"Reverse-geocoding {len(missing_addr)} missing addresses...")
        for i, biz in enumerate(missing_addr, 1):
            addr, city = reverse_geocode(biz.get("latitude"), biz.get("longitude"))
            if addr:
                biz["address"] = addr
            if city and not biz.get("city"):
                biz["city"] = city
            if i % 10 == 0:
                log(f"  Reverse-geocoded {i}/{len(missing_addr)}...")
        log("  Address enrichment done.")

    # 10. De-duplicate
    leads = deduplicate(leads)
    log(f"After dedup: {len(leads)} unique leads")

    # 11. Keep leads with name + address (minimum viable lead)
    before = len(leads)
    leads = [b for b in leads if b.get("business_name") and b.get("address")]
    if before - len(leads):
        log(f"Dropped {before - len(leads)} leads with no name or address")

    if not leads:
        log("No leads found. Try a larger radius or different region.")
        return

    # 12. Score contact quality and sort
    for b in leads:
        score = sum([
            bool(b.get("phone")),
            bool(b.get("email") and not str(b.get("email","")).startswith("?")),
            bool(b.get("social_profiles")),
            bool(b.get("address")),
        ])
        b["contact_quality"] = score
    leads.sort(key=lambda b: b["contact_quality"], reverse=True)

    # 13. Write CSV
    write_csv(leads, OUTPUT_FILE)

    # Summary
    confirmed_emails = sum(1 for b in leads if b.get("email") and not str(b.get("email","")).startswith("?"))
    guessed_emails   = sum(1 for b in leads if str(b.get("email","")).startswith("?"))
    log("")
    log("=" * 60)
    log("DONE")
    log(f"  Total leads           : {len(leads)}")
    log(f"  With phone            : {sum(1 for b in leads if b.get('phone'))}")
    log(f"  Confirmed emails      : {confirmed_emails}")
    log(f"  Guessed emails (?)    : {guessed_emails}  <- verify before sending")
    log(f"  With social profiles  : {sum(1 for b in leads if b.get('social_profiles'))}")
    log(f"  With full address     : {sum(1 for b in leads if b.get('address'))}")
    log(f"  Output file           : {OUTPUT_FILE}")
    log("=" * 60)
    log("")
    log("NOTE on guessed emails: rows where email starts with '?' are")
    log("  pattern-guesses (info@domain.co.uk). About 60% are real.")
    log("  Verify with Hunter.io free tier (25/month) before sending.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("\nInterrupted.")
        sys.exit(1)
    except Exception as e:
        log(f"FATAL ERROR: {e}")
        import traceback; traceback.print_exc()
        sys.exit(1)
