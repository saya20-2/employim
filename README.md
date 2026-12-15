# employim - job application bot

Automated pipeline that finds job openings, classifies them, and drafts tailored
German cover letters (.docx) plus a ready-to-submit application folder for each hit.

1. **scrapes** job openings from LinkedIn (guest API), the Bundesagentur fuer Arbeit,
   Arbeitnow, and StepStone (attempted but usually bot-protected - see limitations),
2. **filters & classifies** each posting with an LLM into one of the tracks defined
   during setup (`technical`, `service`, ...),
3. **generates a tailored German cover letter** via any OpenAI-compatible LLM endpoint
   (see https://github.com/mnfst/awesome-free-llm-apis),
4. **builds a .docx** named like `bewerbung_<company>_<position>.docx` in `bewerbungen/`,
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

- **your contact details** (name, address, phone, email) for the letterhead,
- **the positions you are looking for** - free text, validated and fuzzy-matched to a
  built-in vocabulary of common German job titles (typos are tolerated), each matched
  title is assigned a track (`technical` or `service`),
- **your location** (city or 5-digit German ZIP code),
- **your commute** - how many minutes rush hour takes you to work and by car or public
  transit (your preferred travel radius is derived from that),
- **your CVs** - list the PDFs found in `cvs/` and pick which one belongs to which track.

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
#   --boards LIST     comma-separated: linkedin,stepstone,arbeitnow,arbeitsagentur
#   --limit N         cap jobs per board
#   --profiles LIST   only search these tracks (from your setup)
#   --dry-run         print matches, write nothing
#   --include-seen    re-consider jobs seen in earlier runs
```

## Known limitations

- LinkedIn and StepStone aggressively bot-protect their sites; those scrapers are
  best-effort and may stop working. Arbeitnow and the BA feed are the reliable ones.
- Automating the actual submission (login, captcha) is deliberately **not** done -
  it would violate the job boards' terms of service. Use the `application_queue/`
  folders to submit manually with one click.
- Cover letters are only as good as your LLM endpoint; review them before sending.

## Privacy

`user_profile.json`, `.env`, your CVs and everything under `bewerbungen/`,
`cvs/`, `zeugnisse/` and `application_queue/` are excluded via `.gitignore`.
Nothing personal leaves your machine unless you configure an external LLM endpoint -
in that case cover-letter facts are sent to that provider.
