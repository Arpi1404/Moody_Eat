import { Link, useLocation } from 'react-router-dom'
import { CONTACT_EMAIL, CONTACT_MAILTO, CONTACT_URL } from '../lib/contact'
import { track } from '../lib/analytics'

export function Footer() {
  const year = new Date().getFullYear()
  const { pathname } = useLocation()
  return (
    <footer className="site-footer" aria-label="Footer">
      <div className="site-footer-inner">
        <span className="site-footer-copy">
          © {year} MoodyEat — made with care.
          <span className="site-footer-contact">
            Contact us at{' '}
            <a
              href={CONTACT_MAILTO}
              onClick={() => track('contact_email_tapped', { surface: 'footer' })}
            >
              {CONTACT_EMAIL}
            </a>
          </span>
        </span>
        <nav className="site-footer-links" aria-label="Footer navigation">
          {/* Plain <a>: /guides/ is prerendered static HTML outside the SPA */}
          {/* On the home page: no second copy of it in the history. */}
          <Link to="/?tour=1" replace={pathname === '/'}>
            How it works
          </Link>
          <a href="/guides/">City guides</a>
          <Link to="/privacy">Privacy</Link>
          <Link to="/terms">Terms</Link>
          <a
            href={CONTACT_URL}
            target="_blank"
            rel="noreferrer noopener"
          >
            Instagram
          </a>
        </nav>
      </div>
    </footer>
  )
}

export default Footer
