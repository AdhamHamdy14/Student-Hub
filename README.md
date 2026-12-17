# Student Hub

Student Hub is a Flask web application for Alexandria University Faculty of
Engineering students and staff. It provides role-specific dashboards and
features for events, labs, a used-items marketplace, and lost-and-found reports.

## Current features

- Student registration with university email verification and password recovery.
- Role-based dashboards and permissions for Students, Teaching Assistants,
  Event Organizers, and Admins.
- Event browsing, registration, reminders, and event management.
- Student lab reservation flow: browse labs, view remaining seats, book one
  slot per lab, and view or cancel bookings.
- Lab management for admins and department-specific TAs.
- Used-item and lost-and-found posts with search, filters, and owner controls.
- Responsive mobile navigation and layouts.
- CSRF protection across authentication and core create/update/action forms.
- Admin account management, including verified signups, alphabetical sorting,
  search, role filtering, and protected account deletion.
- Read-only department and University ID profile details, versioned CSS/JS
  assets, and 356-day immutable asset caching.

See [WORK_REPORT.md](WORK_REPORT.md) for detailed documentation of the current
routes, roles, data model, security behavior, and known limitations.

## Run locally

From the project directory, create and activate a virtual environment, then install
the dependencies:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

Set `DATABASE_URL` in the ignored `.env` file to your Supabase PostgreSQL
connection string before starting the app. URL-encode reserved characters in
the username or password (for example, `@` as `%40`). Also set `SECRET_KEY` to
a strong random value; generate one with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Put the generated value in `.env` as `SECRET_KEY=<generated-value>`. Keep it
private and stable across deployments; changing it signs out existing sessions.

For image uploads, configure `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, and
optionally `SUPABASE_STORAGE_BUCKET` (defaults to `student-hub`) in production.
The configured bucket should allow public reads. Local development can fall back
to the project static upload folders when Supabase Storage is not configured.

For student sign-up verification and password-reset emails, set `MAIL_EMAIL` to
a Gmail or Outlook sender account and `MAIL_APP_PASSWORD` to that account's app
password. Gmail addresses use Gmail SMTP and Outlook, Hotmail, Live, and MSN
addresses use Outlook SMTP. Both providers use STARTTLS, and SMTP AUTH must be
enabled for the sender account. Student registration requires an
`@alexu.edu.eg` address and a 6-digit email code; the account is created only
after the code is verified. Signup codes expire after 15 minutes and allow up
to five attempts.

Authenticated sessions use a per-login token, allow only one active device per
account (a new login invalidates the previous device), and expire after one
hour without a request. Five incorrect passwords for an account trigger a
15-minute login lockout. Passwords are stored as Werkzeug password hashes, not
plaintext. Password-reset OTPs are sent by email, expire after 15 minutes, and
are stored hashed.

Admins can create accounts and assign any supported role from the Manage Roles
page. New passwords follow the reset-password rule: at least 8 characters with
at least one number or symbol. TA accounts inherit their department from the
selected TA role; other new accounts start with an unassigned department.

Open these pages to preview the app:

- Home: http://127.0.0.1:5000/
- Events: http://127.0.0.1:5000/events
- Event details: http://127.0.0.1:5000/events/embedded-systems-bootcamp
- Registration confirmation: http://127.0.0.1:5000/events/embedded-systems-bootcamp/registered

## Database migrations

Create a migration after changing the models, review the generated revision,
then apply it:

```powershell
flask --app app db migrate -m "Describe the schema change"
flask --app app db upgrade
```

The initial migration creates the full schema, including the login-lockout
columns. Run it against a new, empty database with `flask --app app db upgrade`.
For an existing database, compare its schema with the models and establish a
baseline before applying this initial migration. Werkzeug password hashing and
login lockout do not require additional secret keys.
