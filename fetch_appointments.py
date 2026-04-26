#!/usr/bin/env python3
"""
DocOnline Appointments Fetcher

On each run, prompts for:
  - Doctor login credentials (email + password)
  - Date range (start date and end date)

Then fetches all fulfilled appointments in that date range and writes a CSV.

Usage:
  python fetch_appointments.py
  python fetch_appointments.py --output my_report.csv
"""
from __future__ import annotations

import argparse
import csv
import datetime
import getpass
import gzip
import json
import logging
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.cookiejar import CookieJar
from typing import Any, Dict, List, Optional, Tuple
from urllib import error, parse, request

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

BASE_URL = "https://app.doconline.com"
APPOINTMENTS_URL = f"{BASE_URL}/doctor/appointments/previous"
PER_PAGE = 50
DETAIL_WORKERS = 12  # good default for Apple Silicon laptops; network-bound workload


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

def prompt_credentials() -> tuple[str, str]:
    print("=== DocOnline Login ===")
    email = input("Email: ").strip()
    password = getpass.getpass("Password: ")
    return email, password


def prompt_date_range() -> tuple[datetime.date, datetime.date]:
    print("\n=== Date Range ===")
    while True:
        try:
            start = datetime.datetime.strptime(input("Start date (DD-MM-YYYY): ").strip(), "%d-%m-%Y").date()
            break
        except ValueError:
            print("  Invalid format, please use DD-MM-YYYY.")
    while True:
        try:
            end = datetime.datetime.strptime(input("End date   (DD-MM-YYYY): ").strip(), "%d-%m-%Y").date()
            if end >= start:
                break
            print("  End date must be on or after start date.")
        except ValueError:
            print("  Invalid format, please use DD-MM-YYYY.")
    return start, end


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------

def login(email: str, password: str) -> Dict[str, str]:
    """Authenticate with DocOnline and return session headers for API calls."""
    import re as _re
    jar = CookieJar()
    opener = request.build_opener(request.HTTPCookieProcessor(jar))

    UA = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) "
        "Version/26.3.1 Safari/605.1.15"
    )

    def extract_xsrf() -> str:
        for cookie in jar:
            if cookie.name == "XSRF-TOKEN":
                return parse.unquote(cookie.value)
        return ""

    # Step 1: Load the login page to get session cookie + hidden _token
    logging.info("Loading login page…")
    page_req = request.Request(
        f"{BASE_URL}/doctor/login",
        headers={
            "Accept": "text/html,application/xhtml+xml,*/*",
            "User-Agent": UA,
        },
    )
    csrf_token = ""
    try:
        with opener.open(page_req, timeout=30) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
            # Look for hidden _token input field (Laravel form token)
            m = _re.search(r'<input[^>]+name=["\']_token["\'][^>]+value=["\']([^"\']+)["\']', html)
            if not m:
                m = _re.search(r'<meta[^>]+name=["\']csrf-token["\'][^>]+content=["\']([^"\']+)["\']', html)
            if m:
                csrf_token = m.group(1)
                logging.info(f"CSRF _token found: {csrf_token[:20]}…")
            else:
                logging.warning("No CSRF _token found in login page HTML")
    except error.HTTPError as e:
        body = e.read().decode("utf-8", errors="ignore")
        logging.error(f"Could not load login page: {e.code} {body[:200]}")
        sys.exit(1)

    xsrf_token = extract_xsrf()
    logging.info(f"XSRF-TOKEN from cookie: {'yes' if xsrf_token else 'missing'}")

    # Step 2: POST form credentials (application/x-www-form-urlencoded with _token)
    logging.info("Logging in…")
    form_data = parse.urlencode({
        "_token": csrf_token,
        "email": email,
        "password": password,
    }).encode()

    login_headers: Dict[str, str] = {
        "Accept": "text/html,application/xhtml+xml,*/*",
        "Content-Type": "application/x-www-form-urlencoded",
        "Origin": BASE_URL,
        "Referer": f"{BASE_URL}/doctor/login",
        "User-Agent": UA,
    }
    if xsrf_token:
        login_headers["X-XSRF-TOKEN"] = xsrf_token

    login_req = request.Request(
        f"{BASE_URL}/doctor/login",
        data=form_data,
        headers=login_headers,
        method="POST",
    )
    try:
        with opener.open(login_req, timeout=30) as resp:
            resp.read()
        logging.info("Login successful.")
    except error.HTTPError as e:
        body = e.read().decode("utf-8", errors="ignore")
        logging.error(f"Login failed: {e.code} {e.reason}\n{body[:500]}")
        print(f"\nLogin failed ({e.code} {e.reason}):\n{body[:500]}", file=sys.stderr)
        sys.exit(1)

    # After login, fetch Sanctum CSRF cookie so API calls have a fresh XSRF token
    try:
        with opener.open(
            request.Request(
                f"{BASE_URL}/sanctum/csrf-cookie",
                headers={"Accept": "application/json", "Referer": f"{BASE_URL}/doctor", "User-Agent": UA, "X-Requested-With": "XMLHttpRequest"},
            ),
            timeout=30,
        ):
            pass
    except Exception:
        pass

    cookie_str = "; ".join(f"{c.name}={c.value}" for c in jar)
    xsrf_token = extract_xsrf()

    return {
        "Accept": "application/json, text/plain, */*",
        "Accept-Encoding": "gzip, deflate, br",
        "Cookie": cookie_str,
        "DocOnline-Api": "2022-09-12",
        "Origin": BASE_URL,
        "Referer": f"{BASE_URL}/doctor",
        "User-Agent": UA,
        "X-Requested-With": "XMLHttpRequest",
        "X-XSRF-TOKEN": xsrf_token,
    }


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------

