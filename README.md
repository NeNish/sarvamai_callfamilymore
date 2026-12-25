# Kural

Voice notes between family members who don't share a language. You speak English,
your elder hears Tamil, and their Tamil reply comes back to you in English.

*Kural* (குரல்) means "voice" in Tamil. Built for the Sarvam AI Year-End Hackathon,
Call Family More track.

## What it does

- **You** start a conversation and send your elder a private link, for example on WhatsApp.
- **Your elder** opens it with no login and sees two big Tamil buttons: listen and speak.
- Notes are saved, so each side can reply whenever they're free.
- You can also play the original recording, to hear their own voice.

## Run it

Needs Python 3.10 or newer and a Sarvam API key.

    python -m venv .venv
    source .venv/bin/activate      # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    cp .env.example .env           # Windows: copy .env.example .env
                                   # then paste your key into .env
    uvicorn app:app

Open http://127.0.0.1:8000 and allow the microphone. Notes are saved in `kural.db`.

To check your key and all the Sarvam products on their own, set `SARVAM_API_KEY`
in your terminal and run `python test_sarvam.py`.

## Put it online

`render.yaml` sets up a free web service and Postgres database on Render. In the Render
dashboard, choose New > Blueprint, pick this repo, and paste your Sarvam key when asked.
Free services sleep after 15 idle minutes and take about a minute to wake, and free
databases expire after 30 days.

`DAILY_NOTE_LIMIT` caps how many notes the whole app handles in 24 hours, so a public
link can't use up your credits. The default is 60.

## How it works

| Step | Sarvam product |
|---|---|
| Speech to text | Saaras v4 |
| Everyday spoken-style translation | Mayura |
| Text to speech | Bulbul v3 |

`voice.py` is the Sarvam pipeline, `store.py` saves families and notes, `app.py` is the
web server, and `static/` holds the pages.

## Privacy

Each side's link works like a password: anyone who has it can listen and reply. Recordings
are sent to Sarvam for processing, and stored in the app's database.
