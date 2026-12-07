# Decisions for your site

Seven decisions shape who can read your site and what it leaves on people's
devices. The assistant that builds the site goes through them with you, one
at a time, before it writes the first page, and records each answer in
`site.yaml`. You can change most of them later. The two marked as hard to
undo are worth settling first.

Opening a page to more readers later is easy, but a page that has been read
cannot be taken back. When you are unsure, choose the narrower option.

## 1. Decide who can read the site as a whole

- A **public** site can be read by anyone in the world, and search engines
  list its pages.
- A **protected** site needs the site's User role on every page.

The server owner decides who holds the User role. The role is often given
to everyone with the organisation's email address, which can be far more
people than your own team, so tell the server owner who the site is for.

Recommended: protected, unless the site is written for the public or for
colleagues outside the organisation.

## 2. Decide whether the organisation's network may open staff sections without sign-in

This decision is hard to undo.

- A **protected** section opens without sign-in on any device connected to
  the organisation's network. If the guest network reaches the site from the
  same address as the organisation's own computers, visitors' phones on the
  guest Wi-Fi can open the section too.
- A **signed-in** section asks every reader to sign in as themselves, even on
  a computer on the organisation's network.

Rosters, phone numbers, escalation steps and anything about named
colleagues belong in a signed-in section. Use a protected section only for
material that you would be comfortable for a visitor in reception to read.

Recommended: signed in.

## 3. Keep patients out of the site

This decision is hard to undo.

Nothing on the site may identify a patient, even without a name. A case
description, a photograph, or a rare combination of age, condition and date
can each be enough. If a section would need such material, the assistant
stops, and the server owner decides how the site can go ahead.

## 4. Decide whether anyone needs emergency access without an account

A break-glass card lets someone without an account, such as relief staff
at night, open the site's emergency sections by scanning a QR code. An
Emergency access card opens the emergency sections and nothing else, and no
card opens a signed-in section. Whoever holds a card can read everything it
opens, so a card that is lost or photographed works for the finder until
the server owner withdraws it.

Recommended: no emergency sections, unless a real situation calls for one.

## 5. Decide whether devices may keep copies of pages

With offline saving on, a phone or computer keeps a copy of each page it
opens, so the page still opens without a connection. A staff page saved on
a personal phone stays readable on that phone for 30 days after the
person's sign-in lapses (`offline_days`). Signing out clears the copies on
that device. If someone loses an unlocked phone in that time, whoever finds
it can read the staff pages saved on it.

Recommended: on, with `offline: false` for any section that changes daily
or that should never stay on a device.

## 6. Decide whether to show recently viewed pages

The home page and the phone menu can list the pages that a signed-in person
opened recently on that device. The list stays on the device, and the site
never keeps one for the organisation's network or a card.

Recommended: on.

## 7. Decide who may edit the site

The content editor at `/admin` lets people change pages in the browser.
Each editor needs permission to edit this site, which the server owner
gives on the sign-in service, and every change is saved with the editor's
name.

Recommended: give permission to edit to named people, never to a whole
organisation.
