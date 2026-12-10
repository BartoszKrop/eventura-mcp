"""Logika biznesowa (bez zaleznosci od MCP, latwa do testowania): wyszukiwanie sal, kalkulacja kosztow,
walidacja progow regulaminowych, pseudonimizacja kontaktow i przygotowanie oferty do eksportu."""
from __future__ import annotations

import hashlib
import math
import re
import threading
import time
from datetime import date, timedelta

from . import db
from .companies import clean_domain, normalize_company
from .formalities import required_formalities
from .security import (
    CONTACT_TOKEN_RE,
    EMAIL_RE,
    PESEL_RE,
    PHONE_RE,
    ToolInputError,
    mask_pii,
    normalize_key,
    sanitize_text,
    scan_for_injection,
    validate_amount,
    validate_choice,
    validate_city,
    validate_discount,
    validate_event_date,
    validate_guests,
    validate_percent,
    validate_venue_id,
)


# =============================================================================================
# Pseudonimizacja kontaktow (RODO): model widzi tylko tokeny: Cn = firma (np. "C42"); COn = osoba kontaktowa (pojawia sie tylko
# po pseudonimizacji maila, nie jest przyjmowana przez zadne narzedzie)
# =============================================================================================

def contact_token(contact_id: int) -> str:
    """Token firmy (Customer): C42."""
    return f"C{contact_id}"


def person_token(person_id: int) -> str:
    """Token osoby kontaktowej (Contact): CO7. Zastepuje imie, nazwisko, e-mail i telefon osoby w tekstach dla modelu."""
    return f"CO{person_id}"


def parse_contact_token(value: object) -> int:
    """Akceptuje wylacznie token firmy Cn (np. "C42"). Surowy numer, token osoby (COn), imie i nazwisko sa odrzucane."""
    if not isinstance(value, str):
        raise ToolInputError("INVALID_CONTACT", "oczekiwano tokenu firmy w formacie Cn (np. C42)")
    m = CONTACT_TOKEN_RE.fullmatch(value.strip())
    if not m:
        raise ToolInputError("INVALID_CONTACT", "oczekiwano tokenu firmy w formacie Cn, np. C42 (bez danych osobowych)")
    return int(m.group(1))


def _company_view(c: dict, **extra) -> dict:
    return {"contact_token": contact_token(c["contact_id"]), "company": c["company"], **extra}


def find_company(company_name: object = None, email_domain: object = None) -> dict:
    """Szuka firmy w bazie (kontakt = firma). Kolejnosc: domena e-mail, dokladny klucz nazwy (bez formy prawnej
    i polskich znakow), podobienstwo nazwy. Zwraca:
    - result "match": pewne dopasowanie (jedna firma, token Cn) - mozna uzyc bez pytania;
    - result "candidates": podobne lub niejednoznaczne firmy - handlowiec wybiera, agent NIE zgaduje;
    - result "none": nie ma takiej firmy."""
    name = sanitize_text(company_name, 120) if company_name not in (None, "") else ""
    domain = clean_domain(email_domain)          # None dla wolnych skrzynek (gmail, wp.pl...)
    if not name and not domain:
        raise ToolInputError("INVALID_COMPANY", "podaj nazwe firmy albo domene e-mail (sluzbowa, nie gmail/wp.pl)")
    key = normalize_company(name) if name else ""

    by_key = db.find_contacts_by_key(key) if key else []
    by_domain = db.find_contacts_by_domain(domain) if domain else []

    if len(by_key) == 1 and (not by_domain or {c["contact_id"] for c in by_domain} == {by_key[0]["contact_id"]}):
        return {"result": "match", "matched_by": "company_name" + (" + email_domain" if by_domain else ""),
                **_company_view(by_key[0])}
    if len(by_domain) == 1 and not by_key:
        sim = [c for c, _ in db.similar_companies(key)] if key else []
        if not key or by_domain[0]["contact_id"] in {c["contact_id"] for c in sim}:
            return {"result": "match", "matched_by": "email_domain", **_company_view(by_domain[0])}
        # domena wskazuje inna firme niz nazwa z maila: nie decydujemy sami
        return {"result": "candidates", "candidates": [_company_view(by_domain[0], reason="ta sama domena e-mail")],
                "note": "Domena e-mail pasuje do firmy o innej nazwie niz w mailu. Zapytaj handlowca, czy to ta sama firma."}

    cands: dict[int, dict] = {}
    for c in by_key:
        cands[c["contact_id"]] = _company_view(c, reason="ta sama nazwa (kilka firm o tej nazwie)", score=1.0)
    for c in by_domain:
        cands.setdefault(c["contact_id"], _company_view(c, reason="ta sama domena e-mail"))
    if key:
        for c, score in db.similar_companies(key):
            cands.setdefault(c["contact_id"], _company_view(c, reason="podobna nazwa", score=score))
    if cands:
        return {"result": "candidates", "candidates": list(cands.values()),
                "note": "Nie ma pewnego dopasowania. Wypisz firmy handlowcowi i zapytaj, czy to ktoras z nich, czy nowa firma."}
    return {"result": "none", "note": "Brak takiej firmy w bazie. Mozna utworzyc ja przez create_contact."}


EMPTY_PERSON_NOTE = "Zalozona automatycznie z nowa firma: uzupelnij imie, nazwisko i dane kontaktowe."


def _person_for_new_company(contact_id: int, person: object) -> dict:
    """Nowa firma zawsze dostaje osobe kontaktowa. Gdy z maila jest osoba oczekujaca (COTn, podana przez model albo jedyna
    z ostatnich minut), jej e-mail i telefon trafiaja do tej osoby; w przeciwnym razie powstaje osoba pusta (sama firma)."""
    explicit = person not in (None, "")
    token = person if explicit else _auto_pending_token()
    res = attach_person(token, contact_id) if token else {}
    if res.get("linked"):
        return {**res, **({} if explicit else {"auto": True})}
    try:
        pid = db.create_person(contact_id, "", "", None, None, EMPTY_PERSON_NOTE)
    except Exception:
        return {"linked": False, "note": "Nie udalo sie zalozyc osoby kontaktowej (brak uprawnien lub bazy). Dodaj ja recznie w CRM."}
    return {"linked": True, "created": True, "empty": True, "person_token": person_token(pid)}


def create_contact(company: object, role_title: object = None, email_domain: object = None,
                   force_new: object = False, person: object = None) -> dict:
    """Tworzy firme (patrz _create_contact_impl) i, gdy podano token osoby z maila (COTn), podpina ja pod firme."""
    result = _create_contact_impl(company, role_title, email_domain, force_new)
    if result.get("created") is True:      # tylko NOWA firma dostaje osobe kontaktowa; firma juz istniejaca: nic sie nie dzieje
        result["person"] = _person_for_new_company(parse_contact_token(result["contact_token"]), person)
    return result


def _create_contact_impl(company: object, role_title: object = None, email_domain: object = None,
                         force_new: object = False) -> dict:
    """Tworzy nowy, pusty kontakt (firme, bez danych osobowych). Nie tworzy duplikatu: gdy find_company zwroci
    pewne dopasowanie, zwraca istniejacy token; gdy sa podobne firmy, odmawia do czasu decyzji handlowca
    (force_new=true oznacza, ze handlowiec potwierdzil, ze to nowa firma)."""
    company_v = sanitize_text(company, 120)
    if not company_v:
        raise ToolInputError("INVALID_COMPANY", "nazwa firmy nie moze byc pusta")
    role_v = sanitize_text(role_title, 120) if role_title not in (None, "") else None
    domain_v = clean_domain(email_domain)
    if force_new is not True:
        found = find_company(company_v, domain_v)
        if found["result"] == "match":
            return {**{k: found[k] for k in ("contact_token", "company")}, "created": False,
                    "note": f"Firma juz istnieje jako {found['contact_token']}: uzyj tego tokenu, nowy kontakt nie powstal."}
        if found["result"] == "candidates":
            return {"created": False, "candidates": found["candidates"],
                    "note": "Nie utworzono kontaktu: w bazie sa podobne firmy. Zapytaj handlowca, ktora to firma. "
                            "Jesli to nowa firma, wywolaj create_contact ponownie z force_new=true."}
    contact_id = db.create_contact(company_v, role_v, domain_v)
    return {
        "contact_token": contact_token(contact_id),
        "company": company_v,
        "role_title": role_v,
        "created": True,
        "note": "Nowy kontakt utworzony. Uzyj tego tokenu dalej (np. w save_inquiry / prepare_b2b_offer).",
    }


