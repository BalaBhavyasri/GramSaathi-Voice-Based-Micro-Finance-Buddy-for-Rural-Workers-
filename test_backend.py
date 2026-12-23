"""Verification tests for GramSaathi v2: Auth, Multi-User Isolation, 13-Language NLP, Finance Math."""

from fastapi.testclient import TestClient

import app as backend
from finance_engine import calculate_micro_investment, compare_loans
from nlp_parser import parse_voice_utterance


def test_nlp():
    cases = [
        ("Aaj 500 rupees kaam mila", "income", 500),
        ("आज 500 रुपये मिले", "income", 500),
        ("Aaj paanch sau rupaye mile", "income", 500),
        ("Innikku 500 roobai kidaichathu", "income", 500),
        ("Ee roju 500 rupayalu vachayi", "income", 500),
        ("ಇಂದು 500 ರೂಪಾಯಿ ಸಿಕ್ಕಿದೆ", "income", 500),
        ("ഇന്ന് 500 രൂപ കിട്ടി", "income", 500),
        ("আজ 500 টাকা পেয়েছি", "income", 500),
        ("આજે 500 રૂપિયા મળ્યા", "income", 500),
        ("Hoy gané 500", "income", 500),
        ("J'ai gagné 500 aujourd'hui", "income", 500),
        ("كسبت 500 اليوم", "income", 500),
        ("Leo nilipata 500", "income", 500),
        ("Paise ki zarurat hai", "emergency", None),
        ("Necesito dinero urgente", "emergency", None),
        ("Cycle kharidni hai", "goal", 4500),
        ("Mudra loan milega kya?", "loan", None),
        ("Mera financial health score kitna hai", "score", None),
    ]
    for text, expected_intent, expected_amt in cases:
        res = parse_voice_utterance(text)
        assert res["intent"] == expected_intent, f"Failed intent for {text}: got {res}"
        if expected_amt is not None:
            assert res["amount"] == expected_amt, f"Failed amount for {text}: got {res}"
    print("[PASS] NLP parser passed all", len(cases), "Indian + International test cases")


def test_finance_math():
    calc = calculate_micro_investment(500, 1.6)
    assert calc["invested"] == 8.0 and calc["remaining"] == 492.0
    comp = compare_loans(10000, 12, 48.0, 8.0, "simple")
    assert comp["interest_saved"] == 4000.0
    print("[PASS] Finance math verified (₹500->₹8, ₹10k 48% vs 8% -> ₹4,000 saved)")


def test_auth_and_isolation():
    backend.init_db(force_reset=True)
    client = TestClient(backend.app)

    # Unauthenticated access rejected
    assert client.get("/api/dashboard").status_code == 401

    # User A registers fresh (NO random family!)
    reg_a = client.post("/api/auth/register", json={
        "name": "Ananya Reddy",
        "phone": "9000011111",
        "pin": "1234",
        "occupation": "Tailor / Handicraft",
        "village": "Nellore",
        "group_name": "Reddy Family",
        "language": "te",
        "invest_rate": 1.6,
        "include_sample_history": False,
    })
    assert reg_a.status_code == 200, reg_a.text
    tok_a = {"X-Session-Token": reg_a.json()["token"]}

    dash_a = client.get("/api/dashboard", headers=tok_a).json()
    assert len(dash_a["family"]["members"]) == 1, "New user should have ONLY themselves!"
    assert dash_a["summary"]["wallet"]["total_savings"] == 0.0
    assert dash_a["family"]["group_name"] == "Reddy Family"

    # Ananya records ₹500 and adds her own family member
    inc_a = client.post("/api/income", headers=tok_a, json={
        "income_amount": 500,
        "transcript": "Ee roju 500 rupayalu vachayi",
        "language": "te",
    }).json()
    assert inc_a["calculation"]["invested"] == 8.0
    client.post("/api/members", headers=tok_a, json={"name": "Suresh Reddy", "role": "Husband"})

    # User B registers separately — must NOT see Ananya's family or savings
    reg_b = client.post("/api/auth/register", json={
        "name": "Carlos Ruiz",
        "phone": "9000022222",
        "pin": "5678",
        "occupation": "Farmer / Agriculture",
        "language": "es",
        "include_sample_history": False,
    })
    assert reg_b.status_code == 200
    tok_b = {"X-Session-Token": reg_b.json()["token"]}
    dash_b = client.get("/api/dashboard", headers=tok_b).json()
    assert len(dash_b["family"]["members"]) == 1
    assert dash_b["family"]["members"][0]["name"] == "Carlos Ruiz"
    assert dash_b["summary"]["wallet"]["total_savings"] == 0.0

    # Login verification & logout
    login_a = client.post("/api/auth/login", json={"phone": "9000011111", "pin": "1234"})
    assert login_a.status_code == 200
    assert client.post("/api/auth/login", json={"phone": "9000011111", "pin": "0000"}).status_code == 401

    # Demo sandbox works separately
    demo = client.post("/api/auth/demo")
    assert demo.status_code == 200
    tok_d = {"X-Session-Token": demo.json()["token"]}
    dash_d = client.get("/api/dashboard", headers=tok_d).json()
    assert dash_d["summary"]["wallet"]["total_savings"] > 0

    # Reset DB cleanly so user starts fresh on Login/Register screen!
    backend.init_db(force_reset=True)
    print("[PASS] Multi-user registration, login, PIN security, and data isolation verified!")


if __name__ == "__main__":
    test_nlp()
    test_finance_math()
    test_auth_and_isolation()
