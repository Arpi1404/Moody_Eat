import { Link, Navigate } from 'react-router-dom'
import { NewYearsEveButtons, NewYearsEveScene } from '../components/NewYearsEve'
import { canPlanNewYearsEve, newYearsEveCount } from '../lib/newYearsEve'

/** /nye, the address in a story: one question, and the answer opens the
 * planner filled in for the night. The link outlives the night, so on any day
 * the 31st cannot be planned it leads to the home page. */
export function NewYearsEvePage() {
  const now = new Date()
  if (!canPlanNewYearsEve(now)) return <Navigate to="/" replace />
  return (
    <main className="nye nye--page">
      <Link className="nye-brand" to="/">
        MoodyEat
      </Link>
      <span className="nye-count">{newYearsEveCount(now)}</span>
      <h1 className="nye-title">New Year’s Eve, sorted.</h1>
      <p className="nye-text">Dinner first, then somewhere to be at midnight.</p>
      <p className="nye-who">Who are you going with?</p>
      <NewYearsEveButtons place="page" labels={{ friends: 'Friends', date: 'Just us two' }} />
      <p className="nye-fine">Free, no sign-up. Ready in seconds.</p>
      <NewYearsEveScene />
    </main>
  )
}