def pseudonymize_text(text: str, capture_pending: bool = False) -> str:
    """Zamienia w tekscie swobodnym znane dane osob na tokeny, a pozostale e-maile, telefony i PESEL maskuje.
    - osoby z contact_persons (imie nazwisko, nazwisko, imie, e-mail, telefon) -> COn;
    - starsze dane osobowe w tabeli contacts -> Cn (token firmy).
    capture_pending=True (tylko mail z promptu): pierwszy nieznany e-mail i telefon z maila zapisuje tymczasowo na
    serwerze pod tokenem COTn (osoba jeszcze bez firmy), zamiast je tylko maskowac.
    Dziala po stronie serwera, zanim tekst trafi do modelu. Nie zna osob, ktorych nie ma w bazie (te zostaja
    nieruszone poza e-mailem, telefonem i PESEL)."""
    out = text
    replacements: list[tuple[str, str]] = []
    for pid, idents in db.all_person_identifiers():
        replacements += [(i, person_token(pid)) for i in idents if len(i) >= 3]
    for cid, idents in db.all_contact_identifiers():
        replacements += [(i, contact_token(cid)) for i in idents if len(i) >= 4]
    # dluzsze identyfikatory najpierw (imie+nazwisko przed samym nazwiskiem); lewa granica slowa, wiec odmiany
    # ("Kowalskiego") tez sa zamieniane
    for ident, token in sorted(replacements, key=lambda x: -len(x[0])):
        out = re.sub(r"(?<!\w)" + re.escape(ident), token, out, flags=re.IGNORECASE)
    if capture_pending:
        out = _capture_contact_details(PESEL_RE.sub("[PESEL]", out))
    return mask_pii(out)


# --- Osoba z maila jeszcze bez firmy: dane (e-mail, telefon) czekaja w pamieci serwera pod tokenem COTn --------------
_PENDING_TOKEN_RE = re.compile(r"^[Cc][Oo][Tt](\d{1,9})$")
_pending_persons: dict[int, dict] = {}
_pending_lock = threading.Lock()
_pending_seq = 0


def _digits9(value: str | None) -> str:
    return "".join(ch for ch in (value or "") if ch.isdigit())[-9:]


def _register_pending(email: str | None, phone: str | None) -> int:
    """Zwraca numer osoby oczekujacej; ten sam e-mail albo telefon (ponowne wklejenie maila) daje ten sam numer.
    Osoba juz podpieta pod firme jest pomijana: gdy mail z jej danymi dociera tu ponownie, to znaczy, ze osoby nie ma
    juz w bazie (np. po zerowaniu bazy albo usunieciu w CRM), wiec ma powstac nowy wpis oczekujacy, a nie stary token
    przypisany do nieistniejacej firmy."""
    global _pending_seq
    with _pending_lock:
        for n, p in _pending_persons.items():
            if p["person_id"] is not None:
                continue
            same_mail = email and p["email"] and p["email"].lower() == email.lower()
            same_phone = len(_digits9(phone)) == 9 and _digits9(p["phone"]) == _digits9(phone)
            if same_mail or same_phone:
                p["email"], p["phone"] = p["email"] or email, p["phone"] or phone
                return n
        _pending_seq += 1
        _pending_persons[_pending_seq] = {"email": email, "phone": phone, "person_id": None, "contact_id": None,
                                          "ts": time.monotonic()}
        return _pending_seq


def _capture_contact_details(text: str) -> str:
    m_e, m_p = EMAIL_RE.search(text), PHONE_RE.search(text)
    if not (m_e or m_p):
        return text
    email = m_e.group(0) if m_e else None
    phone = m_p.group(0).strip() if m_p else None
    token = f"COT{_register_pending(email, phone)}"
    if email:
        text = re.sub(re.escape(email), token, text, flags=re.IGNORECASE)
    if phone:
        text = text.replace(phone, token)
    return text


PENDING_AUTO_WINDOW_S = 15 * 60   # tyle czasu od wklejenia maila serwer sam podpina osobe do firmy


def _auto_pending_token() -> str | None:
    """Token jedynej nieprzypisanej osoby z maila wklejonego w ostatnich 15 minutach (gdy jest ich wiecej: brak, bo
    nie wiadomo, ktora jest wlasciwa). Zabezpieczenie na wypadek, gdyby model nie przekazal parametru person."""
    now = time.monotonic()
    with _pending_lock:
        fresh = [n for n, p in _pending_persons.items()
                 if p["person_id"] is None and now - p.get("ts", 0) <= PENDING_AUTO_WINDOW_S]
    return f"COT{fresh[0]}" if len(fresh) == 1 else None


def attach_person(person: object, contact_id: int) -> dict:
    """Podpina osobe oczekujaca (token COTn z maila) pod firme: zapisuje w contact_persons osobe bez imienia i
    nazwiska (tylko e-mail i telefon), do uzupelnienia w CRM. Ten sam e-mail lub telefon w firmie nie tworzy duplikatu.
    Nigdy nie zglasza bledu: gdy sie nie da, zwraca linked=False z opisem (firma i zapytanie zapisuja sie normalnie)."""
    if person in (None, ""):
        return {}
    m = _PENDING_TOKEN_RE.fullmatch(person.strip()) if isinstance(person, str) else None
    if not m:
        return {"linked": False, "note": "Oczekiwano tokenu osoby z maila w formacie COTn. Osobe dodaj recznie w CRM."}
    with _pending_lock:
        p = _pending_persons.get(int(m.group(1)))
    if p is None:
        return {"linked": False, "note": "Nieznany token osoby (serwer mogl zostac zrestartowany po wklejeniu maila). Osobe dodaj recznie w CRM."}
    if p["person_id"] is not None:
        if p["contact_id"] != contact_id:
            return {"linked": False, "note": "Ta osoba z maila jest juz podpieta pod inna firme. Sprawdz w CRM."}
        if any(x["id"] == p["person_id"] for x in db.list_persons(contact_id)):    # nie, gdy osobe usunieto w CRM
            return {"linked": True, "created": False, "person_token": person_token(p["person_id"])}
    try:
        pid = db.find_person_by_details(contact_id, p["email"], p["phone"])
        created = pid is None
        if created:
            pid = db.create_person(contact_id, "", "", p["phone"], p["email"],
                                   "Zalozona automatycznie z maila: uzupelnij imie i nazwisko.")
    except Exception:
        return {"linked": False, "note": "Nie udalo sie zapisac osoby (brak uprawnien lub bazy). Dodaj ja recznie w CRM."}
    with _pending_lock:
        p["person_id"], p["contact_id"] = pid, contact_id
    return {"linked": True, "created": created, "person_token": person_token(pid)}


