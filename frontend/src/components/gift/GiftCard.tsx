import { type GiftWords, rise } from '../../lib/gift'

export function GiftCard({ words, note, from }: { words: GiftWords; note: string; from: string }) {
  return (
    <article className="gift-card" style={rise(0)}>
      <p className="gift-eyebrow" style={rise(1)}>
        {words.eyebrow}
      </p>
      <h1 className="gift-headline" style={rise(2)} tabIndex={-1} data-gift-focus>
        {words.headline}
      </h1>
      <p className="gift-when" style={rise(3)}>
        {words.when}
      </p>
      {note && (
        <blockquote className="gift-note" style={rise(4)}>
          “{note}”{from && <cite>{from}</cite>}
        </blockquote>
      )}
      <ol className="gift-stops" style={rise(5)}>
        {words.stops.map((stop, index) => (
          <li key={index} className="gift-stop">
            <span className="gift-stop-time">{stop.time}</span>
            <span>
              {stop.kind && <span className="gift-stop-kind">{stop.kind}</span>}
              <span className="gift-stop-name">{stop.name}</span>
            </span>
          </li>
        ))}
      </ol>
    </article>
  )
}
