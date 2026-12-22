# employim - job application bot

Country-agnostic automated pipeline that finds job openings, classifies them, and
drafts tailored cover letters (.docx) plus a ready-to-submit application folder
for each hit.

1. **scrapes** job openings from LinkedIn (guest API), the Bundesagentur fuer Arbeit,
   Arbeitnow, StepStone (attempted but usually bot-protected - see limitations),
   German apprenticeship postings (meine-ausbildung-in-deutschland.de), and
   industry portals that match your field (e.g. aviation -> career.aero),
2. **filters & classifies** each posting with an LLM into one of the tracks defined
   during setup (`technical`, `service`, ...),
3. **generates a tailored cover letter** in the language of your selected country
   (German or English) via any OpenAI-compatible LLM endpoint
   (see https://github.com/mnfst/awesome-free-llm-apis),
4. **builds a .docx** named `bewerbung_<company>_<position>.docx` (German) or
   `application_<company>_<position>.docx` (English) in `bewerbungen/`,
5. **picks the matching CV** you mapped to each track during setup,
6. **queues the application**: every hit also lands in a folder under
   `application_queue/` containing the cover letter, the matching CV and a
   `README.md` with job link and a "MANUAL - READY TO SUBMIT" checklist.

## Quick start

```powershell
pip install -r requirements.txt
python -m apply_bot.main
```

On first run a short interactive setup walks you through:

- **the country** you are searching for jobs in - everything downstream adapts
  to it (position vocabulary, postal-code validation, default job boards,
  cover-letter language). Typos are matched automatically ("schwiiz", "US",
  "de" ...);
- **the positions you are looking for** - free text, validated and fuzzy-matched
  to a built-in vocabulary of common job titles for your country (typos are
  tolerated), each matched title is assigned a track (`technical` or `service`);
  if your positions belong to a specific industry (e.g. aviation), the matching
  industry portal is activated (see below),
- **your expertise level** - a qualified role (regular job positions), an
  Ausbildung (vocational training) or a Duales Studium (cooperative degree
  programme). For Germany the training levels fetch ALL matching openings
  within your commute radius regardless of profession (source:
  meine-ausbildung-in-deutschland.de); the Ausbildung level can optionally
  include or exclude Duales-Studium postings, and both training levels can
  be narrowed by industry (service, IT, aviation, media, ...) and/or
  concrete training occupations - all fuzzy-matched like the other inputs,
- **your location** (postal code or city name - the format is validated per
  country, e.g. 5-digit German ZIP, US ZIP+4, UK postcode; a valid postal
  code auto-fills the city for it (e.g. 72622 -> Nuertingen), and the city
  is only asked when no postal code is entered),
- **your commute** - how many minutes rush hour takes you to work, by car or
  public transit, and which method you prefer (your search radius is derived
  from that),
- **your contact details** (name, address, phone, email) for the letterhead,
- **your CVs** - list the PDFs found in `cvs/` and pick which one belongs to
  which track.

Everything is stored in `user_profile.json` (git-ignored, stays on your machine).
Re-run the wizard any time with:

```powershell
python -m apply_bot.main --setup
```

### Optional: CVs and letter template

- Put your CV PDFs into `cvs/` (the wizard will offer them to you).
- Optionally put an existing cover letter `.docx` somewhere and tell the wizard its
  path - it will then reuse that document's font/layout instead of the built-in one.

### LLM endpoint (recommended)

Without an API key the bot still runs but falls back to a short template letter.
For tailored letters, pick one preset from `.env.example` / `apply_bot/config.py`:

| preset       | where to get a free key            | notes                        |
|--------------|------------------------------------|------------------------------|
| `openrouter` | openrouter.ai                      | default, many free models     |
| `groq`       | console.groq.com                   | fast, generous free tier      |
| `gemini`     | aistudio.google.com                | free tier                     |
| `cerebras`   | cloud.cerebras.ai                  | free tier                     |
| `ollama`     | local (`ollama serve`)             | no key, runs on your machine  |

Set the key in your shell (or copy `.env.example` and load it yourself):

```powershell
$env:EMPLOYIM_LLM_PRESET = "groq"
$env:EMPLOYIM_API_KEY    = "gsk_..."
```

### Fallback endpoints

You can configure up to three fallback endpoints that take over
automatically when the previous one is exhausted (e.g. a free daily quota
used up) or fails. Tier 1 uses `EMPLOYIM_FALLBACK_*`, tier 2
`EMPLOYIM_FALLBACK2_*`, tier 3 `EMPLOYIM_FALLBACK3_*` (each with its own
`_PRESET`, `_API_KEY`, `_MODEL`), set in `.env`:

```powershell
EMPLOYIM_LLM_PRESET=openrouter
EMPLOYIM_API_KEY=sk-or-v1-...
EMPLOYIM_FALLBACK_PRESET=gemini
EMPLOYIM_FALLBACK_API_KEY=...
EMPLOYIM_FALLBACK_MODEL=gemini-3.6-flash
EMPLOYIM_FALLBACK2_PRESET=groq
EMPLOYIM_FALLBACK2_API_KEY=gsk_...
```

A quota-exhaustion error switches over immediately; transient rate limits
and overloads are retried first, then handed to the next endpoint. Each
cover letter/classification call is capped by an overall time budget
(default 60 seconds, override with `EMPLOYIM_LLM_BUDGET` in seconds), so a
dead or exhausted endpoint chain cannot stall a run for minutes - it falls
back to template letters instead. Ctrl+C stops the run at any point and
saves progress.

### Quota usage bar

After every LLM call, employim prints a small progress bar showing how much
of the provider's quota has been used and when it resets, for example:

```
openrouter: [####################] 50/50 (EXHAUSTED)  resets in 5h 23m
groq:       [##########----------] 40/100  resets in 3h 05m
```

Note: these are per-day **request** quotas, not token limits. Where a
provider does not report limits, nothing is printed.

Where the data comes from:

- **OpenRouter** - fetched once per run from `GET /api/v1/key`
  (free-model daily request counters), plus 429 response headers
  (`X-RateLimit-Limit/Remaining/Reset`).
- **Groq** - rate-limit headers present on every response
  (`x-ratelimit-limit/remaining/reset-requests`).
- **Google AI Studio (Gemini)** - no headers; usage is inferred from 429
  error bodies that state the daily request limit and retry time.
- **Pollinations, Ollama, Cerebras** - no quota reporting available.

## Industry portals

Some industries have dedicated job boards that generic scrapers miss. They are
**only queried when the positions you entered actually belong to that industry** -
the setup decides this from your position titles and stores the result in your
profile. If you did not request anything in that industry, the portal is never
fetched.

Currently supported:

| industry | portal | triggered by titles like |
|----------|--------|--------------------------|
| aviation | career.aero | Pilot, First Officer, Cabin Crew, Avionics ... |
| IT & software | RemoteOK (remote jobs worldwide) | IT-Techniker, Helpdesk, Software Developer, DevOps ... |
| medical | Jobicy healthcare filter | Pflegefachkraft, Nurse, Physician, MFA ... |
| accounting & finance | Jobicy finance filter | Buchhalter, Accountant, Bookkeeper, Tax ... |
| sales | Jobicy sales filter | Vertriebsmitarbeiter, Sales Manager, Account Executive ... |
| engineering | Jobicy engineering filter | Ingenieur, Mechanical/Electrical/Civil Engineer ... |
| education | Jobicy education filter | Lehrer, Teacher, Tutor, Professor ... |
| media & creative | Jobicy media filter | Mediengestalter, Redakteur, Journalist, Video Editor ... |
| government / public sector | ReliefWeb (UN, NGOs, public programmes) | Verwaltungsmitarbeiter, Public Administrator, Policy Analyst ... |

Notes:

- RemoteOK and Jobicy are remote-first boards (Jobicy skews US/UK/EU-remote),
  so - like career.aero - they are not hard-filtered by your city.
- National government portals (USAJOBS, UK civil service) reject scripted
  access, so ReliefWeb stands in for the public-sector/government field.
- Jobicy postings are matched against your position keywords first, then
  filled up with other openings from the same industry.

### Adding an industry portal

1. Add an `Industry(...)` entry to `INDUSTRIES` in `apply_bot/markets.py`
   (key, label, trigger keywords, board name, optional country restriction).
2. Add a scraper module `apply_bot/scraper/<board>.py` exposing
   `fetch_jobs(session, location, keywords, max_jobs) -> list[JobPosting]`
   (copy `scraper/arbeitnow.py` as a starting point).
3. Register it in `BOARDS_INDUSTRIES` in `apply_bot/main.py`
   (`"<board>": <board>.fetch_jobs`).
4. If relevant, tag matching entries in the position vocabulary in
   `apply_bot/wizard.py` with your industry key so the setup activates it.

## Adding a country

Add a `Country(...)` entry to `COUNTRIES` in `apply_bot/markets.py`:

- `key`, `label`, `aliases` (alternative spellings accepted as input),
- `language` - `"de"` or `"en"`; drives the position vocabulary, the classifier
  and cover-letter language,
- `postal_pattern` / `postal_hint` - regex used to validate the location input,
- `boards` - default generic job boards for this country (used when `--boards`
  is not given).

Then add the position vocabulary entries for the new language/region in
`apply_bot/wizard.py` if `"de"`/`"en"` is not enough.

## Usage

```powershell
# see what would match (no files written)
python -m apply_bot.main --dry-run

# full run: scrape, classify, write letters + queue folders
python -m apply_bot.main

# options
python -m apply_bot.main --location Berlin --radius 50 --limit 5
python -m apply_bot.main --boards arbeitnow --profiles technical
python -m apply_bot.main --setup        # re-run the interactive wizard

# key options
#   --location CITY   override the configured location for this run
#   --radius KM       override the derived travel radius for this run
#   --boards LIST     comma-separated generic boards; default: the boards
#                     configured for your country (apply_bot/markets.py).
#                     Industry portals are added automatically when needed.
#   --limit N         cap jobs per board
#   --profiles LIST   only search these tracks (from your setup)
#   --dry-run         print matches, write nothing
#   --include-seen    re-consider jobs seen in earlier runs
#   --mode assist     also open Chrome and pre-fill forms up to the first
#                     human check, then hand over to you
```

## Known limitations

- LinkedIn and StepStone aggressively bot-protect their sites; those scrapers are
  best-effort and may stop working. Arbeitnow, the BA feed and career.aero are
  the reliable ones.
- Position vocabularies ship for German- and English-speaking markets; other
  languages need new vocabulary entries (see "Adding a country").
- Automating the actual submission (login, captcha) is deliberately **not** done -
  it would violate the job boards' terms of service. Use the `application_queue/`
  folders to submit manually with one click.
- Cover letters are only as good as your LLM endpoint; review them before sending.

## Privacy

`user_profile.json`, `.env`, your CVs and everything under `bewerbungen/`,
`cvs/`, `zeugnisse/` and `application_queue/` are excluded via `.gitignore`.
Nothing personal leaves your machine unless you configure an external LLM endpoint -
in that case cover-letter facts are sent to that provider.
