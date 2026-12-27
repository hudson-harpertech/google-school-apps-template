# Letting people connect their Google accounts

Some apps do things in each person's own Google account: put due dates on a
calendar, make a Google Doc in their Drive, find a file to attach. For that,
each person connects their account once, and the app keeps their permission,
encrypted, until they disconnect.

The app lists what it needs, and why, in `app.yaml`:

```yaml
google_connect:
  scopes:
    - scope: https://www.googleapis.com/auth/calendar.app.created
      for: putting your due dates on a calendar the app makes in Google Calendar
```

Choose the narrowest permission that does the job. For example,
`calendar.app.created` (only calendars the app makes) rather than `calendar`
(every calendar), and `drive.file` (only files the app makes or the person
picks) rather than `drive`.

## Setting it up (IT, about 10 minutes)

After `python3 scripts/setup.py app`, run:

```
python3 scripts/setup.py google
```

It prints each step with this app's exact values. In short:

1. **The consent screen**, once per Google Cloud project: Google Auth
   Platform → Get started. Choose **Internal**, so only people at your school
   can connect.
2. **The permissions**: Data access → Add or remove scopes. Paste each scope
   from `app.yaml`. Google calls some "sensitive" or "restricted"; for an
   Internal app that needs no review.
3. **The OAuth client**: Clients → Create client → Web application. Add
   **both** redirect addresses setup prints, one for the live app and one for
   previews, each ending in `/google/callback`.
4. **The secrets**: `python3 scripts/setup.py secret google_oauth_client_id`,
   then `... google_oauth_client_secret`. The encryption key
   (`google_token_key`) is made by setup, and nobody needs to see it.

## What people see

The app sends them to `/google/connect`. Google shows what the app is asking
for, and they tick and allow it. They come back to the page they started
from. If the app later needs a permission they haven't given, it offers
**Connect again**.

To disconnect, the app posts to `/google/disconnect`. The app tells Google to
withdraw the permission and forgets it. People can also withdraw it at any
time in their Google account (Security → Third-party connections); the app
notices and asks them to connect again.

## If something goes wrong

- **redirect_uri_mismatch:** the address on Google's error page isn't one of
  the client's redirect addresses. Add it exactly as shown, with
  `/google/callback` at the end, and wait a minute.
- **"Connecting Google accounts isn't set up":** a secret is still unset.
  Run `python3 scripts/setup.py check`.
- **access_denied or "only people at your school":** the person isn't in your
  Google Workspace, and the consent screen is Internal. That's on purpose.

## For the app's code

```python
CALENDAR = "https://www.googleapis.com/auth/calendar.app.created"
google = current_app.extensions.get("google")          # None until set up

if google is None or not google.has(current_user.email, CALENDAR):
    ...  # offer a link to /google/connect?then=/settings
r = google.request(current_user.email, "POST",
                   "https://www.googleapis.com/calendar/v3/calendars", json={"summary": "Homework"})
```

`google.missing(email)` lists permissions someone hasn't given. `request()`
only calls Google's own API addresses, so a person's permission can't be sent
anywhere else. The sign-in library's `google.py` has the details.
