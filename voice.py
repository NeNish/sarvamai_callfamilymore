"""Everything Kural asks Sarvam to do."""
import base64
import json
import os

from sarvamai import SarvamAI

MY_LANG = "en-IN"
# The languages that Saaras, Mayura, Bulbul and voice cloning all support.
LANGUAGES = {
    "bn-IN": "Bengali",
    "gu-IN": "Gujarati",
    "hi-IN": "Hindi",
    "kn-IN": "Kannada",
    "ml-IN": "Malayalam",
    "mr-IN": "Marathi",
    "od-IN": "Odia",
    "pa-IN": "Punjabi",
    "ta-IN": "Tamil",
    "te-IN": "Telugu",
}
VOICE = "priya"  # any bulbul:v3 voice
MAX_TRANSLATE_CHARS = 1000  # Mayura's limit per request
FLAG_AT = 0.7  # how sure Prism must be before we show a flag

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


def process_note(audio, mime, speaker, elder_lang, voice_id=None):
    """Speech -> text -> translation -> speech."""
    source, target = (MY_LANG, elder_lang) if speaker == "me" else (elder_lang, MY_LANG)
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

    speech, cloned = say(client, translated, target, voice_id if speaker == "me" else None)
    return {"heard": heard, "translated": translated, "speech": speech, "cloned": cloned}


def say(client, text, language, voice_id):
    """Returns (mp3, whether it's in the sender's own cloned voice)."""
    if voice_id:
        try:
            result = client.voice_cloning.convert(
                text=text, voice_id=voice_id, language_code=language, output_audio_codec="mp3",
            )
            return base64.b64decode(result.audio_b64), True
        except Exception:
            pass  # a note in another voice is better than no note
    result = client.text_to_speech.convert(
        text=text, language_code=language, model="bulbul:v3", speaker=VOICE, output_audio_codec="mp3",
    )
    return base64.b64decode(result.audios[0]), False


def spot_flags(translated):
    """Asks Sarvam Prism whether a reply needs attention. Returns a list of flags."""
    answers = get_client().decisions.create(
        model="sarvam-prism",
        state={"voice note from an elderly relative": translated},
        questions={
            "check_in": {
                "type": "noul",
                "instructions": "Does the speaker mention that they are in pain, ill, hurt, worried, sad or lonely?",
                "criteria": {
                    "true": "They mention it about themselves, even briefly or while saying they are fine",
                    "false": "They mention none of these, or only about someone else",
                },
            },
            "call": {
                "type": "noul",
                "instructions": "Does the speaker ask the listener to call or visit them?",
            },
        },
    ).answers
    return [name for name in ("check_in", "call") if answers[name].noul >= FLAG_AT]


def suggest_follow_up(heard, language):
    """Asks Sarvam 105B for one thing to ask about next time."""
    result = get_client().chat.completions(
        model="sarvam-105b",
        messages=[
            {
                "role": "system",
                "content": (
                    f"An elder sent this {LANGUAGES[language]} voice note to a younger relative, the "
                    "listener. 'I' is the elder and 'you' is the listener. Visitors and plans are the "
                    "elder's unless the note says otherwise.\n"
                    "Suggest one question the listener could ask the elder next time. Choose the first "
                    "that applies: health or discomfort, worries, plans, other news. Use only what was "
                    "said, do not guess the elder's gender, and give no medical advice.\n"
                    'Reply as JSON: {"nudge": "..."}. The nudge is one short, warm English sentence '
                    "telling the listener what to ask, such as: Ask how the temple visit went. "
                    'If there is nothing worth asking about, reply {"nudge": ""}.'
                ),
            },
            {"role": "user", "content": heard},
        ],
        response_format={"type": "json_object"},
        max_tokens=2048,
    )
    return str(json.loads(result.choices[0].message.content).get("nudge") or "")[:300]


def save_voice(audio, name):
    """Clones the sender's own voice from a short clip. Returns its ID."""
    created = get_client().voice_cloning.create_voice(
        file=("voice.wav", audio, "audio/wav"), name=f"Kural: {name}", language=MY_LANG,
    )
    return created.data.voice_id


def delete_voice(voice_id):
    get_client().voice_cloning.delete_voice(voice_id)
