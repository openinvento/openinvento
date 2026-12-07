# Bugfix Design

## Overview

The built-in Homebox details are appended to the custom fields as pseudo fields in `_builtin_field_values`. Two bugs prevent them from being taken over correctly. First, `modelNumber` and `serialNumber` are missing from the mapping. Second, the function passes the type `date`, which `_field_type` doesn't know and maps to `text`. The type then conflicts with the default field `purchase_date` (type `date`), and the code for type conflicts creates `purchase_date (text)`.

The fix is small and stays inside the importer. It changes neither models nor migrations.

## Glossary

- **Bug_Condition (C)**: A Homebox item has a non-empty value in `modelNumber`, `serialNumber` or `purchaseDate`.
- **Property (P)**: The value ends up in the matching global field with an OpenInvento type (`model_number` text, `serial_number` barcode, `purchase_date` date), without an extra field.
- **Preservation**: All other input, especially `manufacturer` and custom fields, behaves as before.
- **Pseudo field**: An item from `_builtin_field_values` that is processed like a custom Homebox field.

## Bug Details

### Bug Condition

```text
isBugCondition(details) :=
     details.modelNumber  not in (None, "", 0)
  OR details.serialNumber not in (None, "", 0)
  OR details.purchaseDate not in (None, "", 0)
```

### Examples

| Input | Today | Expected |
| --- | --- | --- |
| `modelNumber: "GSR 12V"` | no value | `model_number = "GSR 12V"` |
| `serialNumber: "SN123"` | no value | `serial_number = "SN123"` (barcode) |
| `purchaseDate: "2024-05-01T00:00:00Z"` | `purchase_date-text = "2024-05-01T00:00:00Z"` | `purchase_date = "2024-05-01"` |
| `purchaseDate: ""` | no value | no value (unchanged) |

## Expected Behavior

### Preservation Requirements

- `manufacturer` keeps going into the global text field `manufacturer` (3.1).
- Empty values are skipped (3.2).
- The type mapping of custom fields stays the same, unknown types become `text` (3.3, 3.4).
- The conflict path with a type suffix stays for custom fields (3.5).
- `update_or_create` prevents duplicate values (3.6).

## Hypothesized Root Cause

1. **Missing mapping**: `names` in `_builtin_field_values` only contains `manufacturer` and `purchaseDate`.
2. **Unknown type**: `_field_type` maps `date` (and `barcode`) to `text`, because its table only knows Homebox types.
3. **Reading the value**: `_entity_field_value` treats `date` like text and does not shorten timestamps to `YYYY-MM-DD`.

## Fix Implementation

- Pseudo fields get a marker `"builtin": True` and an OpenInvento type.
- For `builtin` fields, `_field_type` returns the type unchanged if it is in `CategoryField.FIELD_TYPES`.
- `_entity_field_value` shortens values of type `date` to the first 10 characters, as for `time`.
- `names` is extended:

```python
names = {
    "manufacturer": ("manufacturer", "manufacturer", "text"),
    "modelNumber": ("model_number", "model_number", "text"),
    "serialNumber": ("serial_number", "serial_number", "barcode"),
    "purchaseDate": ("purchase_date", "purchase_date", "date"),
}
```

`serial_number` exists as a field only in the default category Electronics. The import creates the global field `serial_number` (empty category) if it is missing. The existing lookup in `_prepare_custom_fields` already filters on `category__isnull=True`, so it does not collide with the category field.

### API contract

The import endpoint keeps its path, parameters, permissions and error codes. It accepts sessions and API keys as before. Only the stored result changes: model number, serial number and purchase date of a Homebox item are now imported instead of being dropped. Invalid dates are skipped without an error. The fix adds no endpoint and no error code. IPv6 does not apply, because the fix does not touch network code.

## Correctness Properties

**Property 1: Bug Condition - Built-in details end up in the right field**

_For any_ Homebox item where `isBugCondition` holds, the import SHALL store every non-empty value in the matching global field with an OpenInvento type and SHALL not create a field with the key `purchase_date-text`.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4**

**Property 2: Preservation - Other input unchanged**

_For any_ Homebox item where `isBugCondition` does not hold, the import SHALL create the same fields and values as the unfixed code.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6**

Both properties are checked with Hypothesis (at least 100 examples) over generated Homebox responses.

## Error Handling

Invalid date values (not in the format `YYYY-MM-DD` after shortening) are skipped instead of being stored as text. The rest of the import continues.

## Testing Strategy

Tests first, then the full backend suite (`python manage.py test`), `ruff check` and `bandit`. External calls to Homebox are replaced with `unittest.mock`. There are no tests for the importer today.

### Exploratory Fix Checking

A test with a mocked Homebox response and the values from the example table. It fails on the unfixed code (missing values, field `purchase_date-text`).

### Preservation Checking

Tests that pass on the unfixed code: `manufacturer`, empty values, the type mapping of custom fields, the type conflict with suffix and a repeated import.
