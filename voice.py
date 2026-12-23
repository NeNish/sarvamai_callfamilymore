"""The voice-note pipeline: speech -> text -> translation -> speech."""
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


class NoteError(Exception):
    """A problem the person can fix, with a message safe to show them."""


def get_client():
    key = os.environ.get("SARVAM_API_KEY")
    if not key:
        raise NoteError("SARVAM_API_KEY is missing. Add it to your .env file.")
    return SarvamAI(api_subscription_key=key)


def process_note(audio, mime, speaker):
    source, target = DIRECTIONS[speaker]
    client = get_client()

    extension = {"audio/mp4": "m4a", "audio/ogg": "ogg", "audio/wav": "wav"}.get(mime, "webm")
    heard = client.speech_to_text.transcribe(
        file=(f"note.{extension}", audio, mime),
        model="saaras:v4",
        mode="transcribe",
        language_code=source,
    ).transcript.strip()
    if not heard:
        raise NoteError("I couldn't hear any words. Try again a little closer to the mic.")
    if len(heard) > MAX_TRANSLATE_CHARS:
        raise NoteError("That note is too long. Try a shorter one.")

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
        "heard_lang": source,
        "translated": translated,
        "translated_lang": target,
        "audio": "data:audio/mpeg;base64," + speech.audios[0],
    }
