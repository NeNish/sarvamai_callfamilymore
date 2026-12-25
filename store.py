"""Saved families and voice notes. SQLite on your computer, Postgres online."""
import os
import secrets
import time

from sqlalchemy import (
    Column, ForeignKey, Integer, LargeBinary, MetaData, String, Table, Text,
    create_engine, func, or_, select,
)

meta = MetaData()

families = Table(
    "families", meta,
    Column("id", Integer, primary_key=True),
    Column("my_name", String(40), nullable=False),
    Column("elder_name", String(40), nullable=False),
    # Each side has its own unguessable link, which works like a password.
    Column("my_token", String(40), unique=True, nullable=False),
    Column("elder_token", String(40), unique=True, nullable=False),
)
notes = Table(
    "notes", meta,
    Column("id", Integer, primary_key=True),
    Column("family_id", ForeignKey("families.id"), index=True, nullable=False),
    Column("speaker", String(5), nullable=False),  # "me" or "elder"
    Column("heard", Text, nullable=False),
    Column("translated", Text, nullable=False),
    Column("speech", LargeBinary, nullable=False),
    Column("original", LargeBinary, nullable=False),
    Column("original_type", String(20), nullable=False),
    Column("created_at", Integer, nullable=False),
    Column("played_at", Integer),
)
# One row per attempt, so failed notes count towards the daily limit too.
attempts = Table(
    "attempts", meta,
    Column("id", Integer, primary_key=True),
    Column("created_at", Integer, index=True, nullable=False),
)

engine = None


def connect():
    global engine
    url = os.environ.get("DATABASE_URL") or "sqlite:///kural.db"
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            url = "postgresql+psycopg://" + url[len(prefix):]
    engine = create_engine(url, pool_pre_ping=True)
    meta.create_all(engine)


def create_family(my_name, elder_name):
    token = secrets.token_urlsafe(16)
    with engine.begin() as db:
        db.execute(families.insert().values(
            my_name=my_name, elder_name=elder_name,
            my_token=token, elder_token=secrets.token_urlsafe(16),
        ))
    return token


def find_family(token):
    """Returns (family, which side this link belongs to), or (None, None)."""
    with engine.connect() as db:
        family = db.execute(select(families).where(
            or_(families.c.my_token == token, families.c.elder_token == token)
        )).mappings().first()
    if not family:
        return None, None
    return family, "me" if family["my_token"] == token else "elder"


def count_attempt(limit):
    """Uses up one of today's notes. Returns False when none are left."""
    now = int(time.time())
    with engine.begin() as db:
        used = db.scalar(
            select(func.count()).select_from(attempts).where(attempts.c.created_at > now - 86400)
        )
        if used >= limit:
            return False
        db.execute(attempts.insert().values(created_at=now))
    return True


def add_note(family_id, speaker, result, original, original_type):
    with engine.begin() as db:
        db.execute(notes.insert().values(
            family_id=family_id, speaker=speaker, original=original,
            original_type=original_type, created_at=int(time.time()), **result,
        ))


def list_notes(family_id):
    c = notes.c
    with engine.connect() as db:
        rows = db.execute(
            select(c.id, c.speaker, c.heard, c.translated, c.created_at, c.played_at)
            .where(c.family_id == family_id).order_by(c.id)
        ).mappings()
        return [dict(row) for row in rows]


def get_audio(family_id, note_id, kind):
    c = notes.c
    with engine.connect() as db:
        row = db.execute(
            select(c.original if kind == "original" else c.speech, c.original_type)
            .where(c.id == note_id, c.family_id == family_id)
        ).first()
    if not row:
        return None, None
    return bytes(row[0]), row[1] if kind == "original" else "audio/mpeg"


def mark_played(family_id, note_id, listener):
    c = notes.c
    with engine.begin() as db:
        db.execute(notes.update().where(
            c.id == note_id, c.family_id == family_id,
            c.speaker != listener, c.played_at.is_(None),
        ).values(played_at=int(time.time())))
