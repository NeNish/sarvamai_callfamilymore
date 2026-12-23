import logging
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

import voice

load_dotenv()
app = FastAPI()
log = logging.getLogger("uvicorn.error")

PAGE = Path(__file__).parent / "static" / "index.html"
MAX_BYTES = 5 * 1024 * 1024


@app.get("/")
def home():
    return FileResponse(PAGE)


@app.post("/api/notes")
def create_note(audio: UploadFile = File(...), speaker: str = Form(...)):
    if speaker not in voice.DIRECTIONS:
        raise HTTPException(400, "Unknown speaker.")
    data = audio.file.read(MAX_BYTES + 1)
    if not data:
        raise HTTPException(400, "The recording was empty. Try again.")
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "That recording is too large.")

    # Browsers send "audio/webm;codecs=opus"; keep only the first part.
    mime = (audio.content_type or "audio/webm").split(";")[0]
    try:
        return voice.process_note(data, mime, speaker)
    except voice.NoteError as error:
        raise HTTPException(422, str(error))
    except Exception:
        log.exception("Sarvam request failed")
        raise HTTPException(502, "Something went wrong while translating. Please try again.")
