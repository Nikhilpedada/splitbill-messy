from app.currency_utils import parse_amount


def _balance_cents(expenses, members):
    balances = {member: 0 for member in members}
    for expense in expenses:
        amount = parse_amount(expense["amount"])
        numerator, denominator = amount.as_integer_ratio()
        amount_cents = numerator * 100 // denominator
        participants = expense["participants"] or list(members)
        whole_rupees, paise = divmod(amount_cents, 100)
        base_share, rupee_remainder = divmod(whole_rupees, len(participants))
        paise_share, paise_remainder = divmod(paise, len(participants))
        balances[expense["payer"]] += amount_cents
        for index, person in enumerate(participants):
            share = base_share * 100 + paise_share
            if index < rupee_remainder:
                share += 100
            if index < paise_remainder:
                share += 1
            balances[person] -= share
    return balances


def balances_for(expenses, members):
    return {name: cents / 100 for name, cents in _balance_cents(expenses, members).items()}


def settle(expenses, members):
    balances = _balance_cents(expenses, members)
    debtors = sorted(
        ((-cents, name) for name, cents in balances.items() if cents < 0)
    )
    creditors = sorted(
        ((cents, name) for name, cents in balances.items() if cents > 0)
    )
    transfers = []
    i = 0
    j = 0
    while i < len(debtors) and j < len(creditors):
        owed, debtor = debtors[i]
        due, creditor = creditors[j]
        paid = min(owed, due)
        rupees, paise = divmod(paid, 100)
        rendered = f"{rupees}.{paise:02d}"
        transfers.append({"from": debtor, "to": creditor, "amount": rendered})
        owed -= paid
        due -= paid
        debtors[i] = (owed, debtor)
        creditors[j] = (due, creditor)
        if owed <= 0:
            i += 1
        if due <= 0:
            j += 1
    return transfers
