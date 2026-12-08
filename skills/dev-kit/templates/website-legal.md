# Website legal cover — the steps every website project gets

The legal references in this file are Israel-specific; replace them for another jurisdiction. Claude is not a lawyer.

Standing rule: every project that builds a website or web app that real
people will use (a public site, a pilot for friends, a client's site) includes, as part of the
build and before the first deploy: **accessibility** (the site and an accessibility statement),
a **privacy notice**, **terms of use**, and whatever else covers the operator legally. They are
planned as numbered steps in the site's feature spec, with acceptance checks, like any feature.

Claude is not a lawyer. Every legal text is a draft; say so in `_PROGRESS.md`, and a lawyer
reviews it before the site opens to the general public.

## The steps (add them to the site's `features-prompts/<feature>/`, before the deploy step)

### 1. The legal checklist (research, Claude)
`docs/legal/checklist.md` + `docs/legal/sources.md`. Every legal duty that applies to this site,
each with its source (official text, section, date read), met or gap, where in the site it is met
(route, template, model), and which step closes the gap. Start from a scout's map of the code: what
data is stored and for how long, what each third party receives, cookies and browser storage,
existing legal pages, consent, contact details, age, payment. End with the facts only the owner
can give (operator name, contact email, accessibility coordinator, hosting region).

For an Israeli site, check the current text of at least:
- חוק הגנת הפרטיות, התשמ"א-1981, with Amendment 13 (in force 14.8.2025): the duty to inform at
  collection (sec. 11), data of special sensitivity (health, mental state), consent, access and
  correction, the database owner's duties.
- תקנות הגנת הפרטיות (אבטחת מידע), התשע"ז-2017: the security level, the documents it asks for,
  breach reporting.
- תקנות הגנת הפרטיות (העברת מידע אל מאגרי מידע שמחוץ לגבולות המדינה): data sent abroad (AI
  providers, hosting).
- תקנות שוויון זכויות לאנשים עם מוגבלות (התאמות נגישות לשירות), התשע"ג-2013, reg. 35 and
  IS 5568 (WCAG 2.0 AA): what the site must meet, what the statement must say, exemptions (publish
  a statement even when exempt).
- חוק הגנת הצרכן (distance selling, cancellation) when anything is sold; section 30A of the
  Communications Law (anti-spam) when email or SMS is sent.
- GDPR basics when the site serves visitors in the EU (an English site usually does).
Elsewhere: the local equivalents (privacy, accessibility, consumer, spam), researched the same way.

### 2. Accessibility: audit, fixes, statement
- `scripts/a11y_audit.mjs` (to be written per project): axe-core through puppeteer-core on every route, both themes and every
  language; exit 1 on any serious or critical violation. Fix them, and the cheap moderate ones.
- A keyboard pass on every interactive screen: reachable, visible focus, logical order, dialogs
  trap and return focus.
- `/accessibility` in every language: the standard and level (IS 5568 / WCAG 2.0 AA, aim for 2.1
  AA), what was made accessible, known limits, the accessibility coordinator's name and contact,
  the date of the last check. Linked from the footer of every page.

### 3. Terms of use and the privacy notice
- Privacy: who runs the site and how to reach them; what is collected and why; sensitive data and
  where it goes; every third party and its country; retention and deletion; the person's rights
  and how to use them; security in short; every cookie and storage key (name, purpose, lifetime;
  a consent banner only if a non-essential one exists); changes and versions; the date.
- Terms: what the service is and is not (medical, legal or financial disclaimers where they
  apply); minimum age; AI-generated content may be wrong (when AI is used); ownership and licence
  of what users create; acceptable use; payment and cancellation (when sold); liability within the
  law; governing law and courts; changes and versions; contact.
- The texts and the code agree: every claim in the privacy notice is checked against the code
  (encryption, retention, logs). A claim the code does not back is fixed in the code or dropped.
- Versioned: a content change bumps the version; where consent is recorded, a person who agreed
  to an older version is asked again.
- Copy: drafts in `docs/copy/legal-v1.md`, the owner approves.

## Acceptance checks (add to the feature's `_PROGRESS.md`)
1. `docs/legal/checklist.md` — every duty has a source and the status "met".
2. `node scripts/a11y_audit.mjs` (written per project) — exits 0.
3. `/accessibility`, `/terms`, `/privacy` answer 200 in every language, and the footer of every
   page links to all three.
4. The privacy notice names every cookie the browser shows (DevTools → Application) and nothing more.
