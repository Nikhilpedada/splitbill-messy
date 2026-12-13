import os
import sys
import tempfile

from fastapi.testclient import TestClient

from app.main import create_app


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    previous_db = os.environ.get("SPLITBILL_DB")
    try:
        with tempfile.TemporaryDirectory(prefix="splitbill-") as directory:
            os.environ["SPLITBILL_DB"] = os.path.join(directory, "demo.db")
            with TestClient(create_app()) as client:
                created = client.post(
                    "/groups",
                    json={"name": "Friday dinner", "participants": ["Dev", "Rhea", "Asha"]},
                )
                group_id = created.json()["id"]
                client.post(
                    f"/groups/{group_id}/expenses",
                    json={
                        "payer": "Asha",
                        "amount": "100.00",
                        "description": "dinner",
                        "participants": ["Dev", "Rhea", "Asha"],
                    },
                )
                settlement = client.get(f"/groups/{group_id}/settlement").json()
    finally:
        if previous_db is None:
            os.environ.pop("SPLITBILL_DB", None)
        else:
            os.environ["SPLITBILL_DB"] = previous_db
    print("Asha paid ₹100.00 for dinner. Dev is listed first, so Dev should owe ₹34.00.")
    for transfer in settlement["transfers"]:
        print(f"{transfer['from']} pays {transfer['to']} ₹{transfer['amount']}")


if __name__ == "__main__":
    main()
