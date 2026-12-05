# Sunday drop checklist (v0.2.0, 2026-12-06, 7:00 AM CT)

Drafts only. Nothing here is published until Dan says go.

## Before Saturday night
- [ ] Dan: read PRESS_RELEASE.md, DISCORD_POST.md and CREATOR_PITCH.md; fill in the contact line.
- [x] Version: v0.2.0 (Dan 12/05 "go build").
- [x] README fixed: v0.1.1 never reached GitHub; its notes are now docs/HISTORY_v0.1.1_README.md and v0.2.0 carries the wrong-results fix.
- [x] README tables: Acer + Asus game rows added; version 0.2.0.
- [x] VERSION 0.2.0.
- [x] Image: no rebuild (Dockerfile, patch_nak.sh, glibcshim.c unchanged since the 11/30 v0.1.1 build); same image retagged 0.2.0, saved, sha256 → SHA256SUMS.txt.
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
