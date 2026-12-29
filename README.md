# Kural

Voice notes between family members who don't share a language. You speak English,
your elder hears their own language, and their reply comes back to you in English.

*Kural* (குரல்) means "voice" in Tamil. Built for the Sarvam AI Year-End Hackathon,
Call Family More track.

**Try it: https://kural-family.vercel.app**

![Kural's start page](docs/start.jpg)

## Try both sides yourself

**The quick way:** on the start page, choose **Play a sample conversation**. You don't need a
microphone. A computer voice speaks both sides, and Sarvam's models do everything else live:
speech to text, translation, speech, flags and the suggested question. Samples are labelled.

**With your own voice:**

1. Pick a language, enter two names and choose **Create their link**.
2. Record a short note in English.
3. Choose **See what they'll see** to open the elder's page in a new tab. Listen, then reply.
4. Go back to the first tab. The reply appears within a few seconds.

![A reply, with its flag, suggested question and family word explained](docs/reply.jpg)

*The reply in this picture is a sample message.*

## What it does

- **You** start a conversation and send your elder a private link, for example on WhatsApp.
- **Your elder** opens it with no login and sees two big buttons in their language: listen and speak.
- Notes are saved, so each side can reply whenever they're free.
- Tamil family words that English flattens, like சித்தி (Chithi), are explained beside the reply.
- You can also play the original recording, to hear their own voice.
- Your notes can use a consented copy of **your own voice**, speaking their language.
- Your elder can photograph a **handwritten or printed letter**, and you read and hear it in English.
- When a reply mentions pain, worry or loneliness, even in passing, it's flagged
  **"Might need a check-in"**, with one idea for what to ask next time.

Languages: Bengali, Gujarati, Hindi, Kannada, Malayalam, Marathi, Odia, Punjabi, Tamil
and Telugu.

## Run it

Needs Python 3.10 or newer and a Sarvam API key.

    python -m venv .venv
    source .venv/bin/activate      # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    cp .env.example .env           # Windows: copy .env.example .env
                                   # then paste your key into .env
    uvicorn app:app

Open http://127.0.0.1:8000 and allow the microphone. Notes are saved in `kural.db`.

To test the whole reply path with the real models, in all ten languages and without a
microphone, run `python check_sarvam.py`. Use `python check_sarvam.py ta` for Tamil only.

## Put it online

**Vercel:** import this repo at vercel.com/new and add `SARVAM_API_KEY` as an environment
variable. Then add a Neon Postgres database from the Storage tab, connect it to the project,
and redeploy. `vercel.json` has the rest of the settings.

**Render:** `render.yaml` sets up a free web service and Postgres database on Render. In the Render
dashboard, choose New > Blueprint, pick this repo, and paste your Sarvam key when asked.
Free services sleep after 15 idle minutes and take about a minute to wake, and free
databases expire after 30 days.

`DAILY_NOTE_LIMIT` caps how many notes the whole app handles in 24 hours, so a public
link can't use up your credits. The default is 60.

## How it works

| What it does | Sarvam product |
|---|---|
| Turns each note into text | Saaras v4 |
| Translates it in an everyday spoken style | Mayura |
| Speaks the translation | Bulbul v3 |
| Speaks your notes in your own voice | Instant voice cloning (Content Studio) |
| Reads photos of letters | Document AI |
| Spots replies that need attention | Sarvam Prism |
| Suggests what to ask next time | Sarvam 105B |

`voice.py` holds every Sarvam call, `store.py` saves families and notes, `app.py` is the
web server, and `static/` holds the pages.

The pages use the Geist and Anek typefaces, under the SIL Open Font License.

## Privacy

Each side's link works like a password: anyone who has it can listen and reply. Recordings
and letter photos are sent to Sarvam for processing, and stored in the app's database. Voice copies need
consent, are labelled as computer-made on the elder's page, and can be deleted from Sarvam
at any time. Flags and suggestions come from AI and can be wrong; they aren't medical advice.
