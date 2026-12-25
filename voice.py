"""The voice-note pipeline: speech -> text -> translation -> speech."""
import base64
import os

from sarvamai import SarvamAI

ELDER_LANG = "ta-IN"
MY_LANG = "en-IN"
VOICE = "priya"  # any bulbul:v3 voice
MAX_TRANSLATE_CHARS = 1000  # Mayura's limit per request

# who is speaking -> (language they speak, language the listener hears)
DIRECTIONS = {
    "me": (MY_LANG, ELDER_LANG),
    "elder": (ELDER_LANG, MY_LANG),
}

# recording types we accept -> file extension
AUDIO_TYPES = {
    "audio/webm": "webm",
    "audio/mp4": "m4a",
    "audio/ogg": "ogg",
    "audio/wav": "wav",
}


class NoteError(Exception):
    """A problem worth explaining. Each page shows its own wording for the code."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def get_client():
    key = os.environ.get("SARVAM_API_KEY")
    if not key:
        raise NoteError("no_key", "SARVAM_API_KEY is missing. Add it to your .env file.")
    return SarvamAI(api_subscription_key=key)


def process_note(audio, mime, speaker):
    source, target = DIRECTIONS[speaker]
    client = get_client()

    heard = client.speech_to_text.transcribe(
        file=(f"note.{AUDIO_TYPES[mime]}", audio, mime),
        model="saaras:v4",
        mode="transcribe",
        language_code=source,
    ).transcript.strip()
    if not heard:
        raise NoteError("no_words", "I couldn't hear any words. Try again a little closer to the mic.")
    if len(heard) > MAX_TRANSLATE_CHARS:
        raise NoteError("too_long", "That note is too long. Try a shorter one.")

    # Everyday spoken style: formal Tamil sounds like a news bulletin.
    translated = client.text.translate(
        input=heard,
        source_language_code=source,
        target_language_code=target,
        model="mayura:v1",
        mode="modern-colloquial",
    ).translated_text

    speech = client.text_to_speech.convert(
        text=translated,
        language_code=target,
        model="bulbul:v3",
        speaker=VOICE,
        output_audio_codec="mp3",
    )
    return {
        "heard": heard,
        "translated": translated,
        "speech": base64.b64decode(speech.audios[0]),
    }
