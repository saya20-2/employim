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
    positions: List[str] = field(default_factory=list)   # desired job titles, free text
    industries: List[str] = field(default_factory=list)  # e.g. ["aviation"] - gates industry portals
    location: str = ""                                  # city name or postal code
    radius_km: int = 30
    commute_minutes: int = 45                          # rush-hour commute tolerance
    preferred_transport: str = "car"                   # "car" | "public"

    # --- CVs / letterhead ----------------------------------------------------
    cv_technical: str = ""                             # path relative to repo root
    cv_service: str = ""
    letter_template: str = ""                          # optional .docx for fonts/layout

    # --- travel --------------------------------------------------------------
    # Approx. typical rush-hour speeds in km/h, used to turn the commute
    # time into a rough search radius (public transit is assumed slower).
    @property
    def commute_speed_kmh(self) -> float:
        return 80.0 if self.preferred_transport == "car" else 45.0

    @property
    def travel_radius_km(self) -> int:
        return max(5, int(round(self.commute_minutes / 60.0 * self.commute_speed_kmh)))

    def location_display(self) -> str:
        return f"{self.postal_code} {self.city}".strip()

    # ------------------------------------------------------------------ io --
    @classmethod
    def load(cls) -> "UserProfile":
        if PROFILE_FILE.exists():
            try:
                data = json.loads(PROFILE_FILE.read_text(encoding="utf-8"))
                known = {f.name for f in fields(cls)}
                return cls(**{k: v for k, v in data.items() if k in known})
            except (json.JSONDecodeError, TypeError, OSError):
                pass
        return cls()

    def save(self) -> None:
        PROFILE_FILE.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def is_complete(self) -> bool:
        return bool(
            self.country and self.name and self.street and self.city
            and self.email and self.positions and self.location
        )

    # ------------------------------------------------- config compatibility -
    def applicant_block(self) -> dict:
        """Letterhead dict used by docx_builder (ue/oe/ae-safe + display)."""
        from .umlaute import to_ascii, to_display

        return {
            "name": self.name,
            "street": self.street,
            "city": to_ascii(f"{self.postal_code} {self.city}"),
            "city_display": to_display(f"{self.postal_code} {self.city}"),
            "phone": self.phone,
            "email": self.email,
            "links": list(self.links),
            "location_for_date": to_ascii(self.city),
            "location_for_date_display": to_display(self.city),
        }
