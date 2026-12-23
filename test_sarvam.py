"""Checks your Sarvam key by running one full voice-note round trip.

    pip install -U sarvamai
    export SARVAM_API_KEY="your-key"        (Windows PowerShell: $env:SARVAM_API_KEY="your-key")
    python test_sarvam.py                   uses a made-up reply from Paati
    python test_sarvam.py reply.ogg         uses your own voice note (under 30 seconds)
"""
import base64
import json
import os
import sys

from sarvamai import SarvamAI

ELDER_LANG = "ta-IN"   # language your grandparent speaks
MY_LANG = "en-IN"      # language you want to read and hear
VOICE = "priya"        # a bulbul:v3 voice

SAMPLE_REPLY = (
    "நான் நல்லா இருக்கேன் கண்ணா. முட்டி மட்டும் கொஞ்சம் வலிக்குது. "
    "ஞாயிற்றுக்கிழமை உன் சித்தி வர்றா, அப்போ போன் பண்ணு."
)


def speak(client, text, lang, path):
    result = client.text_to_speech.convert(
        text=text, language_code=lang, model="bulbul:v3", speaker=VOICE
    )
    with open(path, "wb") as f:
        f.write(base64.b64decode(result.audios[0]))
    return path


def listen(client, path):
    with open(path, "rb") as f:
        result = client.speech_to_text.transcribe(
            file=f, model="saaras:v4", mode="transcribe", language_code=ELDER_LANG
        )
    return result.transcript


def translate(client, text, source, target):
    result = client.text.translate(
        input=text,
        source_language_code=source,
        target_language_code=target,
        model="mayura:v1",
        mode="modern-colloquial",
    )
    return result.translated_text


def suggest_follow_up(client, message):
    result = client.chat.completions(
        model="sarvam-105b",
        messages=[
            {
                "role": "system",
                "content": (
                    "You read a voice note from someone's grandparent. Pick one thing "
                    "worth asking about next time, using only what was said. Never give "
                    'medical advice. Reply as JSON: {"topic": "...", "nudge": "..."}. '
                    "The nudge is one short, warm sentence addressed to the grandchild."
                ),
            },
            {"role": "user", "content": message},
        ],
        response_format={"type": "json_object"},
        max_tokens=2048,
    )
    return json.loads(result.choices[0].message.content)


def main():
    key = os.environ.get("SARVAM_API_KEY")
    if not key:
        sys.exit("Set SARVAM_API_KEY first. See the top of this file.")
    client = SarvamAI(api_subscription_key=key)

    step = "Bulbul (making a sample voice note)"
    try:
        if len(sys.argv) > 1:
            note = sys.argv[1]
        else:
            note = speak(client, SAMPLE_REPLY, ELDER_LANG, "paati_reply.wav")

        step = "Saaras (speech to text)"
        heard = listen(client, note)
        print("Heard:     ", heard)

        step = "Mayura (translation)"
        translated = translate(client, heard, ELDER_LANG, MY_LANG)
        print("Translated:", translated)

        step = "Sarvam 105B (follow-up nudge)"
        print("Nudge:     ", suggest_follow_up(client, translated)["nudge"])

        step = "Bulbul (speaking the translation)"
        print("Saved:     ", speak(client, translated, MY_LANG, "for_you.wav"))
    except Exception as error:
        sys.exit(f"\nFailed at {step}:\n{error}")

    print("\nAll four products work.")


if __name__ == "__main__":
    main()
