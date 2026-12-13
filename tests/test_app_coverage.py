import sqlite3
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app import db
from app.config import currency_label, database_path
from app.currency_utils import as_money, parse_amount, round_rupees, to_float
from app.exceptions import (
    InvalidInputError,
    MissingResourceError,
    swallow,
)
from app.main import create_app
from app.models import expense_payload, group_payload, transfer_payload
from app.notifications import format_summary
from app.routes_expenses import _check_expense
from app.routes_groups import _require_name
from app.settlement_engine import _balance_cents, balances_for, settle


def test_configuration_fallbacks_and_overrides(monkeypatch):
    monkeypatch.delenv("SPLITBILL_DB", raising=False)
    monkeypatch.delenv("DB_PATH", raising=False)
    monkeypatch.delenv("SPLITBILL_CURRENCY", raising=False)
    assert database_path() == "splitbill.db"
    assert currency_label() == "Rs"

    monkeypatch.setenv("DB_PATH", "fallback.db")
    assert database_path() == "fallback.db"
    monkeypatch.setenv("SPLITBILL_DB", "primary.db")
    assert database_path() == "primary.db"
    monkeypatch.setenv("SPLITBILL_CURRENCY", "USD")
    assert currency_label() == "USD"


def test_currency_utils():
    assert parse_amount("12.34") == Decimal("12.34")
    assert to_float("12.34") == 12.34
    assert round_rupees("12.34") == 12.34
    assert as_money("12.34") == "12.34"
    assert as_money(Decimal("12.3")) == "12.30"

    invalid_values = [None, 12, "12", "12.3", "Rs12.00"]
    for value in invalid_values:
        with pytest.raises(InvalidInputError):
            parse_amount(value)

    with pytest.raises(InvalidInputError):
        to_float("9" * 400 + ".00")
    with pytest.raises(InvalidInputError):
        as_money(float("inf"))
    with pytest.raises(InvalidInputError):
        as_money(object())


def test_payload_helpers():
    assert group_payload(1, "Dinner", ["Asha"]) == {
        "id": 1,
        "name": "Dinner",
        "participants": ["Asha"],
    }
    assert expense_payload(2, "Asha", "10.00", "Cab", ["Asha"]) == {
        "id": 2,
        "payer": "Asha",
        "amount": "10.00",
        "description": "Cab",
        "participants": ["Asha"],
    }
    assert transfer_payload("Asha", "Dev", "10.00") == {
        "from": "Asha",
        "to": "Dev",
        "amount": "10.00",
    }


def test_exception_decorator():
    @swallow
    def success():
        return "ok"

    @swallow
    def missing():
        raise MissingResourceError("missing")

    @swallow
    def invalid():
        raise InvalidInputError("invalid")

    assert success() == "ok"
    assert missing().status_code == 404
    assert invalid().status_code == 422


def test_database_functions(tmp_path, monkeypatch):
    monkeypatch.setenv("SPLITBILL_DB", str(tmp_path / "coverage.db"))
    group_id = db.insert_group("Dinner", ["Asha", "Dev"])
    assert db.get_group(group_id) == {
        "id": group_id,
        "name": "Dinner",
        "participants": ["Asha", "Dev"],
    }
    assert db.get_group(999) is None
    assert db.list_expenses(group_id) == []

    expense_id = db.insert_expense(
        group_id,
        "Asha",
        "10.00",
        "Cab",
        ["Asha", "Dev"],
    )
    assert expense_id > 0
    assert db.list_expenses(group_id)[0]["participants"] == ["Asha", "Dev"]


def test_get_conn_closes_when_schema_creation_fails(monkeypatch):
    class BrokenConnection:
        row_factory = None

        def __init__(self):
            self.closed = False

        def execute(self, _statement):
            raise sqlite3.OperationalError("broken schema")

        def close(self):
            self.closed = True

    connection = BrokenConnection()
    monkeypatch.setattr(db.sqlite3, "connect", lambda _path: connection)
    with pytest.raises(sqlite3.OperationalError):
        db.get_conn()
    assert connection.closed


def test_group_validation():
    with pytest.raises(InvalidInputError):
        _require_name([])
    with pytest.raises(InvalidInputError):
        _require_name({"name": "", "participants": ["Asha"]})
    with pytest.raises(InvalidInputError):
        _require_name({"name": "Dinner", "participants": []})
    with pytest.raises(InvalidInputError):
        _require_name({"name": "Dinner", "participants": [" "]})
    with pytest.raises(InvalidInputError):
        _require_name({"name": "Dinner", "participants": ["Asha", "Asha"]})
    assert _require_name({"name": "Dinner", "participants": ["Asha"]}) == (
        "Dinner",
        ["Asha"],
    )


