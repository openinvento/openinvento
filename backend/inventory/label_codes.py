"""Label codes: short, fixed, instance-wide codes for printed labels.

A label code is 8 characters of Crockford Base32: 7 random ones and a Luhn mod 32 check character, so a
mistyped code is rejected instead of opening another entry. Unlike the editable identifier it never changes,
and it doesn't depend on the inventory, so a label keeps working after a rename or a move.
"""

import secrets

from django.db import IntegrityError, transaction

from .models import CODE_CHARACTERS, Label, LabelCodeGrouping

LABEL_CODE_LENGTH = 8
RANDOM_LENGTH = LABEL_CODE_LENGTH - 1  # About 34 billion combinations.
MAX_ATTEMPTS = 10

# Crockford Base32 decoding: letters that look like digits are read as those digits.
ALIASES = str.maketrans({"O": "0", "I": "1", "L": "1"})
# What people type between the groups of a code.
SEPARATORS = str.maketrans("", "", "- ")

GROUPINGS = {
    LabelCodeGrouping.GROUPS_OF_FOUR: (4, 4),
    LabelCodeGrouping.GROUPS_OF_TWO: (2, 2, 2, 2),
    LabelCodeGrouping.NONE: (8,),
}
DEFAULT_GROUPING = LabelCodeGrouping.GROUPS_OF_FOUR


def check_character(payload: str) -> str:
    """The Luhn mod 32 check character for a payload of CODE_CHARACTERS."""
    base = len(CODE_CHARACTERS)
    total = 0
    # Every second character from the right, starting with the rightmost, is doubled.
    for position, character in enumerate(reversed(payload)):
        value = CODE_CHARACTERS.index(character) * (2 if position % 2 == 0 else 1)
        total += value // base + value % base
    return CODE_CHARACTERS[(base - total % base) % base]


def is_valid_label_code(code: str) -> bool:
    return (
        len(code) == LABEL_CODE_LENGTH
        and all(character in CODE_CHARACTERS for character in code)
        and check_character(code[:-1]) == code[-1]
    )


def normalize_label_code(value: str) -> str | None:
    """The label code a person typed or scanned, or None if it isn't one.

    Accepts lowercase, the separators of the grouped form and the letters Crockford reads as digits.
    """
    code = value.strip().upper().translate(SEPARATORS).translate(ALIASES)
    return code if is_valid_label_code(code) else None


def generate_label_code() -> str:
    payload = "".join(secrets.choice(CODE_CHARACTERS) for _ in range(RANDOM_LENGTH))
    return payload + check_character(payload)


def format_label_code(code: str, grouping: str) -> str:
    """The code as printed next to the QR code. Presentation only: scans always contain the bare code."""
    parts = []
    start = 0
    for size in GROUPINGS.get(grouping, GROUPINGS[DEFAULT_GROUPING]):
        parts.append(code[start:start + size])
        start += size
    return "-".join(parts)


def get_or_create_label(entry) -> Label:
    """The entry's label, created with a new code on first use. Once created, the code never changes.

    Safe against concurrent print jobs: the unique entry makes a second insert fail, and the label of the
    job that won is returned. A taken code is retried with a new one. The returned label is also cached as
    entry.label, so code that reads entry.label afterwards never sees a code that wasn't saved.
    """
    label = Label.objects.filter(entry=entry).first()
    for _ in range(MAX_ATTEMPTS):
        if label is not None:
            break
        code = generate_label_code()
        try:
            with transaction.atomic():
                # By id, so a failed insert never leaves its unsaved label in the entry's relation cache.
                label = Label.objects.create(entry_id=entry.pk, code=code)
        except IntegrityError:
            label = Label.objects.filter(entry=entry).first()
    if label is None:
        raise RuntimeError("Could not find a free label code.")
    entry.label = label
    return label
