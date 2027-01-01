"""The rule for low stock, shared by the API and the notifications."""

MINIMUM_QUANTITY_KEY = "minimum_quantity"


def minimum_quantity(entry):
    """The minimum quantity of an article, or None when it has none or the value is not a number."""
    for field_value in entry.field_values.all():
        if field_value.field.key == MINIMUM_QUANTITY_KEY:
            value = field_value.value
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return None
            return value
    return None


def is_low_stock(entry):
    """Whether an article with stock tracking has no more than its minimum quantity left."""
    if entry.type != "article" or not entry.stock_tracking:
        return False
    minimum = minimum_quantity(entry)
    return minimum is not None and entry.quantity <= minimum