def pseudonymize_mail(text: str, domains: list[str] | None = None) -> str:
    """Pseudonimizacja maila z promptu zapytanie_z_maila. Jak pseudonymize_text, a dodatkowo pierwszy nieznany e-mail
    i telefon z maila zapisuje jako osobe oczekujaca (COTn). Osoba trafia do bazy dopiero przy utworzeniu NOWEJ firmy
    (create_contact); dla firmy, ktora juz istnieje, nic sie nie tworzy. Parametr domains zostaje dla zgodnosci."""
    return pseudonymize_text(text, capture_pending=True)


def firms_in_text(text: str) -> list[str]:
    """Tokeny firm (Cn) rozpoznane w tekscie po pseudonimizacji: bezposrednio (Cn) albo przez osobe (COn -> jej firma)."""
    ids = {int(m) for m in re.findall(r"\bC(\d{1,9})\b", text)}
    for pid in {int(m) for m in re.findall(r"\bCO(\d{1,9})\b", text)}:
        cid = db.get_person_contact_id(pid)
        if cid:
            ids.add(cid)
    return [contact_token(i) for i in sorted(ids)]


def public_contact(contact_id: int) -> dict:
    """Widok kontaktu dla modelu: bez imienia, nazwiska, e-maila i telefonu."""
    c = db.get_contact(contact_id)
    if c is None:
        raise ToolInputError("CONTACT_NOT_FOUND", f"brak kontaktu {contact_token(contact_id)}")
    if c["erased"]:
        raise ToolInputError("CONTACT_ERASED", "dane kontaktu zostaly usuniete na zadanie osoby (RODO art. 17)")
    return {
        "contact_token": contact_token(contact_id),
        "company": c["company"],
        "role_title": c["role_title"],
        "personal_data": "zamaskowane; prawdziwe dane sa wstawiane lokalnie dopiero w pliku PDF/CSV",
    }


INQUIRY_ID_RE = re.compile(r"^C\d{1,9}_\d{1,6}$")


def _opt_bool(value: object, what: str) -> bool | None:
    if value in (None, ""):
        return None
    if not isinstance(value, bool):
        raise ToolInputError("INVALID_FLAG", f"{what} musi byc true albo false")
    return value


def _flag(v: object) -> bool | None:
    return None if v is None else bool(v)


def _save_inquiry_impl(contact: object, city: object = None, guests_count: object = None,
                  catering_tier: object = None, tech_package: object = None, discount: object = None,
                  event_date: object = None, suggested_venue_id: object = None, inquiry_id: object = None,
                  outdoor: object = None, sells_alcohol: object = None, music: object = None) -> dict:
    """Zapisuje wstepne, czesto niekompletne zapytanie klienta (np. z maila) do pozniejszego uzycia
    w prepare_b2b_offer / discount_request_check / large_event_checklist (parametr inquiry_id).
    Zapisuje zawsze, niezaleznie od tego czy sala jest wolna, czy wogole jakakolwiek sala pasuje -
    inquiry_id ma byc generowany dla kazdego zapytania klienta."""
    pricing = db.load_pricing()
    contact_id = parse_contact_token(contact)
    c = db.get_contact(contact_id)
    if c is None:
        raise ToolInputError("CONTACT_NOT_FOUND", f"brak kontaktu {contact_token(contact_id)}")
    if c["erased"]:
        raise ToolInputError("CONTACT_ERASED", "dane kontaktu zostaly usuniete (RODO art. 17)")

    city_v = validate_city(city) if city not in (None, "") else None
    guests_v = validate_guests(guests_count) if guests_count not in (None, "", 0) else None
    tier_v = (
        validate_choice(catering_tier, list(pricing["catering_tiers"]), "INVALID_CATERING_TIER", "catering_tier")
        if catering_tier not in (None, "") else None
    )
    tech_v = (
        validate_choice(tech_package, list(pricing["tech_packages"]), "INVALID_TECH_PACKAGE", "tech_package")
        if tech_package not in (None, "") else None
    )
    disc_v = validate_discount(discount) if discount not in (None, "") else None
    date_v = validate_event_date(event_date, db.today()) if event_date not in (None, "") else None

    outdoor_v, alcohol_v, music_v = (_opt_bool(outdoor, "outdoor"), _opt_bool(sells_alcohol, "sells_alcohol"),
                                     _opt_bool(music, "music"))

    venue_v = None
    if suggested_venue_id not in (None, ""):
        venue_v = validate_venue_id(suggested_venue_id)
        if db.get_venue(venue_v) is None:
            raise ToolInputError("VENUE_NOT_FOUND", f"nie ma sali {venue_v}. Uzyj search_venues")

    if inquiry_id not in (None, ""):
        found = list_inquiries(inquiry_id=inquiry_id)["inquiries"]
        if not found or found[0]["contact_token"] != contact_token(contact_id):
            raise ToolInputError("INQUIRY_NOT_FOUND", "brak takiego zapytania dla tego kontaktu")
        db.update_inquiry(inquiry_id, {"city": city_v, "guests_count": guests_v, "catering_tier": tier_v,
                                       "tech_package": tech_v, "discount": disc_v, "event_date": date_v,
                                       "suggested_venue_id": venue_v, "outdoor": outdoor_v,
                                       "sells_alcohol": alcohol_v, "music": music_v})
        row = list_inquiries(inquiry_id=inquiry_id)["inquiries"][0]
        row["note"] = "Uzupelniono zapytanie."
        return row

    inquiry_id = db.save_inquiry(contact_id, city_v, guests_v, tier_v, tech_v, disc_v, date_v, venue_v,
                                 outdoor_v, alcohol_v, music_v)
    return {
        "inquiry_id": inquiry_id,
        "contact_token": contact_token(contact_id),
        "city": city_v,
        "guests_count": guests_v,
        "catering_tier": tier_v,
        "tech_package": tech_v,
        "discount": disc_v,
        "event_date": date_v,
        "suggested_venue_id": venue_v,
        "outdoor": outdoor_v,
        "sells_alcohol": alcohol_v,
        "music": music_v,
        "note": "Zapisano. Mozna to pozniej wybrac przez inquiry_id w prepare_b2b_offer, "
                "discount_request_check lub large_event_checklist.",
    }


def save_inquiry(contact: object, city: object = None, guests_count: object = None,
                 catering_tier: object = None, tech_package: object = None, discount: object = None,
                 event_date: object = None, suggested_venue_id: object = None, inquiry_id: object = None,
                 outdoor: object = None, sells_alcohol: object = None, music: object = None) -> dict:
    """Zapisuje zapytanie klienta (osoby kontaktowej nie tworzy: robi to create_contact przy nowej firmie)."""
    return _save_inquiry_impl(contact, city, guests_count, catering_tier, tech_package, discount, event_date,
                              suggested_venue_id, inquiry_id, outdoor, sells_alcohol, music)


def _pl_date(iso: str | None) -> str:
    if not iso:
        return "brak"
    try:
        return date.fromisoformat(iso[:10]).strftime("%d.%m.%Y")
    except ValueError:
        return "brak"


def _case_status(inquiry_id: str, offers: list[dict]) -> str:
    mine = [o for o in offers if o["inquiry_id"] == inquiry_id]
    if not mine:
        return "zapytanie zapisane, bez oferty"
    kinds = {o["kind"] for o in mine}
    parts = []
    if "offer" in kinds:
        parts.append(f"oferta wygenerowana (wersji: {sum(o['kind'] == 'offer' for o in mine)})")
    if "contract" in kinds:
        parts.append("projekt umowy wygenerowany")
    return ", ".join(parts)


def _inquiry_label(r: dict, offers: list[dict]) -> str:
    guests = f"{r['guests_count']} osób" if r.get("guests_count") else "liczba gości: brak"
    return (f"{r['inquiry_id']} — zapisano {_pl_date(r['created_at'])} — event {_pl_date(r.get('event_date'))}, "
            f"{guests} — status: {_case_status(r['inquiry_id'], offers)}")


