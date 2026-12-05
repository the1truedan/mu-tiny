# Sunday drop checklist (v0.2.0, 2026-12-06, 7:00 AM CT)

Drafts only. Nothing here is published until Dan says go.

## Before Saturday night
- [ ] Dan: read PRESS_RELEASE.md, DISCORD_POST.md and CREATOR_PITCH.md; fill in the contact line.
- [ ] Dan: pick the version, v0.2.0 (recommended: 62 commits since v0.1.0) or v0.1.1.
- [ ] Fix the README: it says v0.1.1 is "Released", but GitHub has no v0.1.1 release (latest is v0.1.0, 11/30).
- [ ] README status table and "Tested" table: add the Acer and Asus game numbers (docs/bench/), and bump the version.
- [ ] VERSION file → 0.2.0.
- [ ] Build the image: `docker build -t mu-tiny:0.2.0 .`, save + gzip, sha256 → `SHA256SUMS`.
- [ ] Smoke test on one node (Acer or Asus): boot from the stick, the DEK menu comes up, one game runs.
- [ ] nodent pre-push sweep (keys, PII, setup leaks) on the release branch.

## Sunday 7:00 AM
- [ ] Tag `v0.2.0`, push to GitHub and Forgejo.
- [ ] `gh release create v0.2.0` with RELEASE_NOTES_v0.2.0.md, the image tar.gz and SHA256SUMS.
- [ ] Post DISCORD_POST.md. Send CREATOR_PITCH.md to the creator list (Dan picks the names).

## Sunday run of show (Dan 12/05)
1. 7:00 AM mu-tiny v0.2.0 + Molden Ticket.
2. Album drop (DistroKid).
3. "The View" episode 1 (Dan's selfie podcast). Plan: grokcode `docs/ideas/WATCHER_MONETIZERS_AND_THE_VIEW_PODCAST_EARMARK_2026-12-05.md`.

## Not in this drop
- Rent-a-node livestream: announced as "coming next" only. See `docs/ideas/` earmark in grokcode.
- No games ship. Crysis, GTA III, DOOM: users bring their own copies.
