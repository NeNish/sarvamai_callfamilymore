# Kural

Voice notes between family members who don't share a language. You speak English,
your elders hear Tamil, and their Tamil reply comes back to you in English.

*Kural* (குரல்) means "voice" in Tamil. Built for the Sarvam AI Year-End Hackathon.

## Run it

Needs Python 3.10 or newer and a Sarvam API key.

    python -m venv .venv
    source .venv/bin/activate      # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    cp .env.example .env           # Windows: copy .env.example .env
                                   # then paste your key into .env
    uvicorn app:app --reload

Open http://localhost:8000 and allow the microphone.

To check your key and all the Sarvam products on their own, set `SARVAM_API_KEY`
in your terminal and run `python test_sarvam.py`.

## How it works

| Step | Sarvam product |
|---|---|
| Speech to text | Saaras v4 |
| Everyday spoken-style translation | Mayura |
| Text to speech | Bulbul v3 |
