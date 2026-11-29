# Maatram Student Lifecycle Platform (MH26-05)

One application that keeps a single, trustworthy record of a person from their first
application to Maatram, through selection, to their career as an alumnus.

It has the four connected parts from the problem statement:

| Part | What it does |
|---|---|
| **Event log with replay** | Every important change is saved as an append-only event, in the same transaction as the change. Background workers replay events from the start, from a time, or from their bookmark, without duplicate emails and without missing events that committed out of order. |
| **Alumni career tracker** | Career history with its source (self-reported, referral, placement). The current profile is rebuilt by replaying that history. Query "who works at company X", with different spellings of a company merged by clear rules. |
| **Admission, end to end** | Public form with saved drafts and submission before the cycle closes. Staff review, shortlist, select or reject in bulk with reasons. Selecting creates a linked student record. Every year is its own cycle, with year-on-year comparison and an audit trail. |
| **Smart uploads** | The browser uploads straight to S3-compatible storage (MinIO) through short-lived signed links. The server checks file type and size before signing and again after upload. Changing storage provider is a configuration change only. |

Everything uses **synthetic data only**.

> **Storage image:** MinIO withdrew its public Docker images in 2026, so `docker-compose.yml` uses
> `pgsty/silo`, a MinIO-compatible S3 server that reads the same `MINIO_ROOT_*` settings. Any
> S3-compatible service works by changing the `S3_*` settings.

## Run it

You need Docker with Docker Compose.

```bash
cp .env.example .env            # then edit the passwords and the staff key
docker compose up --build
docker compose exec api python -m app.seed      # loads synthetic demo data (once)
```

Open:

* **http://localhost:8000**: the app (Apply, Review, Alumni, Event log)
* http://localhost:8000/docs: interactive API documentation
* http://localhost:9001: storage console (log in with the `MINIO_ROOT_*` values from `.env`; may be limited in Silo)

Paste the `STAFF_API_KEY` from `.env` into the "Staff key" box on the left of the app to use
Review, Alumni and Event log. Applicants never need it.

## Run the tests

The tests use an in-memory database and a fake object store, so they need no running services:

```bash
docker compose run --rm api pytest -q
# or, without Docker:
cd backend && pip install -r requirements-dev.txt && pytest -q
```

They cover the trickiest logic: out-of-order events, replay without duplicate emails, career
queries and company merging, the apply, shortlist and select flow, cycle filtering, and
rejection of an oversized upload.

## Demo script (about 5 minutes)

1. **Apply.** Pick the 2026 intake, fill the form, "Save draft", refresh the page (the draft is
   still there), upload a small PDF, "Submit application".
2. **Review.** Enter the staff key. Load applications, tick several, Shortlist, then Select some
   and Reject others (a reason is required). Open the audit trail for one application. Use
   "Compare intakes" for 2025 vs 2026.
3. **Event log.** Every action above is in "Latest events". The worker has sent the emails
   ("Emails sent"). Run **Replay from the very start** twice: "Emails sent: 0, duplicates
   avoided: N". Nothing is sent twice.
4. **Alumni.** Search "Acme": the same company is found whether it was entered as
   "Acme Pvt. Ltd.", "ACME Private Limited" or "Acme". Open a profile to see the current role,
   the history and where each entry came from.
5. **Uploads.** Try a file over 5 MB or a `.txt` file: it is refused.

## How it works

```
Browser ──> FastAPI (api) ──> MariaDB (events + data, one transaction)
   │             │
   │             └─ signs upload links ──> MinIO (S3 storage)
   └──── uploads files directly ─────────^

worker ──> reads the events table, sends emails, keeps its own bookmark
```

### Event log and replay
* `events` is append-only. `append_event()` only adds the row to the current database
  transaction; the request commits once, so the change and its event succeed or fail together
  (tested by rolling back).
* Each worker has a bookmark (`consumer_progress`) and a list of handled events
  (`consumer_processed`).
* **No duplicate emails:** the `email_log` table has a unique key on (event, kind). A replay from
  the start or from a time re-runs the handler, but an email that was already sent is skipped.
  In normal bookmark mode each event is also marked as handled in the same transaction as its work.
