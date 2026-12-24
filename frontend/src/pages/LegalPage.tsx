import { useEffect } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { CONTACT_EMAIL, CONTACT_MAILTO, CONTACT_URL } from '../lib/contact'
import '../App.css'

function LegalShell({
  title,
  updated,
  children,
}: {
  title: string
  updated: string
  children: React.ReactNode
}) {
  return (
    <main className="legal-page">
      <div className="legal-inner">
        <Link to="/" className="legal-back">
          ← Back to Home
        </Link>
        <h1 className="legal-title">{title}</h1>
        <p className="legal-updated">Last updated {updated}</p>
        {children}
      </div>
    </main>
  )
}

export function PrivacyPage() {
  return (
    <LegalShell title="Privacy" updated="December 2026">
      <h2>The short version</h2>
      <p>
        MoodyEat has no accounts, and you never have to say who you are. Your
        saved quests and journal live in your browser's local storage on your
        device. Your journal, photos and notes included, stays in your browser.
        The one exception is when you tick "Also send this to MoodyEat" while
        saving a memory: then that memory's rating and note are sent to us (see
        Feedback below). Photos are never sent. A quest is stored on our
        server only when you share it (see Sharing below). A rating you give a
        quest is sent to us (see Feedback below).
      </p>

      <h2>What leaves your device</h2>
      <ul>
        <li>
          <strong>Quest requests.</strong> When you ask us for a quest, the
          area you gave, the occasion, budget, time of day and number of stops,
          and the IDs of places from your recent quests (so we can suggest
          different ones) are sent to our server, which asks Google for
          matching places. When a quest is built, the occasion, time of day,
          number of people, the area name as you typed or picked it, the
          quest's start time, and the chosen places' names, with what kind of
          place each is, what it is there for and whether the way between
          them is a walk or a ride, are sent to a text-generation service to
          write the quest's opening lines. Nothing that says who you are is
          sent to it, and nor are your coordinates. Place suggestions outside
          a quest send it the mood, budget, number of people and the places'
          names and types, to describe them. We don't save your request or
          link it to you. Our server's technical logs can record the area a
          search was for.
        </li>
        <li>
          <strong>Location suggestions.</strong> As you type in the location
          field, what you have typed so far is sent to our server, and on to
          Google, to suggest matching places. It is not stored or linked to
          you.
        </li>
        <li>
          <strong>Search by name.</strong> When you search for a place by name
          while building your own quest, or when you swap or add a stop, what
          you typed and the area to look in are sent to our server, and on to
          Google, to find matching places.
          We do not store what you typed or link it to you.
        </li>
        <li>
          <strong>Location access.</strong> If you tap "Use my current
          location", your coordinates are used to look up the name of your
          area (via OpenStreetMap Nominatim) and, rounded to about 100 metres,
          are sent to our server with that quest request so the plan is built
          around where you actually are. They are not stored. Denying access
          works fine — just type an area instead.
        </li>
        <li>
          <strong>The map on a quest.</strong> Your browser gets the map
          straight from Google. Google sees which area the map shows, and what
          any website you open sees, like your IP address and the kind of
          browser you use. It is told our site's address, not the link to your
          quest.{' '}
          <a
            href="https://policies.google.com/privacy"
            target="_blank"
            rel="noopener noreferrer"
          >
            Google's privacy policy
          </a>{' '}
          covers what it does with that.
        </li>
        <li>
          <strong>Analytics.</strong> We use Umami, a cookie-free
          analytics tool that records aggregate page views and events (like
          "quest created") without identifying you.
        </li>
        <li>
          <strong>Swaps.</strong> When you swap a stop, we keep a record of
          which place you replaced and which one you chose instead, along
          with the occasion, the budget and the time of that stop. We use it
          to suggest better places in future plans. The record does not say
          who you are or which quest it came from, and it holds no location
          of yours, only the two places. Nothing is recorded if your browser
          sends a Do Not Track or Global Privacy Control signal.
        </li>
        <li>
          <strong>Feedback.</strong> When you rate a quest, we keep your
          rating, any message you send, when you sent it, and which quest and
          places it was about, with the occasion and the budget. We use it to
          make better plans. It does not say who you are unless you write that
          in your message, and other visitors never see it. Because you choose
          to send it, it is recorded even if your browser sends a Do Not Track
          or Global Privacy Control signal. To have a message removed,{' '}
          <a href={CONTACT_MAILTO}>contact us</a> with roughly when you sent
          it and what it said.
        </li>
        <li>
          <strong>Feedback after an outing.</strong> If you tick "Also send
          this to MoodyEat" when you save a memory, we get that memory's
          rating and note. We keep them in the same way as the feedback above,
          marked as coming after an outing. Your photos are never sent.
          Deleting the memory on your device does not delete what you sent: to
          have it removed, contact us in the same way.
        </li>
      </ul>

      <h2>Reports</h2>
      <p>
        When you report a shared quest or a creator page, we get the quest's
        code or the page's address, the reason you picked, any words you add,
        and when you sent it. We keep nothing else about you with it. Only our
        team reads it, in a private inbox, and other visitors never see it.
        Because you choose to send it, it is recorded even if your browser
        sends a Do Not Track or Global Privacy Control signal. To have a
        report you sent removed, <a href={CONTACT_MAILTO}>contact us</a> with
        roughly when you sent it and what it said.
      </p>

      <h2>Third-party data</h2>
      <p>
        Place details, ratings, photos, opening hours and the map on a quest
        come from Google. Its own terms apply to that content.
      </p>

      <h2>Sharing</h2>
      <p>
        When you share a quest (on WhatsApp, from your phone's share menu, by
        copying its link, or from the story-card option), we may store a copy
        of it on our server and give it a short link. The copy holds what the quest shows: its title, places,
        times and cost estimates, and anything you typed, including your "Made
        by" name, your intro and your notes on stops. We also keep how many
        times the link has been opened and when it was last opened. That count
        does not say who opened it.
      </p>
      <p>
        Anyone who has the link can see the quest, so share it the way you'd
        share a screenshot. We ask search engines not to list shared quests.
        If our server can't be reached, the link you get carries the whole
        quest inside the address instead.
      </p>
      <p>
        When you wrap a plan as a gift, the names and the note travel inside
        the link itself. They are never sent to our server. Your browser
        remembers what you typed until you close the tab. The plan inside is
        stored like any shared quest, and anyone who has the link can open it.
      </p>
      <p>
        When you let a group choose between plans, the plans are stored like
        any shared quest. With them we keep when the voting ends, which plan
        each browser picked and when, and a name if the person typed one. To
        tell one browser from another, each makes up a random code for that
        vote, and we keep only a scrambled form of it. No phone number,
        address or IP address is kept with a vote. Whoever started it, and
        anyone who has voted, can see how many picked each plan and the names.
        Once it is over, so can everyone with the link. A vote stops working
        30 days after it closes, and is then deleted, names included. To have
        one deleted sooner, <a href={CONTACT_MAILTO}>contact us</a> with its
        link. Your browser remembers its code and the last name you used.
      </p>
      <p>
        Changing a quest on your device does not change a link you have already
        sent; sharing again makes a new one. We keep shared quests until they
        are removed. To report one, tap "Report this quest" at the bottom of it.
        To have one of yours removed,{' '}
        <a href={CONTACT_URL} target="_blank" rel="noopener noreferrer">
          message us on Instagram
        </a>{' '}
        with its link. Removing it stops the link working. It cannot reach
        copies people have already opened or saved, downloaded story cards, or
        previews other apps have kept.
      </p>

      <h2>Creator pages</h2>
      <p>
        Some people we invite have a creator page at an address ending
        /by/their-name. It is public. It shows the name they go by, that
        handle, a short bio and an Instagram username if they give them, and
        the quests they picked, with their titles, stop names and anything
        typed on them. We store this on our server, along with the list of
        picked quests and a count of page views that only the page's owner is
        shown. We ask search engines not to list these pages.
      </p>
      <p>
        There are no accounts, passwords or cookies. A private manage link is
        the key to a page. Our server keeps only a one-way hash of the key.
        Once the link is opened, the browser keeps the key in its local storage
        and sends it to our server when the owner uses their page. The
        browser's own history may also keep the link that was opened. To report
        a page, tap "Report this page" on it. To have your own page removed, or
        to replace a lost or leaked link,{' '}
        <a href={CONTACT_URL} target="_blank" rel="noopener noreferrer">
          message us on Instagram
        </a>
        . Removing a page does not remove its quests' share links; ask us to
        remove those too if you want them gone.
      </p>

      <h2>Questions</h2>
      <p>
        Contact us at <a href={CONTACT_MAILTO}>{CONTACT_EMAIL}</a>, or{' '}
        <a href={CONTACT_URL} target="_blank" rel="noopener noreferrer">
          reach us on Instagram
        </a>
        . We're a small team and we read everything.
      </p>
    </LegalShell>
  )
}

