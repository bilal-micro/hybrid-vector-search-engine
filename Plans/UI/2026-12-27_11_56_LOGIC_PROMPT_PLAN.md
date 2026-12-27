# Logic Prompt Plan — Complete Project Rename to `hybrid-vector-search-engine`

## Goal & UI Context
The project was renamed from `SearchEngine-NLP` to `hybrid-vector-search-engine`. The UI/showcase files (`showcase/architecture-simulation.svg`, `showcase/ArchitectureSimulator.tsx`) were already updated in UI Style chat to the display name **Hybrid Vector Search Engine** (Title Case) with the exact slug **hybrid-vector-search-engine** reserved for identifiers/paths. The remaining non-UI files must be updated in a Logic/Docs chat because UI Style isolation forbids editing them.

## Exact Assumed Contracts / Required Changes
| File | Current Lines | Required Change |
| :--- | :--- | :--- |
| `portfolio-meta.json` | L2, L3 | `"slug": "hybrid-vector-search-engine"` (verify external portfolio routing / links before deploy) and `"title": "Hybrid Vector Search Engine — Bilingual Semantic Product Search"`. Also review `positioning`/`solution`/`architectureHighlights` prose that still describes the old in-memory NumPy + standby Celery architecture if a docs refresh is in scope. |
| `README.md` | L1, L12 | H1 → `# Hybrid Vector Search Engine — Bilingual Semantic Product Search Engine (EN / AR)`; image alt → `![Hybrid Vector Search Engine Live Architecture Simulation](showcase/architecture-simulation.svg)`. Update any other project-name mentions while keeping clone/remote URLs consistent with `https://github.com/bilal-micro/hybrid-vector-search-engine`. |
| `docs/PROJECT_CONTEXT.md` | L1, L4, L7, L19 | Title → `# Project Context Pack — Hybrid Vector Search Engine`; overview prose → `Hybrid Vector Search Engine`; directory tree root → `hybrid-vector-search-engine/`. Update the local repository path on L4 to the verified current working copy path instead of assuming one. |
| `docs/flows/01_system_architecture.excalidraw` | L32, L33 | `"text"` and `"originalText"` → `"01 — System Architecture (hybrid-vector-search-engine)"` or `(Hybrid Vector Search Engine)` per confirmed display convention; verify the title box width still fits (widen if needed). |
| `EXECUTION_SUMMARY.md` | L1 (optional) | Optionally update H1 to `# Execution Summary — Hybrid Vector Search Engine`. Keep L41 historical SQLite filename `SearchEngine-NLP_20261226T210452Z.sqlite3` unchanged for auditability. |

**Leave unchanged (historical logs):**
- `Plans/Documentary/2026-12-26_22_57_TODO_PLAN.md` (L1, L15, L16)
- `Plans/Logic/2026-12-26_23_02_TODO_PLAN.md` (L7, L8)
- `EXECUTION_SUMMARY.md` L41 historical index filename

**Out of scope / check separately:** local workspace directory name, `searcher` MCP project key, and any `portfolio-meta.json` architecture prose still describing the pre-`pgvector` design. No branding references exist in `django/core/settings.py`, `docker-compose.yaml`, or `.env.example`.

## Acceptance Criteria
- Case-insensitive grep for `searchengine` in non-historical, non-`Plans/UI` files returns 0 matches (historical plan logs and the historical SQLite filename exception noted above may remain).
- `portfolio-meta.json` remains valid JSON.
- `docs/flows/01_system_architecture.excalidraw` remains valid JSON and the architecture title renders without clipping.
- No changes to backend application code or UI showcase files.

## Ready-to-Use Logic Chat Prompt
```text
In repository base_path (active repo: hybrid-vector-search-engine), finish renaming the project from `SearchEngine-NLP` to `hybrid-vector-search-engine`.

Display name convention: use `Hybrid Vector Search Engine` (Title Case) for human-readable titles, headings, and prose, and `hybrid-vector-search-engine` for technical identifiers, slugs, and paths.

Update these files only:
1. `portfolio-meta.json`: set `"slug": "hybrid-vector-search-engine"` and `"title": "Hybrid Vector Search Engine — Bilingual Semantic Product Search"`. Flag (do not silently break) any external link coupling for the slug change. Also note that architecture prose still references the old in-memory NumPy design — update only if a docs refresh is part of this task.
2. `README.md`: update the H1 heading (line 1) and the SVG image alt text (line 12) to the new display name. Keep repository/remote URLs aligned with `https://github.com/bilal-micro/hybrid-vector-search-engine`.
3. `docs/PROJECT_CONTEXT.md`: update the H1 title, overview prose, and directory-tree root (`hybrid-vector-search-engine/`). Verify the actual local repository path and update line 4 accordingly rather than guessing.
4. `docs/flows/01_system_architecture.excalidraw`: update the title element `"text"` and `"originalText"` on lines 32–33 to `01 — System Architecture (Hybrid Vector Search Engine)` and ensure the box width still fits the longer string.
5. `EXECUTION_SUMMARY.md`: optionally update the H1 to `# Execution Summary — Hybrid Vector Search Engine`; keep the historical `SearchEngine-NLP_20261226T210452Z.sqlite3` filename on line 41 unchanged.

Do NOT modify historical plan logs under `Plans/Documentary/` or `Plans/Logic/` (keep literal for auditability). Do NOT modify `showcase/` files (already updated in the UI Style chat).

Verify: case-insensitive search for `searchengine` across the repo returns only intentional historical-log/filename matches; `portfolio-meta.json` and the `.excalidraw` file parse as valid JSON; review `git diff` and run `searcher.remap_files` for changed files.
```
