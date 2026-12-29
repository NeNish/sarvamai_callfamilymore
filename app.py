import logging
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StringConstraints
from typing_extensions import Annotated

import store
import voice

load_dotenv()
log = logging.getLogger("uvicorn.error")

STATIC = Path(__file__).parent / "static"
MAX_BYTES = 4 * 1024 * 1024  # Vercel accepts up to 4.5 MB per request
# Keeps a public link from using up your Sarvam credits.
DAILY_NOTE_LIMIT = int(os.environ.get("DAILY_NOTE_LIMIT", "60"))


@asynccontextmanager
async def lifespan(_):
    store.connect()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def private_links(request, call_next):
    """Family links are secrets: keep them out of search results and other sites' logs."""
    response = await call_next(request)
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Robots-Tag"] = "noindex"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.exception_handler(voice.NoteError)
async def note_error(_, error):
    return JSONResponse({"code": error.code, "message": str(error)}, 422)


def family_side(token: str):
    family, side = store.find_family(token)
    if not family:
        raise HTTPException(404, "This link doesn't work. Check that you copied all of it.")
    return family, side


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class NewFamily(BaseModel):
    my_name: Name
    elder_name: Name
    elder_lang: Literal[tuple(voice.LANGUAGES)] = "ta-IN"


@app.get("/healthz")
def health():
    return {"ok": True}


@app.get("/")
def home():
    return FileResponse(STATIC / "home.html")


@app.get("/f/{token}")
def family_page(token: str):
    side = store.find_family(token)[1]
    if not side:
        return FileResponse(STATIC / "lost.html", 404)
    return FileResponse(STATIC / ("me.html" if side == "me" else "elder.html"))


@app.post("/api/families")
def create_family(new: NewFamily):
    return {"path": "/f/" + store.create_family(new.my_name, new.elder_name, new.elder_lang)}


@app.get("/api/f/{token}")
def read_family(found=Depends(family_side)):
    family, side = found
    answer = {
        "my_name": family["my_name"],
        "elder_name": family["elder_name"],
        "elder_lang": family["elder_lang"],
        "notes": store.list_notes(family["id"]),
    }
    if side == "me":
        answer["language"] = voice.LANGUAGES[family["elder_lang"]]
        answer["elder_path"] = "/f/" + family["elder_token"]
        answer["own_voice"] = bool(family["voice_id"])
    else:  # the elder's page never sees the other link, the flags or the nudges
        for note in answer["notes"]:
            del note["flags"], note["nudge"], note["waiting"]
    return answer


@app.post("/api/f/{token}/notes/{note_id}/finish")
def finish_note(note_id: int, found=Depends(family_side)):
    """Reads letters and looks for flags and nudges. The elder's page asks for this as soon as
    a reply is saved, so they never wait for it. The other page asks again if that didn't happen."""
    family = found[0]
    note = store.claim_work(family["id"], note_id)
    if not note:
        return {"ok": True}  # already done, or being done
    if note["state"] == "reading":
        try:
            note = voice.read_letter(note["original"], family["elder_lang"])
        except Exception:
            log.exception("Couldn't read the letter")
            store.update_note(note_id, state="failed", work_at=None)
            return {"ok": True}
        store.update_note(note_id, state="ready", **note)
    understand(note_id, note, family["elder_lang"])
    store.update_note(note_id, work_at=None)
    return {"ok": True}


def understand(note_id, result, language):
    try:
        store.update_note(note_id, flags=",".join(voice.spot_flags(result["translated"])))
    except Exception:
        log.exception("Couldn't check the note for flags")
    try:
        store.update_note(note_id, nudge=voice.suggest_follow_up(result["heard"], language))
    except Exception:
        log.exception("Couldn't suggest a follow-up")


def use_attempt():
    if not store.count_attempt(DAILY_NOTE_LIMIT):
        raise voice.NoteError("limit", "Kural has reached today's limit. Please try again tomorrow.")