def http_get(url: str, params: Dict[str, Any], headers: Dict[str, str], timeout: int = 60) -> Any:
    qs = parse.urlencode(params)
    full = f"{url}?{qs}" if qs else url
    logging.info(f"GET {full}")
    req = request.Request(full, headers=headers, method="GET")
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            if resp.info().get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
            return json.loads(raw.decode("utf-8"))
    except error.HTTPError as e:
        body = e.read().decode("utf-8", errors="ignore")
        logging.error(f"HTTP {e.code}: {e.reason} — {full}")
        print(f"HTTP error {e.code}: {e.reason}", file=sys.stderr)
        print(body[:400], file=sys.stderr)
        sys.exit(3)
    except error.URLError as e:
        print(f"URL error: {e.reason}", file=sys.stderr)
        sys.exit(2)
    except json.JSONDecodeError as e:
        print("Failed to parse JSON response:", e, file=sys.stderr)
        sys.exit(4)


# ---------------------------------------------------------------------------
# Data fetching
# ---------------------------------------------------------------------------

def fetch_fulfilled_in_range(
    auth_headers: Dict[str, str],
    start: datetime.date,
    end: datetime.date,
) -> List[Any]:
    """Page through the appointments API and return fulfilled records in [start, end]."""
    collected: List[Any] = []
    page = 1

    while True:
        data = http_get(
            APPOINTMENTS_URL,
            {
                "page": page,
                "perPage": PER_PAGE,
                "from_date": start.strftime("%Y-%m-%d"),
                "to_date": end.strftime("%Y-%m-%d"),
            },
            auth_headers,
        )

        inner = data.get("data", {})
        if isinstance(inner, dict):
            records: List[Any] = inner.get("data", [])
            last_page: int = int(inner.get("last_page", 1))
        elif isinstance(inner, list):
            records = inner
            last_page = 1
        else:
            records = []
            last_page = 1

        if not records:
            break

        page_oldest: Optional[datetime.date] = None
        for r in records:
            scheduled = r.get("scheduled_at", "")
            if scheduled:
                try:
                    appt_date = datetime.datetime.fromisoformat(scheduled.rstrip("Z")).date()
                    if page_oldest is None or appt_date < page_oldest:
                        page_oldest = appt_date
                except Exception:
                    pass

            if str(r.get("is_fulfilled", "")).strip().lower() != "fulfilled":
                continue
            # Client-side date guard in case the API ignores date params
            if scheduled:
                try:
                    appt_date = datetime.datetime.fromisoformat(scheduled.rstrip("Z")).date()
                    if not (start <= appt_date <= end):
                        continue
                except Exception:
                    pass
            collected.append(r)

        logging.info(f"Page {page}/{last_page} — {len(collected)} fulfilled records so far")

        # API returns newest-first; if the oldest record on this page is already
        # before our start date, all subsequent pages will be even older — stop early.
        if page_oldest is not None and page_oldest < start:
            logging.info(f"Oldest record on page {page} ({page_oldest}) is before start date — stopping early.")
            break

        if page >= last_page:
            break
        page += 1

    return collected


