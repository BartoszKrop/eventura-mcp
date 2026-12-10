"""Firmy klientow: normalizacja nazwy, domena e-mail i miara podobienstwa (bez dostepu do bazy).

Kontakt = firma (decyzja z 6.12): jedna firma ma jeden contact_id (token CUn). Dopasowanie nazwy z maila do
istniejacego kontaktu opiera sie na kluczu `company_key` (nazwa znormalizowana bez form prawnych)."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from .security import ToolInputError, normalize_key

# formy prawne zdejmowane z KONCA nazwy (po normalizacji: male litery, bez diakrytykow i interpunkcji)
_LEGAL_FORMS = [
    "spolka z ograniczona odpowiedzialnoscia", "spolka komandytowo akcyjna", "spolka komandytowa", "spolka akcyjna",
    "spolka jawna", "spolka cywilna", "spolka partnerska",
    "sp z o o", "sp z oo", "spzoo", "sp k", "sp j", "sp p", "s k a", "s a", "sa", "s c", "sc",
    "gmbh", "ag", "ltd", "limited", "llc", "inc", "bv", "plc",
]
_LEGAL_TOKENS = sorted((f.split() for f in _LEGAL_FORMS), key=len, reverse=True)

# domeny wolnych skrzynek: nie identyfikuja firmy
FREE_MAIL_DOMAINS = {
    "gmail.com", "googlemail.com", "wp.pl", "o2.pl", "onet.pl", "onet.eu", "interia.pl", "interia.eu", "op.pl",
    "poczta.fm", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "icloud.com", "me.com", "proton.me",
    "protonmail.com", "gmx.com", "gmx.net", "tlen.pl", "vp.pl", "buziaczek.pl",
}

DOMAIN_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")
_EMAIL_DOMAIN_RE = re.compile(r"[\w.+\-]+@((?:[A-Za-z0-9\-]+\.)+[A-Za-z]{2,})")


def normalize_company(name: str) -> str:
    """'Acme Software Sp. z o.o.' -> 'acme software'. Gdy po zdjeciu formy prawnej nic nie zostaje, zwraca pelny klucz."""
    flat = re.sub(r"[^0-9a-z]+", " ", normalize_key(name)).strip()
    tokens = flat.split()
    changed = True
    while changed:
        changed = False
        for form in _LEGAL_TOKENS:
            if len(tokens) > len(form) and tokens[-len(form):] == form:
                tokens = tokens[:-len(form)]
                changed = True
                break
    return " ".join(tokens) if tokens else flat


def clean_domain(value: object) -> str | None:
    """Przyjmuje domene albo caly adres e-mail; zwraca TYLKO domene (czesc lokalna adresu nigdy nie jest zapisywana).
    Domeny wolnych skrzynek (gmail, wp.pl...) zwracaja None, bo nie wskazuja firmy."""
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise ToolInputError("INVALID_EMAIL_DOMAIN", "oczekiwano domeny, np. acme-software.pl")
    d = value.strip().lower().rsplit("@", 1)[-1].strip(" .")
    if d.startswith("www."):
        d = d[4:]
    if not DOMAIN_RE.fullmatch(d) or len(d) > 100:
        raise ToolInputError("INVALID_EMAIL_DOMAIN", "oczekiwano domeny, np. acme-software.pl")
    return None if d in FREE_MAIL_DOMAINS else d


def extract_domains(text: str) -> list[str]:
    """Domeny sluzbowe z adresow e-mail w tekscie (bez wolnych skrzynek), w kolejnosci wystapienia."""
    out: list[str] = []
    for m in _EMAIL_DOMAIN_RE.finditer(text or ""):
        d = m.group(1).lower()
        if d not in FREE_MAIL_DOMAINS and d not in out:
            out.append(d)
    return out


def similarity(a_key: str, b_key: str) -> float:
    """0..1: wiekszy z (podobienstwo znakow, zawieranie sie slow). 'acme' vs 'acme software' = 0.9."""
    if not a_key or not b_key:
        return 0.0
    ratio = SequenceMatcher(None, a_key, b_key).ratio()
    ta, tb = set(a_key.split()), set(b_key.split())
    shorter, longer = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    contained = 0.9 if shorter and shorter <= longer else 0.0
    return round(max(ratio, contained), 3)
