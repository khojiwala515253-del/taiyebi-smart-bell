# Taiyebi Smart Bell — cloud starter

## Files
- `app.py`: Flask web app for Render
- `requirements.txt`: Python dependencies

## Render settings
- Runtime: Python 3
- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn app:app`

## Environment variables (Render → Environment)
Set these values privately:
- `SUPABASE_URL` = your Supabase project URL
- `SUPABASE_SECRET_KEY` = your Supabase Secret key (never put this in GitHub)
- `FLASK_SECRET_KEY` = a long random secret string
- `ADMIN_USERNAME` = your chosen admin username
- `ADMIN_PASSWORD` = a strong, new admin password
- `COOKIE_SECURE` = `true`

The app creates the first admin user on its first request if the username is not already in `app_users`.
If an admin row already exists, it will not overwrite that account's password.

## Supabase schema expected
The app expects the tables created in the project:
- `public.bells(id, day, bell_time, label, enabled, created_at)`
- `public.app_users(id, username, full_name, password_hash, role, active, created_at)`

Both tables should have Row Level Security enabled and no public policies.
The app uses the server-side Secret key only. Do not expose that key in browser JavaScript or commit it to GitHub.

## Important
This is a cloud starter, not a completed production school deployment. Test with a few non-critical timetable entries first. Teacher announcements require the Teacher page to remain open and the browser to permit speech; background announcements after closing the page are not guaranteed.
