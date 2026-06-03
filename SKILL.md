---
name: source-first-catalyst-monitoro
description: Skill-first daily catalyst monitoring workflow using SourcePoint First methodology. It collects public updates from watchlist.yml topics, keywords, assets, and sources; identifies source points; grades source credibility; extracts structured events; updates theme stages; produces daily Markdown reports and alert files. No traditional web app, no complex database, no auto-trading.
version: 0.1.0
---

# source-first-catalyst-monitoro

## Purpose
Run daily via Codex Automation to monitor configured market themes and catalysts. The workflow is **Skill-first**: Codex reads configuration files, collects public information, applies SourcePoint First evidence discipline, updates lightweight state, and writes Markdown/YAML/JSONL/SQLite artifacts for review and later replay.

## Non-goals for Phase 1
- Do not build a traditional web application.
- Do not design a complex database or backend service.
- Do not implement auto-trading, order placement, position management, or portfolio advice.
- Do not produce strong investment conclusions without a traceable source point.

## Required files
- `watchlist.yml`: themes, keywords, assets, source allowlist, and search hints.
- `alert-rules.yml`: alert trigger rules.
- `state/state.yml`: current topic stages and run status.
- `state/events.jsonl`: append-only structured event log.
- `state/sources.jsonl`: append-only source-point registry.
- `reports/YYYY-MM-DD-daily.md`: daily Markdown report.
- `alerts/YYYY-MM-DD-*.md`: alert files when trigger conditions are met.

## SourcePoint First methodology
1. **No source point, no strong conclusion.** If a claim cannot be tied to a specific public source point, it must be labeled as unverified, rumor, or inference.
2. Distinguish evidence classes:
   - `fact`: official announcement, regulatory filing, public tender, government document, exchange disclosure, company IR, court or patent record.
   - `inference`: analyst or Codex reasoning derived from facts.
   - `rumor`: unverified market/social chatter.
   - `research_view`: brokerage or research report view.
   - `market_confirmation`: price/volume/sector movement confirming market attention, not proving the underlying fact.
   - `risk_disconfirming`: evidence weakening or contradicting the catalyst thesis.
3. Social media and forums are **diffusion signals only**. They may prove market attention, not the underlying fact.
4. Every event must contain: source grade, evidence summary, event type, stage impact, next verification step.
5. Every alert must explain: why it triggered, evidence, next verification, and risks.
6. Every run must update state files to support replay, backtesting, and review.

## Source credibility grading
- `S1_OFFICIAL_PRIMARY`: exchange filings, company announcements, government/regulator documents, tender platforms, court/patent databases.
- `S2_AUTHORIZED_OR_REPUTABLE`: company website/IR, official media, reputable financial media quoting named sources, industry association.
- `S3_RESEARCH_OR_DATA_VENDOR`: brokerage reports, paid databases, industry data platforms, expert conference notes with attribution.
- `S4_SOCIAL_DIFFUSION`: X/Weibo/雪球/股吧/论坛/Telegram/Discord/Reddit and influencer posts; diffusion only.
- `S5_UNKNOWN_OR_UNVERIFIED`: anonymous screenshots, unsourced summaries, copied chat logs.

## Topic stage model
- `S0_watch`: theme is monitored; no validated fresh catalyst.
- `S1_source_point_found`: credible source point found but impact uncertain.
- `S2_catalyst_verified`: source-backed catalyst is verified and relevant.
- `S3_diffusion`: market/social/media diffusion becomes broad.
- `S4_market_confirmation`: price/volume/sector chain confirms market attention.
- `S5_risk_or_fade`: risk disconfirmation, catalyst fade, or thesis weakening.

## Daily workflow
1. Load `watchlist.yml`, `alert-rules.yml`, and `state/state.yml`.
2. For each theme:
   - Search configured official, media, research, and social diffusion sources.
   - Prefer official/primary sources before media/social.
   - Deduplicate against `state/events.jsonl` by URL/hash/date/title.
3. Identify source points:
   - Record canonical URL, title, publisher, publish time, capture time, evidence class, and source grade.
   - If only social/forum evidence exists, label it `rumor` or `market_confirmation`, never `fact`.
4. Extract structured events:
   - Use `resources/event.schema.json`.
   - Include stage impact and next verification step.
5. Update theme state:
   - Move stages only when event evidence supports it.
   - Record previous stage, new stage, rationale, and supporting event IDs.
6. Evaluate alerts:
   - Key catalyst, stage upgrade, strong rumor, risk disconfirmation.
   - Write Markdown alert from `templates/alert.md`.
7. Write daily report from `templates/dailyreport.md`.
8. Append state logs and update `state/state.yml` with run metadata.

## Output rules
- Use Chinese for reports by default if watchlist topic names are Chinese.
- Keep facts, inference, rumor, research views, market confirmation, and risks in separate sections.
- Never merge social diffusion with factual confirmation.
- If evidence is insufficient, say exactly what is missing.

## Suggested Codex Automation command
```bash
# Example only; actual scheduler can call Codex with this skill directory loaded.
codex run --skill ./source-first-catalyst-monitoro \
  --prompt "Run daily catalyst monitor for $(date +%F). Use watchlist.yml and update reports/alerts/state."
```
