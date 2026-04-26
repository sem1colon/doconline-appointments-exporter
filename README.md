
# DocOnline Appointments Fetcher

Exports fulfilled appointments to CSV — available as a **local web UI** or a **terminal CLI**.

## Web UI (recommended)

```bash
python3 server.py
```

Opens `http://localhost:8765` in your browser automatically. Fill in your credentials and date range, watch live progress, then download the CSV.

## CLI

```bash
python3 fetch_appointments.py
# or specify an output file:
python3 fetch_appointments.py --output my_report.csv
```

Prompts for email, password, start date, and end date interactively.

## Output columns

| Column | Description |
|---|---|
| Booking Id | Appointment ID |
| MRN | Patient MRN number |
| Name | Patient full name |
| Age | Patient age |
| Gender | Patient gender |
| Appointment Date | Appointment time (IST, DD-MM-YYYY HH:MM:SS) |
| Follow-up Date | Follow-up date if set |
| Diagnosis Info | ICD code descriptions |

## Requirements

- Python 3.10+ (standard library only — no pip installs needed)

## Notes

- No `headers.json` required — login is handled automatically.
- Detail API calls are parallelised (10 threads); tune `DETAIL_WORKERS` in `fetch_appointments.py` if needed.
- Generated CSV files are git-ignored.

