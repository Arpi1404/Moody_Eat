/** The small pictures beside each way of sharing a quest. */

const stroke = {
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.8,
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
} as const

export function ChatIcon() {
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden {...stroke}>
      <path d="M12 4a8 8 0 0 0-6.9 12L4 20l4.1-1.1A8 8 0 1 0 12 4Z" />
      <path d="M9 10.5h6M9 13.5h4" />
    </svg>
  )
}

export function PictureIcon() {
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden {...stroke}>
      <rect x="4" y="4" width="16" height="16" rx="3" />
      <circle cx="9" cy="9.5" r="1.4" />
      <path d="m5 17 4.5-4.5 3 3L15 13l4 4" />
    </svg>
  )
}

export function LinkIcon() {
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden {...stroke}>
      <path d="M10 14a4 4 0 0 0 5.7 0l2.8-2.8a4 4 0 0 0-5.7-5.7L11.6 6.7" />
      <path d="M14 10a4 4 0 0 0-5.7 0l-2.8 2.8a4 4 0 0 0 5.7 5.7l1.2-1.2" />
    </svg>
  )
}

export function MoreIcon() {
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden {...stroke}>
      <path d="M12 14V4M8.5 7.2 12 3.8l3.5 3.4" />
      <path d="M8 11H6.5A1.5 1.5 0 0 0 5 12.5v6A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5v-6a1.5 1.5 0 0 0-1.5-1.5H16" />
    </svg>
  )
}

export function GiftIcon() {
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden {...stroke}>
      <rect x="4" y="11" width="16" height="9" rx="1.5" />
      <path d="M3 7.5h18V11H3zM12 7.5V20" />
      <path d="M12 7.5C10 3.5 6.5 4 7 6c.4 1.4 3 1.5 5 1.5Zm0 0c2-4 5.5-3.5 5-1.5-.4 1.4-3 1.5-5 1.5Z" />
    </svg>
  )
}
