"""Generowanie dokumentow oferty (PDF, CSV). Prawdziwe dane osoby kontaktowej sa wstawiane TUTAJ, lokalnie,
a nigdy nie wracaja do modelu. Nazwa pliku wynika wylacznie ze zweryfikowanego tokenu Cn / numeru zapytania (brak path traversal)."""
from __future__ import annotations

import csv
import hashlib
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xml.sax.saxutils import escape

from . import db
from .security import csv_safe

_FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
_FONT, _FONT_BOLD = "DejaVu", "DejaVu-Bold"
_registered = False


def _register_fonts() -> None:
    global _registered
    if not _registered:
        pdfmetrics.registerFont(TTFont(_FONT, str(_FONTS / "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont(_FONT_BOLD, str(_FONTS / "DejaVuSans-Bold.ttf")))
        _registered = True


def _money(x: float) -> str:
    return f"{x:,.2f}".replace(",", " ").replace(".", ",") + " PLN"


BLANK = "." * 40  # puste miejsce do recznego dopisania na wydruku


def _fill(value: object) -> str:
    v = str(value).strip() if value is not None else ""
    return v if v else BLANK


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _out_path(name: str, ext: str) -> Path:
    """Np. C48_1_oferta.pdf; istniejacego pliku nie nadpisuje (kolejne wersje: _2, _3...)."""
    db.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path, n = db.OUTPUT_DIR / f"{name}.{ext}", 2
    while path.exists():
        path, n = db.OUTPUT_DIR / f"{name}_{n}.{ext}", n + 1
    return path


def write_pdf(prep: dict) -> dict:
    """Oferta dla klienta: tylko ceny (bez kosztow wlasnych i marzy)."""
    _register_fonts()
    c, contact = prep["calc"], prep["contact"]
    path = _out_path(f"{prep['file_stem']}_oferta", "pdf")

    ss = getSampleStyleSheet()
    base = ParagraphStyle("base", parent=ss["Normal"], fontName=_FONT, fontSize=9.5, leading=13)
    bold = ParagraphStyle("bold", parent=base, fontName=_FONT_BOLD)
    h1 = ParagraphStyle("h1", parent=base, fontName=_FONT_BOLD, fontSize=18, leading=22, spaceAfter=4)
    banner = ParagraphStyle("banner", parent=bold, textColor=colors.HexColor("#9a3412"), backColor=colors.HexColor("#ffedd5"),
                            borderPadding=6, spaceAfter=10)

    def P(text: str, style=base) -> Paragraph:
        return Paragraph(escape(str(text)), style)

    story = [P("Eventura Sp. z o.o.", bold), P(f"Oferta nr {c['offer_id']}", h1)]
    if prep["status"] != "FINAL":
        story.append(P("WERSJA ROBOCZA: umowa wymaga weryfikacji przez dział prawny. Nie wysyłać klientowi bez zgody.", banner))
    story += [
        P(f"Data wystawienia: {prep['issue_date'].isoformat()}   |   Ważna do: {prep['valid_until'].isoformat()}"),
        Spacer(1, 6 * mm),
        P("Osoba kontaktowa klienta", bold),
        P(f"Firma: {_fill(contact['company'])}"),
        P(f"Imię i nazwisko: {_fill(' '.join(x for x in (contact['first_name'], contact['last_name']) if x))}"),
        P(f"Stanowisko: {_fill(contact['role_title'])}"),
        P(f"E-mail: {_fill(contact['email'])}"),
        P(f"Telefon: {_fill(contact['phone'])}"),
        Spacer(1, 4 * mm),
        P("Wydarzenie", bold),
        P(f"Nazwa: {_fill(prep['event_name'])}"),
        P(f"Data: {_fill(prep['event_date'])}"),
        P(f"Liczba gości: {c['guests_count']}"),
        P(f"Miejsce: {c['venue']['name']}, {c['venue']['city']}"),
    ]
    story.append(P(f"Uwagi: {_fill(prep['notes'])}"))
    story.append(Spacer(1, 5 * mm))

    rows = [[P("Pozycja", bold), P("Cena netto", bold)]]
    for it in c["line_items"]:
        label = it["label"] + (" (obowiązkowe)" if it["mandatory"] else "")
        rows.append([P(label), P(_money(it["price_net"]))])
    rows.append([P("Suma netto przed rabatem", bold), P(_money(c["price_net_before_discount"]), bold)])
    if c["discount_pct"] > 0:
        rows.append([P(f"Rabat {c['discount_pct']:g}%"), P("-" + _money(c["discount_amount"]))])
    rows.append([P("Wartość netto", bold), P(_money(c["net_price"]), bold)])
    rows.append([P(f"VAT {int(c['vat_rate'] * 100)}%"), P(_money(c["vat_amount"]))])
    rows.append([P("Do zapłaty brutto", bold), P(_money(c["gross_price"]), bold)])

    t = Table(rows, colWidths=[115 * mm, 55 * mm])
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story += [t, Spacer(1, 6 * mm),
              P("Oferta nie stanowi rezerwacji sali. Zaliczka 30% przy podpisaniu umowy. Pełne warunki: Warunki współpracy Eventura."),
              P("Oferta przygotowana przy wsparciu systemu AI i zweryfikowana przez handlowca.")]

    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
                      title=f"Oferta {c['offer_id']}", author="Eventura Sp. z o.o.").build(story)
    return {"format": "pdf", "path": str(path), "sha256": _sha256(path)}


def write_contract(prep: dict) -> dict:
    """Projekt umowy do podpisu. Dane, ktorych system nie ma, to kropki do recznego dopisania."""
    _register_fonts()
    c, contact = prep["calc"], prep["contact"]
    number = c["offer_id"].replace("OFR-", "UMW-")
    path = _out_path(f"{prep['file_stem']}_umowa", "pdf")
    base = ParagraphStyle("cbase", fontName=_FONT, fontSize=9.5, leading=14)
    bold = ParagraphStyle("cbold", parent=base, fontName=_FONT_BOLD, spaceBefore=6)
    h1 = ParagraphStyle("ch1", parent=base, fontName=_FONT_BOLD, fontSize=16, leading=20, spaceAfter=8)

    def P(text: str, style=base) -> Paragraph:
        return Paragraph(escape(str(text)), style)

    person = " ".join(x for x in (contact["first_name"], contact["last_name"]) if x)
    story = [
        P(f"Umowa o organizację wydarzenia nr {number}", h1),
        P("PROJEKT DO PODPISU" + ("" if prep["status"] == "FINAL" else ": wymaga jeszcze weryfikacji przez dział prawny"), bold),
        P(f"zawarta dnia {BLANK} w {BLANK} pomiędzy:"),
        P("Eventura Sp. z o.o. (Wykonawca), reprezentowaną przez: " + BLANK),
        P("a"),
        P(f"Firma (Zamawiający): {_fill(contact['company'])}"),
        P(f"Adres: {BLANK}"),
        P(f"NIP: {BLANK}"),
        P(f"Reprezentowana przez: {BLANK}"),
        P(f"Osoba kontaktowa: {_fill(person)}"),
        P(f"E-mail: {_fill(contact['email'])}"),
        P(f"Telefon: {_fill(contact['phone'])}"),
        P("Przedmiot umowy", bold),
        P(f"Organizacja wydarzenia na podstawie oferty {c['offer_id']}."),
        P(f"Nazwa wydarzenia: {_fill(prep['event_name'])}"),
        P(f"Data: {_fill(prep['event_date'])}"),
        P(f"Miejsce: {c['venue']['name']}, {c['venue']['city']}"),
        P(f"Liczba gości: {c['guests_count']}"),
        P("Zakres: " + "; ".join(i["label"] for i in c["line_items"])),
        P("Wynagrodzenie", bold),
        P(f"Netto: {_money(c['net_price'])}, VAT: {_money(c['vat_amount'])}, brutto: {_money(c['gross_price'])}."),
        P("Warunki współpracy", bold),
    ]
    for line in (db.DATA_DIR / "terms.md").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("## "):
            story.append(P(line[3:], bold))
        elif line and not line.startswith(("#", ">")):
            story.append(P(line))
    story += [
        P(f"Uwagi: {_fill(prep['notes'])}"),
        Spacer(1, 18 * mm),
        P(f"Wykonawca: {BLANK}"),
        Spacer(1, 10 * mm),
        P(f"Zamawiający: {BLANK}"),
        Spacer(1, 6 * mm),
        P("Projekt umowy przygotowany przy wsparciu systemu AI; przed podpisaniem sprawdza go człowiek."),
    ]
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
                      title=f"Umowa {number}", author="Eventura Sp. z o.o.").build(story)
    return {"format": "pdf", "path": str(path), "sha256": _sha256(path)}


def write_csv(prep: dict) -> dict:
    """CSV z pozycjami oferty (ceny netto); kazde pole zabezpieczone przed CSV injection."""
    c = prep["calc"]
    path = _out_path(f"{prep['file_stem']}_oferta", "csv")
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["offer_id", "status", "pozycja", "cena_netto_pln"])
        for it in c["line_items"]:
            w.writerow([c["offer_id"], prep["status"], csv_safe(it["label"]), f"{it['price_net']:.2f}"])
        if c["discount_pct"] > 0:
            w.writerow([c["offer_id"], prep["status"], f"Rabat {c['discount_pct']:g}%", f"-{c['discount_amount']:.2f}"])
        w.writerow([c["offer_id"], prep["status"], "Wartosc netto", f"{c['net_price']:.2f}"])
        w.writerow([c["offer_id"], prep["status"], f"VAT {int(c['vat_rate'] * 100)}%", f"{c['vat_amount']:.2f}"])
        w.writerow([c["offer_id"], prep["status"], "Brutto", f"{c['gross_price']:.2f}"])
        w.writerow([c["offer_id"], prep["status"], "Wydarzenie", csv_safe(_fill(prep["event_name"]))])
        w.writerow([c["offer_id"], prep["status"], "Data", _fill(prep["event_date"])])
        w.writerow([c["offer_id"], prep["status"], "Uwagi", csv_safe(_fill(prep["notes"]))])
    return {"format": "csv", "path": str(path), "sha256": _sha256(path)}
