# Failed attempt — dirty checkout

This campaign run is preserved as non-positive evidence. Between the freeze
and the formal stages, the agent edited `docs/rsi-v23.md` in the KDA
checkout, so every formal stage recorded `provenance.agent_dirty: true`.
`campaign_evidence` rejected the run (every formal stage must come from the
frozen clean checkout). The builds, duels and selection are real, but they
are not first-class evidence for the campaign. The clean re-run is in
`campaign-v23/` with a fresh manifest, preflight and freeze; the
determinism records and query regression are copied there because the
toolchain probes and Wiki queries are independent of the campaign directory.
