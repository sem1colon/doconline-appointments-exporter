
# DocOnline Fulfilled Appointments Exporter

Local tool for exporting fulfilled DocOnline appointments into CSV. It includes a browser-based UI for end users and a CLI fallback for direct terminal use.

## Recommended Usage

Start the local web app:

```bash
python3 server.py
```

Or on macOS, double-click:

```bash
Launch DocOnline Exporter.command
```

If the browser does not open automatically, go to `http://localhost:8765`.

## Web UI Flow

The local webpage lets the user:
- log in with their DocOnline doctor account
- choose a start and end date
- watch a live export progress view with status updates
- download the generated fulfilled appointments CSV as soon as it is ready

The UI is fully local. No `headers.json` or manual cookie handling is required.

## CLI Fallback

```bash
python3 fetch_appointments.py
python3 fetch_appointments.py --output my_report.csv
```

The CLI prompts for:
- email
- password
- start date
- end date

## Output

Default filename pattern:

```text
fulfilled_appointments_DDMMYYYY_DDMMYYYY.csv
```

CSV columns:

| Column | Description |
|---|---|
| Booking Id | Appointment ID |
| MRN | Patient MRN number |
| Name | Patient full name |
| Age | Patient age |
| Gender | Patient gender |
| Appointment Date | Appointment timestamp |
| Follow-up Date | Follow-up date if present |
| Diagnosis Info | ICD descriptions |

## Requirements

- Python 3.10 or newer
- No third-party Python packages

## Notes

- Authentication is handled automatically using the DocOnline login flow.
- The fetch process prioritizes patient details over user details where applicable.
- Fulfilled records are filtered for the selected date range.
- Detail requests are fetched concurrently for faster export generation.
- Generated CSV files are ignored by git.

