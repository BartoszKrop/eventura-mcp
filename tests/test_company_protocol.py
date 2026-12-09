"""Przez prawdziwy protokol MCP: narzedzia find_company / resolve_case / list_offers i prompty z polem company."""
import json

from test_mcp_protocol import _run, _session_calls, _text  # noqa: E402


def test_new_tools_and_company_field_are_exposed():
    async def calls(s):
        tools = {t.name: t for t in (await s.list_tools()).tools}
        prompts = {p.name: p for p in (await s.list_prompts()).prompts}
        return tools, prompts

    tools, prompts = _run(_session_calls(calls))
    assert {"find_company", "resolve_case", "list_offers"} <= set(tools)
    for name in ("prepare_b2b_offer", "prepare_contract", "discount_request_check", "backup_plan", "large_event_checklist"):
        assert "company" in {a.name for a in prompts[name].arguments}, name


def test_find_company_and_resolve_case_over_protocol():
    async def calls(s):
        await s.call_tool("save_inquiry", {"contact": "C2", "guests_count": 30})
        await s.call_tool("save_inquiry", {"contact": "C2", "guests_count": 90, "event_date": "2027-02-02"})
        return (await s.call_tool("find_company", {"company_name": "nordic logistics sa"}),
                await s.call_tool("resolve_case", {"company": "Nordic Logistics"}),
                await s.call_tool("resolve_case", {"company": "Nordic Logistics", "inquiry_id": "C2_1"}))

    found, many, direct = _run(_session_calls(calls))
    assert json.loads(_text(found))["result"] == "match"
    d = json.loads(_text(many))
    assert d["result"] == "choose" and len(d["options"]) == 2
    assert json.loads(_text(direct))["result"] == "resolved"


def test_prompt_with_company_and_many_cases_asks_before_working():
    async def calls(s):
        await s.call_tool("save_inquiry", {"contact": "C3", "guests_count": 30})
        await s.call_tool("save_inquiry", {"contact": "C3", "guests_count": 90})
        return await s.get_prompt("prepare_b2b_offer", {"company": "BioFarma Polska"})

    text = _run(_session_calls(calls)).messages[0].content.text
    assert "WYBOR SPRAWY WYMAGANY" in text and "C3_1" in text and "C3_2" in text and "zapisano" in text


def test_prompt_with_company_and_one_case_uses_it():
    async def calls(s):
        await s.call_tool("save_inquiry", {"contact": "C4", "city": "Gdańsk", "guests_count": 220})
        return await s.get_prompt("discount_request_check", {"company": "Finverse Bank Digital"})

    text = _run(_session_calls(calls)).messages[0].content.text
    assert "C4_1" in text and "[guests_count]: 220 (z zapytania)" in text and "WYBOR SPRAWY WYMAGANY" not in text


def test_prompt_with_unknown_company_does_not_invent_data():
    async def calls(s):
        return await s.get_prompt("backup_plan", {"company": "Nie Ma Takiej Firmy"})

    text = _run(_session_calls(calls)).messages[0].content.text
    assert "USTALENIE FIRMY" in text and "[guests_count]: (brak - do uzupelnienia)" in text


def test_large_event_checklist_covers_any_size_and_shows_flags():
    async def calls(s):
        await s.call_tool("save_inquiry", {"contact": "C5", "guests_count": 60})
        return await s.get_prompt("large_event_checklist", {"inquiry_id": "C5_1"})

    text = _run(_session_calls(calls)).messages[0].content.text
    assert "formalities" in text and "[guests_count]: 60 (z zapytania)" in text
    assert "[outdoor]" not in text and "[music]" not in text  # flagi usuniete z interfejsu AI
    assert "nie jest wymagana" not in text


def test_email_prompt_asks_find_company_with_domain_before_save():
    async def calls(s):
        return await s.get_prompt("inquiry_from_email", {
            "email_text": "Dzien dobry, zapytanie na 80 osob w Krakowie. Pozdrawiam, Ewa Test, Zenit Media sp. z o.o., ewa@zenit-media.pl"})

    text = _run(_session_calls(calls)).messages[0].content.text
    assert "find_company" in text and "zenit-media.pl" in text and "create_contact" in text
    assert text.index("find_company") < text.index("save_inquiry")


def test_email_prompt_recognized_contact_skips_company_lookup():
    async def calls(s):
        return await s.get_prompt("inquiry_from_email", {"email_text": "Prosimy o wycene, 50 osob.", "contact": "C7"})

    assert "find_company" not in _run(_session_calls(calls)).messages[0].content.text.split("{")[0].split("DANE od klienta")[0]
