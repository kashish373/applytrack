import csv
import io
import os
import sqlite3
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Cookie, Depends, FastAPI, HTTPException, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from . import auth
from .db import Database

STATIC = Path(__file__).parent.parent / "static"
Status = Literal["saved", "applied", "interview", "offer", "rejected"]


class Credentials(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def lowercase(cls, value):
        return value.lower()


class Application(BaseModel):
    company: str = Field(min_length=1, max_length=100)
    role: str = Field(min_length=1, max_length=100)
    # Only web links: a "javascript:" link would run code when clicked.
    link: str = Field("", max_length=500, pattern=r"^(https?://\S+)?$")
    deadline: date | None = None
    status: Status = "saved"
    notes: str = Field("", max_length=2000)


def csv_safe(value):
    """Stop spreadsheet programs from running a cell that starts like a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


def create_app(db_path=None):
    app = FastAPI(title="ApplyTrack")
    database = Database(db_path or os.getenv("APPLYTRACK_DB", "applytrack.db"))
    secure_cookie = os.getenv("SECURE_COOKIES") == "1"

    def get_db():
        with database.connect() as db:
            yield db

    # scope="function" commits before the response is sent, so the next request sees the change.
    Db = Annotated[sqlite3.Connection, Depends(get_db, scope="function")]

    def current_user(db: Db, session: Annotated[str | None, Cookie()] = None):
        user_id = auth.user_for_token(db, session) if session else None
        if user_id is None:
            raise HTTPException(401, "Please log in")
        return user_id

    User = Annotated[int, Depends(current_user)]

    def log_in(db, response, user_id):
        response.set_cookie(
            "session", auth.create_session(db, user_id), max_age=auth.SESSION_SECONDS,
            httponly=True, samesite="strict", secure=secure_cookie,
        )

    def find(db, user_id, app_id):
        # The user_id check stops people from reading each other's applications.
        row = db.execute(
            "SELECT id, company, role, link, deadline, status, notes FROM applications "
            "WHERE id = ? AND user_id = ?", (app_id, user_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Application not found")
        return dict(row)

    def record_status(db, app_id, status):
        db.execute(
            "INSERT INTO status_changes (application_id, status) VALUES (?, ?)", (app_id, status)
        )

    @app.post("/api/register", status_code=201)
    def register(body: Credentials, response: Response, db: Db):
        try:
            user_id = db.execute(
                "INSERT INTO users (email, password_hash) VALUES (?, ?)",
                (body.email, auth.hash_password(body.password)),
            ).lastrowid
        except sqlite3.IntegrityError:
            raise HTTPException(409, "This email is already registered")
        log_in(db, response, user_id)
        return {"email": body.email}

    @app.post("/api/login")
    def login(body: Credentials, response: Response, db: Db):
        user = db.execute("SELECT * FROM users WHERE email = ?", (body.email,)).fetchone()
        valid = auth.verify_password(
            body.password, user["password_hash"] if user else auth.DUMMY_HASH
        )
        if not user or not valid:
            raise HTTPException(401, "Wrong email or password")
        log_in(db, response, user["id"])
        return {"email": body.email}

    @app.post("/api/logout", status_code=204)
    def logout(response: Response, db: Db, session: Annotated[str | None, Cookie()] = None):
        if session:
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (auth.hash_token(session),))
        response.delete_cookie("session")

    @app.get("/api/applications")
    def list_applications(user: User, db: Db, status: Status | None = None, q: str = ""):
        # instr() finds plain text, so % and _ in a search have no special meaning.
        rows = db.execute(
            "SELECT id, company, role, link, deadline, status, notes FROM applications "
            "WHERE user_id = :user AND (:status IS NULL OR status = :status) "
            "AND (instr(lower(company), lower(:q)) OR instr(lower(role), lower(:q))) "
            "ORDER BY deadline IS NULL, deadline, id",
            {"user": user, "status": status, "q": q},
        )
        return [dict(row) for row in rows]

    @app.post("/api/applications", status_code=201)
    def create_application(body: Application, user: User, db: Db):
        app_id = db.execute(
            "INSERT INTO applications (user_id, company, role, link, deadline, status, notes) "
            "VALUES (:user, :company, :role, :link, :deadline, :status, :notes)",
            body.model_dump(mode="json") | {"user": user},
        ).lastrowid
        record_status(db, app_id, body.status)
        return find(db, user, app_id)

    @app.put("/api/applications/{app_id}")
    def update_application(app_id: int, body: Application, user: User, db: Db):
        old = find(db, user, app_id)
        db.execute(
            "UPDATE applications SET company = :company, role = :role, link = :link, "
            "deadline = :deadline, status = :status, notes = :notes WHERE id = :id",
            body.model_dump(mode="json") | {"id": app_id},
        )
        if old["status"] != body.status:
            record_status(db, app_id, body.status)
        return find(db, user, app_id)

    @app.delete("/api/applications/{app_id}", status_code=204)
    def delete_application(app_id: int, user: User, db: Db):
        find(db, user, app_id)
        db.execute("DELETE FROM applications WHERE id = ?", (app_id,))

    @app.get("/api/applications/{app_id}/history")
    def history(app_id: int, user: User, db: Db):
        find(db, user, app_id)
        rows = db.execute(
            "SELECT status, changed_at FROM status_changes WHERE application_id = ? ORDER BY id",
            (app_id,),
        )
        return [dict(row) for row in rows]

    @app.get("/api/stats")
    def stats(user: User, db: Db):
        counts = dict.fromkeys(Status.__args__, 0)
        rows = db.execute(
            "SELECT status, COUNT(*) FROM applications WHERE user_id = ? GROUP BY status", (user,)
        )
        counts.update({row[0]: row[1] for row in rows})
        due = db.execute(
            "SELECT COUNT(*) FROM applications WHERE user_id = ? AND status = 'saved' "
            "AND deadline BETWEEN date('now') AND date('now', '+7 days')", (user,),
        ).fetchone()[0]
        return {"by_status": counts, "due_this_week": due}

    @app.get("/api/export.csv")
    def export(user: User, db: Db):
        out = io.StringIO()
        writer = csv.writer(out)
        columns = ["company", "role", "link", "deadline", "status", "notes"]
        writer.writerow(columns)
        for row in list_applications(user, db):
            writer.writerow([csv_safe(row[c]) for c in columns])
        return Response(
            out.getvalue(), media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=applications.csv"},
        )

    app.mount("/", StaticFiles(directory=STATIC, html=True))
    return app
