# Agent instructions — fork of dkwolf1/ha-deco

This fork follows [dkwolf1/ha-deco](https://github.com/dkwolf1/ha-deco). [amosyuen/ha-tplink-deco](https://github.com/amosyuen/ha-tplink-deco) is only the historical origin and is abandoned: do not sync from it or record its ancestry. Fork-specific improvements include the session lock, extended polling, and security audit.

## Skills (repo root)

Agent skills live in [`skills/`](skills/) — tool-agnostic, version-controlled runbooks.

| Skill                                                            | When to use                                           |
| ---------------------------------------------------------------- | ----------------------------------------------------- |
| [ha-tplink-deco-release](skills/ha-tplink-deco-release/SKILL.md) | Release, tag, publish, bump version, ship HACS update |

**Before any release task:** read and follow [skills/ha-tplink-deco-release/SKILL.md](skills/ha-tplink-deco-release/SKILL.md) completely.

Validator script:

```bash
bash skills/ha-tplink-deco-release/scripts/validate-release.sh <VERSION>
```

## Fork safeguards (upstream syncs)

**Before merging any upstream change:** read [docs/FORK-SAFEGUARDS.md](docs/FORK-SAFEGUARDS.md). It lists every fork-specific behaviour (session anti-churn, request lock, retry backoff, presence retention, resilient `performance` endpoint, health sensors used by the owner's HA) with the file and the test that protects it, plus the sync checklist. Removing one is a regression even if CI is green. Add any new fork safeguard there in the same PR.

## Upstream sync — preserve history, monitor versions

The owner's HA (`ForkUpstreamMonitor`) uses version mode for this fork. `dkwolf1/ha-deco` is in a different GitHub fork network, so cross-repository Compare returns 404. The monitor compares the upstream release tag/manifest version with the first three parts of this fork's manifest version (`X.Y.Z.N`). It does not count ancestry; real merge commits are still required to preserve history.

1. Read [docs/FORK-SAFEGUARDS.md](docs/FORK-SAFEGUARDS.md) before syncing and follow its checklist. Do not use the historical `upstream` (`amosyuen/ha-tplink-deco`) remote; use `ha-deco` for `https://github.com/dkwolf1/ha-deco.git`.
2. Fetch only the tag being synced, e.g. `git fetch ha-deco refs/tags/v4.8.0:refs/tags/v4.8.0`; do not fetch all tags because names can collide with historical amosyuen tags. On a sync branch, merge the tag with `git merge --no-ff v4.8.0`.
3. Merge the PR with a merge commit (`gh pr merge --merge`) — never squash or rebase-merge a sync PR.
4. Confirm the first three parts of the fork manifest version match the upstream release version. This version alignment, not a `git rev-list` ancestry count, is the monitor's completion criterion.

## Versioning

Fork uses **4-part** versions: `X.Y.Z.N` (`X.Y.Z` = upstream base, `N` = fork revision). See the release skill for details.

## Documentation on release

Every release must update docs **in the same commit** as the version bump. The release skill defines:

- `README.md` changelog (top of `## 📝 Changelog`, mandatory)
- Fork status block (when upstream alignment changes)
- GitHub release notes (mirror README changelog)
- `hacs.json` / HA badge (only if min HA version changes)

Run `bash skills/ha-tplink-deco-release/scripts/validate-release.sh <VERSION>` before tagging.

## Key paths

- Integration: `custom_components/tplink_deco/`
- Tests: `tests/` (pytest + coverage, see `requirements-dev.txt`)
- Version: `custom_components/tplink_deco/manifest.json`
- Changelog: `README.md` → `## 📝 Changelog`
- HACS config: `hacs.json`

## Cursor Cloud specific instructions

This is a Home Assistant custom integration (single Python package, no
frontend build). Dependencies live in a `.venv` at the repo root, created by
the startup update script. Activate it first: `source .venv/bin/activate`
(or call tools directly via `.venv/bin/<tool>`).

- **Lint:** `pre-commit run --all-files` (black, flake8, isort, prettier). Also
  described in `CONTRIBUTING.md`. The first run downloads the prettier hook env.
- **Test:** `pytest` (config in `setup.cfg`; 55 tests, coverage gate 75%).
- **Run the app:** `.devcontainer/develop.sh` starts Home Assistant on port
  8123 using the `config/` dir. It only sets `PYTHONPATH`, which is NOT enough
  for HA to discover the custom integration.
- **Gotcha — integration discovery:** HA only loads custom integrations from
  `config/custom_components/`. Before starting HA, symlink it once (the whole
  `config/` dir except `configuration.yaml` is git-ignored, so this is not
  committed):
  `mkdir -p config/custom_components && ln -sfn ../../custom_components/tplink_deco config/custom_components/tplink_deco`
  Then run HA and restart it after adding the symlink so the config flow appears.
- **Gotcha — offline VM:** Harmless `aiodns Channel.getaddrinfo()` TypeErrors
  and `homeassistant_alerts` connection errors appear at startup because the VM
  has no outbound DNS; they do not block HA from initializing or the integration
  from working.
- **No hardware needed to exercise the integration end to end:** the config
  flow / API talk to a real Deco over an RSA+AES handshake. A tiny mock router
  that implements just that handshake (login, `device_list`, `client_list`,
  `performance`) is enough to complete the config flow and create
  `device_tracker`/sensor entities against `http://127.0.0.1:8080` with
  "Verify SSL" unchecked. See `tests/fixtures/` for the expected payload shapes.

<!-- entire-agent:begin -->

Read .entire/agent-guide.md for this repository's workflow, source inspection, and verification guidance.
@.entire/agent-guide.md

<!-- entire-agent:end -->
