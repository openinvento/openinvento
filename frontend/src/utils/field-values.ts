import type { CategoryField } from "@/utils/api/inventory"

// Not the key of the field: a field of the category and a global one can have the same.

/** The name of the input that holds the value of a field. */
export const fieldInputName = (field: CategoryField) => `custom_${field.uuid}`

/** The name of the switch for the reminder of a date field. */
export const reminderInputName = (field: CategoryField) => `notify_date_${field.uuid}`
