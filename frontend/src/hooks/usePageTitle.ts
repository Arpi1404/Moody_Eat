import { useEffect } from 'react'

const DEFAULT_TITLE = document.title

/** Names the browser tab while a page is open.
 *
 * Only ever fixed words: the analytics tool sends the tab's title with each
 * page view, so a quest's own title, which can name an area somebody typed,
 * must not go here. */
export function usePageTitle(title: string): void {
  useEffect(() => {
    document.title = `${title} · MoodyEat`
    return () => {
      document.title = DEFAULT_TITLE
    }
  }, [title])
}
