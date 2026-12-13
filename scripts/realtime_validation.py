"""Run a live API validation with realistic expense data."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.main import create_app


def require_status(response, expected: int) -> dict:
    if response.status_code != expected:
        raise AssertionError(
            f"Expected HTTP {expected}, got {response.status_code}: {response.text}"
        )
    return response.json()


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="splitbill-validation-") as directory:
        database = Path(directory) / "validation.db"
        previous_db = os.environ.get("SPLITBILL_DB")
        os.environ["SPLITBILL_DB"] = str(database)
        try:
            with TestClient(create_app()) as client:
                created = require_status(
                    client.post(
                        "/groups",
                        json={
                            "name": "Friday dinner",
                            "participants": ["Asha", "Dev", "Rhea", "O'Brien"],
                        },
                    ),
                    201,
                )
                group_id = created["id"]

                require_status(
                    client.post(
                        f"/groups/{group_id}/expenses",
                        json={
                            "payer": "Asha",
                            "amount": "100.00",
                            "description": "Dinner",
                            "participants": ["Dev", "Rhea", "Asha"],
                        },
                    ),
                    201,
                )
                require_status(
                    client.post(
                        f"/groups/{group_id}/expenses",
                        json={
                            "payer": "Dev",
                            "amount": "80.00",
                            "description": "Cab home",
                        },
                    ),
                    201,
                )
                require_status(
                    client.post(
                        f"/groups/{group_id}/expenses",
                        json={
                            "payer": "Rhea",
                            "amount": "30.00",
                            "description": "Dessert",
                            "participants": ["Rhea", "Asha"],
                        },
                    ),
                    201,
                )

                before_self_expense = require_status(
                    client.get(f"/groups/{group_id}/settlement"),
                    200,
                )
                require_status(
                    client.post(
                        f"/groups/{group_id}/expenses",
                        json={
                            "payer": "O'Brien",
                            "amount": "10.00",
                            "description": "Coffee",
                            "participants": ["O'Brien"],
                        },
                    ),
                    201,
                )
                after_self_expense = require_status(
                    client.get(f"/groups/{group_id}/settlement"),
                    200,
                )

                expected = {
                    "transfers": [
                        {"from": "O'Brien", "to": "Dev", "amount": "20.00"},
                        {"from": "Rhea", "to": "Dev", "amount": "6.00"},
                        {"from": "Rhea", "to": "Asha", "amount": "32.00"},
                    ]
                }
                if after_self_expense != expected:
                    raise AssertionError(
                        f"Settlement mismatch.\nExpected: {expected}\nActual:   {after_self_expense}"
                    )
                if before_self_expense != after_self_expense:
                    raise AssertionError("A self-only expense changed the settlement.")

                require_status(
                    client.post(
                        f"/groups/{group_id}/expenses",
                        json={
                            "payer": "Asha",
                            "amount": "100",
                            "description": "Bad amount",
                        },
                    ),
                    422,
                )
                require_status(
                    client.post(
                        f"/groups/{group_id}/expenses",
                        json={
                            "payer": "Unknown",
                            "amount": "10.00",
                            "description": "Unknown payer",
                        },
                    ),
                    422,
                )
                require_status(client.get("/groups/999999/settlement"), 404)

                print("PASS: live API validation completed")
                print(f"Group: {created['name']} ({created['participants']})")
                print("Expected settlement:")
                for transfer in expected["transfers"]:
                    print(
                        f"  {transfer['from']} -> {transfer['to']}: "
                        f"₹{transfer['amount']}"
                    )
                print("Actual settlement:")
                for transfer in after_self_expense["transfers"]:
                    print(
                        f"  {transfer['from']} -> {transfer['to']}: "
                        f"₹{transfer['amount']}"
                    )
        finally:
            if previous_db is None:
                os.environ.pop("SPLITBILL_DB", None)
            else:
                os.environ["SPLITBILL_DB"] = previous_db


if __name__ == "__main__":
    main()
