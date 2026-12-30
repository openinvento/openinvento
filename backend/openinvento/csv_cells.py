"""Texts in CSV files that people open in a spreadsheet."""

_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r", "\n")


def defused(text):
    """The text with an apostrophe in front if a spreadsheet would take it for a formula.

    Only for texts that members entered. A number can start with a minus sign.
    """
    # Some programs also look behind spaces.
    return f"'{text}" if text.startswith(_FORMULA_STARTS) or text.lstrip().startswith(_FORMULA_STARTS) else text
