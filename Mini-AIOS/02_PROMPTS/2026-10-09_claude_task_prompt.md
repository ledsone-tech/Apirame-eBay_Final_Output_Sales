# GPT task prompt of record — 2026-10-09

**Purpose:** Preserve the exact GPT-generated task instructions under which this workbench was built, and record the approved scope.
**Requirement ID:** REQ-EFOS-D01
**Business question:** What was the execution worker authorized to do today?
**Owner/Reviewer:** Planner = GPT (prompt author). Executor = Claude. Reviewer — Pending confirmation.
**Status:** EXECUTED (discovery + workbench setup); implementation NOT yet authorized.

## Approved scope (as executed)

- **Authorized:** workbench setup inside the existing project, read-only discovery (file inspection, read-only SELECTs, offline unit test), documentation, evidence capture.
- **Explicitly NOT authorized:** the production fix, DB changes, BLOS rule changes, dashboard modification, live automation, commits/pushes, scheduling, secret exposure.
- **Deviations from the prompt:** none of substance. One addition: the already-applied 10:10 parser patch (made before this workbench, in an earlier session) was *discovered and documented* rather than created here — see `../03_EVIDENCE` E3.

## Prompt verbatim

> # TASK: Set Up Mini-AIOS Workbench for eBay Final Output Sales
> **Date:** 2026-10-09 · **Requirement ID:** REQ-EFOS-D01 · **Project Code:** EFOS
>
> ROLE: execution worker under the Mini-AIOS Master Instruction & Skill Guide. The GPT is responsible for planning and review. Your job is discovery, safe file creation, documentation and evidence capture.
>
> PROJECT LOCATION: `C:\Users\LED 222\eBay_Final_Output_Sales`. Create the Mini-AIOS workbench inside this existing project only. Do not create another independent project, repository or parallel sales system.
>
> OBJECTIVE — today's technical objectives:
> 1. Investigate missing October 8, 2026 eBay sales data.
> 2. Document the PostgreSQL data source and sync problem.
> 3. Investigate the `extract_prices` parser issue caused by the additional `db:€…` BLOS output line.
> 4. Document the finalized recommended price source and SKU matching rules currently used.
> 5. Prepare the work for safe technical implementation, testing, review and handover.
> **This prompt authorizes workbench setup and read-only discovery only, not the production fix itself.**
>
> PHASE 1 — EXISTING ASSET DISCOVERY: inspect the project; identify requirement/skill/evidence/capability/validation/handover files, README, Git config, dashboard scripts, source mapping, the sales extraction and `extract_prices` implementations, Oct 8 sync documentation, any existing Mini-AIOS structure; record assets and duplication risks. Decision order: Reuse → Extend → Merge → Create New. Do not overwrite or duplicate canonical documentation.
>
> PHASE 2 — CREATE THE WORKBENCH: Mini-AIOS/ with README.md and 00_REQUIREMENTS … 10_SOURCE_MAPPING (11 folders). Reuse equivalents if they exist and document the mapping. Every folder must contain at least one meaningful file.
>
> PHASE 3 — CREATE AND POPULATE FILES: the 12 named files per folder (requirement, discovery, this prompt file, evidence, validation checklist, skill DRAFT, capability, handover, daily summary OPEN, read-only SQL pack from actual schema, source mapping).
>
> PHASE 4 — DATABASE CREDENTIAL HANDLING: inspect `temp_user (1) 2.py` securely if accessible; never execute its CREATE/INSERT SQL; never print or copy the password anywhere; no credential files in version control; no sync repairs or record changes; document a blocker if unavailable.
>
> PHASE 5 — DOCUMENTATION STANDARD: every important file carries Title, Purpose, Requirement ID, Business question, Source references, Evidence references, Owner/reviewer or Pending confirmation, Status, Pass/fail criteria, Known limitations, Next action. Unknowns marked NOT VERIFIED / PENDING. No fabricated SQL outputs, validations, Git hashes or implementation results.
>
> SAFETY RULES: no deletions, no production DB changes, no BLOS business-rule changes, no live automation, no dashboard modification during setup, no unrelated changes, no commit/push, no scheduling, no secret exposure, no parent-AIOS file changes.
>
> FINAL VALIDATION: folders exist/equivalents documented; every folder has a substantive file; files hold actual inspected findings with pending items marked; existing assets checked first; nothing important overwritten; no credentials in docs; no DB modifications; dashboard and automation unchanged; requirement/evidence/validation/handover cross-reference; an unfamiliar developer can understand the project without conversation history.
>
> FINAL RESPONSE FORMAT: 1 Top Weak Point · 2 Safe Subfolder Task Performed · 3 Existing Asset Discovery · 4 Complete Folder Tree · 5 Files Created or Updated · 6 Required Evidence and Paths · 7 Duplicate/Parent-Truth Risk · 8 Validation Results · 9 Review Needed · 10 One Next Step · 11 Final Decision: GREEN / AMBER / RED.
>
> Execute discovery and safe workbench setup now, then stop and return the evidence for GPT review before implementation.

*(Condensed only in layout — section texts preserved; the operative rules are quoted in full. The original arrived as a pasted task block on 2026-10-09.)*

**Known limitations:** none.
**Next action:** GPT issues the implementation-phase prompt; store it beside this file.