# ---------------------------------------------------------------------------
# CSV writing
# ---------------------------------------------------------------------------

def convert_utc_to_ist(dt_str: str) -> str:
    if not dt_str:
        return ""
    try:
        s = dt_str.rstrip("Z")
        dt = None
        try:
            dt = datetime.datetime.fromisoformat(s)
        except Exception:
            for fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
                try:
                    dt = datetime.datetime.strptime(s, fmt)
                    break
                except Exception:
                    continue
        if dt is None:
            return dt_str
        return (dt + datetime.timedelta(hours=5, minutes=30)).strftime("%d-%m-%Y %H:%M:%S")
    except Exception:
        return dt_str


def fetch_detail(booking_id: Any, auth_headers: Dict[str, str]) -> Tuple[Any, str, str]:
    """Fetch follow-up date and diagnosis for a single booking. Returns (booking_id, follow_up_date, diagnosis_info)."""
    follow_up_date = ""
    diagnosis_info = ""
    try:
        detail = http_get(
            f"{BASE_URL}/doctor/appointments/{booking_id}",
            {},
            auth_headers,
        ).get("data", {})
        if not isinstance(detail, dict):
            detail = {}
        follow_up_date = detail.get("follow_up_date", "") or ""
        icd_codes = detail.get("icd_codes", [])
        if not icd_codes and isinstance(detail.get("consultation_advice"), dict):
            icd_codes = detail["consultation_advice"].get("icd_codes", [])
        if isinstance(icd_codes, list):
            diagnosis_info = ", ".join(
                str(icd.get("description", ""))
                for icd in icd_codes
                if isinstance(icd, dict)
            )
    except Exception as e:
        logging.warning(f"Could not fetch details for booking {booking_id}: {e}")
    return booking_id, follow_up_date, diagnosis_info


def write_csv(records: List[Any], out_path: str, auth_headers: Dict[str, str]) -> None:
    cols = ["Booking Id", "MRN", "Name", "Age", "Gender", "Appointment Date", "Follow-up Date", "Diagnosis Info"]
    total = len(records)
    print(f"Fetching details for {total} records using {DETAIL_WORKERS} threads…")

    # Fetch all appointment details in parallel
    details_map: Dict[Any, Tuple[str, str]] = {}
    booking_ids = [r.get("appointment_id", "") for r in records]
    with ThreadPoolExecutor(max_workers=DETAIL_WORKERS) as pool:
        futures = {
            pool.submit(fetch_detail, bid, auth_headers): bid
            for bid in booking_ids if bid
        }
        done = 0
        for future in as_completed(futures):
            bid, follow_up_date, diagnosis_info = future.result()
            details_map[bid] = (follow_up_date, diagnosis_info)
            done += 1
            if done % 10 == 0 or done == total:
                logging.info(f"Details fetched: {done}/{total}")

    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=cols)
        writer.writeheader()
        for r in records:
            user = r.get("user") or {}
            patient = r.get("patient") or {}
            booking_id = r.get("appointment_id", "")
            follow_up_date, diagnosis_info = details_map.get(booking_id, ("", ""))
            writer.writerow({
                "Booking Id": booking_id,
                "MRN": patient.get("mrn_no") or user.get("mrn_no") or "",
                "Name": patient.get("full_name") or user.get("full_name") or "",
                "Age": patient.get("age") or user.get("age") or "",
                "Gender": patient.get("gender") or user.get("gender") or "",
                "Appointment Date": convert_utc_to_ist(r.get("scheduled_at", "")),
                "Follow-up Date": follow_up_date,
                "Diagnosis Info": diagnosis_info,
            })


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    p = argparse.ArgumentParser(description="Fetch fulfilled appointments for a date range")
    p.add_argument("--output", default="appointments.csv", help="Output CSV path (default: appointments.csv)")
    args = p.parse_args()

    email, password = prompt_credentials()
    auth_headers = login(email, password)

    start, end = prompt_date_range()
    print(f"\nFetching fulfilled appointments from {start} to {end}…")

    records = fetch_fulfilled_in_range(auth_headers, start, end)
    if not records:
        print("No fulfilled appointments found in that date range.")
        sys.exit(0)

    write_csv(records, args.output, auth_headers)
    print(f"\nDone. Wrote {len(records)} records to {args.output}")


if __name__ == "__main__":
    main()
