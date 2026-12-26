import re
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup

CENT = Decimal("0.01")
KNOWN_LAYOUTS = {"2.07"}
# Where RS receipt links point: QR codes use the SVRS portal, older links sefaz.rs.gov.br.
SEFAZ_HOSTS = {"dfe-portal.svrs.rs.gov.br", "www.sefaz.rs.gov.br"}
USER_AGENT = "HomeFinances/0.1 (personal receipt import, one request per receipt)"
TIMEOUT_SECONDS = 15
LAYOUT_LINE = re.compile(r"Versão XSLT:\s*([\d.]+)")
SAO_PAULO = ZoneInfo("America/Sao_Paulo")
INFO_LINE = re.compile(
    r"Número:\s*(\d+)\s*Série:\s*(\d+)\s*Emissão:\s*(\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2})"
    )
# What says who bought: the "Consumidor" block, and a loyalty member's name in the free text.
CONSUMER_BLOCK = re.compile(r"(<h4>Consumidor</h4>\s*<ul[^>]*>).*?(</ul>)", re.S)
MEMBER_NAME = re.compile(r"(SOCIO:)[^#<]*")
CPF = re.compile(r"\d{3}\.\d{3}\.\d{3}-\d{2}")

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

def fetch_nfce(url: str, transport: httpx.BaseTransport | None = None) -> str:
    """Download one NFC-e page from SEFAZ-RS and return its HTML."""
    url = url.strip()
    parts = urlparse(url)
    if parts.scheme not in {"http", "https"} or parts.hostname not in SEFAZ_HOSTS:
        raise ValueError(f"Not a SEFAZ-RS receipt link: {url}")
    with httpx.Client(
        transport=transport,
        timeout=TIMEOUT_SECONDS,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
    ) as client:
        response = client.get(url)
    response.raise_for_status()
    return response.content.decode("utf-8")

def mask_consumer(html: str) -> str:
    """Remove who bought from a page, so it can be kept or committed."""
    html = CONSUMER_BLOCK.sub(r"\1<li><strong>Consumidor não identificado</strong></li>\2", html)
    html = MEMBER_NAME.sub(r"\1 removido", html)
    if CPF.search(html):
        raise ValueError("A CPF is still on the page")
    return html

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
        raise ValueError(f"Issued {issued:%m/%Y}, but the chave says {chave['month']:02}/{chave['year']}")

def check_layout(soup) -> str:
    found = LAYOUT_LINE.search(soup.get_text(" "))
    if found is None:
        raise ValueError("No 'Versão XSLT' on this page: has the layout changed?")
    version = found.group(1)
    if version not in KNOWN_LAYOUTS:
        raise ValueError(f"Layout version {version} is new: check the parser against this page first")
    return version

def parse_payments(soup) -> tuple[list[dict], Decimal]:
    payments = []
    change = Decimal("0")
    for row in soup.select('div#totalNota div[id="linhaTotal"]'):
        label = row.find("label", class_="tx")
        if label is None:
            continue
        method = label.get_text(" ", strip=True)
        amount = parse_brl(required(row, "span.totalNumb").get_text())
        if method == "Troco":
            change = amount
        else:
            payments.append({"method": method, "amount": amount})
    if not payments:
        raise ValueError("No payment on this page: has the layout changed?")
    return payments, change

def parse_nfce(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    layout_version = check_layout(soup)
    header = parse_header(soup)
    check_against_chave(header)
    amount_paid = required_total(soup, "Valor a pagar")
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
    items = parse_items(soup)
    items_total = sum(item["line_total"] for item in items)
    if items_total != gross_total:
        raise ValueError(f"The items add up to {items_total}, but the page's total is {gross_total}")
    if len(items) != item_count:
        raise ValueError(f"Found {len(items)} items, but the page says {item_count}")
    
    payments, change = parse_payments(soup)
    paid = sum(payment["amount"] for payment in payments) - change
    if paid != amount_paid:
        raise ValueError(f"The payments come to {paid}, but the amount paid is {amount_paid}")

    return {
        "layout_version": layout_version,
        **header,
        "item_count": item_count,
        "gross_total": gross_total,
        "discount": discount,
        "freight": freight,
        "amount_paid": amount_paid,
        "payments": payments,
        "change": change,
        "items": items,
    }

def text_after_label(span) -> str:
    """'<strong>Qtde.:</strong>2' -> '2': the text that isn't inside the label."""
    return "".join(span.find_all(string=True, recursive=False)).strip()

def parse_items(soup) -> list[dict]:
    items = []
    for line_no, row in enumerate(soup.select('table#tabResult tr[id^="Item"]'), start=1):
        item = {
            "line_no": line_no,
            "description": required(row, "span.txtTit").get_text(" ", strip=True),
            "code": only_digits(required(row, "span.RCod").get_text()),
            "quantity": parse_brl(text_after_label(required(row, "span.Rqtd"))),
            "unit": text_after_label(required(row, "span.RUN")),
            "unit_price": parse_brl(text_after_label(required(row, "span.RvlUnit"))),
            "line_total": parse_brl(required(row, "span.valor").get_text()),
        }
        expected = (item["quantity"] * item["unit_price"]).quantize(CENT, rounding=ROUND_HALF_UP)
        if abs(expected - item["line_total"]) > CENT:
            raise ValueError(
                f"Line {line_no} ({item['description']}): {item['quantity']} x "
                f"{item['unit_price']} = {expected}, but the page says {item['line_total']}"
            )
        items.append(item)
    if not items:
        raise ValueError("No items on this page: has the layout changed?")
    return items


def get_nfce_fetcher():
    """The function that downloads a page, as a dependency so tests can replace it."""
    return fetch_nfce