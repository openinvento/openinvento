# Bugfix Requirements Document

## Introduction

Issue #229: the Homebox import does not take over the model number and serial number, and the purchase date ends up in an extra text field `purchase_date (text)` instead of the existing global date field `purchase_date`. The cause is in `_builtin_field_values` and `_field_type` in `backend/inventory/import/homebox.py`. All imports from Homebox v0.26 or later with these details are affected. PR #230 already addresses this. This spec serves as the reference for reviewing that PR and is only implemented if the PR is not merged.

## Bug Analysis

### Current Behavior (Defect)

1.1 WHEN a Homebox item has a non-empty `modelNumber` THEN the system does not take over the model number.
1.2 WHEN a Homebox item has a non-empty `serialNumber` THEN the system does not take over the serial number.
1.3 WHEN a Homebox item has a non-empty `purchaseDate` THEN the system creates an extra global text field `purchase_date (text)` with the key `purchase_date-text`.
1.4 WHEN a Homebox item has a non-empty `purchaseDate` THEN the system stores the date as text in the extra field and leaves the global date field `purchase_date` empty.

### Expected Behavior (Correct)

2.1 WHEN a Homebox item has a non-empty `modelNumber` THEN the system SHALL take over the value into a global text field `model_number`.
2.2 WHEN a Homebox item has a non-empty `serialNumber` THEN the system SHALL take over the value into a global field `serial_number` of type `barcode`.
2.3 WHEN a Homebox item has a non-empty `purchaseDate` THEN the system SHALL not create an extra field `purchase_date (text)`.
2.4 WHEN a Homebox item has a non-empty `purchaseDate` THEN the system SHALL store the date in the format `YYYY-MM-DD` in the existing global date field `purchase_date`.

### Unchanged Behavior (Regression Prevention)

3.1 WHEN a Homebox item has a non-empty `manufacturer` THEN the system SHALL CONTINUE TO take over the value into the global text field `manufacturer`.
3.2 WHEN `purchaseDate`, `modelNumber` or `serialNumber` are empty (`""`), `null` or `0` THEN the system SHALL CONTINUE TO create no field value for this detail.
3.3 WHEN a custom Homebox field of type `text`, `number`, `boolean` or `time` is imported THEN the system SHALL CONTINUE TO map it to `text`, `number`, `boolean` or `date`.
3.4 WHEN a custom Homebox field with an unknown type is imported THEN the system SHALL CONTINUE TO create it as `text`.
3.5 WHEN a custom Homebox field has the same key as an existing field of another type THEN the system SHALL CONTINUE TO create a distinguishable field with a type suffix.
3.6 WHEN the same import runs twice THEN the system SHALL CONTINUE TO create no duplicate field values per entry and field.