def list_inquiries(contact: object = None, inquiry_id: object = None) -> dict:
    """Lista zapisanych zapytan, opcjonalnie filtrowana po kontakcie lub konkretnym inquiry_id.
    Kazde zapytanie ma gotowa etykiete `label` (id, data zapisu, termin, goscie, status)."""
    contact_id = parse_contact_token(contact) if contact not in (None, "") else None
    iid = None
    if inquiry_id not in (None, ""):
        if not isinstance(inquiry_id, str) or not INQUIRY_ID_RE.fullmatch(inquiry_id):
            raise ToolInputError("INVALID_INQUIRY_ID", "oczekiwano formatu Cn_m, np. C43_1")
        iid = inquiry_id
    rows = db.list_inquiries(contact_id=contact_id, inquiry_id=iid)
    offers = db.list_offers(contact_id=contact_id, inquiry_id=iid) if rows else []
    return {
        "count": len(rows),
        "inquiries": [
            {
                "inquiry_id": r["inquiry_id"],
                "contact_token": contact_token(r["contact_id"]),
                "city": r["city"],
                "guests_count": r["guests_count"],
                "catering_tier": r["catering_tier"],
                "tech_package": r["tech_package"],
                "discount": r["discount"],
                "event_date": r["event_date"],
                "created_at": r["created_at"],
                "suggested_venue_id": r.get("suggested_venue_id"),
                "suggested_venue_name": (db.get_venue(r["suggested_venue_id"]) or {}).get("name")
                if r.get("suggested_venue_id") else None,
                "outdoor": _flag(r.get("outdoor")),
                "sells_alcohol": _flag(r.get("sells_alcohol")),
                "music": _flag(r.get("music")),
                "label": _inquiry_label(r, offers),
            }
            for r in rows
        ],
    }


# =============================================================================================
# Oferty i umowy (rejestr wygenerowanych dokumentow) oraz wybor sprawy po nazwie firmy
# =============================================================================================

_VERSION_RE = re.compile(r"_(oferta|umowa)(?:_(\d+))?$")


def record_export(prep: dict, file_info: dict, kind: str) -> None:
    """Zapisuje w bazie, ze powstal dokument (oferta lub projekt umowy): numer wersji wynika z nazwy pliku (_2, _3...).
    Awaria rejestru nie moze przewrocic eksportu (plik juz istnieje)."""
    try:
        stem = file_info["path"].replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0]
        m = _VERSION_RE.search(stem)
        version = int(m.group(2)) if m and m.group(2) else 1
        iid = prep["file_stem"] if INQUIRY_ID_RE.fullmatch(prep["file_stem"]) else None
        c = prep["calc"]
        db.record_offer(c["offer_id"], iid, prep["contact_id"], kind, version, stem + "." + file_info["format"],
                        prep["status"], c["net_price"], c["guests_count"], prep.get("event_date"), c["venue"]["venue_id"])
    except Exception as e:  # noqa: BLE001
        import sys
        print(f"[WARN] offer registry write failed: {type(e).__name__}", file=sys.stderr)


def hold_for_contract(prep: dict) -> dict:
    """Po wygenerowaniu umowy sala dostaje wstepna blokade (hold): termin jest w trakcie, umowa czeka na podpis.
    Potwierdzenie (confirmed) robi dopiero create_booking. Blad zapisu nie przewraca eksportu (plik juz istnieje)."""
    iid = prep["file_stem"] if INQUIRY_ID_RE.fullmatch(prep["file_stem"]) else None
    vid, day = prep["calc"]["venue"]["venue_id"], prep.get("event_date")
    if not iid:
        return {"held": False, "reason": "umowa bez numeru zapytania: sali nie zablokowano wstepnie (podaj inquiry_id)"}
    if not day:
        return {"held": False, "reason": "umowa bez daty wydarzenia: sali nie zablokowano wstepnie (podaj event_date)"}
    try:
        res = db.hold_booking(vid, day, iid)
    except Exception as e:  # noqa: BLE001
        import sys
        print(f"[WARN] hold booking write failed: {type(e).__name__}", file=sys.stderr)
        return {"held": False, "reason": "nie udalo sie zapisac wstepnej blokady sali (sprawdz uprawnienia i schemat bazy: scripts/supabase_roles.sql)"}
    if res == "unavailable":
        return {"held": False, "reason": f"termin {day} jest juz zajety przez inna rezerwacje"}
    return {"held": True, "action": res, "venue_id": vid, "event_date": day, "status": db.booking_status(vid, day) or "hold"}


def create_booking(inquiry_id: object) -> dict:
    """Potwierdzenie rezerwacji sali (status confirmed) po podpisaniu umowy. Mozliwe dopiero PO wygenerowaniu umowy do
    zapytania. Sala i termin pochodza z ostatniej umowy, nie od modelu. Wstepna blokada (hold) zalozona przy umowie
    zamienia sie w potwierdzona; cudzej ani recznej rezerwacji nigdy nie nadpisuje."""
    if not isinstance(inquiry_id, str) or not INQUIRY_ID_RE.fullmatch(inquiry_id.strip()):
        raise ToolInputError("INVALID_INQUIRY_ID", "oczekiwano formatu Cn_m, np. C43_1")
    iid = inquiry_id.strip()
    rows = db.list_inquiries(inquiry_id=iid)
    if not rows:
        raise ToolInputError("INQUIRY_NOT_FOUND", f"brak zapytania {iid}. Sprawdz numer (list_inquiries)")
    inquiry = rows[0]

    contracts = db.list_offers(inquiry_id=iid, kind="contract", limit=1)
    if not contracts:
        raise ToolInputError(
            "CONTRACT_REQUIRED",
            f"dla zapytania {iid} nie wygenerowano jeszcze umowy, wiec nie mozna zarezerwowac sali. "
            "Najpierw przygotuj umowe (procedura przygotuj_umowe); rezerwacje potwierdzisz po jej wygenerowaniu.",
        )
    contract = contracts[0]
    venue_id = contract.get("venue_id")
    if not venue_id:
        raise ToolInputError(
            "CONTRACT_VENUE_UNKNOWN",
            f"umowa {contract['file_name']} nie ma zapisanej sali (baza wymaga aktualizacji: scripts/supabase_roles.sql). "
            "Wygeneruj umowe ponownie (przygotuj_umowe), a potem potwierdz rezerwacje.",
        )
    day = contract.get("event_date") or inquiry.get("event_date")
    if not day:
        raise ToolInputError(
            "EVENT_DATE_MISSING",
            f"ani umowa {contract['file_name']}, ani zapytanie {iid} nie maja daty wydarzenia. Ustal date z handlowcem, "
            "zapisz ja (save_inquiry) i wygeneruj umowe ponownie, a potem potwierdz rezerwacje.",
        )
    day = validate_event_date(day, db.today())
    venue = db.get_venue(venue_id)
    if venue is None:
        raise ToolInputError("VENUE_NOT_FOUND", f"nie ma sali {venue_id}")

    res = db.confirm_booking(venue_id, day, iid)
    if res == "unavailable":
        taken = db.booking_status(venue_id, day) or "confirmed"
        raise ToolInputError(
            "VENUE_UNAVAILABLE",
            f"sala {venue_id} jest juz niedostepna {day} ({_status_label(taken)}) dla innego zapytania; rezerwacji nie zmieniono. "
            "Uzyj check_venue_availability, aby znalezc wolny termin, albo alternatywna_sala.",
        )
    return {
        "booked": True,
        "inquiry_id": iid,
        "venue": {"venue_id": venue_id, "name": venue["name"], "city": venue["city"]},
        "event_date": day,
        "status": "confirmed",
        "status_label": _status_label("confirmed"),
        "already_confirmed": res == "already_confirmed",
        "contract_file": contract["file_name"],
        "contract_version": contract["version"],
        "next_step": "Rezerwacja potwierdzona w kalendarzu sal (w CRM zielony znacznik): sala jest niedostepna w tym dniu dla innych zapytan.",
    }


