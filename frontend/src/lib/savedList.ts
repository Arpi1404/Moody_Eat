// The saved list as plain data, so the rules can be tested without React.

/** The list with the entry saved as `oldId` swapped for `quest`: in the same
 * place and with the same saved date, so a plan that was redrawn on its page
 * is still the one that opens from Saved. Null when `oldId` is not saved. */
export function replaceInList<T extends { id: string; saved_at: string }>(
  list: T[],
  oldId: string,
  quest: Omit<T, 'saved_at'>,
): { next: T[]; previous: T } | null {
  const at = list.findIndex((q) => q.id === oldId)
  if (at < 0) return null
  const previous = list[at]
  const entry = { ...quest, saved_at: previous.saved_at } as T
  const next: T[] = []
  list.forEach((q, i) => {
    if (i === at) next.push(entry)
    // The new plan saved twice would show twice.
    else if (q.id !== quest.id) next.push(q)
  })
  return { next, previous }
}
