export interface JournalEntry {
  questId: string
  completedAt: string
  rating: number
  photos: string[]
  note: string
  /** Set when, saving this memory, the person ticked "Also send this to
   * MoodyEat". It means they chose to send it, not that we have it: it is
   * never unset after a failed send, because a lost answer does not prove we
   * hold nothing. Memories saved before this existed do not have it. */
  sentToTeam?: true
}
