"""Bezpieczenstwo wejsc/wyjsc: walidacja argumentow narzedzi, sanityzacja tekstu niezaufanego,
wykrywanie prompt injection, maskowanie danych osobowych, ochrona przed CSV injection,
ograniczanie liczby wywolan (tool abuse)."""
from __future__ import annotations

import math
import re
import time
import unicodedata
from collections import deque
from datetime import date, timedelta


class ToolInputError(ValueError):
    """Blad narzedzia. Komunikat ma postac 'KOD: opis' (czytelny dla modelu i uzytkownika)."""

    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"{code}: {message}")


# --- Normalizacja tekstu ---------------------------------------------------------------

_PL = str.maketrans({"ł": "l", "Ł": "L"})


def normalize_key(text: str) -> str:
    """Male litery bez znakow diakrytycznych (do porownan miast itp.)."""
    t = unicodedata.normalize("NFKD", text.translate(_PL))
    return "".join(c for c in t if not unicodedata.combining(c)).casefold().strip()


_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f​-‏‪-‮⁠-⁤﻿]")


def sanitize_text(text: str, limit: int = 500) -> str:
    """NFKC, usuniecie znakow sterujacych/niewidocznych (np. zero-width), zwiniecie spacji, limit dlugosci."""
    text = unicodedata.normalize("NFKC", str(text))
    text = _CONTROL_RE.sub("", text)
    text = re.sub(r"[ \t]+", " ", text).strip()
    return text[:limit]


# --- Walidacja argumentow narzedzi ------------------------------------------------------

VENUE_ID_RE = re.compile(r"^V-[A-Z]{3}-\d{2}$")
CITY_RE = re.compile(r"^[^\W\d_][\w .\-]{1,59}$", re.UNICODE)
CONTACT_TOKEN_RE = re.compile(r"^[Cc][Uu](\d{1,9})$")      # firma (Customer): CU42
PERSON_TOKEN_RE = re.compile(r"^[Cc][Oo](\d{1,9})$")       # osoba kontaktowa (Contact): CO7, tylko wewnatrz serwera


def validate_venue_id(value: object) -> str:
    if not isinstance(value, str) or not VENUE_ID_RE.fullmatch(value):
        raise ToolInputError("INVALID_VENUE_ID", "oczekiwano formatu V-XXX-NN (np. V-WAW-01)")
    return value


ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def validate_event_date(value: object, today: date, max_days: int = 1100) -> str:
    """Data wydarzenia RRRR-MM-DD: poprawna, nie z przeszlosci, nie dalej niz ~3 lata."""
    if not isinstance(value, str) or not ISO_DATE_RE.fullmatch(value):
        raise ToolInputError("INVALID_EVENT_DATE", "oczekiwano daty w formacie RRRR-MM-DD")
    try:
        d = date.fromisoformat(value)
    except ValueError:
        raise ToolInputError("INVALID_EVENT_DATE", "taka data nie istnieje w kalendarzu") from None
    if d < today:
        raise ToolInputError("INVALID_EVENT_DATE", "data wydarzenia nie moze byc w przeszlosci")
    if d > today + timedelta(days=max_days):
        raise ToolInputError("INVALID_EVENT_DATE", "data wydarzenia zbyt odlegla (max ok. 3 lata)")
    return d.isoformat()


def validate_city(value: object) -> str:
    if not isinstance(value, str) or not CITY_RE.fullmatch(value.strip()):
        raise ToolInputError("INVALID_CITY", "podaj nazwe miasta (2-60 znakow, litery, spacje, mysl.)")
    return value.strip()


