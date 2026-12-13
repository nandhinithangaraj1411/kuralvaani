# KuralVaani · कुरलवाणी · குரல்வாணி

A voice-first helper for elderly and low-literacy users in India. The user just **talks**, in Hindi, Tamil or
English, to check their pension status or find out which welfare schemes they can claim. No forms, no menus.

## Run it

```bash
docker compose up
```

Then open **http://localhost:8000** in **Google Chrome**. No `.env` file and no keys are needed.

The app opens on a language picker: **हिंदी · தமிழ் · English**. Tap one, or tap the mic and say
"Hindi", "Tamil" or "English". That tap is also the gesture Chrome requires before a page can use audio.
The app then stays in that language for the whole session.

After a short intro comes the **home hub**: say what you need, or tap one of four cards (pension status, what help
can I get, file a complaint, check a complaint). The house button at the top left of every feature returns here.

### Without Docker

```bash
pip install -r requirements.txt
uvicorn app.main:app --port 8000
```

## Environment variables (all optional)

| Variable       | Default     | Purpose |
|----------------|-------------|---------|
| `APP_PORT`     | `8000`      | Host port that Docker Compose publishes (the container always listens on 8000). |
| `LLM_API_KEY`  | *(empty)*   | If set, an LLM classifies the intent when the rule-based parser can't. Empty → rule-based only; the footer shows `LLM: key not set`. |
| `LLM_PROVIDER` | `anthropic` | `anthropic` or `openai`. |

Copy `.env.example` to `.env` to change any of these. The placeholder key in the example is treated as "not set".

## How to test in Chrome

1. Open http://localhost:8000, then press **F12 → Console**. KuralVaani logs every installed speech voice and
   which one it picked for `hi-IN`, `ta-IN` and `en-IN`, or `NO VOICE INSTALLED` for a language with none.
2. **Pick a language.** Click a card, or tap the mic, allow microphone access, and say "Tamil" / "Hindi" / "English".
   After the intro (or **Skip**), the hub asks what you need in that language only, and the app starts listening.
3. **Pension:** "my pension didn't come" / "मेरी पेंशन नहीं आई" / "என் பென்ஷன் வரல" → **9876** → yes →
   hear "stopped, life certificate pending" → yes → a confirmation number appears.
4. **Eligibility:** "what can I claim" / "मुझे क्या मदद मिल सकती है" / "எனக்கு என்ன உதவி கிடைக்கும்" →
   three questions: **age** (confirmed by repeating it back), **are you a widow?**, **do you own farmland?** →
   the app reads only the schemes you qualify for (name + how to claim), then offers to register the first.
5. **Error paths:**
   - Stay silent for ~5 s, twice: the app apologises, then switches to yes/no questions.
   - Say "no" to "I heard 9 8 7 5": it asks again and lets you say one digit at a time ("done" / "बस" / "போதும்").
   - Say something unrelated: it offers the two choices, pension or schemes.
6. **Change language** (top-right button) returns to the picker and starts a fresh conversation.
7. Check the filed requests at http://localhost:8000/api/grievances.

Shortcuts: `/?lang=ta` skips the picker and intro and opens the hub. `/?type=1` adds a text box, for testing without a microphone.
Keyboard: **Tab** to a language card + Enter; **Space** = mic; **R** = say again.

### Tamil voice

Chrome on Windows usually has no Tamil voice, so the console shows `ta-IN → NO VOICE INSTALLED`.
The app then keeps the large Tamil captions on screen long enough to read and shows a notice. It never reads
Tamil text with a Hindi or English voice. To get spoken Tamil, do one of these:
- **Windows:** Settings → Time & language → Language & region → add **Tamil (India)** and tick
  *Text-to-speech*, then restart Chrome (adds "Microsoft Valluvar").
- Or open the app in **Microsoft Edge**, which has online ta-IN voices.

## Welfare schemes and rules (`app/mock_data.json`)

| Scheme | Eligible when |
|---|---|
| Old-Age Pension | age ≥ 60 |
| Widow Pension | widow **and** age ≥ 18 |
| Ration Support (Antyodaya card) | age ≥ 60 **or** widow (low-income priority groups; income isn't asked) |
| PM-KISAN Farmer Support | owns farmland **and** age ≥ 18 |

Each scheme's `eligibility` has `all` conditions (every one must hold) and/or `any` conditions (at least
one must hold), e.g. `{"field": "age", "op": ">=", "value": 60}`. You can add schemes without touching code.

| Age | Widow | Farmland | Schemes read out |
|---|---|---|---|
| 35 | no | no | *none*: a kind "sorry, ask at your Common Service Centre" |
| 35 | no | yes | PM-KISAN |
| 35 | yes | no | Widow Pension, Ration Support |
| 35 | yes | yes | Widow Pension, Ration Support, PM-KISAN |
| 65 | no | no | Old-Age Pension, Ration Support |
| 65 | no | yes | Old-Age Pension, Ration Support, PM-KISAN |
| 65 | yes | no | Old-Age Pension, Widow Pension, Ration Support |
| 65 | yes | yes | all four |

## Design

- **Stateless backend.** `POST /api/converse` takes `{event, text, alternatives, confidence, state}` and returns
  `{state, segments:[{lang,text}], listen, listen_lang, ticket}`. The browser keeps `state` and sends it back each turn.
  The only server memory is the in-memory grievance list, which resets on restart.
- **Home hub.** `{event:"hub", lang, state}` speaks the hub prompt; `{event:"start_intent", intent, lang, state}` opens a
  feature directly without classification (`pension`, `eligibility`, `file_complaint`, `track_status`). Both start a
  clean task but keep the person's details, session and transcript for the report.
- **State machine** (`app/state_machine.py`): `ask_intent → pension_id → confirm_id → offer_fix → anything_else`,
  `ask_age → confirm_age → ask_widow → ask_land → offer_apply → anything_else`, plus `simple_*` yes/no fallbacks and `ask_lang`.
  A "no" always goes back a step. Critical numbers are always read back and confirmed.
- **Language.** Chosen once on the picker (`POST /api/converse {event:"start", lang}`) and locked for the session.
  Recognition uses `hi-IN` / `ta-IN` / `en-IN`, and every reply comes back in that one language.
- **Voices.** Each utterance is a single language spoken with a voice for that language: first the exact
  locale, then the same language from another region (for example `ta-LK`), never another language. With no
  matching voice, the captions are the output.
- **Intent** (`app/intent.py`): keyword and phrase rules for colloquial Hindi, Tamil, English and romanised text; yes/no where
  "no" wins (*"सही नहीं"*, *"சரியில்லை"*); digits in any script or spoken as words; ages as Hindi number words
  (1–100) or Tamil compounds (*அறுபத்தைந்து* = 65).

## Files

```
app/        main.py (FastAPI) · state_machine.py · intent.py · mock_data.json
static/     index.html · app.js · styles.css
Dockerfile · docker-compose.yml · .env.example · requirements.txt
```
