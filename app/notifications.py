from app.config import currency_label


def format_summary(group_name, transfers):
    currency = currency_label()
    if not transfers:
        return group_name + " is settled"
    bits = [group_name]
    for transfer in transfers:
        text = (
            transfer["from"]
            + " pays "
            + transfer["to"]
            + " "
            + currency
            + " "
            + transfer["amount"]
        )
        bits.append(text)
    return " | ".join(bits)
