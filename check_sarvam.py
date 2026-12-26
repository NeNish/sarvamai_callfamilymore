"""Checks an elder's reply from start to finish, with the real Sarvam models.

For each language, Mayura and Bulbul make a sample voice note. It then goes through the same
code as the app: speech to text, translation, English speech, Prism's flags and the question
to ask next. The key is read from .env. All ten languages should cost roughly 10 rupees.

    python check_sarvam.py                        all ten languages
    python check_sarvam.py ta hi                  only Tamil and Hindi
    python check_sarvam.py ta --letter photo.jpg  also reads a photo of a letter (JPEG)
"""
import argparse
import base64
import time

from dotenv import load_dotenv

import voice

SAMPLE = "I am fine, dear. Only my knee is hurting a little. Please call me on Sunday."


def check_reply(client, language):
    said = voice.translate(client, SAMPLE, voice.MY_LANG, language)
    speech = client.text_to_speech.convert(
        text=said, language_code=language, model="bulbul:v3", speaker=voice.VOICE,
    )
    start = time.time()
    note = voice.process_note(base64.b64decode(speech.audios[0]), "audio/wav", "elder", language)
    seconds = time.time() - start
    flags = voice.spot_flags(note["translated"])
    nudge = voice.suggest_follow_up(note["heard"], language)

    print(f"  Said:    {said}\n  Heard:   {note['heard']}\n  English: {note['translated']}")
    print(f"  Flags:   {', '.join(flags) or 'none'}\n  Ask:     {nudge or 'nothing'}\n  Ready in {seconds:.1f} seconds")

    missing = []
    if "knee" not in note["translated"].lower():
        missing.append("the knee was lost in translation")
    if "check_in" not in flags:
        missing.append("no check-in flag")
    if "call" not in flags:
        missing.append("no call flag")
    if not nudge:
        missing.append("no question")
    return missing


def main():
    parser = argparse.ArgumentParser()
    codes = [code[:2] for code in voice.LANGUAGES]
    parser.add_argument("languages", nargs="*", metavar="language", help=" ".join(codes))
    parser.add_argument("--letter", help="a JPEG photo of a letter, in the first language listed")
    options = parser.parse_args()
    unknown = [code for code in options.languages if code not in codes]
    if unknown:
        parser.error(f"unknown language {unknown[0]}: choose from {' '.join(codes)}")

    load_dotenv()
    client = voice.get_client()
    languages = [f"{code}-IN" for code in options.languages or codes]
    results = {}
    for language in languages:
        name = voice.LANGUAGES[language]
        print(f"\n{name}")
        try:
            results[name] = check_reply(client, language)
        except Exception as error:
            print(f"  Failed: {error}")
            results[name] = ["failed"]

    if options.letter:
        print(f"\nLetter in {voice.LANGUAGES[languages[0]]}")
        try:
            with open(options.letter, "rb") as photo:
                letter = voice.read_letter(photo.read(), languages[0])
            print(f"  Read:    {letter['heard']}\n  English: {letter['translated']}")
            results["Letter"] = []
        except Exception as error:
            print(f"  Failed: {error}")
            results["Letter"] = ["failed"]

    print("\nSummary")
    for name, missing in results.items():
        print(f"  {name}: {'; '.join(missing) or 'works'}")


if __name__ == "__main__":
    try:
        main()
    except voice.NoteError as error:
        raise SystemExit(str(error))