* **No missed events:** auto-increment ids are given out when a transaction starts, but become
  visible when it commits, so event 7 can appear after event 8 was handled. The bookmark only
  moves over events older than `REPLAY_SETTLE_SECONDS` (default 60). Younger events are scanned
  again and skipped if already handled.

### Alumni careers
* Career changes are events (`career.added`, `career.updated`, `career.removed`). The profile is
  built by replaying them in the order they **happened** (`occurred_at`), not the order they
  arrived, so late or out-of-order entries still give the right answer.
* **Company name rules** (`app/normalize.py`): remove accents and capitals, `&` becomes "and",
  punctuation becomes a space, a leading "the" is dropped, and legal suffixes at the end
  (pvt, private, ltd, limited, inc, llp, llc, corp, corporation, co, company, plc, gmbh) are
  dropped. "Acme Pvt. Ltd." and "ACME Private Limited" both become `acme`.
* Names that are genuinely different spellings ("TCS" and "Tata Consultancy Services") are merged
  explicitly with `POST /companies/{id}/aliases`. If both already exist as companies, they are
  merged and all careers follow.

### Admission
* States: `draft` then `submitted` then `shortlisted` then `selected` or `rejected`. A rejection
  needs a reason. Each change writes a `status_history` row (who, why, when) and an event.
* An application can only be created, edited or submitted while its cycle is open.
* Selecting creates a `students` row linked to the application (one student per application).
* Bulk decisions handle each application on its own: invalid ones are reported, the rest succeed.
* Each year is a separate cycle. `GET /applications?cycle_id=&status=` filters, and
  `GET /cycles/compare?year_a=&year_b=` compares counts and selection rates.

### Uploads
* `POST /uploads/sign` checks the type and size, then returns a signed **POST form** whose policy
  makes the storage service itself enforce the type and a size range.
* `POST /uploads/{id}/confirm` checks what actually arrived. An oversized or wrong-type file is
  deleted and marked `rejected`.
* To use another S3 provider, change `S3_ENDPOINT_URL`, `S3_PUBLIC_ENDPOINT_URL`, `S3_ACCESS_KEY`,
  `S3_SECRET_KEY`, `S3_BUCKET` and `S3_REGION`. No code changes.

## Configuration (environment variables)

No secrets are in the code. See `.env.example`.

| Variable | Purpose |
|---|---|
| `DB_*`, `DB_ROOT_PASSWORD` | MariaDB name, user and passwords |
| `STAFF_API_KEY` | Unlocks staff screens (sent as `X-Staff-Key`). If unset, staff endpoints refuse every request. |
| `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD` | Object storage credentials |
| `S3_PUBLIC_ENDPOINT_URL` | Address the browser uses to reach storage |
| `MAX_UPLOAD_BYTES`, `ALLOWED_CONTENT_TYPES` | Upload limits (5 MB; PDF, PNG, JPEG) |
| `REPLAY_SETTLE_SECONDS`, `WORKER_POLL_SECONDS` | Replay tuning |

## Edge cases handled

* **Duplicate events:** an event id is stored once; replays never repeat emails.
* **Out-of-order events:** bookmark with a settle window; career events applied by when they happened.
* **Outages:** the API and worker wait for the database; if storage is down, uploads fail with a
  clear error and the rest of the app keeps working; a failed email send rolls back and is retried.
* **Bad input:** validated (emails, dates, reasons, sources); one application per email per cycle.
* **Oversized or wrong-type files:** refused before signing, enforced by storage, re-checked after upload.

## Known limits (honest list)

* Emails are written to the worker log (`log_sender` in `app/handlers.py`); plug in SMTP there.
* Alumni queries rebuild profiles from events on request. Fine for thousands of alumni; at larger
  scale, keep a projection table updated by a worker.
* Staff access uses one shared key and applicants use a per-application edit token. A real
  deployment would use proper accounts and roles.
* The settle window assumes a database transaction commits within `REPLAY_SETTLE_SECONDS`.
* Tables are created at start-up; a production system would use migrations.