def _offer_view(o: dict) -> dict:
    return {
        "offer_id": o["offer_id"], "inquiry_id": o["inquiry_id"], "contact_token": contact_token(o["contact_id"]),
        "kind": o["kind"], "version": o["version"], "file_name": o["file_name"], "status": o["status"],
        "net_price": o["net_price"], "guests_count": o["guests_count"], "event_date": o["event_date"],
        "created_at": o["created_at"],
        "label": f"{o['file_name']} — zapisano {_pl_date(o['created_at'])} — wersja {o['version']} — "
                 f"event {_pl_date(o['event_date'])}, {o['guests_count'] or 'brak'} osób — status: {o['status']}",
    }


def _company_contact(company: object) -> tuple[dict | None, dict]:
    """(kontakt, odpowiedz do zwrocenia, gdy firmy nie da sie jednoznacznie ustalic)."""
    found = find_company(company)
    if found["result"] == "match":
        return {"contact_id": parse_contact_token(found["contact_token"]), "company": found["company"]}, {}
    if found["result"] == "candidates":
        return None, {"result": "company_ambiguous", "candidates": found["candidates"],
                      "instruction": "Wypisz podobne firmy handlowcowi i zapytaj, o ktora chodzi. Nie zgaduj."}
    return None, {"result": "company_not_found",
                  "instruction": "Nie ma takiej firmy w bazie. Powiedz to handlowcowi; dla nowego maila uzyj inquiry_from_email."}


def list_offers(company: object = None, contact: object = None, inquiry_id: object = None) -> dict:
    """Wygenerowane oferty i projekty umow z data zapisu i numerem wersji (_1, _2...). Filtr: firma (nazwa), token
    kontaktu albo numer zapytania."""
    cid, iid = None, None
    if inquiry_id not in (None, ""):
        if not isinstance(inquiry_id, str) or not INQUIRY_ID_RE.fullmatch(inquiry_id):
            raise ToolInputError("INVALID_INQUIRY_ID", "oczekiwano formatu Cn_m, np. C43_1")
        iid = inquiry_id
    if contact not in (None, ""):
        cid = parse_contact_token(contact)
    elif company not in (None, ""):
        c, problem = _company_contact(company)
        if c is None:
            return {"count": 0, "offers": [], **problem}
        cid = c["contact_id"]
    rows = db.list_offers(contact_id=cid, inquiry_id=iid)
    return {"count": len(rows), "offers": [_offer_view(o) for o in rows]}


def resolve_case(company: object = None, inquiry_id: object = None, kind: object = "inquiry") -> dict:
    """Ustala, o ktora sprawe chodzi handlowcowi. inquiry_id podane -> uzywa go bez pytan. Samo `company`: jedna sprawa
    -> bierze ja i mowi, ktora; kilka -> zwraca liste opcji (agent pyta, ZANIM cokolwiek policzy); zero -> informuje."""
    kind_v = validate_choice(kind, ["inquiry", "offer"], "INVALID_KIND", "kind")
    if inquiry_id not in (None, ""):
        found = list_inquiries(inquiry_id=inquiry_id)["inquiries"]
        if not found:
            raise ToolInputError("INQUIRY_NOT_FOUND", f"brak zapytania {inquiry_id}. Uzyj list_inquiries")
        out = {"result": "resolved", "kind": kind_v, "inquiry": found[0],
               "note": "Zapytanie wskazane bezposrednio (inquiry_id); nie trzeba pytac handlowca."}
        if kind_v == "offer":
            out["offers"] = list_offers(inquiry_id=inquiry_id)["offers"]
        return out
    if company in (None, ""):
        raise ToolInputError("INVALID_COMPANY", "podaj nazwe firmy albo inquiry_id")
    c, problem = _company_contact(company)
    if c is None:
        return {"kind": kind_v, **problem}
    token = contact_token(c["contact_id"])
    if kind_v == "inquiry":
        items = list_inquiries(contact=token)["inquiries"]
        ids = [i["inquiry_id"] for i in items]
    else:
        items = list_offers(contact=token)["offers"]
        items = [o for o in items if o["kind"] == "offer"]
        ids = [o["file_name"] for o in items]
    base = {"kind": kind_v, "contact_token": token, "company": c["company"]}
    if not items:
        return {**base, "result": "no_cases", "instruction": (
            f"Firma {c['company']} ({token}) nie ma zapisanych {'zapytan' if kind_v == 'inquiry' else 'ofert'}. "
            "Powiedz to handlowcowi i zaproponuj inquiry_from_email (nowe zapytanie z maila).")}
    if len(items) == 1:
        key = "inquiry" if kind_v == "inquiry" else "offer"
        return {**base, "result": "resolved", key: items[0],
                "note": f"Firma {c['company']} ma jedno {'zapytanie' if kind_v == 'inquiry' else 'oferte'}: {ids[0]}. "
                        "Uzyj go i powiedz handlowcowi, ktore to."}
    return {**base, "result": "choose", "options": [i["label"] for i in items], "options_data": items,
            "instruction": (f"Firma {c['company']} ma kilka spraw ({len(items)}). Wypisz handlowcowi opcje (pole options) "
                            "i zapytaj, o ktora chodzi. Nie licz, nie eksportuj i nie zapisuj niczego przed odpowiedzia.")}


# =============================================================================================
# 1. search_venues
# =============================================================================================

def _status_label(status: str) -> str:
    return "zarezerwowana" if status == "confirmed" else "wstepna rezerwacja (hold: umowa czeka na podpis)"


def search_venues(city: object, guests_count: object, event_date: object = None) -> dict:
    city = validate_city(city)
    guests = validate_guests(guests_count)
    day = validate_event_date(event_date, db.today()) if event_date not in (None, "") else None
    venues = db.find_venues(normalize_key(city), guests)
    unavailable = []
    if day:
        free = []
        for v in venues:
            st = db.booking_status(v["venue_id"], day)
            if st:
                unavailable.append({"venue_id": v["venue_id"], "name": v["name"], "reason": _status_label(st)})
            else:
                free.append(v)
        venues = free
    results = [
        {
            "venue_id": v["venue_id"],
            "name": v["name"],
            "city": v["city"],
            "district": v["district"],
            "capacity": f"{v['capacity_min']}-{v['capacity_max']}",
            "rental_fee_net": v["rental_fee"],
            "per_guest_fee_net": v["per_guest_fee"],
            "indicative_venue_cost_net": round(v["rental_fee"] + v["per_guest_fee"] * guests, 2),
            "features": v["features"],
        }
        for v in venues
    ]
    out = {
        "city": city,
        "guests_count": guests,
        "event_date": day,
        "count": len(results),
        "venues": results,
        "note": "Koszt orientacyjny dotyczy wylacznie sali (koszt wlasny Eventura, netto). "
        "Pelna wycene zwraca calculate_event_cost.",
    }
    if day:
        out["unavailable_on_date"] = unavailable
    return out


