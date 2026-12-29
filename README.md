# ApplyTrack

A web app for tracking internship applications: deadlines, status, search and CSV export. Built with FastAPI, SQLite and plain JavaScript.

![Dashboard](screenshots/dashboard.png)

## Features

- Accounts with login and logout
- Applications sorted by deadline, with search and a status filter
- A history of every status change (API only)
- Counts by status, and how many saved applications are due this week
- CSV export

## Run it

```bash
pip install -r requirements.txt
python -m pytest
uvicorn --factory applytrack.api:create_app
```

Then open http://localhost:8000. API documentation is at `/docs`. A `Dockerfile` is included.

## Design decisions

- **Passwords** are stored as salted scrypt hashes. **Session tokens** are random, stored hashed, and sent in an HttpOnly cookie that JavaScript cannot read.
- **Every query is limited to the logged-in user.** Someone else's application returns 404, so its existence is not revealed.
- **SQL uses parameters** throughout, to prevent injection. The page inserts user text as text, to prevent script injection.
- **CSV export** escapes cells that a spreadsheet would run as formulas.
- **SQLite** is enough for a small app and needs no server. PostgreSQL would suit many simultaneous writers.

When serving over HTTPS, set `SECURE_COOKIES=1`.

## Limitations

There is no login rate limit, password reset or email verification. Add those before opening it to the public.
