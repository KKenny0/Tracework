# Reporting Narrative Contract

Use `python <this-skill>/scripts/tracework_raw.py read-report --cwd <project-root> --report <daily|weekly|monthly> --start YYYY-MM-DD --end YYYY-MM-DD` (add `--scope` only for explicit user choice; `--as-of` only for explicit cutoffs).

## Scope & Failure Boundaries
- Consume only projects returned under `groups`; never read excluded projects or leak `personal`/`unassigned` names, paths, or refs into `work` output. `all` keeps separate complete sections per group.
- `status=partial`: return a conversation draft from surviving projects, disclose failures, and save only on explicit request (`explicit_save_only`). `conversation_only`: write nothing. `status=blocked`: stop and explain the metadata error without falling back to raw/Git.
- Reading reports never mutates raw or advances watermarks. If `unscanned_sessions` is non-empty before finalizing a thin/`limited` report, mention it and offer `tracework_sessions.py list-period`.
- Admit visible conversation facts only when project, group, and work date fall in scope/period; deduplicate exact entry/commit/message refs and keep raw/conversation disagreements `limited`.

## Narrative Spine, Truth Layers & Clarity
- **Spine**: starting situation -> decisive movement -> observable end state -> management meaning -> closure boundary (closed vs remaining gate). Commits, files, lines, and active days are coverage metadata, never outcomes.
- **Closure types**: `delivery`, `decision`, `risk`, `learning`. Keep `O#/W#/D#/E#` out of main prose (place compact mappings in the appendix when drill-down helps).
- **Five truth layers**: keep `recorded intent`, `implemented structure`, `tested behavior`, `observed effect`, and `target design` distinct. Grade claims `verified` (independent proof), `recorded` (raw/admitted record only), or `limited` (git fallback, inference, or conflict).
- **Clarity**: use one consistent name per object; embed verification scope, sample, and limits inline beside each claim (e.g., `"已在 22 个真实样本完成字节级回验，待生产流量灰测"`, not boilerplate disclaimers like `"（仅本地验证，生产未验证，收口条件未记录）"`); distinguish proposals, decisions, implementation, and observed effects; avoid empty buzzwords ("推进", "闭环", "赋能").
- **Prose craft (evidence wins)**: cut/ground copy-pasteable sentences; link paired facts with explicit evidenced `因为/尽管/所以` (`because/although/so`) or split them (no juxtaposed fake causality); drop `"不是 X，而是 Y"`, forced triads, empty importance words (`crucial`/`pivotal`/`显著的`), topic intros, and closing platitudes (stop at the last boundary); take a clear supported stance (plain doubt, no both-sides waffle) and lead with the sharpest conclusion without smoothing raw specifics.
