# Spec 014: Only real pages, only the competitor's own

**Status:** Approved (2026-12-20)
**Depends on:** spec 013

## Goal

The pages saved for a competitor exist and belong to the competitor's own website.

## Why

Seen on real sites on 2026-12-20 (G-150, G-151):

- usesupportiq.com (the user's own product, not a competitor; used here only as a real example of a one-page site) is a single-page app that answers every address with the same page, so ARCIP saved
  five "pages" that were all one.
- groovehq.com lists `https://helply.com`, its new owner, so a page of another domain was saved as the
  competitor's own.

## Out of scope

Pages already saved (they are replaced the next time the user asks for a search, spec 013); pages of
a company that live on a separate domain, such as `docs.example.io` for `example.com`; a way for the
user to add such a page by hand; detecting a site's pages by reading their text.

## Requirements

| ID | Requirement |
|---|---|
| R-SIT-1 | Before the home page and the four common paths are trusted, one made-up address on the site is asked for. If it also answers with success, the site answers everything and the common paths are not counted as existing; only the home page can be saved from this step |
| R-SIT-2 | R-SIT-1 also holds when the made-up address redirects to another page that answers with success |
| R-SIT-3 | Pages a sitemap or `llms.txt` lists are not affected by R-SIT-1: a site's own list is believed |
| R-SIT-4 | If the made-up address gets no answer, the common paths are judged as before |
| R-SIT-5 | Only pages on the competitor's own website are saved: the same host or a subdomain of it, ignoring a leading `www.`. This holds for every step |
| R-SIT-6 | A page on another domain is dropped before anything else is asked of it, so that domain is not contacted for its `robots.txt` |
| R-SIT-7 | If every listed page is on another domain, the next step is tried, as for pages that are excluded |

## Acceptance criteria

| ID | Criterion |
|---|---|
| AC-SIT-1 | A site with no sitemap or `llms.txt` that answers 200 to every address saves its home page only, and the competitor is `ready` |
| AC-SIT-2 | The same site, with a sitemap listing `/pricing`, saves `/pricing` too |
| AC-SIT-3 | A site where only `/pricing` exists still saves its home page and `/pricing` |
| AC-SIT-4 | A site that redirects every unknown address to its home page saves its home page only |
| AC-SIT-5 | A site whose made-up address gets no answer, but whose `/pricing` answers, still saves `/pricing` |
| AC-SIT-6 | A sitemap listing pages of `www.`, a subdomain and another domain saves the first two kinds only, and no request goes to the other domain |
| AC-SIT-7 | The competitor's address given with `www.` still accepts its pages on `docs.` and on the bare domain |
| AC-SIT-8 | A sitemap listing only another domain's pages falls through to `llms.txt`, then to the common paths |

## Plan

| Slice | Content | Criteria |
|---|---|---|
| 014.1 | Keep only pages of the competitor's own website, in every step | AC-SIT-6 to 8 |
| 014.2 | Ask for a made-up address before trusting the common paths | AC-SIT-1 to 5 |

No migration: nothing is stored differently. One request more per search, for the made-up address.

## Risks

- A company whose site really lives on two domains loses the second one's pages. Subdomains are the
  usual case and are kept.
- A site that blocks automated requests to unknown addresses with a 403 or 404 looks normal to the
  check, so it behaves as today.
- Competitors already saved keep any made-up or foreign pages until a new search replaces them.
