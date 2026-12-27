/** The due date of a loan, the chosen day written as midnight UTC. In local time it can be the day before. */
export function formatDueDate(language: string, dueAt: string) {
  return new Intl.DateTimeFormat(language, { dateStyle: "medium", timeZone: "UTC" }).format(new Date(dueAt))
}
