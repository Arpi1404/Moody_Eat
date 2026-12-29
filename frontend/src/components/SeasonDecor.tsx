import { useLayoutEffect, useRef, type CSSProperties } from 'react'
import { useLocation } from 'react-router-dom'
import { isGiftPath } from '../lib/gift'
import { activeSeason } from '../lib/season'
import { isVotePath } from '../lib/vote'
import '../season.css'

// left (%), size (px), opacity, seconds per fall, delay (s), sway (px), near.
// Written out rather than random, so every render draws the same sky. Phones
// show the first 34: spread across the width, a good share of them down the
// side margins, which is the sky a phone shows beside the plan card.
const FLAKES: [number, number, number, number, number, number, boolean][] = [
  [1, 5, 0.75, 19, -1.7, 11, false],
  [9, 2, 0.45, 28, -19.8, -12, false],
  [43, 10, 0.9, 13, -4.2, 14, true],
  [95, 4, 0.8, 17, -16, -8, false],
  [77, 3, 0.5, 34, -19.1, 9, false],
  [28, 5, 0.75, 21, -3.8, -14, false],
  [4, 2, 0.45, 26, -20.8, 8, false],
  [62, 10, 0.9, 15, -6.2, -9, true],
  [13, 4, 0.8, 19, -0.7, 11, false],
  [93, 3, 0.5, 28, -18.3, -12, false],
  [47, 5, 0.75, 24, -6.5, 9, false],
  [81, 7, 0.9, 12, -10.7, -11, true],
  [2, 5, 0.85, 20, -10.1, 12, false],
  [32, 2, 0.55, 31, -3.9, -14, false],
  [66, 5, 0.75, 17, -12.6, 8, false],
  [96, 8, 0.9, 14, -5, -12, true],
  [17, 2, 0.45, 31, -30.3, 14, false],
  [51, 5, 0.85, 17, -10.1, -8, false],
  [6, 2, 0.55, 34, -7.3, 9, false],
  [85, 8, 0.9, 12, -10, -11, true],
  [36, 5, 0.75, 17, -7.7, 8, false],
  [94, 2, 0.45, 34, -2.3, -9, false],
  [70, 5, 0.85, 19, -13, 11, false],
  [20, 2, 0.55, 28, -8.5, -12, false],
  [3, 8, 0.9, 13, -12, 14, true],
  [55, 5, 0.75, 19, -10.3, -11, false],
  [89, 2, 0.45, 28, -4.4, 12, false],
  [95, 5, 0.85, 21, -16.3, -14, false],
  [39, 9, 0.9, 11, -4.3, 8, true],
  [74, 5, 0.75, 24, -0.3, -9, false],
  [5, 3, 0.5, 31, -19.6, 14, false],
  [24, 4, 0.7, 17, -4.2, -8, false],
  [58, 10, 0.9, 15, -13, 9, true],
  [93, 2, 0.55, 29, -14.1, -11, false],
  [3, 5, 0.75, 20, -2.1, 12, false],
  [39, 5, 0.75, 24, -17.3, -9, false],
  [74, 7, 0.9, 12, -4.1, 11, true],
  [10, 5, 0.85, 20, -19.1, -12, false],
  [46, 2, 0.55, 31, -17.8, 14, false],
  [81, 5, 0.75, 17, -3.3, -8, false],
  [17, 3, 0.5, 28, -22.7, 12, false],
  [53, 7, 0.9, 13, -5.6, -14, true],
  [88, 5, 0.85, 17, -0.8, 8, false],
  [24, 2, 0.55, 34, -22.6, -9, false],
  [60, 5, 0.75, 19, -5.4, 11, false],
  [95, 8, 0.9, 11, -9.9, -8, true],
  [31, 4, 0.7, 24, -12.5, 9, false],
  [67, 3, 0.6, 29, -4, -11, false],
]

/** The backdrop behind the home page's hero: sky, moon, forest, sleigh, lights,
 * tree, reindeer, snow and a drift, back to front. season.css hides it until
 * the page is found to have a hero, so the hero's light text can never appear
 * without the dark colour behind it. Scrolled out of view, everything in it
 * stands still. */
export function SeasonDecor() {
  const { pathname } = useLocation()
  const scene = useRef<HTMLDivElement>(null)

  useLayoutEffect(() => {
    const element = scene.current
    const hero = document.querySelector('.home-hero')
    const { dataset } = document.documentElement
    if (!element || !hero) {
      delete dataset.seasonScene
      return
    }
    const deck = hero.querySelector('.quest-deck')
    const card = hero.querySelector<HTMLElement>('.quest-deck-card')
    const measure = () => {
      const bottom = hero.getBoundingClientRect().bottom + window.scrollY
      element.style.setProperty('--season-hero-bottom', `${Math.round(bottom)}px`)
      if (!deck || !card) return
      // offsetTop, because a card on its way in is not in its place yet.
      const cards = deck.getBoundingClientRect().top + window.scrollY + card.offsetTop
      element.style.setProperty('--season-cards-top', `${Math.round(cards)}px`)
    }
    dataset.seasonScene = 'on'
    measure()
    const observer =
      typeof ResizeObserver !== 'undefined' ? new ResizeObserver(measure) : null
    observer?.observe(hero)
    const watcher =
      typeof IntersectionObserver !== 'undefined'
        ? new IntersectionObserver((entries) => {
            if (entries[entries.length - 1].isIntersecting) delete dataset.seasonRest
            else dataset.seasonRest = 'on'
          })
        : null
    watcher?.observe(element)
    return () => {
      observer?.disconnect()
      watcher?.disconnect()
      delete dataset.seasonScene
      delete dataset.seasonRest
    }
  }, [pathname])

  // A present is its own page, and so is a vote: no sky behind them.
  if (activeSeason() !== 'christmas' || isGiftPath(pathname) || isVotePath(pathname)) {
    return null
  }

  return (
    <div ref={scene} className="season-scene" aria-hidden="true">
      <div className="season-glow" />
      <div className="season-moon">
        <div className="season-moon-ride" />
      </div>
      <div className="season-forest" />
      <div className="season-sleigh" />
      <div className="season-lights" />
      <div className="season-tree" />
      <div className="season-reindeer" />
      <div className="season-snow">
        {FLAKES.map(([left, size, opacity, seconds, delay, sway, near], index) => (
          <span
            key={index}
            className={near ? 'season-flake season-flake--near' : 'season-flake'}
            style={
              {
                left: `${left}%`,
                width: size,
                height: size,
                animationDuration: `${seconds}s`,
                animationDelay: `${delay}s`,
                '--season-o': opacity,
                '--season-sway': `${sway}px`,
              } as CSSProperties
            }
          />
        ))}
      </div>
      <div className="season-drift" />
    </div>
  )
}