def check_availability(venue_id: object, event_date: object) -> dict:
    vid = validate_venue_id(venue_id)
    day = validate_event_date(event_date, db.today())
    venue = db.get_venue(vid)
    if venue is None:
        raise ToolInputError("VENUE_NOT_FOUND", f"nie ma sali {vid}. Uzyj search_venues")
    status = db.booking_status(vid, day)
    d0 = date.fromisoformat(day)
    horizon = d0 + timedelta(days=120)
    booked = db.booked_dates(vid, day, horizon.isoformat())
    next_free, cur = [], d0 + timedelta(days=1)
    while len(next_free) < 3 and cur <= horizon:
        if cur.isoformat() not in booked:
            next_free.append(cur.isoformat())
        cur += timedelta(days=1)
    return {
        "venue": {"venue_id": vid, "name": venue["name"], "city": venue["city"]},
        "event_date": day,
        "available": status is None,
        "reason": None if status is None else _status_label(status),
        "next_free_dates": next_free,
    }


def compare_venues(venue_ids: object, guests_count: object, catering_tier: object, tech_package: object,
                   discount: object = 0, event_date: object = None) -> dict:
    """Zestawia 2-5 sal obok siebie. Bledy pojedynczych sal (np. pojemnosc) nie przerywaja porownania."""
    pricing = db.load_pricing()
    if not isinstance(venue_ids, list) or not (2 <= len(venue_ids) <= 5):
        raise ToolInputError("INVALID_VENUE_LIST", "podaj od 2 do 5 identyfikatorow sal (lista)")
    ids = [validate_venue_id(v) for v in venue_ids]
    if len(set(ids)) != len(ids):
        raise ToolInputError("INVALID_VENUE_LIST", "identyfikatory sal nie moga sie powtarzac")
    guests = validate_guests(guests_count)
    tier = validate_choice(catering_tier, list(pricing["catering_tiers"]), "INVALID_CATERING_TIER", "catering_tier")
    tech = validate_choice(tech_package, list(pricing["tech_packages"]), "INVALID_TECH_PACKAGE", "tech_package")
    disc = validate_discount(discount)
    day = validate_event_date(event_date, db.today()) if event_date not in (None, "") else None

    rows = []
    for vid in ids:
        try:
            c = calculate_event_cost(vid, guests, tier, tech, disc)
        except ToolInputError as e:
            rows.append({"venue_id": vid, "error": str(e)})
            continue
        status = db.booking_status(vid, day) if day else None
        rows.append({
            "venue_id": vid,
            "name": c["venue"]["name"],
            "net_price": c["net_price"],
            "gross_price": c["gross_price"],
            "margin_pct": c["margin_pct"],
            "policy_status": c["policy"]["status"],
            "requires_manager_approval": c["policy"]["requires_manager_approval"],
            "requires_legal_review": c["policy"]["requires_legal_review"],
            "security_and_oc_included": c["security_and_oc_included"],
            "available": (status is None) if day else None,
            "offer_id": c["offer_id"],
        })
    eligible = [r for r in rows if "error" not in r and r["available"] is not False and not r["requires_manager_approval"]]
    return {
        "guests_count": guests, "catering_tier": tier, "tech_package": tech, "discount_pct": disc, "event_date": day,
        "comparison": rows,
        "lowest_net_price": min(eligible, key=lambda r: r["net_price"])["venue_id"] if eligible else None,
        "highest_margin": max(eligible, key=lambda r: r["margin_pct"])["venue_id"] if eligible else None,
        "note": "Wskazania (lowest_net_price, highest_margin) dotycza tylko sal dostepnych w dniu wydarzenia i bez blokady regulaminowej.",
    }


# =============================================================================================
# 3. validate_event_policy (progi regulaminowe)
# =============================================================================================

def evaluate_policy(guests: int, net_price: float, discount_pct: float, margin_pct: float | None,
                    event_flags: dict | None = None) -> dict:
    rules = db.load_policy_rules()
    checks: list[dict] = []
    reasons: list[str] = []

    max_disc = rules["max_discount_pct_without_approval"]
    disc_violation = discount_pct > max_disc
    checks.append({"rule": "P1", "name": "Rabat", "value": discount_pct, "limit": f"<= {max_disc}%", "ok": not disc_violation})
    if disc_violation:
        reasons.append(f"P1: rabat {discount_pct:g}% przekracza {max_disc}%: wymagana reczna zgoda managera")

    min_margin = rules["min_margin_pct_without_approval"]
    margin_violation = False
    if margin_pct is None:
        checks.append({"rule": "P2", "name": "Marza", "value": None, "limit": f">= {min_margin}%", "ok": None,
                       "comment": "nie oceniono: brak marzy (uzyj calculate_event_cost)"})
    else:
        margin_violation = round(margin_pct, 2) < min_margin
        checks.append({"rule": "P2", "name": "Marza", "value": round(margin_pct, 2), "limit": f">= {min_margin}%", "ok": not margin_violation})
        if margin_violation:
            reasons.append(f"P2: marza {margin_pct:.2f}% ponizej {min_margin}%: wymagana reczna zgoda managera")

    sec_threshold = rules["security_oc_threshold_guests"]
    needs_security = guests > sec_threshold
    checks.append({"rule": "P3", "name": "Liczba gosci", "value": guests, "limit": f"<= {sec_threshold} bez ochrony/OC", "ok": not needs_security})
    if needs_security:
        reasons.append(f"P3: powyzej {sec_threshold} gosci: obowiazkowa ochrona wydarzenia i ubezpieczenie OC (doliczane automatycznie)")

    legal_threshold = rules["legal_review_threshold_net_pln"]
    needs_legal = net_price > legal_threshold
    checks.append({"rule": "P4", "name": "Wartosc oferty netto", "value": round(net_price, 2), "limit": f"<= {legal_threshold} PLN", "ok": not needs_legal})
    if needs_legal:
        reasons.append(f"P4: wartosc netto {net_price:,.2f} PLN przekracza {legal_threshold:,} PLN: wymagana reczna weryfikacja umowy przez dzial prawny")

    requires_manager = disc_violation or margin_violation
    if requires_manager:
        status = "BLOKADA_WYMAGANA_ZGODA_MANAGERA"
    elif needs_legal:
        status = "WYMAGA_WERYFIKACJI_PRAWNEJ"
    elif margin_pct is None:
        status = "NIEKOMPLETNA_OCENA_BRAK_MARZY"
    else:
        status = "ZGODNA_Z_REGULAMINEM"

    return {
        "status": status,
        "requires_manager_approval": requires_manager,
        "requires_security_and_oc": needs_security,
        "requires_legal_review": needs_legal,
        "reasons": reasons,
        "checks": checks,
        "formalities": required_formalities(guests, rules=rules, **(event_flags or {})),
        "policy_version": rules["version"],
        "note": "Zgody (manager, dzial prawny) agent rejestruje dopiero po oswiadczeniu handlowca (uproszczenie demo, bez weryfikacji tozsamosci).",
    }


def validate_event_policy(guests_count: object, total_cost: object, discount: object, margin_pct: object = None,
                          outdoor: object = None, sells_alcohol: object = None, music: object = None,
                          public_event: object = None) -> dict:
    guests = validate_guests(guests_count)
    flags = {"outdoor": _opt_bool(outdoor, "outdoor"), "sells_alcohol": _opt_bool(sells_alcohol, "sells_alcohol"),
             "music": _opt_bool(music, "music"), "public_event": _opt_bool(public_event, "public_event")}
    net_price = validate_amount(total_cost)
    disc = validate_discount(discount)
    margin = None if margin_pct is None else validate_percent(margin_pct, "marza (w procentach)")
    return evaluate_policy(guests, net_price, disc, margin, flags)


# =============================================================================================
# 2. calculate_event_cost
# =============================================================================================

def _r(x: float) -> float:
    return round(x + 1e-9, 2)


