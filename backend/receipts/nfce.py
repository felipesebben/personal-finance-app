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