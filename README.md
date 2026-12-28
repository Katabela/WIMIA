# WIMIA — Travel & event management

Flask application for event coordinators and coaches. Development work is isolated on `redesign/wimia-experience`; production stays on the existing branch until an approved release.

## Experience refresh

- Self-hosted Graduate, Barlow Condensed and Inter typography, Bootstrap, responsive components, and the original airplane artwork with scroll-based movement and word highlighting. Reduced-motion support is included.
- Coordinator workspace with event search, draft/published/cancelled states, assigned coach status, and queued/sent/failed email counts. Admins can manage all events; managers can manage events they created, and see only their associated coach directory. Manager roles are provisioned by a trusted administrator, not by registration. This is owner-based access, not a complete multi-organization architecture.
- Private coach dashboard with upcoming and past events, coach-specific flight and booking details, live schedule, editable CSV download, print-to-PDF and Notes-friendly share/copy/text export, packing checklist and email compose links (Gmail, personal/business Outlook, and default client/Apple Mail).
- The event editor supports multiple flight rows, check-in URLs, detailed schedule activities, airports, flight numbers, travel notes, accommodation links, emergency/coordinator contacts, and custom packing items. More than one new coach can be added by saving again; existing coaches can be selected together.
- Existing invited placeholders from older versions may require a verified manual account recovery. The migration intentionally does not assume that existing users are unactivated.

## Local development

Use a separate disposable database. Never point development/test configuration at production.

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-local.txt pytest
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
export DATABASE_URI="sqlite:///local-dev.db"
export ENV=development
export DOMAIN_URL="http://127.0.0.1:5000"
flask --app app:create_app run
pytest -q
```

For a new disposable local database, initialize with `flask --app app:create_app shell` and `from app.extensions import db; db.create_all()`. The historical Alembic chain assumes earlier tables exist; don't apply that chain to an empty database. To test an existing production-style database, create an isolated schema/data copy and check its actual Alembic revision before upgrading. For an existing disposable SQLite preview built from the previous redesign with db.create_all(), back up the local file, then run `flask --app app:create_app shell` and `from app.preview_schema import ensure_preview_schema; ensure_preview_schema()` to add the new schedule, check-in, and profile columns to the isolated preview.

## Profiles

Existing and newly activated accounts see a non-blocking setup prompt on the dashboard or assigned itinerary until they save or dismiss it. Name is required; photo and birth date are optional. Profile pictures are stored as small, re-encoded JPEGs in the database with metadata removed; only the owner, admin, or manager of an assigned employee can access them. Other users get no photo response. The optional birthday is shown only on the owner’s settings page, not in coordinator screens or exports. Users can remove these optional details. Existing accounts and assignments are preserved. The profile schema migration is `a53c913e602b`. Review the privacy notice and retention requirements before production rollout.

## Live scheduling and check-in

Open an event and choose **Edit schedule** to change only the schedule without resaving flights or assignments. Entries are sorted by start time; coaches can view and download the latest published version. CSV export is editable in spreadsheet apps; the printable schedule supports browser Print / Save as PDF. Notes export provides plain text, a download and copy-to-clipboard, plus native share on browsers supporting Web Share. The available share destinations depend on the device, and downloaded/shared schedules remain snapshots. Uploaded files remain separate attachments. Schedule revisions in the editor help avoid overwriting a newer edit. Check-in links for common carriers use official HTTPS destinations; managers can add an official URL for other carriers. App handoff depends on the airline and device. Never put passenger booking details or login credentials in the check-in URL.

## Email process and deployment

New assignment, publishing, travel reminder, update, cancel and standalone invitation emails are queued in the same database transaction as the itinerary. No real emails are sent during automated tests. A worker claims the queue rows, retries failures with backoff, and uses dedupe keys for 7-day and 1-day reminders. Reminders use the earlier of the first scheduled event day or the coach's first recorded departure date, interpreted as calendar dates in the event time zone. A missed week reminder can catch up 2–7 days before the trip; a day reminder only runs the previous calendar day. Reminder emails omit personal booking references. Operational itinerary notices are independent of optional marketing/travel email preferences.

Before deployment:

1. Back up the production PostgreSQL database and uploaded schedule documents (a source ZIP does not back up deployed data). Review the legacy committed local database and credential-related files privately before any public repository cleanup or credential rotation.
2. Create an independent Railway staging environment/database and test with fictional users. Do not copy production email credentials into staging without a delivery safeguard.
3. Verify current Alembic revision. Migration `b7c1d912e001` is additive from `9c2f0b5141a7`. Migration `c84c2aa74231` adds optional activity name, location, notes and check-in URL without changing existing records. Migration `a53c913e602b` adds optional profile fields, with no deletion or changes to existing account names or assignments. Existing events become published; existing accounts remain active. Existing events receive the default `America/New_York` time zone, which managers must review and correct if needed. Apply with `flask --app app:create_app db upgrade` only after backup and migration validation against a representative database schema.
4. Configure `DOMAIN_URL` as the correct public HTTPS origin, `SECRET_KEY`, `DATABASE_URL`, and the existing Gmail API configuration (`GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN`, `EMAIL_SENDER`). Never store credentials in Git. Configure persistent schedule upload storage (`UPLOAD_FOLDER`).
5. Deploy the web process normally. Configure a separate scheduled Railway service from the same release and database to run `flask --app app:create_app send-notifications` at a regular supported interval (e.g. every 15 minutes). It should terminate when the queue batch finishes. Do not run it against staging with real recipients. Without this scheduler the emails remain queued, not delivered.
6. Verify one internal test invitation, activation, update, cancellation, reminder and the Reply-To address; check failed delivery counts and logs. Verify manager and coach access, mobile browser layouts, and production health. Only then merge and promote this branch.

The worker offers at-least-once delivery semantics: a provider success immediately followed by a worker interruption can cause a duplicate on retry. The queue does not yet include a per-notice admin retry/inspection screen; managers can resend published itineraries and see aggregate delivery counts. No actual Railway configuration or production deployment is changed by this branch.

## Additional roadmap

- Complete multi-organization membership and role provisioning; account/password recovery and stronger server-side signup throttling.
- Autosave, fully validated multi-step wizard, reusable itinerary templates, calendar exports, complete offline itinerary, and documents backed by object storage.
- Per-flight time zones/arrival and return legs as structured fields, itinerary confirmation and change history.
- Detailed email delivery audit and recovery, provider delivery webhooks and stronger idempotency.
- Staging regression tests against PostgreSQL, live Gmail delivery and accessibility reviews before production rollout.

Third-party Bootstrap and font licenses are in `app/static/vendor`.
