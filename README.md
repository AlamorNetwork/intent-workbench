
<div align="center">

<img src="assets/hero.svg" alt="Intent Workbench — Define before you generate" width="100%" />

<br />

**A local-first intent engineering workbench for AI-assisted software development.**

Turn a project's goals, constraints, visual references, requirements, and acceptance criteria into a **reviewable, portable handoff** for coding agents.

<br />

![Status](https://img.shields.io/github/v/release/AlamorNetwork/intent-workbench?include_prereleases)
![Python](https://img.shields.io/badge/Python-3.10%2B-33343C?style=flat-square&logo=python&logoColor=white)
![Interface](https://img.shields.io/badge/UI-charcoal-22232A?style=flat-square)
![Architecture](https://img.shields.io/badge/architecture-local--first-494353?style=flat-square)
![Agents](https://img.shields.io/badge/coding_agents-tool--agnostic-686070?style=flat-square)

[Quick start](#-quick-start) · [Features](#-what-you-can-do) · [Workflow](#-how-it-works) · [Project tabs](#illustrated-guide-to-all-15-project-tabs) · [JSON & assets](#-json-and-visual-references) · [Limitations](#-current-limitations)

[🇮🇷 فارسی](README.fa.md) | [🇬🇧 English](README.md)

</div>

---

## The idea

**Stop asking a coding agent to guess what you meant.**

Most AI coding workflows mix requirements discovery, product design, architecture, and implementation in the same conversation. Intent Workbench separates **defining the work** from **doing the work**:

- The **human** owns scope, priorities, reference fidelity, and final approval.
- The **Workbench** helps structure and package those decisions.
- The **coding agent** implements the agreed contract in its own environment.

**This is not an agent harness, IDE, LLM router, or code execution engine.** Intent Workbench does not run your coding agent or manage its token budget. It generates files you can inspect, edit, export, and hand to the tool of your choice.

<div align="center">
  <img src="assets/workflow.gif" alt="Animated four-step workflow: Define → Structure → Package → Build" width="100%" />
</div>

## ✨ What you can do

| Workspace | Capabilities |
|:--|:--|
| **Project Intent** | Describe the product, intended audience, scope, non-goals, technical constraints, and fixed requirements. |
| **Requirements** | Manage traceable requirements, priorities, dependencies, change policies, and acceptance criteria. |
| **Visual Intent** | Define screens and link references to individual requirements. Distinguish inspiration from structural or strict references. |
| **User Journeys** | Document end-to-end acceptance scenarios and separate planned tests from executed results. |
| **Skill & Role Bank** | Select instruction-based project Skills and expert-role briefs; review suggestions before including them in an agent handoff. |
| **Execution Planner** | Create and edit tasks, dependencies, statuses, ownership, and evidence; exchange a task board with the coding agent manually. |
| **Document Manager** | Maintain project-level agent guidance and companion documents. |
| **Preflight & Export** | Find missing or inconsistent contract fields, then export a portable project package. |
| **JSON import/export** | Fill projects manually or obtain structured JSON from another model, then review everything locally. |

> **Approval matters:** AI-produced suggestions and imported data are not automatically approved requirements. Confirm critical choices before handoff.

## 🖥️ Interface preview

<div align="center">
  <img src="assets/workbench-demo.jpg" alt="Workbench dashboard with synthetic demo data" width="94%" />
  <br />
  <sub>Synthetic demo projects</sub>
</div>

## 🚀 Quick start

**Requirements:** Python 3.10+ and a modern web browser. The core local server uses the Python standard library.

```bash
# Clone your repository once you publish it
# git clone https://github.com/AlamorNetwork/intent-workbench.git
# cd intent-workbench

python server.py
```

Open **http://127.0.0.1:8787**.

On Windows, you can also run `start-windows.bat` from the project root.

> Local-first does not mean public-network hardened. Keep the development server on your machine and do not expose it directly to the internet.

The Home view shows recent projects with the contract version, approval status
and last update time. On mobile, open the right-side navigation from the top bar.
The Python launcher is in `server.py`. The `workbench/` package contains the local
storage, contract services and HTTP routes.

### Run the tests

```bash
python -m unittest discover -s tests -v
```

The source snapshot used to prepare this README passed **32 unit tests** in the packaging environment. Browser-wide interactive testing, device-specific validation, and third-party installation flows have **not** been independently verified here.

## 🧭 How it works

1. **Define** — Write the project goal, boundaries, requirements, and acceptance criteria.
2. **Ground** — Attach design references to screens and requirements; declare what must be preserved and what may change.
3. **Plan** — Choose appropriate Skills/role briefs and organize work into verifiable tasks.
4. **Review** — Run preflight, inspect open questions, and approve the contract.
5. **Package** — Export documents and machine-readable artifacts for a coding agent.
6. **Verify** — Test the agent's result against the approved contract and record your evidence.

```mermaid
flowchart LR
  A[Human intent] --> B[Structured project]
  B --> C[Visual and functional requirements]
  C --> D[Review and preflight]
  D --> E[Portable contract]
  E --> F[Your coding agent]
  F --> G[User acceptance testing]
  G -. Feedback .-> B
```

### Contract handoff example

A project export can include documents such as:

```text
project-handoff/
├── AGENTS.md
├── PROJECT_INTENT.md
├── REQUIREMENTS.md
├── ACCEPTANCE_TESTS.md
├── VISUAL_INTENT.md
├── USER_JOURNEYS.md
├── EXECUTION_PLAN.md
├── TASK_BOARD.json
├── CONTRACT_AUDIT.md
├── .agents/
│   └── skills/
│       └── project-intent/
│           └── SKILL.md
└── references/
    └── ...
```

Exact filenames and contents depend on the exported project and selected resources; the example illustrates the handoff pattern, not an API compatibility guarantee for every coding agent.

## Generate your Project JSON with any AI model

The standalone [extraction kit 1.7.2](docs/extraction/intent-workbench-extraction-kit-1.7.json) includes the complete validation schema, an example, 63 roles, 31 skills and 21 Workbench capabilities. The JSON dialog also offers the blank template, example and schema as separate downloads. Use the [Engineering Atlas project context](docs/extraction/PROJECT_CONTEXT.json) when asking a model to advise on that project.

**Schema 1.7** is available from the import dialog. Use the
[current template](template_v1.7.json) and
[1.7 extraction prompt](AI_EXTRACTION_PROMPT_1.7.md) for portable settings,
proposed decisions and typed references to local evidence and reports.
[Schema guide and examples](docs/PORTABLE_CONTRACT.md#schema-17)

### Schema 1.6 compatibility

1. Run `python server.py`, open the local address it prints, and use **Import JSON → Download AI Extraction Kit**. You can also retrieve `/api/extraction-kit` from the running app.
2. Give the kit and the prompt below to your chosen AI model with the conversation, files, and images you intend it to use.
3. Save the response as UTF-8 JSON or paste it into **Import JSON**. Review the import as a draft, run Preflight, and approve only after a human review.

```text
# INTENT WORKBENCH v0.9 — AI EXTRACTION CONTRACT

You are a requirements engineer and context compiler. Analyze the conversation, accessible images and documents. DO NOT write code.

1. Return ONLY one valid JSON document matching `template` of the supplied extraction kit. Use schema_version 1.6. Do not include commentary or Markdown fences.
2. Extract all confirmed requirements and exact source provenance. Keep unapproved ideas flagged as such, and use `approval` rather than `locked` for uncertain requirements.
3. The extraction kit contains `available_skills` and `available_roles`. Examine their descriptions, then put ONLY genuinely useful entries into `bank.skills` and `bank.roles` using their exact IDs and fields. Those selections are proposals pending human review, not installed execution agents. If no role fits, leave empty and explain in notes. Never invent a role ID.
4. Produce detailed `screens`: for EACH real screen or distinct flow described by evidence, include name, purpose, layout, components, interactions, states, responsive, tokens, acceptance, role, related_requirements. If exact styling is unknown use NOT_SPECIFIED; do not claim it is approved. Do not create placeholder empty screens.
5. Produce realistic `journeys` for critical end-to-end user actions with name, preconditions, numbered steps, expected outcome and requirement links. Set `actual` to empty and `status` to `not_run` unless verified user-test evidence explicitly exists. Do not fabricate pass results. Do not leave six fake blank tests.
6. Preserve image references and `reference_ids`; images not directly available must be `mentioned_only` or `external_url_only`, not `attached`.
7. Include implementation tasks and dependencies where grounded, but do not mark tasks `done` without test evidence.
8. All required JSON keys from the template must be present. JSON must parse, with no trailing commas. If unknown, leave exact value `NOT_SPECIFIED` and explain open decisions in `conflicts`.
9. Never assert that a repo was inspected if source code is unavailable. Minimize duplication and keep acceptance criteria measurable.

Output the full JSON now.

Use NOT_SPECIFIED only in appropriate text fields. Keep arrays and objects correctly typed, using empty collections when no entries are supported. Preserve stable IDs and reciprocal reference links. A human must review any proposed decisions before approval.
```

Minimal Schema 1.6 example. Add real entities from your evidence using the kit template.

```json
{"schema_version":"1.6","project":{"title":"Example","summary":"","audience":"","goals":[],"non_goals":[],"technical":"","constraints":[]},"requirements":[],"references":[],"screens":[],"journeys":[],"tasks":[],"design_system":"","architecture":"","workflow":"","conflicts":"","notes":"","bank":{"skills":[],"roles":[],"documents":{}}}
```

## Update or remove a project

Open an existing project and use **Update this project with JSON** to preview and merge a new draft. Both versions are saved in History. The sidebar **Import JSON** action creates a new project. Use **Delete project** to move a project to **Project Trash**, where you can restore it with its images and history.

## Import an existing project folder

Choose **Import from project folder** to bring an existing Workbench export into
the app or create a draft from recognized project documents. Review the preview
and apply follow-up JSON changes from inside that project. See the [folder import
guide](docs/CONTRACT_TOOLS.md#import-an-existing-project-folder).

## Contract tools

Use **Traceability** to find documentation gaps, **History** to compare or restore snapshots, and **Handoff Profiles** to preview a Codex, Claude Code, or generic ZIP. **Acceptance Evidence** imports and reports test results locally. **AI Review** is optional and requires a local provider configuration and consent on each preview.

See the [migration, provider setup and evidence format guide](docs/CONTRACT_TOOLS.md).

## Workspace AI review and Engineering Atlas

Set up the optional AI connection from the sidebar before selecting a project.
The connection test uses a sample message. Project review shows the outgoing
payload and asks for confirmation before sending selected data. See the [AI
review guide](docs/CONTRACT_TOOLS.md#optional-ai-review).

Engineering Atlas can search a bundled catalog and produce an advisory sidecar
offline. Open **Atlas tools** in Workbench or use the standalone command line.
The standalone vault adds six selectable starter packs, local DocSet import,
locally resolvable citations and optional loopback models. See the [Atlas guide](docs/atlas/README.md#offline-knowledge-vault).

## Illustrated guide to all 15 project tabs

Open a project, then use the tabs beneath its title. The screenshots follow a fictional neighborhood library website from its first draft to a handoff with test evidence. Expand a tab’s entry for its screenshot and steps. The Persian labels match the interface.

Follow one result through the project. `REQ-001` defines opening hours, `UI-001` places them on the home page, `TASK-001` assigns the work, and `UAT-001` checks the result.

| What you want to do | Where to start |
|---|---|
| Define the project and its screens | [Project Brief, Requirements, References and Screen Design](#define-the-project) |
| Prepare implementation | [Task Board, User Journeys, Skill and Role Bank and Project Knowledge](#prepare-implementation) |
| Review changes and hand off the contract | [Review, Traceability, Contract History and Handoff Profiles](#review-and-hand-off) |
| Evaluate decisions and record results | [AI Review, Atlas Tools and Acceptance Evidence](#evaluate-and-record) |

### Define the project

<details open>
<summary><strong>01 · Project Brief · شناسنامه</strong></summary>

Set the project name, product goal, audience, constraints and out-of-scope work. Enter separate goals and limits on separate lines, then choose **Save** (ذخیره). To apply a follow-up JSON draft to this project, use **Update this project with JSON** (به‌روزرسانی این پروژه با JSON) and review the preview before confirming.

![Project Brief with the library website’s goal, audience and constraints](assets/project-tabs/01-intent.jpg)

</details>

<details>
<summary><strong>02 · Requirements · نیازمندی‌ها</strong></summary>

Add a requirement for each verifiable outcome. Open its card, describe the behavior, write an observable acceptance criterion, and set its category, priority and change policy. Link relevant references and dependencies. For the library, a reader should see today’s opening hours on the home page.

![Expanded requirement showing its expected behavior, priority and change policy](assets/project-tabs/02-requirements.jpg)

</details>

<details>
<summary><strong>03 · References · مراجع</strong></summary>

Upload an image or add a source link. Set its role to **Inspiration**, **Structure** or **Strict**, describe what to preserve or may change, and link it to relevant requirements. Uploaded images travel with the ZIP. A URL-only reference travels as metadata.

![References with a local library wireframe and the image upload area](assets/project-tabs/03-references.jpg)

</details>

<details>
<summary><strong>04 · Screen Design · طراحی صفحات</strong></summary>

Add a screen and specify its purpose, layout, components, interactions and states. Describe what changes on a narrow display and link the screen to its requirements. Use the acceptance field to make the responsive result checkable.

![Screen Design showing the library home page’s purpose, layout and components](assets/project-tabs/04-visual.jpg)

</details>

### Prepare implementation

<details>
<summary><strong>05 · Task Board · برنامه و To-Do</strong></summary>

Add tasks by hand, generate a starting board from requirements, or import a task board JSON. Set phase, owner, dependencies and linked requirements. Use the status filter to find blocked or active work. A completed task requires verification evidence. The contract ZIP includes the task board and execution plan.

![Task Board with phases, status counts and example implementation tasks](assets/project-tabs/05-tasks.jpg)

</details>

<details>
<summary><strong>06 · User Journeys · تست مسیر کاربر</strong></summary>

Describe the starting conditions, user actions and expected outcome. Link the journey to its requirements, then record the actual outcome and status after testing. For keyboard access, write down how to reach the Events link with Tab and open it with Enter.

![User Journeys with preconditions, steps and expected results](assets/project-tabs/06-journeys.jpg)

</details>

<details>
<summary><strong>07 · Skill and Role Bank · بانک ابزار و نقش</strong></summary>

Search the bundled catalog, add a custom skill or role, or import a local JSON role catalog. Review the selected guidance and edit the supported handoff notes. The project includes these instructions in its export for the receiving team or tool to review and use.

![Skill and Role Bank with searchable catalogs and selected project skills](assets/project-tabs/07-bank.jpg)

</details>

<details>
<summary><strong>08 · Project Knowledge · دانش پروژه</strong></summary>

Keep the design system, architecture, development workflow, open conflicts and notes with the project. Document decisions with context, such as why the library site uses static pages. Save the changes to include them in the project JSON and contract ZIP.

![Project Knowledge with design system, architecture and workflow notes](assets/project-tabs/08-context.jpg)

</details>

### Review and hand off

<details>
<summary><strong>09 · Review · بازبینی</strong></summary>

Run the contract audit and inspect the findings. Return to the relevant tabs to resolve blockers and confirm the project is ready for approval. Save the approved project and download its contract ZIP, or export the portable project JSON from Review.

![Review with contract audit results and export controls](assets/project-tabs/09-review.jpg)

</details>

<details>
<summary><strong>10 · Traceability · ردیابی نیازمندی‌ها</strong></summary>

Search for a requirement or filter by coverage and missing links. Follow a row to the linked screen, reference, task or journey. Filter for missing acceptance criteria to find requirements that need a way to verify them. Use Acceptance Evidence to see reported test results.

![Traceability matrix linking requirements to screens, references, tasks and journeys](assets/project-tabs/10-trace.jpg)

</details>

<details>
<summary><strong>11 · Contract History · تاریخچه قرارداد</strong></summary>

Create a named snapshot and add a change note. Select a baseline and compare it with another snapshot or the current contract. To restore an earlier version, review the restore preview and then confirm. Download a full backup when you want a separate copy of the project history.

![Contract History with named snapshots and comparison controls](assets/project-tabs/11-history.jpg)

</details>

<details>
<summary><strong>12 · Handoff Profiles · پروفایل‌های تحویل</strong></summary>

Choose **Codex**, **Claude Code** or **Generic Coding Agent**. Inspect the file manifest and reference availability, then download the ZIP for the receiving environment. The profile supplies its own entry document alongside the project contract.

![Handoff Profiles showing the Codex package manifest](assets/project-tabs/12-handoff.jpg)

</details>

### Evaluate and record

<details>
<summary><strong>13 · AI Review · ارزیابی AI</strong></summary>

Configure the provider in **AI Connection Settings**. Back in the project, redact sections, choose eligible images if your model supports vision, and optionally set the focus and weights. Preview the exact outgoing request and send only after confirming. Treat ratings and suggestions as advisory. The screenshot uses a sample connection.

![Optional AI Review with redaction, image selection and a sample provider](assets/project-tabs/13-ai-review.jpg)

</details>

<details>
<summary><strong>14 · Atlas Tools · ابزارهای Atlas</strong></summary>

Search the bundled engineering catalog, such as for SQLite. Fill the JSON engineering profile with known classes and project facts, then choose **Preview analysis** (پیش‌نمایش تحلیل). Inspect the recommendations and open questions, then save the proposed report or download its JSON. For versioned documentation packs and local models, see the [Atlas vault guide](docs/atlas/README.md#offline-knowledge-vault).

![Atlas Tools with a SQLite catalog search and a static-site recommendation](assets/project-tabs/14-engineering.jpg)

</details>

<details>
<summary><strong>15 · Acceptance Evidence · شواهد پذیرش</strong></summary>

Choose a JSON or CSV result file and preview how its rows map to existing IDs. Fix unmatched entries before confirming the import. Filter the report by requirement, status, source, type or date, then download JSON, CSV or Markdown. Requirements without a reported result remain **unverified**. See the [evidence format](docs/CONTRACT_TOOLS.md#acceptance-evidence-format).

![Acceptance Evidence showing one synthetic result and two unverified requirements](assets/project-tabs/15-evidence.jpg)

</details>

## 🧩 JSON and visual references

The application supports project JSON import/export and provides an **AI Extraction Kit** with a template and curated Skill/Role information for the upstream model.

Two supported creation paths:

- **Manual:** Fill in project fields, edit requirements, and attach images inside the app.
- **Assisted:** Give the extraction kit to a model familiar with the project, import its JSON response, then review the proposed requirements, roles, screens, and journeys.

Reference images can be attached to requirements. For portable JSON exports, image bytes may be embedded in the supported image-data field. External URLs are **not the same** as attached files; verify that the agent handoff actually contains the assets you need.

Project JSON uses a versioned schema. The current source snapshot exports schema **`1.6`** and can import earlier supported versions.

## 🎭 Skills and expert roles

Skill files and role briefs provide **task-specific guidance**, not extra system authority.

- Import or curate a role catalog; choose only roles relevant to the project.
- Include selected instruction-based Skills in an exported project.
- Keep third-party sources and licenses in mind before sharing their content.
- Selecting a role does **not** create a real subagent unless the target coding environment supports and invokes one.
- Unknown third-party scripts are **not** automatically executed.

## 🔒 Design boundaries

Intent Workbench is intentionally **a preparation and documentation tool**:

**In scope:** authoring, reference linking, review, controlled document generation, JSON interchange, manual agent handoff, and evidence tracking.

**Out of scope:** invoking or supervising coding models, automatic code execution, live token metering, orchestration of subagents, unattended repository mutation, or claiming that instructions cannot be ignored by an agent.

Contract files are project-level instructions. A coding agent's actual instruction hierarchy and tool permissions still apply.

## 🧪 Quality and trust

- A successful build does not prove correct behavior or visual fidelity.
- A completed checklist entry is not independent test evidence.
- An imported model suggestion is not an approved product decision.
- A reference URL is not an available local image file.
- The Workbench cannot guarantee that a coding agent follows every instruction.

Use a real user-acceptance pass before marking an application complete. Back up project data before upgrading installations or writing exported files into an existing repository.

## 🤝 Contributing

Issues and pull requests are welcome. For bug reports, include your OS, Python version, steps to reproduce, and a **redacted** sample project JSON. Never attach tokens, passwords, private media, or unreviewed personal project files.

Before opening a PR, run:

```bash
python -m unittest discover -s tests -v
```

## 📜 License

Workbench is distributed under the [MIT License](LICENSE). Check the applicable licenses before redistributing third-party materials.

---

<div align="center">

**Make intent explicit. Keep implementation flexible. Let the human decide what “done” means.**

<sub>Intent Workbench · Define before you generate.</sub>

</div>
