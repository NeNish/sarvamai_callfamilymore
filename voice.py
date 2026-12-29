"""Everything Kural asks Sarvam to do."""
import base64
import json
import os
import re
import time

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
MAX_SPEECH_CHARS = 2400  # Bulbul's limit is 2,500 per request
MAX_LETTER_CHARS = 6000
LETTER_WAIT_SECONDS = 180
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

    translated = translate(client, heard, source, target)
    speech, cloned = say(client, translated, target, voice_id if speaker == "me" else None)
    return {"heard": heard, "translated": translated, "speech": speech, "cloned": cloned}


SAMPLE_NOTE = "Hi! How is your knee today? I will call you on Sunday."
SAMPLE_REPLY = "I am fine, dear. Only my knee is hurting a little. Please call me on Sunday."
# Written the way it's spoken, with a family word that English flattens.
SAMPLE_REPLY_TAMIL = (
    "நான் நல்லா இருக்கேன் கண்ணா. முட்டி மட்டும் கொஞ்சம் வலிக்குது. "
    "ஞாயிற்றுக்கிழமை உன் சித்தி வர்றா, அப்போ போன் பண்ணு."
)


def sample_recording(speaker, elder_lang):
    """A computer-spoken voice note (WAV), so people can try Kural without a microphone."""
    client = get_client()
    language = MY_LANG if speaker == "me" else elder_lang
    if speaker == "me":
        text = SAMPLE_NOTE
    elif elder_lang == "ta-IN":
        text = SAMPLE_REPLY_TAMIL
    else:
        text = translate(client, SAMPLE_REPLY, MY_LANG, elder_lang)
    speech = client.text_to_speech.convert(text=text, language_code=language, model="bulbul:v3", speaker=VOICE)
    return base64.b64decode(speech.audios[0])


def translate(client, text, source, target):
    # Everyday spoken style: formal Tamil sounds like a news bulletin.
    return client.text.translate(
        input=text,
        source_language_code=source,
        target_language_code=target,
        model="mayura:v1",
        # The modern style mixes in English words, which an elder may not know.
        mode="modern-colloquial" if target == MY_LANG else "classic-colloquial",
    ).translated_text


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


def read_letter(photo, elder_lang):
    """Photo of a letter -> text -> English -> speech. Takes a while, so run it in the background."""
    client = get_client()
    job = client.doc_ai.parse(
        file=[("letter.jpg", photo, "image/jpeg")],
        language=elder_lang,
        content_type="mixed",  # handwritten, printed or both
        auto_orient=True,
    )
    give_up = time.time() + LETTER_WAIT_SECONDS
    while True:
        status = client.doc_ai.get_status(job_id=job.job_id).status
        if status in ("completed", "partially_completed"):
            break
        if status in ("failed", "rejected") or time.time() > give_up:
            raise RuntimeError(f"Document AI job {job.job_id} ended as {status}")
        time.sleep(3)

    paragraphs = []
    for document in client.doc_ai.get_results(job_id=job.job_id).documents:
        for page in document.pages or []:
            for block in sorted(page.blocks or [], key=lambda b: b.reading_order or 0):
                words = re.sub(r"<[^>]+>", " ", block.text or "").strip()
                if words and block.layout_tag not in ("image", "figure"):
                    paragraphs.append(words)
    letter = "\n".join(paragraphs)[:MAX_LETTER_CHARS]
    if not letter:
        raise RuntimeError("No text found in the photo")

    translated = "\n".join(
        translate(client, part, elder_lang, MY_LANG) for part in split_text(letter, MAX_TRANSLATE_CHARS)
    )
    speech = b"".join(say(client, part, MY_LANG, None)[0] for part in split_text(translated, MAX_SPEECH_CHARS))
    return {"heard": letter, "translated": translated, "speech": speech}


def split_text(text, limit):
    """Splits text into parts of at most `limit` characters, between sentences where possible."""
    parts = []
    while len(text) > limit:
        breaks = [match.end() for match in re.finditer(r"[.!?।\n]+\s*", text[:limit])]
        cut = breaks[-1] if breaks else text.rfind(" ", 0, limit) + 1 or limit
        parts.append(text[:cut].strip())
        text = text[cut:]
    return [part for part in [*parts, text.strip()] if part]


def spot_flags(translated):
    """Asks Sarvam Prism whether a reply needs attention. Returns a list of flags."""
    answers = get_client().decisions.create(
        model="sarvam-prism",
        state={"message from an elderly relative": translated},
        questions={
            "check_in": {
                "type": "noul",
                "instructions": "Does the writer mention that they are in pain, ill, hurt, worried, sad or lonely?",
                "criteria": {
                    "true": "They mention it about themselves, even briefly or while saying they are fine",
                    "false": "They mention none of these, or only about someone else",
                },
            },
            "call": {
                "type": "noul",
                "instructions": "Does the writer ask the listener to call or visit them?",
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
                    f"An elder sent this {LANGUAGES[language]} message to a younger relative, the "
                    "listener. 'I' is the elder and 'you' is the listener. Visitors and plans are the "
                    "elder's unless the message says otherwise.\n"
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


CLONE_ADVICE = {
    "volume": "That was too quiet. Hold your phone closer and try again.",
    "snr": "There was too much background noise. Try again somewhere quieter.",
    "clipping": "That was too loud. Hold your phone a little further away and try again.",
    "single_speaker": "Kural heard more than one voice. Try again on your own.",
    "speech_ratio": "There wasn't enough talking. Start reading straight away and don't pause for long.",
}
for check in ("duration", "vocal_duration", "leading_silence", "trailing_silence"):
    CLONE_ADVICE[check] = CLONE_ADVICE["speech_ratio"]


def clone_advice(error):
    """Turns Sarvam's reasons for rejecting a recording into something the person can fix."""
    def read(thing, name):
        return thing.get(name) if isinstance(thing, dict) else getattr(thing, name, None)

    checks = read(read(getattr(error, "body", None), "error"), "failed_checks") or []
    for check in checks:
        if check in CLONE_ADVICE:
            return CLONE_ADVICE[check]
    return "Couldn't copy your voice. Try again somewhere quiet, reading the whole passage aloud."


def delete_voice(voice_id):
    get_client().voice_cloning.delete_voice(voice_id)
