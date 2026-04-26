
# DocOnline Appointments Fetcher

Fetches all **fulfilled** appointments for a date range and writes them to a CSV.

## Usage

```bash
python3 fetch_appointments.py
# or specify an output file:
python3 fetch_appointments.py --output my_report.csv
```

On each run you will be prompted for:

1. **Email** — your DocOnline doctor login email
2. **Password** — your password (hidden input)
3. **Start date** — in `YYYY-MM-DD` format
4. **End date** — in `YYYY-MM-DD` format

The script logs in automatically (no `headers.json` needed), pages through all appointments in the date range, and fetches per-appointment details in parallel (10 threads by default).

## Output columns

| Column | Description |
|---|---|
| Booking Id | Appointment ID |
| MRN | Patient MRN number |
| Name | Patient full name |
| Age | Patient age |
| Gender | Patient gender |
| Appointment Date | Appointment time (IST) |
| Follow-up Date | Follow-up date if set |
| Diagnosis Info | ICD code descriptions |

## Requirements

- Python 3.10+ (standard library only, no third-party packages needed)

## Notes

- `headers.json` is no longer required or used.
- Appointment details are fetched concurrently; tune `DETAIL_WORKERS` in the script if you hit rate limits.