def calculate_event_cost(venue_id: object, guests_count: object, catering_tier: object, tech_package: object, discount: object) -> dict:
    pricing = db.load_pricing()
    vid = validate_venue_id(venue_id)
    guests = validate_guests(guests_count)
    tier = validate_choice(catering_tier, list(pricing["catering_tiers"]), "INVALID_CATERING_TIER", "catering_tier")
    tech = validate_choice(tech_package, list(pricing["tech_packages"]), "INVALID_TECH_PACKAGE", "tech_package")
    disc = validate_discount(discount)

    venue = db.get_venue(vid)
    if venue is None:
        raise ToolInputError("VENUE_NOT_FOUND", f"nie ma sali {vid}. Uzyj search_venues")
    if not (venue["capacity_min"] <= guests <= venue["capacity_max"]):
        raise ToolInputError(
            "GUESTS_OUT_OF_CAPACITY",
            f"sala {vid} przyjmuje {venue['capacity_min']}-{venue['capacity_max']} gosci, podano {guests}",
        )

    mk = pricing["markup_pct"]
    rules = db.load_policy_rules()
    items: list[dict] = []

    def add(code: str, label: str, cost: float, markup_key: str, mandatory: bool = False) -> None:
        cost = _r(cost)
        price = _r(cost * (1 + mk[markup_key] / 100))
        items.append({"code": code, "label": label, "cost_net": cost, "price_net": price, "mandatory": mandatory})

    add("VENUE", f"Wynajem sali: {venue['name']}", venue["rental_fee"] + venue["per_guest_fee"] * guests, "venue")
    add("CATERING", pricing["catering_tiers"][tier]["label"], pricing["catering_tiers"][tier]["cost_per_guest"] * guests, "catering")
    if pricing["tech_packages"][tech]["cost"] > 0:
        add("TECH", pricing["tech_packages"][tech]["label"], pricing["tech_packages"][tech]["cost"], "tech")

    security_included = guests > rules["security_oc_threshold_guests"]
    if security_included:
        sec = pricing["security"]
        staff = math.ceil(guests / sec["guests_per_staff"])
        add("SECURITY", f"{sec['label']} ({staff} os.)", staff * sec["cost_per_staff"], "security", mandatory=True)
        oc = pricing["insurance_oc"]
        add("OC", oc["label"], oc["fixed_cost"] + oc["cost_per_guest"] * guests, "insurance", mandatory=True)

    cost_total = _r(sum(i["cost_net"] for i in items))
    price_before = _r(sum(i["price_net"] for i in items))
    discount_amount = _r(price_before * disc / 100)
    net_price = _r(price_before - discount_amount)
    vat = _r(net_price * pricing["vat_rate"])
    gross = _r(net_price + vat)
    margin_pln = _r(net_price - cost_total)
    margin_pct = round(margin_pln / net_price * 100, 2) if net_price > 0 else 0.0

    return {
        "venue": {"venue_id": venue["venue_id"], "name": venue["name"], "city": venue["city"]},
        "guests_count": guests,
        "catering_tier": tier,
        "tech_package": tech,
        "line_items": items,
        "cost_net_total": cost_total,
        "price_net_before_discount": price_before,
        "discount_pct": disc,
        "discount_amount": discount_amount,
        "net_price": net_price,
        "vat_rate": pricing["vat_rate"],
        "vat_amount": vat,
        "gross_price": gross,
        "margin_pln": margin_pln,
        "margin_pct": margin_pct,
        "security_and_oc_included": security_included,
        "currency": pricing["currency"],
        "offer_id": offer_fingerprint(vid, guests, tier, tech, disc),
        "policy": evaluate_policy(guests, net_price, disc, margin_pct),
    }


def max_allowed_discount(venue_id: object, guests_count: object, catering_tier: object, tech_package: object) -> dict:
    """Najwiekszy rabat (w %, z dokladnoscia do 0,01, zaokraglony w dol), przy ktorym oferta NIE wymaga zgody managera:
    rabat <= P1 oraz marza >= P2 po rabacie."""
    rules = db.load_policy_rules()
    base = calculate_event_cost(venue_id, guests_count, catering_tier, tech_package, 0)
    price, cost = base["price_net_before_discount"], base["cost_net_total"]
    p1 = float(rules["max_discount_pct_without_approval"])
    m = rules["min_margin_pct_without_approval"] / 100
    # marza >= m  <=>  cena po rabacie >= koszt / (1 - m)
    p2 = (1 - cost / ((1 - m) * price)) * 100
    cand = max(0.0, min(p1, p2))
    d = math.floor(cand * 100 + 1e-9) / 100
    final = calculate_event_cost(venue_id, guests_count, catering_tier, tech_package, d)
    while d > 0 and final["policy"]["requires_manager_approval"]:   # zabezpieczenie przed bledami zaokraglen
        d = round(d - 0.01, 2)
        final = calculate_event_cost(venue_id, guests_count, catering_tier, tech_package, d)
    return {
        "venue": base["venue"],
        "guests_count": base["guests_count"],
        "max_discount_pct": d,
        "limiting_rule": "P1 (limit rabatu)" if p1 <= p2 else "P2 (minimalna marza)",
        "net_price_without_discount": base["net_price"],
        "net_price_at_max_discount": final["net_price"],
        "discount_amount_at_max": final["discount_amount"],
        "margin_pct_without_discount": base["margin_pct"],
        "margin_pct_at_max_discount": final["margin_pct"],
        "requires_legal_review": final["policy"]["requires_legal_review"],
        "security_and_oc_included": final["security_and_oc_included"],
        "note": "Wiekszy rabat wymaga zgody managera. Decyzje o wyjatku podejmuje czlowiek.",
    }


# =============================================================================================
# 4. export_event_offer (przygotowanie; sam zapis plikow: documents.py)
# =============================================================================================

def offer_fingerprint(venue_id: str, guests: int, tier: str, tech: str, discount: float) -> str:
    """Stabilny identyfikator oferty. Zgody sa przypisane do niego: kazda zmiana parametrow uniewaznia zgode."""
    raw = "|".join([venue_id, str(guests), tier, tech, f"{discount:.2f}"])
    return "OFR-" + hashlib.sha256(raw.encode()).hexdigest()[:12].upper()


MAX_ALTERNATIVES = 2


def _prepare_alternatives(offer_data: dict, main_calc: dict, event_date: str | None) -> tuple[list[dict], list[dict]]:
    """Do 2 sal alternatywnych z tymi samymi parametrami (goscie, catering, technika, rabat). Ceny liczy serwer.
    Pomijane (z powodem): ta sama sala, brak sali lub pojemnosci, zajety termin, blokada regulaminowa bez zgody managera."""
    raw = offer_data.get("alternative_venue_ids") or []
    if not isinstance(raw, list):
        raise ToolInputError("INVALID_OFFER_DATA", "alternative_venue_ids musi byc lista identyfikatorow sal")
    ok: list[dict] = []
    skipped: list[dict] = []
    seen = {main_calc["venue"]["venue_id"]}
    for item in raw:
        vid = validate_venue_id(item)
        if vid in seen:
            continue
        seen.add(vid)
        if len(ok) >= MAX_ALTERNATIVES:
            skipped.append({"venue_id": vid, "reason": f"limit {MAX_ALTERNATIVES} alternatyw"})
            continue
        try:
            alt = calculate_event_cost(vid, offer_data["guests_count"], offer_data["catering_tier"],
                                       offer_data["tech_package"], offer_data.get("discount", 0))
        except ToolInputError as e:
            skipped.append({"venue_id": vid, "reason": str(e)})
            continue
        if event_date:
            st = db.booking_status(vid, event_date)
            if st:
                skipped.append({"venue_id": vid, "reason": f"zajeta {event_date} ({_status_label(st)})"})
                continue
        if alt["policy"]["requires_manager_approval"] and "manager" not in db.get_approvals(alt["offer_id"]):
            skipped.append({"venue_id": vid, "reason": "blokada regulaminowa (rabat/marza) bez zgody managera"})
            continue
        ok.append(alt)
    return ok, skipped