@app.post("/api/f/{token}/notes")
def create_note(audio: UploadFile = File(...), found=Depends(family_side)):
    family, side = found
    data = audio.file.read(MAX_BYTES + 1)
    # Browsers send "audio/webm;codecs=opus"; keep only the first part.
    mime = (audio.content_type or "").split(";")[0]
    if not data or len(data) > MAX_BYTES or mime not in voice.AUDIO_TYPES:
        raise voice.NoteError("bad_audio", "That recording didn't work. Please try again.")
    use_attempt()
    try:
        result = voice.process_note(data, mime, side, family["elder_lang"], family["voice_id"])
    except voice.NoteError:
        raise
    except Exception:
        log.exception("Sarvam request failed")
        return JSONResponse({"code": "failed", "message": "Couldn't send your note. Please try again."}, 502)
    return {"id": store.add_note(family["id"], side, result, data, mime)}


@app.post("/api/f/{token}/letters")
def create_letter(photo: UploadFile = File(...), found=Depends(family_side)):
    family, side = found
    if side != "elder":
        raise HTTPException(403, "Letters are sent from the elder's page.")
    data = photo.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES or not data.startswith(b"\xff\xd8\xff"):  # the page always sends JPEG
        raise voice.NoteError("bad_photo", "That photo didn't work. Please try again.")
    use_attempt()
    return {"id": store.add_letter(family["id"], data)}


def my_side(found=Depends(family_side)):
    if found[1] != "me":
        raise HTTPException(403, "Only the sender can change this.")
    return found[0]


@app.post("/api/f/{token}/samples/{speaker}")
def create_sample(speaker: Literal["me", "elder"], family=Depends(my_side)):
    """Lets anyone see Kural working alone: a computer voice speaks, then everything else is real."""
    for note in store.list_notes(family["id"]):
        if note["sample"] and note["speaker"] == speaker:
            return {"id": note["id"]}  # one of each is enough
    use_attempt()
    try:
        audio = voice.sample_recording(speaker, family["elder_lang"])
        result = voice.process_note(audio, "audio/wav", speaker, family["elder_lang"])
    except voice.NoteError:
        raise
    except Exception:
        log.exception("Sample note failed")
        return JSONResponse({"code": "failed", "message": "Couldn't make the sample. Please try again."}, 502)
    return {"id": store.add_note(family["id"], speaker, result, audio, "audio/wav", sample=1)}


@app.post("/api/f/{token}/voice")
def save_voice(audio: UploadFile = File(...), consent: bool = Form(False), family=Depends(my_side)):
    if not consent:
        raise voice.NoteError("consent", "Please confirm that this is your own voice.")
    data = audio.file.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES:
        raise voice.NoteError("bad_audio", "That recording didn't work. Please try again.")
    use_attempt()
    try:
        voice_id = voice.save_voice(data, family["my_name"])
    except voice.NoteError:
        raise
    except Exception as error:
        log.exception("Voice cloning failed")
        raise voice.NoteError("voice_failed", voice.clone_advice(error))
    forget_voice(family)
    store.set_voice(family["id"], voice_id)
    return {"ok": True}


@app.delete("/api/f/{token}/voice")
def remove_voice(family=Depends(my_side)):
    forget_voice(family)
    return {"ok": True}


def forget_voice(family):
    if not family["voice_id"]:
        return
    try:
        voice.delete_voice(family["voice_id"])
    except Exception:
        log.exception("Couldn't delete voice %s from Sarvam", family["voice_id"])
        raise voice.NoteError("voice_failed", "Couldn't delete your old voice. Please try again.")
    store.set_voice(family["id"], None)


@app.post("/api/f/{token}/notes/{note_id}/played")
def played(note_id: int, found=Depends(family_side)):
    store.mark_played(found[0]["id"], note_id, found[1])
    return {"ok": True}


@app.get("/api/f/{token}/notes/{note_id}/{kind}")
def note_audio(note_id: int, kind: Literal["speech", "original"],
               range: str | None = Header(None), found=Depends(family_side)):
    data, mime = store.get_audio(found[0]["id"], note_id, kind)
    if data is None:
        raise HTTPException(404, "Note not found.")
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "private, max-age=86400"}
    # Safari only plays audio from servers that answer range requests.
    wanted = re.fullmatch(r"bytes=(\d+)-(\d*)", range or "")
    if not wanted:
        return Response(data, media_type=mime, headers=headers)
    start = int(wanted[1])
    end = min(int(wanted[2] or len(data) - 1), len(data) - 1)
    if start > end:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{len(data)}"})
    headers["Content-Range"] = f"bytes {start}-{end}/{len(data)}"
    return Response(data[start:end + 1], 206, media_type=mime, headers=headers)
