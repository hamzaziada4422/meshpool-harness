# Links that others can open: what a server must do

meshpool has no hosted links. The app exports a chat, a reply or a page as a file (`share_api.py`, `share_read.py`,
`share_page.py`), and the person sends that file. A link that a colleague opens in a browser needs a server that keeps the
file. This page says what that server must do. Nothing in the app calls it, and nothing here is built.

## The rule

The server gets exactly the file that "Web page" or "One file that works offline" saves today, and only after the person has
pressed a button that says who will be able to open it. It never gets the chat's record, the folder, the model's name or a
key. What the export leaves out (folders of the computer, keys, passwords, hidden notes, steps unless asked for) is left out
before anything is sent, on the person's computer.

An incognito chat has no link. It can be exported as a file only.

## Calls

All calls go over `https` with the person's sign-in token (`docs/dev/signin-contract.md`), except opening a link.

### `POST /v1/shares`

Body: the file (`text/html`, or `application/zip` for a page with many files). Headers: `X-Share-Kind: chat | page`,
`X-Share-Access: link | people | workspace`, `X-Share-Expires: <days>`, `X-Share-Title: <percent-encoded>`, `Idempotency-Key`.

Answer `201`: `{"id", "url", "access", "expires_at", "size", "version": 1}`. The same `Idempotency-Key` gives the same
answer and never a second link.

- Size: 25 MB for a chat, 100 MB for a page. A larger file is refused with `413` before it is stored.
- `400` a file that is not what its type says. `401` not signed in. `403` the workspace does not allow links. `409` a link
  that was changed meanwhile. `429` too many links, with `Retry-After`. Each with `{"error": "<one plain sentence>"}`, which
  the app shows as it is.

### `PUT /v1/shares/{id}`

A new version behind the same address. Needs `If-Match: <version>`. The app never does this by itself: a chat that goes on
does not change what others see until the person presses "Update the link".

### `PATCH /v1/shares/{id}`

`{"access"?, "people"?: [emails], "expires_at"?}`: who can open it, and until when. Takes effect at once.

### `GET /v1/shares`

The person's own links: `[{"id", "url", "title", "kind", "access", "created_at", "expires_at", "size", "opened"}]`.
`opened` is a number. Who opened it is not kept.

### `DELETE /v1/shares/{id}`

Revoke. The address answers `410` within one minute everywhere, copies at the edge included. The file is deleted within 24
hours and is out of the backups within 30 days. Deleting the chat in the app asks whether its links should go too.

## Who can open it

| Access | Who | Checked by |
|---|---|---|
| `people` | the named email addresses | sign-in, on each opening |
| `workspace` | members of the person's company in meshpool | sign-in, on each opening |
| `link` | everyone who has the address | an id of 128 random bits or more, never a counter |

The default is `people`, or `workspace` when the person belongs to one. `link` says in the same dialog: "Anyone with this
link can read it." A company can turn `link` off for its members, and links that exist then stop working.

Every link has an end. The default is 30 days, the longest is 1 year. An expired link answers `410` with one sentence and no
title.

## Serving the file

What a chat or a page says is not trusted, not even the person's own page, because a model wrote it.

- A separate domain (for example `meshpool-shares.net`, not a subdomain of the app's or the account's domain), with each link
  on an origin of its own (`{id}.meshpool-shares.net`). No cookie of the account is ever valid there. The sign-in for
  `people` and `workspace` sets a cookie for that one origin only.
- A chat: `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none';
  form-action 'none'; frame-ancestors 'none'`. The exported file carries the same policy without the last part.
- A page: its scripts run, so `Content-Security-Policy: sandbox allow-scripts allow-popups; default-src 'self' data: blob:
  'unsafe-inline'; connect-src 'none'; form-action 'none'; frame-ancestors 'none'`. A page that needs the internet does not
  work behind a link, and the app says so before it makes one.
- `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Robots-Tag: noindex, nofollow`,
  `Cache-Control: private, no-store` (for `link`: `max-age=60`).
- A bar above the page that belongs to the server, not to the file: "Made with meshpool by someone else", "Report".
- No password field and no payment field is served: a page with one is refused when it is sent.
- A zip is unpacked by the server with limits: 2,000 files, 300 MB unpacked, no path with `..`, no link, no file type outside
  the list of the page export.

## Takedown

- "Report" on every shared page, without an account. A report is read by a person within one working day.
- The team can switch a link off at once. The address then answers `451` or `410`, and the owner gets an email with the reason
  and a way to object.
- Files are compared with lists of known malware and phishing before the first opening and again each day.
- An account with three takedowns cannot make links until someone has looked at it.

## What is kept

- The file, encrypted at rest with a key per account; its size, times, access and number of openings.
- A log of creating, changing, revoking and takedown: account, link, time. 1 year. No contents and no reader's address.
- Files stay in the region of the account. A person can ask for all links and their files, and for their removal.
- The files are never used to train a model.

## In the app, once the server exists

The Export dialog gets one more kind: "Link", after "Web page". It shows who can open it, already set to the narrowest
choice, and says "Saved to a link" only after the server answered `201`. With no internet the file is saved as today and the
app says that the link was not made. A list of the links with "Revoke" is in Settings, Privacy.
