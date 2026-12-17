# Product brief

**FactCard — evidence-graded competitive intelligence for founders.**

## Problem
A founder preparing for a sales conversation spends hours reading competitor pricing, docs and changelogs, then writes a battlecard
that mixes quotes, guesses and wishful thinking. Generic AI summaries make it worse: confident prose, no citations, no sign of what is
uncertain, and nothing that stops an invented quote reaching a prospect.

## Who it is for
A solo founder or small team selling B2B SaaS who competes with 1–3 named products and must decide what to claim in sales conversations.

## What it does
1. The founder describes their product and a positioning hypothesis and enters public competitor page URLs.
2. FactCard collects the pages safely, extracts claims with exact quotations, and checks every quotation against the stored text.
3. It surfaces conflicts, missing evidence, outdated sources and where the hypothesis is *not* supported.
4. The founder reviews evidence, challenges anything, and explicitly approves.
5. Only then can the battlecard be exported (Markdown, PDF, JSON).

## What makes it different
- **Evidence grades, not confidence prose** — SOURCE_STATED / INFERENCE / CONFLICT / INSUFFICIENT_EVIDENCE / OUTDATED_SOURCE.
- **Deterministic verification** — models propose, Python verifies; failures are shown, not hidden.
- **Human approval is a server-side lock**, bound to a revision and content hash.
- **Equal access** — runs on a local open-weight model; no paid API.
- **Honest time-saved** — measured against a baseline the founder recorded, or "Baseline not recorded".

## Scope guard (not built)
Multi-user accounts, billing, CRM/email integrations, scheduled monitoring, crawling beyond founder-entered URLs, auto-publishing.

## Success criteria
A founder can go from URLs to an approved, source-linked battlecard; any fabricated quote is blocked; export is impossible without
approval; every number on the time-saved screen can be traced to a recorded measurement.
