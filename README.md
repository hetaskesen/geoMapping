# TextMapper

Current State: A responsive React UI

## Run locally

```sh
npm install
npm run dev
```

## Pages

- `/#home`: overview, illustrative map, and contact draft form
- `/#why-us`: manual workflow and planned automated workflow comparison
- `/#pricing`: Free, Individual Premium, and Business Premium plans, plus shared-map access rules
- `/#signup` and `/#login`: local demo workspace entry
- `/#workspace`: editable map name, Telegram source-link form, source list and details, empty event state, zoom, and tutorial
- `/#colors`: three palette presets, individual color pickers, live app preview, reset, and CSS export
- `/#settings`: local display name

Colors, demo profile, map name, sources, and contact drafts persist in localStorage on the current browser. Use the Colors page to experiment without changing code. Default palettes are defined in `src/App.jsx`; styles use shared CSS variables.

This is a frontend prototype. Authentication, contact delivery, subscriptions, geographic tiles, automatic place extraction, and sharing are not connected. Public pages use a clearly labeled illustrative map. The workspace starts with no events and saves source URLs only; adding a link does not fetch content or create a map point. The Free plan retains the three-source limit. The initial source form accepts Telegram links only; existing saved non-Telegram links are preserved and can be removed. Earlier text-source drafts remain untouched in their original localStorage key; URL sources use `textmapper-source-links`. This is before the text scrapping which will be done later on with actual sources.

## Checks

```sh
npm run build
npm run lint
```

## Confirmed product decisions

- Telegram only for the initial release.
- Free: retain the existing one-map, three-source preview.
- Individual Premium: a single-user plan with unlimited Telegram sources and unlimited maps, including the ability to create share links.
- Business Premium: base fee plus a per-user charge, with collaboration across different maps and the ability to create share links. Paid pricing is shown as coming soon.
- Shared maps: only Premium owners can create share links. Visitors see events through the latest update at the moment that link was created. Signing up for a free account unlocks all later updates for now; viewers do not need Premium.
- Paid subscriptions, team collaboration, server-side access enforcement, and actual map sharing are not implemented. The Sharing dialog previews the access model only.

## Deferred implementation

Premium amounts and billing periods are undecided and shown as coming soon. When sharing is connected, each link needs an immutable cutoff identifying the latest update at creation. Enforce Premium ownership for link creation and viewer authentication for later updates on the server, not just in the UI. Existing links must retain their cutoff as scraping adds new events.
