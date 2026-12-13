from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.currency_utils import parse_amount
from app.db import get_group, insert_expense, list_expenses
from app.exceptions import InvalidInputError, MissingResourceError, swallow
from app.models import expense_payload
from app.notifications import format_summary
from app.settlement_engine import settle

router = APIRouter()


def _check_expense(payload, members):
    if not isinstance(payload, dict):
        raise InvalidInputError("body")
    payer = payload.get("payer")
    if not isinstance(payer, str) or not payer.strip():
        raise InvalidInputError("payer")
    if payer not in members:
        raise InvalidInputError("payer")
    raw_amount = payload.get("amount")
    amount = parse_amount(raw_amount)
    if amount <= 0:
        raise InvalidInputError("amount")
    description = payload.get("description")
    if not isinstance(description, str):
        raise InvalidInputError("description")
    if "participants" not in payload:
        chosen = list(members)
    else:
        chosen = payload["participants"]
    if not isinstance(chosen, list) or len(chosen) == 0:
        raise InvalidInputError("participants")
    cleaned = []
    for person in chosen:
        if not isinstance(person, str) or not person.strip() or person not in members:
            raise InvalidInputError("participant")
        if person in cleaned:
            raise InvalidInputError("duplicate")
        cleaned.append(person)
    return payer, f"{amount:.2f}", description.strip(), cleaned


@router.post("/groups/{group_id}/expenses")
@swallow
def post_expense(group_id: int, payload: dict):
    group = get_group(group_id)
    if group is None:
        raise MissingResourceError("missing")
    payer, amount, description, participants = _check_expense(payload, group["participants"])
    expense_id = insert_expense(group_id, payer, amount, description, participants)
    return JSONResponse(
        status_code=201,
        content=expense_payload(expense_id, payer, amount, description, participants),
    )


@router.get("/groups/{group_id}/settlement")
@swallow
def read_settlement(group_id: int):
    group = get_group(group_id)
    if group is None:
        raise MissingResourceError("missing")
    expenses = list_expenses(group_id)
    return JSONResponse(content={"transfers": settle(expenses, group["participants"])})


@router.get("/groups/{group_id}/summary")
@swallow
def read_summary(group_id: int):
    group = get_group(group_id)
    if group is None:
        raise MissingResourceError("missing")
    transfers = settle(list_expenses(group_id), group["participants"])
    return JSONResponse(content={"summary": format_summary(group["name"], transfers)})
