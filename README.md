# source-first-catalyst-monitoro

Phase-1 CodexSkill scaffold for daily SourcePoint First catalyst monitoring.

## Directory structure
```text
source-first-catalyst-monitoro/
  SKILL.md
  watchlist.yml
  alert-rules.yml
  resources/
    source-grades.yml
    stage-model.yml
    event.schema.json
  templates/
    dailyreport.md
    alert.md
  state/
    state.yml
    events.jsonl
    sources.jsonl
  reports/
  alerts/
  samples/
    mlcc-fenghua/
      events.sample.jsonl
      dailyreport.sample.md
      alert.sample.md
```


## Phase 2 lightweight runner

Run sample mode:

```bash
python run_daily.py --date 2026-06-03 --sample
```

Run with manual intake:

```bash
mkdir -p intake
# create intake/2026-06-03.yml
python run_daily.py --date 2026-06-03
```

Outputs:
- `reports/YYYY-MM-DD-daily.md`
- `alerts/YYYY-MM-DD-*.md`
- `state/events.jsonl`
- `state/sources.jsonl`
- `state/state.yml`
- optional `state/events.sqlite`

The runner is intentionally small. It performs deterministic classification, stage update, alert rendering, and state persistence. External collection can be added later as source adapters, but the SourcePoint First evidence rules should remain unchanged.
