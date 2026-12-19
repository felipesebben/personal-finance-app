from decimal import Decimal

from bs4 import BeautifulSoup

def parse_chave(chave: str) -> dict:
    digits = chave.replace(" ", "")
    if len(digits) != 44:
        raise ValueError(f"A chave has 44 digits, got {len(digits)}")
    if not digits.isdigit():
        raise ValueError("A chave must contain only digits")
    total = 0
    for position, digit in enumerate(reversed(digits[:43])):
        total += int(digit) * (2 + position % 8)
    r = total % 11
    if r < 2:
        expected = 0
    else:
        expected = 11 - r
    if expected != int(digits[43]):
        raise ValueError(f"Check digit should be {expected}, the chave has {digits[43]}")
    return {
        "uf":           digits[0:2],
        "year":         2000 + int(digits[2:4]),
        "month":        int(digits[4:6]),
        "cnpj":         digits[6:20],
        "model":        digits[20:22],
        "series":       digits[22:25],
        "number":       digits[25:34],
        "emission_type":digits[34:35],
        "code":         digits[35:43],
        "check_digit":  digits[43],
    }

def parse_brl(text: str) -> Decimal:
    """'1.234,56' -> Decimal('1234.56')"""
    return Decimal(text.strip().replace(".", "").replace(",", "."))

def total_by_label(soup, label_start):
    for row in soup.select('div#totalNota div[id="linhaTotal"]'):
        label = row.find("label")
        if label and label.get_text(strip=True).startswith(label_start):
            return parse_brl(row.find("span", class_="totalNumb").get_text())
    return None

def required_total(soup, label_start):
    value = total_by_label(soup, label_start)
    if value is None:
        raise ValueError(f"No '{label_start}' on this page: has the layout changed?")
    return value

def parse_nfce(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    amount_paid = total_by_label(soup, "Valor a pagar")
    item_count = int(required_total(soup, "Qtd. total de itens"))

    # Optional rows: absent when there is no discount or delivery.
    gross_total = total_by_label(soup, "Valor total")
    if gross_total is None:
        gross_total = amount_paid
    discount = total_by_label(soup, "Descontos")
    if discount is None:
        discount = Decimal("0")
    freight = total_by_label(soup, "Frete")
    if freight is None:
        freight = Decimal("0")

    if gross_total - discount + freight != amount_paid:
        raise ValueError(
            f"Totals don't add up: {gross_total} - {discount} + {freight} != {amount_paid}"
        )

    return {
        "item_count": item_count,
        "gross_total": gross_total,
        "discount": discount,
        "freight": freight,
        "amount_paid": amount_paid,
    }