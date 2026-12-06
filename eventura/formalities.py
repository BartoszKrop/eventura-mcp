"""Wymogi formalne zalezne od wielkosci i charakteru eventu (modul DEMONSTRACYJNY, nie porada prawna).

Progi (gosci):  do 50 - brak szczegolnych formalnosci | 51-150 - zabezpieczenie ppoz. po stronie organizatora |
od 151 - ochrona i OC (regula P3) | impreza masowa: od 300 w budynku, od 1000 w plenerze.
Flagi: plener, sprzedaz alkoholu, muzyka, wydarzenie publiczne (otwarte dla osob z zewnatrz).
Do potwierdzenia z prawnikiem: prog 300 vs 500 w budynku (zrodla sie roznia) i status zamknietego eventu firmowego."""
from __future__ import annotations

DEFAULTS = {
    "fire_safety_from_guests": 51,
    "security_oc_from_guests": 151,
    "mass_event_building_guests": 300,
    "mass_event_open_air_guests": 1000,
    "mass_event_application_days": 30,
}

DISCLAIMER = "Moduł demonstracyjny, nie porada prawna: progi do potwierdzenia przez dział prawny."


def _item(code: str, name: str, required: bool | None, reason: str, lead_time: str | None = None) -> dict:
    d = {"code": code, "name": name, "required": required, "reason": reason}
    if lead_time:
        d["lead_time"] = lead_time
    return d


def required_formalities(guests: int, outdoor: bool | None = None, sells_alcohol: bool | None = None,
                         music: bool | None = None, public_event: bool | None = None,
                         rules: dict | None = None) -> dict:
    """Zwraca liste wymogow formalnych. `required`: True = wymagane, False = nie dotyczy, None = brak danych (do ustalenia)."""
    cfg = {**DEFAULTS, **((rules or {}).get("formalities") or {})}
    # prog ochrony i OC pochodzi z regulaminu (P3: > N gosci), zeby oba miejsca nigdy sie nie rozjechaly
    if rules and "security_oc_threshold_guests" in rules:
        cfg["security_oc_from_guests"] = rules["security_oc_threshold_guests"] + 1

    items: list[dict] = []
    notes: list[str] = []

    if guests < cfg["fire_safety_from_guests"]:
        size_class = "do_50"
        items.append(_item("F0", "Brak szczególnych formalności wynikających z liczby gości", False,
                           f"do {cfg['fire_safety_from_guests'] - 1} gości"))
    else:
        size_class = "51_150" if guests < cfg["security_oc_from_guests"] else "od_151"
        items.append(_item("F1", "Zabezpieczenie przeciwpożarowe po stronie organizatora", True,
                           f"od {cfg['fire_safety_from_guests']} gości: instrukcja, drogi ewakuacyjne, sprzęt gaśniczy, osoba odpowiedzialna"))

    if guests >= cfg["security_oc_from_guests"]:
        items.append(_item("F2", "Ochrona wydarzenia i ubezpieczenie OC (reguła P3)", True,
                           f"od {cfg['security_oc_from_guests']} gości; doliczane automatycznie w wycenie"))

    limit = cfg["mass_event_open_air_guests"] if outdoor else cfg["mass_event_building_guests"]
    if guests >= limit:
        size_class = "impreza_masowa"
        if public_event is False:
            items.append(_item("F3", "Impreza masowa: zezwolenie gminy", False,
                               f"liczba gości przekracza próg {limit}, ale wydarzenie jest zamknięte (firmowe): "
                               "status do potwierdzenia z działem prawnym"))
            notes.append("Zamknięty event firmowy może nie podlegać reżimowi imprez masowych: potwierdź z działem prawnym.")
        else:
            items.append(_item("F3", "Impreza masowa: zezwolenie gminy, opinie służb (policja, straż pożarna, medyczna)", True,
                               f"próg {limit} gości ({'plener' if outdoor else 'budynek'})"
                               + ("; nie wiadomo, czy wydarzenie jest publiczne: potwierdź" if public_event is None else ""),
                               f"wniosek min. {cfg['mass_event_application_days']} dni wcześniej"))
    if outdoor is None and guests >= cfg["mass_event_building_guests"]:
        notes.append(f"Nie podano, czy event jest w plenerze: dla plenerów próg imprezy masowej to {cfg['mass_event_open_air_guests']} gości.")
    if not outdoor and cfg["mass_event_building_guests"] <= guests:
        notes.append("Próg w budynku (300) bywa podawany inaczej (np. 500): do potwierdzenia z działem prawnym.")

    if sells_alcohol:
        items.append(_item("F4", "Jednorazowe zezwolenie gminy na sprzedaż alkoholu (jeśli sprzedaż nie odbywa się na koncesji obiektu)", True,
                           "sprzedaż alkoholu na evencie"))
    elif sells_alcohol is None:
        items.append(_item("F4", "Zezwolenie na sprzedaż alkoholu", None, "nie podano, czy będzie sprzedaż alkoholu"))

    if music:
        items.append(_item("F5", "Opłaty za publiczne odtwarzanie muzyki (organizacje zbiorowego zarządzania, np. ZAiKS, STOART)", True,
                           "muzyka na evencie"))
    elif music is None:
        items.append(_item("F5", "Licencje muzyczne", None, "nie podano, czy będzie muzyka"))

    if outdoor:
        notes.append("Plener: zgoda zarządcy terenu i plan awaryjny na pogodę (do potwierdzenia).")

    return {
        "size_class": size_class,
        "guests_count": guests,
        "items": items,
        "mass_event": any(i["code"] == "F3" and i["required"] for i in items),
        "notes": notes,
        "disclaimer": DISCLAIMER,
    }
