================================================================
  Business Outreach Lead Finder — Restaurants & Cafes Edition
  Version 1.0.0 (OpenStreetMap / Overpass API — 100% FREE)
================================================================

WHAT IT DOES
------------
Finds restaurants and cafes in any region that have NO live website
and NO app — prime prospects for a web/app development agency.

For every candidate it:
  1. Fetches from OpenStreetMap via Overpass API (100% FREE, no API key).
  2. Checks if a website URL is on file.
  3. Makes a real HTTP request to verify whether that URL actually loads
     (dead domains, parked pages, social-only redirects all count as
     "no website").
  4. If no URL is on file, runs a lightweight supplementary check.
  5. Exports a clean, de-duplicated CSV sorted by how complete the contact data is.

OUTPUT COLUMNS
--------------
business_name, category, address, city, region, phone, email,
has_website (always false), website_check_result, social_profiles,
rating (blank for OSM), review_count (0 for OSM), maps_url,
latitude, longitude, date_collected

website_check_result values:
  "no listing"        — no URL in OSM, supplementary check also found nothing
  "domain dead"       — URL on file but domain does not resolve or errors
  "parked domain"     — URL resolves but page is a parked/for-sale page
  "redirect to social"— URL redirects to Facebook/Instagram/etc.
  "social only"       — only a social media URL was on file
  "verification error"— HTTP check encountered an unexpected error


REQUIREMENTS
------------
  Python 3.10 or higher
  No API keys. No costs. Ever.


SETUP
-----
1. Install Python 3.10+ from python.org (see Step 1 below for details)

2. Install Python dependencies:

     python -m pip install -r requirements.txt

3. Edit config.yaml to set your target region. That's it.


NO API KEY NEEDED
-----------------
This tool uses:
  - OpenStreetMap (OSM) — free, open geographic database
  - Overpass API — free public query endpoint for OSM
  - Nominatim — free geocoding (place name → lat/lng)

All are 100% free with no registration. Rate limits are generous for
reasonable use (1 request/sec for Nominatim, Overpass handles
hundreds of results per query).

Trade-offs:
  OSM Pros: Zero cost, no API key, global coverage, respects rate limits
  OSM Cons: Website/phone fields are spottier than Google Places, no ratings
            or review counts, data quality varies by region (urban areas better)

This tool compensates by doing real HTTP verification of every "no website"
candidate instead of trusting missing data.


HOW TO RUN
----------
Basic run using config.yaml:

    python -m lead_finder

Override region on the command line:

    python -m lead_finder --region "Birmingham, UK"

Specify lat/lng + radius:

    python -m lead_finder --region "lat=52.48,lng=-1.90,radius=5km"

Limit to 100 businesses (useful for testing):

    python -m lead_finder --region "Manchester, UK" --limit 100

Custom output filenames:

    python -m lead_finder --region "Leeds, UK" --output leads_leeds.csv --output-cleaned leads_leeds_final.csv

See all options:

    python -m lead_finder --help


CONFIG FILE (config.yaml)
-------------------------
Non-technical operators: edit ONLY this file and re-run.

  region        — target area (place name or lat=X,lng=Y,radius=Zkm)
  limit         — max businesses to process; 0 = no limit
  output        — raw CSV filename
  output_cleaned— cleaned final CSV filename (leave blank for auto-name)
  verify_timeout— seconds before an HTTP check times out (default 8)
  verify_workers— parallel workers for website checking (default 10)
  api_page_delay— seconds between batches during verification (default 0.3)


FILES PRODUCED
--------------
  leads_<region>.csv          — raw leads (pre-cleaning)
  leads_<region>_cleaned.csv  — FINAL deliverable (use this one)
  leads_<region>.checkpoint.jsonl — incremental progress file
                                    (auto-deleted on success)


RESUMABLE RUNS
--------------
If the script crashes mid-run (network blip, power cut, etc.), simply
re-run the same command. It reads the checkpoint file and picks up
where it left off. No data is lost.


PHONE NUMBER FORMAT
-------------------
All phone numbers are normalised to E.164 format: +CountryCodeNumber
Example: +441612345678 (UK Manchester number)
If a number cannot be parsed, the original value is kept as-is.


DE-DUPLICATION RULES
--------------------
A business is considered a duplicate if ANY of these match:
  1. Same OSM element ID (node/way/relation ID)
  2. Same normalised business name + address
  3. Same normalised phone number


DATA SOURCE
-----------
OpenStreetMap / Overpass API — 100% free, no registration required.

  How it works:
    1. Nominatim geocodes the place name to lat/lng (free OSM service)
    2. Overpass API returns all restaurant/cafe nodes within the radius
    3. Results include any website, phone, email, social tags that OSM
       community contributors have added

  Pros:
    - Zero cost, no API key, no credit card, no account
    - No hard cap on results — a city run can return 1,000+ businesses
    - Global coverage; UK and US urban areas are very well mapped

  Cons:
    - Website/phone fields only present if a contributor added them
    - No ratings or review counts
    - Rural areas may have gaps in coverage


KNOWN LIMITATIONS
-----------------
  - OSM data is community-contributed. Dense cities are well-covered;
    smaller towns may be incomplete.
  - Email addresses are rare in OSM data. Column will often be blank.
  - The supplementary website check uses domain-name guessing (slug from
    business name + common TLDs). Catches obvious cases, not exhaustive.
  - Social media presence (Facebook/Instagram) is recorded in
    social_profiles but NOT counted as a website — strong leads.
  - Rating and review_count will be 0/blank for all OSM results.


EXAMPLE OUTPUT
--------------
See sample_output/leads_manchester_uk_cleaned.csv for a representative
example of the final deliverable format.


TROUBLESHOOTING
---------------
"Could not geocode 'X'"
  → Make your region name more specific, e.g. "Manchester, UK" not just
    "Manchester". Or switch to lat/lng format: lat=53.48,lng=-2.24,radius=10km

"Overpass query failed"
  → The Overpass public server may be temporarily busy. Wait 30 seconds
    and re-run. The checkpoint will resume from where it stopped.

"No leads found"
  → Try a larger radius in config.yaml (radius_km: 20) or a different region.

Script is slow on verification
  → Increase verify_workers in config.yaml (try 20). Decrease verify_timeout
    to 5 if you don't mind skipping slow-loading sites.