def test_expense_validation():
    members = ["Asha", "Dev"]
    with pytest.raises(InvalidInputError):
        _check_expense([], members)
    with pytest.raises(InvalidInputError):
        _check_expense({"payer": " ", "amount": "10.00"}, members)
    with pytest.raises(InvalidInputError):
        _check_expense(
            {"payer": "Unknown", "amount": "10.00"},
            members,
        )
    with pytest.raises(InvalidInputError):
        _check_expense(
            {"payer": "Asha", "amount": "0.00", "description": "Cab"},
            members,
        )
    with pytest.raises(InvalidInputError):
        _check_expense({"payer": "Asha", "amount": "10.00"}, members)
    with pytest.raises(InvalidInputError):
        _check_expense(
            {
                "payer": "Asha",
                "amount": "10.00",
                "description": "Cab",
                "participants": [],
            },
            members,
        )
    with pytest.raises(InvalidInputError):
        _check_expense(
            {
                "payer": "Asha",
                "amount": "10.00",
                "description": "Cab",
                "participants": [" "],
            },
            members,
        )
    with pytest.raises(InvalidInputError):
        _check_expense(
            {
                "payer": "Asha",
                "amount": "10.00",
                "description": "Cab",
                "participants": ["Asha", "Asha"],
            },
            members,
        )
    assert _check_expense(
        {"payer": "Asha", "amount": "10.00", "description": "Cab"},
        members,
    ) == ("Asha", "10.00", "Cab", members)


def test_settlement_engine():
    expenses = [
        {
            "payer": "Asha",
            "amount": "100.00",
            "participants": ["Dev", "Rhea", "Asha"],
        },
        {
            "payer": "Dev",
            "amount": "80.00",
            "participants": ["Asha", "Dev", "Rhea", "O'Brien"],
        },
        {
            "payer": "Rhea",
            "amount": "30.00",
            "participants": ["Rhea", "Asha"],
        },
    ]
    members = ["Asha", "Dev", "Rhea", "O'Brien"]
    assert balances_for(expenses, members) == {
        "Asha": 32.0,
        "Dev": 26.0,
        "Rhea": -38.0,
        "O'Brien": -20.0,
    }
    assert settle(expenses, members) == [
        {"from": "O'Brien", "to": "Dev", "amount": "20.00"},
        {"from": "Rhea", "to": "Dev", "amount": "6.00"},
        {"from": "Rhea", "to": "Asha", "amount": "32.00"},
    ]
    assert settle([], members) == []
    assert _balance_cents(
        [
            {
                "payer": "Asha",
                "amount": "1.01",
                "participants": ["Asha", "Dev", "Rhea"],
            }
        ],
        members,
    ) == {
        "Asha": 0,
        "Dev": 0,
        "Rhea": 0,
        "O'Brien": 0,
    }


def test_summary_and_routes(tmp_path, monkeypatch):
    monkeypatch.setenv("SPLITBILL_DB", str(tmp_path / "routes.db"))
    monkeypatch.setenv("SPLITBILL_CURRENCY", "USD")
    client = TestClient(create_app())

    created = client.post(
        "/groups",
        json={"name": "Dinner", "participants": ["Asha", "Dev"]},
    )
    assert created.status_code == 201
    group_id = created.json()["id"]
    assert client.get(f"/groups/{group_id}").status_code == 200
    assert client.get("/groups/999").status_code == 404
    assert client.post("/groups", json={"name": " ", "participants": ["Asha"]}).status_code == 422

    expense = client.post(
        f"/groups/{group_id}/expenses",
        json={"payer": "Asha", "amount": "10.00", "description": "Cab"},
    )
    assert expense.status_code == 201
    assert client.get(f"/groups/{group_id}/settlement").status_code == 200
    assert client.get(f"/groups/{group_id}/summary").json()["summary"] == (
        "Dinner | Dev pays Asha USD 5.00"
    )
    assert client.get("/groups/999/settlement").status_code == 404
    assert client.get("/groups/999/summary").status_code == 404
    assert client.post("/groups/999/expenses", json={}).status_code == 404

    assert format_summary("Dinner", []) == "Dinner is settled"
    assert format_summary("Dinner", [{"from": "Dev", "to": "Asha", "amount": "5.00"}]) == (
        "Dinner | Dev pays Asha USD 5.00"
    )
