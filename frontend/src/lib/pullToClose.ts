/** A panel pulled down by its handle closes if it was pulled far, or flicked:
 * a short pull that was quick. Anything less and it springs back. */
export function pulledShut(distance: number, milliseconds: number): boolean {
  if (distance >= 90) return true
  return distance >= 24 && distance / Math.max(milliseconds, 1) >= 0.5
}
