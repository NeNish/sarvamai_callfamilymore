"""Saved families and voice notes. SQLite on your computer, Postgres online."""
import os
import secrets
import time

from sqlalchemy import (
    Column, ForeignKey, Integer, LargeBinary, MetaData, String, Table, Text,
    and_, create_engine, func, inspect, or_, select, text,
)
from sqlalchemy.exc import DBAPIError

WORK_SECONDS = 330  # longer than any request is allowed to run

meta = MetaData()

families = Table(
    "families", meta,
    Column("id", Integer, primary_key=True),
    Column("my_name", String(40), nullable=False),
    Column("elder_name", String(40), nullable=False),
    # Each side has its own unguessable link, which works like a password.
    Column("my_token", String(40), unique=True, nullable=False),
    Column("elder_token", String(40), unique=True, nullable=False),
    Column("elder_lang", String(5), nullable=False, server_default="ta-IN"),
    Column("voice_id", String(80)),  # the sender's cloned voice, if they made one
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
    Column("cloned", Integer, nullable=False, server_default="0"),
    Column("flags", String(40)),  # from Prism, comma-separated
    Column("nudge", Text),
    Column("kind", String(10), nullable=False, server_default="voice"),  # or "letter"
    Column("state", String(10), nullable=False, server_default="ready"),  # letters: "reading", then "ready" or "failed"
    # Reading letters, flags and nudges happen after a reply is saved.
    # 0 means waiting, a time means someone started on it then, and empty means done.
    Column("work_at", Integer),
    Column("sample", Integer, nullable=False, server_default="0"),  # 1 when a computer spoke it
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
    url = os.environ.get("DATABASE_URL")
    if not url:
        if os.environ.get("VERCEL"):  # nothing saved to disk survives there
            raise RuntimeError("DATABASE_URL is missing. Connect a Postgres database to this project, then redeploy.")
        url = "sqlite:///kural.db"
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            url = "postgresql+psycopg://" + url[len(prefix):]
    # Hosted databases often share connections, which prepared statements don't get along with.
    options = {"connect_args": {"prepare_threshold": None}} if url.startswith("postgresql") else {}
    engine = create_engine(url, pool_pre_ping=True, **options)
    try:
        meta.create_all(engine)
        add_missing_columns()
    except DBAPIError:  # another copy of the app was setting it up at the same moment
        meta.create_all(engine)
        add_missing_columns()


def add_missing_columns():
    """Brings a database made by an earlier version up to date, keeping its notes."""
    for table in meta.sorted_tables:
        existing = {column["name"] for column in inspect(engine).get_columns(table.name)}
        for column in table.columns:
            if column.name in existing:
                continue
            kind = column.type.compile(engine.dialect)
            default = f" NOT NULL DEFAULT '{column.server_default.arg}'" if column.server_default else ""
            with engine.begin() as db:
                db.execute(text(f"ALTER TABLE {table.name} ADD COLUMN {column.name} {kind}{default}"))


def create_family(my_name, elder_name, elder_lang):
    token = secrets.token_urlsafe(16)
    with engine.begin() as db:
        db.execute(families.insert().values(
            my_name=my_name, elder_name=elder_name, elder_lang=elder_lang,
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


def set_voice(family_id, voice_id):
    with engine.begin() as db:
        db.execute(families.update().where(families.c.id == family_id).values(voice_id=voice_id))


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


def add_note(family_id, speaker, result, original, original_type, sample=0):
    with engine.begin() as db:
        done = db.execute(notes.insert().values(
            family_id=family_id, speaker=speaker, original=original,
            original_type=original_type, created_at=int(time.time()),
            work_at=0 if speaker == "elder" else None, sample=sample,
            **{**result, "cloned": int(result["cloned"])},
        ))
        return done.inserted_primary_key[0]


def add_letter(family_id, photo):
    """Saves the photo straight away. Its words are filled in once they've been read."""
    with engine.begin() as db:
        done = db.execute(notes.insert().values(
            family_id=family_id, speaker="elder", kind="letter", state="reading",
            heard="", translated="", speech=b"", original=photo, original_type="image/jpeg", work_at=0,
            created_at=int(time.time()),
        ))
        return done.inserted_primary_key[0]


def waiting():
    """Work nobody has started, or that was started but cut off. Gives up after an hour."""
    now = int(time.time())
    c = notes.c
    return and_(or_(c.work_at == 0, and_(c.work_at > 0, c.work_at < now - WORK_SECONDS)), c.created_at > now - 3600)


def claim_work(family_id, note_id):
    """Returns the note if its work is still waiting, and makes sure nobody else gets it too."""
    c = notes.c
    with engine.begin() as db:
        claimed = db.execute(
            notes.update().where(c.id == note_id, c.family_id == family_id, waiting())
            .values(work_at=int(time.time()))
        ).rowcount
        if not claimed:
            return None
        return db.execute(select(notes).where(c.id == note_id)).mappings().first()


def update_note(note_id, **values):
    with engine.begin() as db:
        db.execute(notes.update().where(notes.c.id == note_id).values(**values))


def list_notes(family_id):
    c = notes.c
    with engine.connect() as db:
        rows = db.execute(
            select(c.id, c.speaker, c.heard, c.translated, c.created_at, c.played_at,
                   c.cloned, c.flags, c.nudge, c.kind, c.state, c.sample,
                   waiting().label("waiting"))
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
