#!/usr/bin/env python3
"""
Simple fetcher: call the appointments API and write a flattened CSV.

Usage:
  python fetch_appointments.py --page 1 --perPage 100 --headers-file headers.json --output appointments.csv

Provide a JSON file with the headers the site requires (cookies, CSRF tokens). Alternatively set
DOCL_HEADERS env var to the same JSON string.

This file is intentionally single-file and uses only the Python standard library.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import logging
import os
import sys
from typing import Any, Dict, List
from urllib import request, parse, error

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")


def load_headers(path: str | None) -> Dict[str, str]:
    if path:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("headers file must contain a JSON object of header key/values")
            return {k: str(v) for k, v in data.items()}

    env = os.environ.get("DOCL_HEADERS") or os.environ.get("DOCT_HEADERS")
    if env:
        data = json.loads(env)
        if not isinstance(data, dict):
            raise ValueError("DOCL_HEADERS must be a JSON object string")
        return {k: str(v) for k, v in data.items()}

    return {}


def flatten(obj: Any, parent: str = "") -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            key = f"{parent}.{k}" if parent else k
            out.update(flatten(v, key))
    elif isinstance(obj, list):
        if all(not isinstance(x, (dict, list)) for x in obj):
            out[parent] = ",".join(str(x) for x in obj)
        else:
            out[parent] = json.dumps(obj, ensure_ascii=False)
    else:
        out[parent] = obj
    return out


def choose_records(data: Any) -> List[Any]:
    # Special handling for DocOnline response structure
    if isinstance(data, dict) and "data" in data:
        inner = data["data"]
        if isinstance(inner, dict) and "data" in inner and isinstance(inner["data"], list):
            return inner["data"]
        if isinstance(inner, list):
            return inner
    if isinstance(data, list):
        return data
    if not isinstance(data, dict):
        return []
    for key in ("appointments", "items", "rows", "results", "payload"):
        if key in data and isinstance(data[key], list):
            return data[key]
    for v in data.values():
        if isinstance(v, list):
            return v
    return []


def http_get(url: str, params: Dict[str, Any], headers: Dict[str, str], timeout: int = 60) -> Any:
    qs = parse.urlencode(params)
    full = f"{url}?{qs}" if qs else url
    logging.info(f"Fetching URL: {full}")
    req = request.Request(full, headers=headers, method="GET")
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            info = resp.info()
            raw = resp.read()
            logging.info(f"Successfully fetched {len(raw)} bytes from {full}")
            # Handle gzip compressed responses
            if info.get("Content-Encoding") == "gzip":
                logging.info("Decompressing gzip response")
                raw = gzip.decompress(raw)
            return json.loads(raw.decode("utf-8"))
    except error.HTTPError as e:
        body = e.read().decode("utf-8", errors="ignore")
        logging.error(f"HTTP error {e.code}: {e.reason} from {full}")
        print(f"HTTP error {e.code}: {e.reason}", file=sys.stderr)
        print(body[:400], file=sys.stderr)
        sys.exit(3)
    except error.URLError as e:
        logging.error(f"URL error: {e.reason} from {full}")
        print(f"URL error: {e.reason}", file=sys.stderr)
        sys.exit(2)
    except json.JSONDecodeError as e:
        logging.error(f"Failed to parse JSON from response: {e} from {full}")
        print("Failed to parse JSON from response:", e, file=sys.stderr)
        sys.exit(4)
    except TimeoutError:
        logging.error(f"Request timed out after {timeout} seconds for {full}")
        print(f"Request timed out after {timeout} seconds, try increasing the timeout.", file=sys.stderr)
        sys.exit(5)


def write_csv(records: List[Any], out_path: str, headers_file: str | None) -> None:
    # Filter for fulfilled records and map columns
    filtered = [r for r in records if str(r.get("is_fulfilled", "")).strip().lower() == "fulfilled"]
    import datetime
    def convert_utc_to_ist(dt_str):
        if not dt_str:
            return ""
        try:
            # Try to parse ISO format, fallback to original string
            dt = None
            # Remove 'Z' if present
            if dt_str.endswith('Z'):
                dt_str = dt_str[:-1]
            # Try parsing with fromisoformat
            try:
                dt = datetime.datetime.fromisoformat(dt_str)
            except Exception:
                # Try parsing with common formats
                for fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
                    try:
                        dt = datetime.datetime.strptime(dt_str, fmt)
                        break
                    except Exception:
                        continue
            if dt is None:
                return dt_str
            dt_ist = dt + datetime.timedelta(hours=5, minutes=30)
            return dt_ist.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            return dt_str

    with open(out_path, "w", newline="", encoding="utf-8") as f:
        cols = ["Booking Id", "MRN", "Name", "Age", "Gender", "Appointment Date", "Follow-up Date", "Diagnosis Info"]
        writer = csv.DictWriter(f, fieldnames=cols)
        writer.writeheader()
        # Load headers once for all detail API calls
        detail_headers = load_headers(headers_file)
        total_records = len(filtered)
        for i, r in enumerate(filtered):
            logging.info(f"Processing record {i+1}/{total_records}")
            user = r.get("user") or {}
            patient = r.get("patient") or {}
            booking_id = r.get("appointment_id", "")
            follow_up_date = ""
            diagnosis_info = ""
            # Fetch details from second API
            if booking_id:
                try:
                    details_url = f"https://app.doconline.com/doctor/appointments/{booking_id}"
                    details_response = http_get(details_url, {}, detail_headers)
                    details = details_response.get("data", {})
                    if not isinstance(details, dict):
                        details = {}

                    # Extract follow-up date
                    follow_up_date = details.get("follow_up_date", "")
                    # Extract all icd_codes descriptions
                    icd_codes = details.get("icd_codes", [])
                    if not icd_codes and "consultation_advice" in details:
                        advice = details["consultation_advice"]
                        if isinstance(advice, dict):
                            icd_codes = advice.get("icd_codes", [])
                    if isinstance(icd_codes, list):
                        diagnosis_info = ", ".join([str(icd.get("description", "")) for icd in icd_codes if isinstance(icd, dict)])
                except Exception as e:
                    logging.warning(f"Could not fetch details for booking {booking_id}: {e}")
                    pass
            out = {
                "Booking Id": booking_id,
                "MRN": patient.get("mrn_no") or user.get("mrn_no") or "",
                "Name": patient.get("full_name") or user.get("full_name") or "",
                "Age": patient.get("age") or user.get("age") or "",
                "Gender": patient.get("gender") or user.get("gender") or "",
                "Appointment Date": convert_utc_to_ist(r.get("scheduled_at", "")),
                "Follow-up Date": follow_up_date,
                "Diagnosis Info": diagnosis_info
            }
            writer.writerow(out)


def main() -> None:
    p = argparse.ArgumentParser(description="Fetch appointments and write CSV (single-file)")
    p.add_argument("--page", type=int, default=1)
    p.add_argument("--perPage", type=int, default=100)
    p.add_argument("--url", default="https://app.doconline.com/doctor/appointments/previous")
    p.add_argument("--headers-file", help="Path to JSON file with headers")
    p.add_argument("--output", default="appointments.csv")
    p.add_argument("--output-json", help="Optional: save JSON response to file")
    args = p.parse_args()

    headers = load_headers(args.headers_file)
    params = {"page": args.page, "perPage": args.perPage}

    logging.info(f"GET {args.url} params={params}")
    data = http_get(args.url, params, headers)

    if args.output_json:
        logging.info(f"Writing JSON response to {args.output_json}")
        with open(args.output_json, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    records = choose_records(data)
    if not records:
        if isinstance(data, dict):
            records = [data]
        else:
            logging.warning("No records found in response.")
            sys.exit(0)

    write_csv(records, args.output, args.headers_file)
    logging.info(f"Wrote {len(records)} rows to {args.output}")


if __name__ == "__main__":
    main()
