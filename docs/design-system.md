# UI design system and page map

## Interface principles

EvalLab uses a compact, data-first interface. Charts and summary numbers appear only when backed by stored runs. Empty states explain the next useful action. The landing page uses “Evaluate before you deploy.” and routes to documentation, registration or the workspace. No invented model results appear in its preview; the preview may show static interface chrome with an explicit “example layout” label until real screenshots exist.

## Tokens and interaction

| Element | Proposal |
| --- | --- |
| Typography | Inter with system sans fallback; ui-monospace for IDs, prompts, JSON and numerical tables. Base text 14px in application views, accessible line height. |
| Light | Background `#f8f9fa`, surface `#ffffff`, text `#1d2329`, muted `#5d6873`, border `#dce1e5`. |
| Dark | Background `#111417`, surface `#191d21`, text `#edf0f2`, muted `#a4adb5`, border `#343b42`. |
| Accent | Teal `#087f76` for primary action and focus, with contrast-adjusted dark variant. Status colors are separate and always paired with text. |
| Shape | 4–6px radius, 1px borders, little or no shadow. |
| Spacing | 4px scale; common controls 32–36px tall; tables use 40px rows by default with optional density control. |
| Accessibility | Visible keyboard focus, semantic labels, logical tab order, contrast checks, reduced motion, textual chart summaries, full keyboard operation for menus and dialogs. |

The shell has a narrow left sidebar for Projects, Models, Datasets, Prompts, Experiments, Results, Regressions and Reports; a top bar carries project switcher, breadcrumbs, job status and profile. Page actions stay beside page titles. Table filters are explicit and saved in URL query parameters. Long text opens in an inspector panel or dedicated page, never truncates without a way to view it.

## Pages and data contracts

| Page | Primary content and action | Empty state |
| --- | --- | --- |
| Landing, docs, login, registration | Short product explanation, installation and auth forms. | N/A |
| Workspace and projects | Membership list, create project, recent real runs. | “Create a project to organize evaluations.” |
| Project dashboard | Run counts, cases, score and latency distributions, model comparisons and recent regressions from dashboard API. | Link to add a model, dataset and prompt. |
| Model registry | Provider, model ID, endpoint scope, last real connection check, parameter editor. | “Connect Ollama or another configured provider.” |
| Datasets and editor | Versions, validated import, case table, filters, duplicate warning, stats and export. | Link to create or import a dataset. |
| Prompts and editor | Template variables, version history, notes and side-by-side diff. | Link to create first prompt. |
| Experiments and new experiment | Draft table and structured configuration wizard with dataset/prompt/model/metric checks. | Link to configure first experiment. |
| Live run | State, completed/failed counts, event timeline, cancel and per-case results. | Waiting state tied to actual queued run. |
| Results and inspector | Filtered result table; input, rendered prompt, output, metric diagnostics, timings, errors, retries and reviews. | Clear no-results message for active filters. |
| Comparison and regression | Compatibility warnings, paired changes, newly failed/recovered cases and rule outcomes. | Prompt to select two completed runs. |
| Reports | Export formats, run manifest, methodology and limitations. | Link to a completed run. |
| Settings | Profile, sessions, project members, credential rotation entry and API keys when implemented. | No non-functional controls. |

Charts use measured values and show sample size, metric version, denominator and missing-data state. P50/P95/P99 require enough observed requests to be meaningful; small samples display the exact sample count and do not imply statistical confidence. The correlation view is hidden or marked unavailable when data is insufficient.

## Component inventory

Application shell, project selector, data table, filter bar, form field, code editor, JSON viewer, metric cell, status text, progress timeline, side-by-side diff, confirmation dialog, toast and chart frame. Use accessible headless primitives for dialogs, menus and selects. Prefer one shared result inspector over duplicating details across pages.

