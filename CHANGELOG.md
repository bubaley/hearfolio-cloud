# Changelog

All notable changes to this project are documented in this file.
It is generated from conventional commits by the release job; do not edit it by hand.

## [0.14.0] - 2026-12-10

### Features
- **cloud:** add user blocking UI and fix SSO avatar revalidation (DEV-16238) (2bf8c92)
## [0.13.0] - 2026-12-10

### Features
- **cloud:** add member name modal, OIDC avatar sync, and wide projects page (DEV-16238) (1b76792)
## [0.12.0] - 2026-12-09

### Features
- **projects:** add an all-projects page and rank projects first in search (cb15f16)
- **participants:** track meeting participants on recordings (45f9dec)

### Bug fixes
- **docker:** require the patched ffmpeg build in the runtime image (f4f5cee)
## [0.11.1] - 2026-12-04

### Dependencies
- **deps:** update the base and service images to the template versions (28f3931)
## [0.11.0] - 2026-12-04

### Features
- **ai:** mark unrecognized fragments instead of dropping them silently (1e4e3ac)
## [0.10.1] - 2026-12-04

### Bug fixes
- **deploy:** Dokploy runs the exact release image, not a cached latest (eb810db)
- **ai:** long recordings survive silent stretches, clearer failures, instant retry (edef73b)
## [0.10.0] - 2026-11-17

### Features
- AI spending per recording and per user for org admins (8dd126c)
## [0.9.1] - 2026-11-17

### Bug fixes
- **docker:** track .dockerignore so image builds exclude local files (5c5b2c8)
## [0.9.0] - 2026-11-16

### Features
- speaker names from the conversation, renamable everywhere (c95f4d5)
## [0.8.2] - 2026-11-16

### Bug fixes
- **deps:** bump dnspython to 2.9.2 for CVE-2026-128089 (e3944f8)
## [0.8.1] - 2026-11-16

### Bug fixes
- **web:** starting a summary no longer reports an error when it succeeded (2fec78c)

### Performance
- **ai:** ask reasoning models for low effort on summaries, none on title and tags (df801e3)
## [0.8.0] - 2026-11-16

### Features
- **web:** show the server version at the bottom of general settings (4d646a5)

### Bug fixes
- **ai:** summaries no longer come back empty from reasoning models (eb64988)
## [0.7.0] - 2026-11-16

### Features
- **ai:** one speaker's continuous speech reads as one paragraph (8cb08c1)
- **web:** show «Спикер N» above transcript paragraphs (9bcd8c6)
## [0.6.0] - 2026-11-16

### Features
- **web:** left-aligned empty states for transcript and history tabs (39ebc49)
## [0.5.0] - 2026-11-16

### Features
- **web:** tags wrap onto two lines and empty sections read clearly (8e09b38)
## [0.4.0] - 2026-11-15

### Features
- **ai:** cut audio at pauses and keep phrase timings and speakers (cc894fb)
- **sso:** sign in to an organization through its own OpenID Connect provider (b118c9a)
- **web:** send signed-in users from the site root to their recordings (3cb7914)

### Bug fixes
- **ci:** commit transcript test fixtures and mark cleared tokens for bandit (9475a6c)
- **ci:** end transcript test fixtures with a newline (35b6da4)
## [0.3.1] - 2026-11-14

### Bug fixes
- **web:** transcript, summaries and history use the full content column (76eafea)
## [0.3.0] - 2026-11-14

### Features
- **web:** unify the page shell and rework the recording pages (a2de16d)
## [0.2.0] - 2026-11-13

### Features
- **web:** cleaner list pages, tag dialog, app logo and quieter controls (1247bf7)
## [0.1.0] - 2026-11-13

### Features
- **organization:** add membership roles and product spec (17007d2)
- **ai:** add organization AI settings, summary templates and transcription engine (ad1da81)
- **organization:** add roles enforcement, invites, OAuth PKCE and server discovery (d83e163)
- **library:** add projects, tags, recordings, uploads, sync and share links (91efa08)
- **ai:** add recording processing pipeline, summaries and retry/retranscribe (05ec18a)
- **web:** add sidebar shell, organization settings, invite and OAuth consent pages (e4a5026)
- **web:** add projects sidebar and page, project and tag settings, public share page (f1481ee)
- **web:** add recordings list, recording page, browser upload and quick search (127ac38)
- **web:** polish settings, sign-in, landing and shell UX (a98c139)
- **web:** recordings, projects, player and ⌘K UX review fixes (1ea94b8)
- **deploy:** add Dokploy compose that builds from the repository (57c1035)
- close API gaps for the web client and drop its workarounds (7b12042)

### Bug fixes
- **library,ai:** close review findings on privacy, pipeline, uploads and sync (8577b93)
- **ai:** give summary template description a database default so upgrades with existing templates migrate (5873d35)
