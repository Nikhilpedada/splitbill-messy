from app.config import currency_label


def format_summary(group_name, transfers):
    currency = currency_label()
    if not transfers:
        return group_name + " is settled"
    bits = [group_name]
    for transfer in transfers:
        bits.append(transfer["from"] + " pays " + transfer["to"] + " " + currency + " " + transfer["amount"])
    return " | ".join(bits)