def prepare_offer(offer_data: dict) -> dict:
    """Waliduje dane oferty, PRZELICZA wycene po stronie serwera (nie ufa kwotom od modelu),
    sprawdza progi i zgody. Zwraca slownik gotowy do wygenerowania dokumentu albo zglasza ToolInputError."""
    allowed = {"venue_id", "guests_count", "catering_tier", "tech_package", "discount", "contact", "event_name", "event_date", "notes", "inquiry_id",
               "description", "recommendation_reason", "alternative_venue_ids"}
    if not isinstance(offer_data, dict):
        raise ToolInputError("INVALID_OFFER_DATA", "offer_data musi byc obiektem")
    extra = set(offer_data) - allowed
    if extra:
        raise ToolInputError("INVALID_OFFER_DATA", f"niedozwolone pola: {sorted(extra)}. Ceny i marze liczy serwer, nie model")
    missing = {"venue_id", "guests_count", "catering_tier", "tech_package", "contact"} - set(offer_data)
    if missing:
        raise ToolInputError("INVALID_OFFER_DATA", f"brakujace pola: {sorted(missing)}")

    calc = calculate_event_cost(
        offer_data["venue_id"], offer_data["guests_count"], offer_data["catering_tier"],
        offer_data["tech_package"], offer_data.get("discount", 0),
    )
    contact_id = parse_contact_token(offer_data["contact"])
    contact = db.get_contact_with_person(contact_id)   # dane osoby z CRM (contact_persons) trafiaja tylko do PDF
    if contact is None:
        raise ToolInputError("CONTACT_NOT_FOUND", f"brak kontaktu {contact_token(contact_id)}")
    if contact["erased"]:
        raise ToolInputError("CONTACT_ERASED", "dane kontaktu zostaly usuniete (RODO art. 17); nie mozna wygenerowac oferty")

    # nazwa pliku: numer zapytania (C48_1) albo sam token firmy (C48)
    file_stem = contact_token(contact_id)
    iid = offer_data.get("inquiry_id")
    if iid not in (None, ""):
        found = list_inquiries(inquiry_id=iid)["inquiries"]
        if not found or found[0]["contact_token"] != file_stem:
            raise ToolInputError("INQUIRY_NOT_FOUND", "brak takiego zapytania dla tego kontaktu")
        file_stem = iid

    event_name = sanitize_text(offer_data.get("event_name") or "", 120)
    notes_raw = sanitize_text(offer_data.get("notes") or "", 500)
    notes = mask_pii(notes_raw)
    injection = scan_for_injection(event_name + " " + notes_raw)
    # tresc niezaufana: wchodzi do dokumentu jako zwykly tekst, a flaga trafia do raportu i logu
    event_date = offer_data.get("event_date")
    if event_date:
        event_date = validate_event_date(event_date, db.today())
        st = db.booking_status(calc["venue"]["venue_id"], event_date)
        # wlasna rezerwacja tego zapytania (wstepna blokada z umowy) nie blokuje ponownego wygenerowania oferty ani umowy
        if st and not (INQUIRY_ID_RE.fullmatch(file_stem) and db.booking_owner(calc["venue"]["venue_id"], event_date) == file_stem):
            raise ToolInputError(
                "VENUE_UNAVAILABLE",
                f"sala {calc['venue']['venue_id']} jest niedostepna {event_date} ({_status_label(st)}). "
                "Uzyj check_venue_availability lub search_venues z data, aby znalezc wolny termin lub inna sale",
            )

    description = mask_pii(sanitize_text(offer_data.get("description") or "", 700))
    reason = mask_pii(sanitize_text(offer_data.get("recommendation_reason") or "", 400))
    injection += scan_for_injection(description + " " + reason)
    alternatives, skipped = _prepare_alternatives(offer_data, calc, event_date)

    policy = calc["policy"]
    approvals = db.get_approvals(calc["offer_id"])
    if policy["requires_manager_approval"] and "manager" not in approvals:
        raise ToolInputError(
            "MANAGER_APPROVAL_REQUIRED",
            f"oferta {calc['offer_id']} jest zablokowana ({'; '.join(policy['reasons'])}). "
            f"Gdy handlowiec potwierdzi, ze manager zatwierdzil, zarejestruj to narzedziem register_approval (offer_id={calc['offer_id']}, role=manager) i ponow eksport.",
        )
    # weryfikacja prawna dotyczy UMOWY (prepare_contract), nie oferty: oferta dla klienta jest zawsze gotowa, gdy przejdzie blokady P1/P2
    legal_pending = policy["requires_legal_review"] and "legal" not in approvals
    status = "FINAL"

    return {
        "calc": calc,
        "file_stem": file_stem,
        "contact_id": contact_id,
        "contact": contact,
        "event_name": event_name,
        "event_date": event_date,
        "notes": notes,
        "description": description,
        "recommendation_reason": reason,
        "alternatives": alternatives,
        "alternatives_skipped": skipped,
        "injection_flags": injection,
        "status": status,
        "legal_pending": legal_pending,
        "approvals": sorted(approvals),
        "issue_date": db.today(),
        "valid_until": db.today() + timedelta(days=db.load_pricing()["offer_validity_days"]),
    }


def prepare_contract(offer_data: dict) -> dict:
    """Projekt umowy do podpisu, tworzony na prosbe handlowca. Nie wymaga wczesniejszej rejestracji akceptacji
    klienta (akceptacja to podpis na umowie). Blokada regulaminowa (zgoda managera) nadal obowiazuje. Umowa o wartosci
    ponad prog P4 powstaje dopiero po zarejestrowanej weryfikacji prawnej (LEGAL_REVIEW_REQUIRED)."""
    prep = prepare_offer(offer_data)
    if prep["legal_pending"]:
        oid = prep["calc"]["offer_id"]
        limit = db.load_policy_rules()["legal_review_threshold_net_pln"]
        raise ToolInputError(
            "LEGAL_REVIEW_REQUIRED",
            f"umowa do oferty {oid} wymaga weryfikacji przez dzial prawny (netto {prep['calc']['net_price']:,.2f} PLN > {limit:,} PLN), "
            f"a zgody nie ma w systemie. Gdy handlowiec potwierdzi, ze dzial prawny zatwierdzil, zarejestruj to narzedziem "
            f"register_approval (offer_id={oid}, role=legal) i ponow eksport.",
        )
    return prep


def summarize_offer_for_model(prep: dict, files: list[dict]) -> dict:
    """Wynik zwracany modelowi: bez danych osobowych i bez kosztow wlasnych."""
    c = prep["calc"]
    return {
        "offer_id": c["offer_id"],
        "status": prep["status"],
        "contact": contact_token(prep["contact_id"]),
        "net_price": c["net_price"],
        "gross_price": c["gross_price"],
        "margin_pct": c["margin_pct"],
        "approvals_on_record": prep["approvals"],
        "policy_status": c["policy"]["status"],
        "requires_legal_review": c["policy"]["requires_legal_review"],
        "injection_flags": prep["injection_flags"],
        "alternatives": [{"venue_id": a["venue"]["venue_id"], "venue": a["venue"]["name"], "offer_id": a["offer_id"],
                          "net_price": a["net_price"], "gross_price": a["gross_price"]} for a in prep.get("alternatives", [])],
        "alternatives_skipped": prep.get("alternatives_skipped", []),
        "files": files,
        "next_step": "Dokument zapisany lokalnie, nic nie wyslano. Handlowiec sprawdza go przed przekazaniem klientowi.",
    }
