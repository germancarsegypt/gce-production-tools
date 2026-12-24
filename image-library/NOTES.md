# NOTES for whoever takes over image-library

Written 2026-12-24 by the agent that started the library. Everything here is method and dead ends, not
new work.

## Where it stands

10 of 33 parts have a usable image: battery, headlight, coolant, tyre, transmission, engine-oil
(background only), spark-plug, child-seat, sensor, key-remote. 23 are open. `shot-list.md` lists them
in priority order with the shot Mohamed needs to take.

## Brand media centres: settled, do not re-check

All twelve brands were read on 2026-12-24. Five state editorial/press-only terms and forbid or exclude
commercial use (Bosch, ZF incl. Sachs/Lemförder, MAHLE, Continental, MANN+HUMMEL). Six have press or
partner pages with no readable licence text without registration (LIQUI MOLY, Textar/TMD, NGK/Niterra,
BERU/BorgWarner, HEPU, febi/SWAG). Nothing was downloaded from any of them. Quotes are in `README.md`.

The open route is commercial, not technical: Mohamed is a distributor, so the sales rep can send a
brand image package with usage rights, or he can register on LIQUI MOLY Media Center / Niterra MediaBox
and read their terms first. That decision is with Mohamed.

## Wikimedia Commons: method that worked

- Search: `action=query&generator=search&gsrsearch=<terms> filetype:bitmap&gsrnamespace=6&prop=imageinfo&iiprop=url|size|mime|extmetadata&iiurlwidth=1600`.
- Licence filter: keep only `CC0`, `Public domain`, `CC BY <any version>`; drop anything containing
  SA, NC, ND, GFDL. The `LicenseShortName` field is the string to test.
- **Use the `thumburl` the API returns, unchanged.** Rewriting `/1600px-` to another width returns
  HTTP 400 ("Use thumbnail sizes listed"). That one mistake made downloads fall back to full-size
  originals and look like a rate-limit problem.
- `upload.wikimedia.org` / `thumb.wikimedia.org` 429 quickly on bursts. One request per ~1s is fine;
  after a 429 wait 3-4s per retry. Sending a User-Agent with a contact address helps.
- Commons category pages are a dead end for car parts: `Category:Brake pads`, `Category:Gearboxes`,
  `Category:Car keys` and several others return zero members. Full-text search plus visual review is
  the only thing that produced results.

## What Commons does not have (checked, do not repeat)

brake pad, petrol/fuel, air filter, spare wheel, radiator, seat belt, headrest, dashboard, steering
rack, floor mat, wheel bearing, washer fluid reservoir, wheel nuts, wiper blade, shock absorber,
AC compressor, manual gearbox, brake fluid. About 90 candidates across 18 of these were downloaded and
looked at one by one; every one was a whole car, a diagram, a colour chart, or a different object.

Rejected by eye after download, so nobody repeats them: three brake-disc files that were 3D renders
(Atharv Chandel), `Necklace (AM 2016.94.3-4)` style tight crops, a "windscreen wiper blade sharpener"
offered as a wiper blade (R. Henrik Nilsson), an industrial hydraulic shock absorber offered as a car
shock absorber, and `Bolzenbruch.jpg` (a fractured bolt) offered as wheel nuts.

## Rules the brief set, still binding

No Autodoc or competitor store images. No AI-generated images. No CC BY-SA. An image is filed under a
part name only after it has been opened and confirmed to show that part. CC BY images need the credit
line in the video description; the format is in `README.md` and the artist per file is in
`licenses.csv`. Never write "©" on a CC BY image.

## Housekeeping

The repo push needs a token: `tools vault write-file --key password --name "GitHub token — gce-production-tools" --return-channel app_chat`
puts it at `/home/sandbox/.vault/github-token-gce-production-tools-898ba5/password` in the workspace
box; push with `https://x-access-token:$(cat <that file>)@github.com/...`; delete the file afterwards.
Working files from this pass are in `/workspace/pool.json` (Commons candidate pool) and
`/workspace/thumbs3/` (reviewed thumbnails); `/workspace/gce-production-tools` is a shallow clone.
