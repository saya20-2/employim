"""Shared job-posting model, HTTP helpers and filtering logic."""
from __future__ import annotations

import hashlib
import html
import json
import re
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

import requests

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

TRACK_TECHNICAL = "technical"        # -> technical CV
TRACK_SERVICE = "service"            # -> service CV


@dataclass
class JobPosting:
    source: str
    title: str
    company: str
    location: str
    url: str
    description: str = ""
    salary: str = ""
    posted: str = ""
    track: str = ""                  # filled by classifier
    job_id: str = field(default="")

    def __post_init__(self) -> None:
        self.title = clean(self.title)
        self.company = clean(self.company)
        self.location = clean(self.location)
        self.description = clean(self.description)
        if not self.job_id:
            self.job_id = hashlib.sha1(
                f"{self.source}|{self.url}|{self.title}".encode("utf-8")
            ).hexdigest()[:16]

    def to_dict(self) -> dict:
        return asdict(self)


def clean(text: str) -> str:
    if not text:
        return ""
    text = html.unescape(str(text))
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update(
        {
            "User-Agent": USER_AGENT,
            "Accept-Language": "de-DE,de;q=0.9,en;q=0.8",
        }
    )
    return s


def http_get(session: requests.Session, url: str, *, retries: int = 2,
             timeout: int = 20, **kwargs) -> Optional[requests.Response]:
    for attempt in range(retries + 1):
        try:
            resp = session.get(url, timeout=timeout, **kwargs)
            if resp.status_code == 200:
                return resp
            if resp.status_code in (401, 403, 429):
                # blocked / rate limited -> do not hammer
                return None
        except requests.RequestException:
            pass
        time.sleep(1.5 * (attempt + 1))
    return None


# ---------------------------------------------------------------------------
# Persistence of already-seen job ids (so re-runs only surface new openings)
# ---------------------------------------------------------------------------
class SeenStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.ids: set[str] = set()
        if path.exists():
            try:
                self.ids = set(json.loads(path.read_text(encoding="utf-8")))
            except (json.JSONDecodeError, OSError):
                self.ids = set()

    def is_seen(self, job_id: str) -> bool:
        return job_id in self.ids

    def add(self, job_id: str) -> None:
        self.ids.add(job_id)

    def save(self) -> None:
        self.path.write_text(
            json.dumps(sorted(self.ids), ensure_ascii=False), encoding="utf-8"
        )


# ---------------------------------------------------------------------------
# Pre-filter: quick keyword sanity check before spending LLM calls
# ---------------------------------------------------------------------------
EDUCATION_REQUIRED_PATTERNS = [
    r"fachinformatiker.{0,40}(ausbildung|anwendungsentwicklung)",
    r"studium (erfolgreich )?abgeschlossen",
    r"abgeschlossenes studium",
    r"master",
    r"bachelor",
    r"học",  # noise guard
]

SERVICE_NO_DEGREE_HINTS = [
    "ohne ausbildung",
    "kein schulabschluss",
    "quereinsteiger",
    "bartender",
    "barkeeper",
    "kellner",
    "servicekraft",
    "verkäufer",
    "verkaufshelfer",
    "regalpflege",
    "mitarbeiter (im )?verkauf",
    "theke",
    "gastronomie",
    "hotel",
    "restaurant",
    "einzelhandel",
    "cashier",
    "floor staff",
]

# Anchored on the reference posting (IT-Techniker Onsite @ ganss personal
# GmbH): hands-on technician/support roles only. Broad terms like
# "fachinformatiker", "hardware" or "netzwerk" are deliberately not hints -
# ambiguous roles are handed to the LLM classifier instead.
TECHNICAL_HINTS = [
    "it-techniker", "it technician", "it systemtechniker", "systemtechniker",
    "servicetechniker", "onsite techniker", "1st level", "2nd level",
    "helpdesk", "client support", "desktop support", "it support",
    "it-support", "benutzersupport", "ticketsystem", "field service",
    "break&fix", "break & fix", "break/fix", "endgeräte",
    "IT-Systemelektroniker",
]


def prefilter(job: JobPosting) -> Optional[str]:
    """Return 'service' or 'technical' when the title/description clearly matches
    one of the two tracks, else None (-> hand over to the LLM classifier)."""
    text = f"{job.title} {job.description}".lower()

    tech_score = sum(1 for p in TECHNICAL_HINTS if p.lower() in text)
    svc_score = sum(1 for p in SERVICE_NO_DEGREE_HINTS if p.lower() in text)

    # exclude jobs that clearly demand a completed degree unless it's an Ausbildung
    if re.search(r"(abgeschlossenesstudium|master|bachelor)", text.replace(" ", "")) \
            and "ausbildung" not in text:
        return None

    if tech_score >= 1 and tech_score > svc_score:
        return TRACK_TECHNICAL
    if svc_score >= 1 and svc_score >= tech_score:
        return TRACK_SERVICE
    return None
