import { useEffect, useRef, useState } from 'react'
import {
  type PlanInTheMaking,
  WAIT_STEPS_MS,
  waitLines,
  waitTitle,
} from '../lib/planWait'
import { Dumpling, type DumplingLook } from './Dumpling'

const LOOKS: readonly DumplingLook[] = ['around', 'up', 'mood']

/** What the planner shows while a plan is being built. It takes no time of its
 * own: the plan opens the moment it is ready. */
export function PlanWait({ plan }: { plan: PlanInTheMaking }) {
  const [step, setStep] = useState(0)
  const titleRef = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    const timers = WAIT_STEPS_MS.map((ms, i) =>
      window.setTimeout(() => setStep(i + 1), ms),
    )
    return () => timers.forEach((timer) => window.clearTimeout(timer))
  }, [])

  // The button that was pressed is gone. Focus here reads the title out, and
  // puts a phone's keyboard away.
  useEffect(() => {
    titleRef.current?.focus({ preventScroll: true })
  }, [])

  const lines = waitLines(plan)
  const now = Math.min(step, lines.length - 1)

  return (
    <div className="plan-wait">
      <Dumpling look={LOOKS[now]} mood={plan.occasion} />
      <h2 ref={titleRef} className="plan-wait-title" tabIndex={-1}>
        {waitTitle(plan)}
      </h2>
      <ol className="plan-wait-lines">
        {lines.map((text, i) => (
          <li
            key={text}
            data-text={text}
            aria-current={i === now ? 'step' : undefined}
          >
            {text}
          </li>
        ))}
      </ol>
      {/* Always there, so filling it moves nothing and is read out. */}
      <p className="plan-wait-late" role="status">
        {step >= lines.length && 'Taking a little longer than usual.'}
      </p>
    </div>
  )
}
