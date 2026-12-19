import re
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

SAO_PAULO = ZoneInfo("America/Sao_Paulo")
INFO_LINE = re.compile(
    r"Número:\s*(\d+)\s*Série:\s*(\d+)\s*Emissão:\s*(\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2})"
    )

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

def only_digits(text: str) -> str:
    return re.sub(r"\D", "", text)

def required(soup, selector):
    element = soup.select_one(selector)
    if element is None:
        raise ValueError(f"No '{selector}' on this page: has the layout changed?")
    return element

def parse_header(soup):
    store_name = required(soup, "div.txtTopo").get_text(strip=True)

    cnpj_div = next(
        (div for div in soup.select("div.txtCenter div.text") if "CNPJ" in div.get_text()),
        None,
    )
    if cnpj_div is None:
        raise ValueError("No CNPJ in this page: has the layout changed?")
    address_div = cnpj_div.find_next_sibling("div", class_="text")
    parts = [part.strip() for part in address_div.get_text().split(",")]
    parts = [part for part in parts if part]

    info = INFO_LINE.search(required(soup, "#infos").get_text(" ", strip=True))
    if info is None:
        raise ValueError("No 'Número / Série / Emissão' line: has the layout changed?")
    number, series, issued = info.groups()

    return {
        "chave": only_digits(required(soup, "span.chave").get_text()),
        "store_name": store_name,
        "cnpj": only_digits(cnpj_div.get_text()),
        "address": ", ".join(parts),
        "city": parts[-2],
        "state": parts[-1],
        "number": number,
        "series": series,
        "issued_at": datetime.strptime(issued, "%d/%m/%Y %H:%M:%S").replace(tzinfo=SAO_PAULO),
    }

def check_against_chave(header: dict) -> None:
    chave = parse_chave(header["chave"])
    if chave["cnpj"] != header["cnpj"]:
        raise ValueError(f"CNPJ {header['cnpj']}' doesn't match the chave's {chave['cnpj']}")
    if int(chave["number"]) != int(header["number"]):
        raise ValueError(f"Number {header['number']} doesn't match the chave's {chave['number']}")
    if int(chave["series"]) != int(header["series"]):
        raise ValueError(f"Series {header['series']} doesn't match the chave's {chave['series']}")
    issued = header["issued_at"]
    if (chave["year"], chave["month"]) != (issued.year, issued.month):
        raise ValueError(f"Issued {issued:%m%Y}, but the chave says {chave['month']:02}/{chave['year']}")

def parse_nfce(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    header = parse_header(soup)
    check_against_chave(header)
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
        **header,
        "item_count": item_count,
        "gross_total": gross_total,
        "discount": discount,
        "freight": freight,
        "amount_paid": amount_paid,
    }