export function TermsPage() {
  const { hash } = useLocation()
  // A link to #sharing-rules lands on that part: the router does not scroll.
  useEffect(() => {
    if (hash) document.getElementById(hash.slice(1))?.scrollIntoView()
  }, [hash])
  return (
    <LegalShell title="Terms" updated="December 2026">
      <h2>What MoodyEat is</h2>
      <p>
        MoodyEat suggests multi-stop outings built from public place data. It
        is a planning aid, not a booking service — we have no relationship
        with the venues we suggest.
      </p>

      <h2 id="sharing-rules">What you can share</h2>
      <p>
        Anything you share is public to anyone who has the link. That means a
        quest's title, notes and intro, the "Made by" name, the name you vote
        with, and what you put on a creator page.
      </p>
      <p>Don't share:</p>
      <ul>
        <li>hateful, rude or threatening words</li>
        <li>sexual or violent content</li>
        <li>
          other people's private details, such as phone numbers or home
          addresses
        </li>
        <li>spam or adverts</li>
        <li>anything that pretends to be someone else, or breaks the law</li>
      </ul>
      <p>
        We may take down any shared quest, vote or creator page that breaks
        these rules, without telling you first. To report something, tap
        "Report this quest" or "Report this page" on it. For a vote,{' '}
        <a href={CONTACT_MAILTO}>send us its link</a>.
      </p>

      <h2>Booking links</h2>
      <p>
        A place to eat or drink may show links to Zomato, Swiggy and
        EazyDiner. They open a search for that place on those services. Any
        booking, offer or discount is theirs, not ours: we are not connected
        to them, earn nothing from the links, and can't promise a place is
        listed or that an offer applies.
      </p>

      <h2>Google Maps</h2>
      <p>
        MoodyEat includes Google Maps features and content. Using them is
        subject to the{' '}
        <a
          href="https://maps.google.com/help/terms_maps/"
          target="_blank"
          rel="noopener noreferrer"
        >
          Google Maps End User Additional Terms of Service
        </a>{' '}
        and the{' '}
        <a
          href="https://policies.google.com/privacy"
          target="_blank"
          rel="noopener noreferrer"
        >
          Google Privacy Policy
        </a>
        .
      </p>

      <h2>Accuracy</h2>
      <p>
        Ratings, opening hours, prices, and photos come from third-party
        sources and can be wrong or out of date. Check with the venue before
        making a trip you care about. Travel times are estimates.
      </p>

      <h2>Fair use</h2>
      <p>
        Use MoodyEat for personal, non-commercial trip planning. Don't scrape,
        resell, or hammer the service with automated traffic.
      </p>

      <h2>Liability</h2>
      <p>
        MoodyEat is provided as-is, free of charge, without warranties of any
        kind. We are not liable for anything that happens on an outing —
        including a date that goes badly.
      </p>

      <h2>Changes</h2>
      <p>
        We may update these terms as the product evolves; the date above
        reflects the latest revision.
      </p>

      <h2>Contact</h2>
      <p>
        Contact us at <a href={CONTACT_MAILTO}>{CONTACT_EMAIL}</a>.
      </p>
    </LegalShell>
  )
}
