import logging
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Header, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StringConstraints
from typing_extensions import Annotated

import store
import voice

load_dotenv()
log = logging.getLogger("uvicorn.error")

STATIC = Path(__file__).parent / "static"
MAX_BYTES = 5 * 1024 * 1024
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


@app.get("/healthz")
def health():
    return {"ok": True}


@app.get("/")
def home():
    return FileResponse(STATIC / "home.html")


@app.get("/f/{token}")
def family_page(found=Depends(family_side)):
    return FileResponse(STATIC / ("me.html" if found[1] == "me" else "elder.html"))


@app.post("/api/families")
def create_family(new: NewFamily):
    return {"path": "/f/" + store.create_family(new.my_name, new.elder_name)}


@app.get("/api/f/{token}")
def read_family(found=Depends(family_side)):
    family, side = found
    answer = {
        "my_name": family["my_name"],
        "elder_name": family["elder_name"],
        "notes": store.list_notes(family["id"]),
    }
    if side == "me":  # the elder's page never learns the other link
        answer["elder_path"] = "/f/" + family["elder_token"]
    return answer


@app.post("/api/f/{token}/notes")
def create_note(audio: UploadFile = File(...), found=Depends(family_side)):
    family, side = found
    data = audio.file.read(MAX_BYTES + 1)
    # Browsers send "audio/webm;codecs=opus"; keep only the first part.
    mime = (audio.content_type or "").split(";")[0]
    if not data or len(data) > MAX_BYTES or mime not in voice.AUDIO_TYPES:
        raise voice.NoteError("bad_audio", "That recording didn't work. Please try again.")
    if not store.count_attempt(DAILY_NOTE_LIMIT):
        raise voice.NoteError("limit", "Kural has reached today's limit. Please try again tomorrow.")
    try:
        result = voice.process_note(data, mime, side)
    except voice.NoteError:
        raise
    except Exception:
        log.exception("Sarvam request failed")
        return JSONResponse({"code": "failed", "message": "Couldn't send your note. Please try again."}, 502)
    store.add_note(family["id"], side, result, data, mime)
    return {"ok": True}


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