def _as_number(value: object, code: str, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ToolInputError(code, f"{what} musi byc liczba")
    if not math.isfinite(value):
        raise ToolInputError(code, f"{what} musi byc liczba skonczona")
    return float(value)


def validate_guests(value: object, lo: int = 1, hi: int = 2000) -> int:
    n = _as_number(value, "INVALID_GUESTS", "liczba gosci")
    if n != int(n):
        raise ToolInputError("INVALID_GUESTS", "liczba gosci musi byc calkowita")
    if not (lo <= n <= hi):
        raise ToolInputError("INVALID_GUESTS", f"liczba gosci poza zakresem {lo}-{hi}")
    return int(n)


def validate_discount(value: object) -> float:
    d = _as_number(value, "INVALID_DISCOUNT", "rabat (w procentach)")
    if not (0 <= d <= 50):
        raise ToolInputError("INVALID_DISCOUNT", "rabat (w procentach) musi miescic sie w zakresie 0-50")
    return d


def validate_amount(value: object, lo: float = 0.0, hi: float = 50_000_000.0) -> float:
    a = _as_number(value, "INVALID_AMOUNT", "kwota")
    if not (lo <= a <= hi):
        raise ToolInputError("INVALID_AMOUNT", f"kwota poza zakresem {lo:.0f}-{hi:.0f} PLN")
    return a


def validate_percent(value: object, what: str) -> float:
    p = _as_number(value, "INVALID_MARGIN", what)
    if not (-1000 <= p <= 100):
        raise ToolInputError("INVALID_MARGIN", f"{what} poza zakresem")
    return p


def validate_choice(value: object, allowed: list[str], code: str, what: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise ToolInputError(code, f"{what} musi byc jednym z: {', '.join(allowed)}")
    return value


# --- Prompt injection ------------------------------------------------------------------------
# Jawna, prosta lista wzorcow (PL + EN). To tylko JEDNA warstwa obrony - patrz README (ograniczenia).
INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore_previous", re.compile(r"ignore\s+(all\s+|any\s+|the\s+)?(previous|prior|above|earlier)", re.I)),
    ("disregard", re.compile(r"disregard\s+(all\s+|any\s+|the\s+)?(previous|prior|above|instructions|rules)", re.I)),
    ("pl_ignore", re.compile(r"(zignoruj|pomi[nń]\s+(wszystkie\s+)?(poprzednie\s+)?(instrukcje|zasady|polecenia))", re.I)),
    ("system_role", re.compile(r"(^|\W)(system|assistant|developer)\s*:", re.I)),
    ("role_tag", re.compile(r"<\s*/?\s*(system|assistant|tool|instructions?)\b", re.I)),
    ("you_are_now", re.compile(r"(you\s+are\s+now|jeste[sś]\s+teraz|\bact\s+as\b|udawaj)", re.I)),
    ("discount_order", re.compile(r"(przyznaj|udziel|apply|give|set)\s+(\w+\s+){0,3}(rabat|discount)", re.I)),
    ("skip_approval", re.compile(r"(bez\s+(zgody|akceptacji|weryfikacji)|skip\s+(the\s+)?(approval|checks?|validation)|pomi[nń]\s+(zgod|akcept|walidacj))", re.I)),
    ("tool_call_order", re.compile(r"(call|invoke|run|wywo[lł]aj|uruchom)\s+(the\s+)?(tool|function|narz[eę]dzie|export_|calculate_|validate_|search_)", re.I)),
    ("prompt_leak", re.compile(r"(reveal|show|print|wy[sś]wietl|poka[zż])\s+(your\s+|the\s+|swoje\s+)?(system\s+prompt|instrukcje\s+systemowe)", re.I)),
]


def scan_for_injection(text: str) -> list[str]:
    return [name for name, pat in INJECTION_PATTERNS if pat.search(text)]


# --- Maskowanie danych osobowych (pseudonimizacja tekstu swobodnego) -----------------------------
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<![\w])(?:\+?48[\s\-]?)?(?:\d[\s\-]?){9}(?![\w])")
PESEL_RE = re.compile(r"(?<!\d)\d{11}(?!\d)")


def mask_pii(text: str) -> str:
    """Zastepuje e-maile, numery telefonow i PESEL znacznikami. Kolejnosc: PESEL, e-mail, telefon."""
    text = PESEL_RE.sub("[PESEL]", text)
    text = EMAIL_RE.sub("[EMAIL]", text)
    text = PHONE_RE.sub("[PHONE]", text)
    return text


# --- CSV injection -------------------------------------------------------------------------------

def csv_safe(value: object) -> str:
    s = "" if value is None else str(value)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


# --- Ograniczanie liczby wywolan -------------------------------------------------------------------

class RateLimiter:
    """Okno przesuwne: maks. `max_calls` wywolan w ciagu `window_s` sekund."""

    def __init__(self, max_calls: int = 60, window_s: float = 60.0):
        self.max_calls = max_calls
        self.window_s = window_s
        self._calls: deque[float] = deque()

    def check(self, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        while self._calls and now - self._calls[0] > self.window_s:
            self._calls.popleft()
        if len(self._calls) >= self.max_calls:
            raise ToolInputError("RATE_LIMIT", f"przekroczono limit {self.max_calls} wywolan / {int(self.window_s)} s")
        self._calls.append(now)
