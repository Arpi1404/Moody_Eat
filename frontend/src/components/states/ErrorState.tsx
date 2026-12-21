export function ErrorState({
  icon = '!',
  title,
  description,
  retryLabel = 'Try again',
  onRetry,
  wholePage = false,
}: {
  icon?: string
  title: string
  description: string
  retryLabel?: string
  onRetry?: () => void
  /** Nothing else is on the page, so its title is the page's heading. */
  wholePage?: boolean
}) {
  const Title = wholePage ? 'h1' : 'p'
  return (
    <div className="state-card state-card--error" role="alert">
      <span className="state-icon" aria-hidden>
        {icon}
      </span>
      <Title className="state-title">{title}</Title>
      <p className="state-description">{description}</p>
      {onRetry && (
        <button type="button" className="state-action" onClick={onRetry}>
          {retryLabel}
        </button>
      )}
    </div>
  )
}

export default ErrorState
