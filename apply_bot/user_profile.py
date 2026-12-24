"""Persistent user profile: created on first run by the interactive setup.

Everything here is generic on purpose - the bot asks for all personal and
search details when it starts for the first time and stores the answers in
`user_profile.json` in the project root (which is gitignored).
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import List, Optional

ROOT = Path(__file__).resolve().parent.parent
PROFILE_FILE = ROOT / "user_profile.json"

TRACK_TECHNICAL = "technical"
TRACK_SERVICE = "service"


@dataclass
class UserProfile:
    # --- UI / script output language ---------------------------------------
    language: str = "en"
    # "en" | "de" (defaults to English)

    # --- environment -------------------------------------------------------
    environment_type: str = ""
    # "venv" | "system" (empty = not yet configured)

    # --- identity ----------------------------------------------------------
    name: str = ""
    street: str = ""
    postal_code: str = ""
    city: str = ""
    phone: str = ""
    email: str = ""
    links: List[str] = field(default_factory=list)   # e.g. ["linkedin.com/in/...", "github.com/..."]
    background: str = ""                             # free-text CV facts for the letter LLM

    # --- search ------------------------------------------------------------
    country: str = ""                                   # see apply_bot/markets.py
    sector: str = "all"                                 # "all" | "public"
    expertise_level: str = "qualified"                  # "qualified" | "ausbildung" | "duales_studium"
    positions: List[str] = field(default_factory=list)   # desired job titles, free text
    industries: List[str] = field(default_factory=list)  # e.g. ["aviation"] - gates industry portals
    # Selected training industries: numeric IHK group ids ("8" = IT) plus
    # extra-industry keys ("aviation", "media") that the IHK portal has no
    # checkbox for (fetched as free-text keywords instead).
    ausbildung_berufsgruppen: List[str] = field(default_factory=list)
    ausbildung_excluded_berufsgruppen: List[str] = field(default_factory=list)
    ausbildung_positions: List[str] = field(default_factory=list)      # concrete training occupations (Ausbildung mode)
    ausbildung_excluded_positions: List[str] = field(default_factory=list)
    ausbildung_include_duales_studium: bool = False     # Ausbildung level: also accept Duales-Studium postings
    location: str = ""                                  # city name or postal code
    radius_km: int = 30
    commute_minutes: int = 45                          # rush-hour commute tolerance
    preferred_transport: str = "car"                   # "car" | "public"

    # --- CVs / letterhead ----------------------------------------------------
    cv_technical: str = ""                             # path relative to repo root
    cv_service: str = ""
    letter_template: str = ""                          # optional .docx for fonts/layout
    coverletter_prompt: str = ""                       # learned style prompt from past letters (empty = not yet learned)

    # --- travel --------------------------------------------------------------
    # Rush-hour door-to-door averages in km/h (traffic, lights and urban
    # sections included) turned into a search radius. Job boards measure
    # the radius as crow-flies distance, but roads are never straight, so
    # the drivable budget is divided by a 1.3 road-detour factor.
    @property
    def commute_speed_kmh(self) -> float:
        return 40.0 if self.preferred_transport == "car" else 25.0

    @property
    def travel_radius_km(self) -> int:
        drive_km = self.commute_minutes / 60.0 * self.commute_speed_kmh
        return max(5, int(round(drive_km / 1.3)))

    def location_display(self) -> str:
        return f"{self.postal_code} {self.city}".strip()

    # ------------------------------------------------------------------ io --
    @classmethod
    def load(cls) -> "UserProfile":
        if PROFILE_FILE.exists():
            try:
                data = json.loads(PROFILE_FILE.read_text(encoding="utf-8"))
                known = {f.name for f in fields(cls)}
                profile = cls(**{k: v for k, v in data.items() if k in known})
                if profile.language not in ("en", "de"):
                    profile.language = "en"
                return profile
            except (json.JSONDecodeError, TypeError, OSError):
                pass
        return cls()

    def save(self) -> None:
        if self.language not in ("en", "de"):
            self.language = "en"
        PROFILE_FILE.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def is_complete(self) -> bool:
        return bool(
            self.country and self.name and self.street
            and (self.postal_code or self.city)
            and self.email
            and (self.positions
                 or self.expertise_level in ("ausbildung", "duales_studium"))
            and self.location
        )

    # ------------------------------------------------- config compatibility -
    def applicant_block(self) -> dict:
        """Letterhead dict used by docx_builder (ue/oe/ae-safe + display)."""
        from .umlaute import to_ascii, to_display

        return {
            "name": self.name,
            "street": self.street,
            "city": to_ascii(f"{self.postal_code} {self.city}".strip()),
            "city_display": to_display(f"{self.postal_code} {self.city}".strip()),
            "phone": self.phone,
            "email": self.email,
            "links": list(self.links),
            "location_for_date": to_ascii(self.city or self.postal_code),
            "location_for_date_display": to_display(self.city or self.postal_code),
        }