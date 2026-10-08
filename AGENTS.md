# FixPi delivery contract

Runtime owner: semcod/fixpi. Reuse fixos as the command execution dependency.
Tickets are allocated through the established C2004 Planfile allocator; initial user request is PLF-3007 / maskservice/c2004#475. Do not fabricate ticket IDs.
Use canonical wellmanifest Worktrees v5 and a bounded owned lease. One writer per ticket/worktree. Keep checkpoints and receipts in ignored .subactor paths. Preserve unknown work.
Keep repairs local and typed: no arbitrary user shell, fixed LAN IPs, SSH trust weakening, firmware flashing, destructive cleanup or hardware actuation. Keep offline diagnostics usable without an LLM or internet.
Adopt pinned nl-dsl-llm, nl-api-llm and nl-uri-dsl-llm schemas; test every adapter against the same dispatcher. Run affected pytest and packaging checks before delivery.
Publish through independently protected OneDev/Validator profiles; absent profile is a publication gap, not approval to self-merge. Separate local commit, PR, merge and deployment evidence.
