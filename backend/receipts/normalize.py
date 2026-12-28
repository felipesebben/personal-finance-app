"""Turns a receipt's printed description into text we can compare and parse."""
import re
import unicodedata


# The empty spot between a letter and a digit, as in "1L" or "X14" 
LETTER_DIGIT_BOUNDARY = re.compile(r"(?<=[A-Z])(?=\d)|(?<=\d)(?=[A-Z])")


def normalize_text(description: str) -> str:
    decomposed = unicodedata.normalize("NFKD", description)
    text = "".join(char for char in decomposed if not unicodedata.combining(char)).upper()
    text = LETTER_DIGIT_BOUNDARY.sub(" ", text)
    return " ".join(text.split())