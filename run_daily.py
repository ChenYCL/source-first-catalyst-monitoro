#!/usr/bin/env python3
"""
Phase-2 lightweight runner for source-first-catalyst-monitoro.

Design constraints:
- No web app.
- No complex database.
- No auto-trading.
- Persistent artifacts are YAML, JSONL, Markdown, and optional SQLite.

The runner supports two modes:
1. Offline/sample mode: uses samples/manual-intake/*.yml or built-in sample files.
2. Online-lite mode: optionally consumes manually prepared RSS/search JSON files.

This intentionally avoids pretending that social/forum chatter is fact evidence.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

try:
    import yaml
except ImportError as e:
    raise SystemExit("PyYAML is required. Install with: pip install pyyaml") from e

ROOT = Path(__file__).resolve().parent
STAGE_ORDER = [
    "S0_watch",
    "S1_source_point_found",
    "S2_catalyst_verified",
    "S3_diffusion",
    "S4_market_confirmation",
    "S5_risk_or_fade",
]

SOURCE_GRADE_RANK = {
    "S1_OFFICIAL_PRIMARY": 1,
    "S2_AUTHORIZED_OR_REPUTABLE": 2,
    "S3_RESEARCH_OR_DATA_VENDOR": 3,
    "S4_SOCIAL_DIFFUSION": 4,
    "S5_UNKNOWN_OR_UNVERIFIED": 5,
}

EVIDENCE_CLASS_BY_GRADE = {
    "S1_OFFICIAL_PRIMARY": "fact",
    "S2_AUTHORIZED_OR_REPUTABLE": "fact",
    "S3_RESEARCH_OR_DATA_VENDOR": "research_view",
    "S4_SOCIAL_DIFFUSION": "rumor",
    "S5_UNKNOWN_OR_UNVERIFIED": "rumor",
}

EVENT_TYPES = {
    "price_increase": ["涨价", "提价", "价格上调", "price increase"],
    "order": ["订单", "大单", "中标", "定点", "order", "design-win"],
    "capacity_expansion": ["扩产", "产能", "投产", "产线", "capacity"],
    "demand_update": ["需求", "交期", "供不应求", "景气", "demand", "lead time"],
    "policy_support": ["政策", "补贴", "指引", "规划", "policy"],
    "risk_disconfirming": ["降价", "库存", "需求疲软", "产能过剩", "毛利率下滑", "risk", "inventory"],
}


def now_iso(tz_hours: int = 8) -> str:
    tz = dt.timezone(dt.timedelta(hours=tz_hours))
    return dt.datetime.now(tz).replace(microsecond=0).isoformat()


def today_str() -> str:
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date().isoformat()


def load_yaml(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or default


def save_yaml(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)


def append_jsonl(path: Path, rows: Iterable[Dict[str, Any]]) -> int:
    rows = list(rows)
    if not rows:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return len(rows)


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    out = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line=line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return out


def stable_id(prefix: str, *parts: str) -> str:
    h = hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{h}"


def normalize_text(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def load_manual_intake(date: str) -> List[Dict[str, Any]]:
    """Load manually prepared source candidates.

    Expected files:
    - intake/YYYY-MM-DD.yml
    - intake/*.jsonl

    YAML shape:
    items:
      - title: ...
        url: ...
        publisher: ...
        published_at: ...
        source_grade: S1_OFFICIAL_PRIMARY
        text: ...
        theme_id: optional
    """
    items: List[Dict[str, Any]] = []
    intake_dir = ROOT / "intake"
    yml = intake_dir / f"{date}.yml"
    if yml.exists():
        data = load_yaml(yml, {})
        items.extend(data.get("items", []))
    for p in sorted(intake_dir.glob("*.jsonl")):
        items.extend(read_jsonl(p))
    return items


def load_sample_intake() -> List[Dict[str, Any]]:
    sample = ROOT / "samples" / "mlcc-fenghua" / "intake.sample.yml"
    data = load_yaml(sample, {})
    return data.get("items", [])


def match_theme(item: Dict[str, Any], themes: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if item.get("theme_id"):
        for t in themes:
            if t.get("id") == item["theme_id"]:
                return t
    hay = normalize_text(" ".join([item.get("title", ""), item.get("text", "")])).lower()
    best = None
    best_score = 0
    for t in themes:
        kw = t.get("keywords", {})
        words = []
        for key in ["must_any", "catalyst", "risk"]:
            words += kw.get(key, []) or []
        score = sum(1 for w in words if str(w).lower() in hay)
        if score > best_score:
            best, best_score = t, score
    return best if best_score > 0 else None


def infer_event_type(text: str) -> str:
    low = text.lower()
    # Risk/disconfirmation should be detected first.
    if any(k.lower() in low for k in EVENT_TYPES["risk_disconfirming"]):
        return "risk_disconfirming"
    # Avoid false positives from common negated phrases such as "未直接给出涨价或大单".
    negation_patterns = [
        r"未[^。；;,.，]{0,12}(涨价|提价|价格上调|订单|大单|中标)",
        r"没有[^。；;,.，]{0,12}(涨价|提价|价格上调|订单|大单|中标)",
        r"尚未[^。；;,.，]{0,12}(涨价|提价|价格上调|订单|大单|中标)",
        r"未见[^。；;,.，]{0,12}(涨价|提价|价格上调|订单|大单|中标)",
    ]
    masked = low
    for pat in negation_patterns:
        masked = re.sub(pat, "", masked)
    for et in ["price_increase", "order", "capacity_expansion", "demand_update", "policy_support"]:
        kws = EVENT_TYPES[et]
        if any(k.lower() in masked for k in kws):
            return et
    return "other_update"


def infer_evidence_class(grade: str, event_type: str, text: str) -> str:
    if event_type == "risk_disconfirming":
        return "risk_disconfirming"
    # Social or unknown must never become fact.
    return EVIDENCE_CLASS_BY_GRADE.get(grade, "rumor")


def decide_stage(theme_stage: str, evidence_class: str, grade: str, event_type: str) -> Tuple[str, str]:
    """Return new stage and stage impact narrative."""
    cur = theme_stage or "S0_watch"
    if evidence_class == "risk_disconfirming":
        return "S5_risk_or_fade", "发现风险反证或削弱题材的证据，阶段转入风险/退潮观察。"
    if grade in ["S1_OFFICIAL_PRIMARY", "S2_AUTHORIZED_OR_REPUTABLE"]:
        if event_type in ["price_increase", "order", "capacity_expansion", "policy_support"]:
            return "S2_catalyst_verified", "存在可信来源支持的关键催化，可升级至已验证催化。"
        return "S1_source_point_found", "存在可信来源点，但催化强度仍需进一步验证。"
    if grade == "S3_RESEARCH_OR_DATA_VENDOR":
        return max_stage(cur, "S1_source_point_found"), "研报/数据商观点可支持关注，但不能单独作为强事实锚点。"
    if grade == "S4_SOCIAL_DIFFUSION":
        return max_stage(cur, "S3_diffusion") if cur in ["S2_catalyst_verified", "S3_diffusion", "S4_market_confirmation"] else cur, "社媒/论坛仅作为扩散信号；没有事实锚点时不升级为已验证催化。"
    return cur, "来源未知或未验证，不改变阶段。"


def max_stage(a: str, b: str) -> str:
    return a if STAGE_ORDER.index(a) >= STAGE_ORDER.index(b) else b


def build_event(item: Dict[str, Any], theme: Dict[str, Any], state: Dict[str, Any], date: str) -> Dict[str, Any]:
    title = normalize_text(item.get("title", "untitled"))
    url = item.get("url") or "manual://missing-url"
    text = normalize_text(item.get("text") or item.get("summary") or title)
    grade = item.get("source_grade") or item.get("grade") or "S5_UNKNOWN_OR_UNVERIFIED"
    event_type = item.get("event_type") or infer_event_type(title + " " + text)
    evidence_class = item.get("evidence_class") or infer_evidence_class(grade, event_type, title + " " + text)

    theme_state = state.get("themes", {}).get(theme["id"], {})
    stage_from = theme_state.get("current_stage") or theme.get("stage") or "S0_watch"
    stage_to, stage_impact = decide_stage(stage_from, evidence_class, grade, event_type)

    evidence_summary = item.get("evidence_summary") or summarize_evidence(evidence_class, grade, text)
    next_verification = item.get("next_verification") or suggest_next_verification(evidence_class, event_type, grade)
    risk_notes = item.get("risk_notes") or suggest_risk_notes(evidence_class, event_type)
    assets = [f"{a.get('symbol')} {a.get('name')}" for a in theme.get("assets", [])]

    event_id = stable_id("evt", date, theme["id"], title, url)
    return {
        "event_id": event_id,
        "date": date,
        "theme_id": theme["id"],
        "theme_name": theme.get("name", theme["id"]),
        "assets": assets,
        "source": {
            "title": title,
            "url": url,
            "publisher": item.get("publisher") or item.get("source") or "unknown",
            "published_at": item.get("published_at") or date,
            "captured_at": now_iso(),
        },
        "evidence_class": evidence_class,
        "source_grade": grade,
        "event_type": event_type,
        "evidence_summary": evidence_summary,
        "stage_impact": stage_impact,
        "stage_from": stage_from,
        "stage_to": stage_to,
        "confidence": confidence_score(grade, evidence_class),
        "next_verification": next_verification,
        "risk_notes": risk_notes,
        "metadata": item.get("metadata", {}),
    }


def summarize_evidence(evidence_class: str, grade: str, text: str) -> str:
    clipped = text[:180] + ("..." if len(text) > 180 else "")
    if grade == "S4_SOCIAL_DIFFUSION":
        return f"社媒/论坛扩散信号：{clipped}。按方法论不得作为事实锚点。"
    if evidence_class == "research_view":
        return f"研报/数据观点：{clipped}。需寻找一手来源或交叉验证。"
    if evidence_class == "risk_disconfirming":
        return f"风险反证：{clipped}。需要评估是否削弱原催化。"
    return f"来源点摘要：{clipped}"


def suggest_next_verification(evidence_class: str, event_type: str, grade: str) -> str:
    if evidence_class == "rumor":
        return "寻找官方公告、原始文件、权威媒体、下游客户或经销商报价单交叉验证；未验证前不得写成事实。"
    if evidence_class == "research_view":
        return "回溯研报引用的一手数据来源，并查找公司公告、行业协会或监管/招投标文件。"
    if evidence_class == "risk_disconfirming":
        return "确认风险来源是否可靠，检查是否存在更多降价、库存、订单疲软或需求回落证据。"
    if event_type == "price_increase":
        return "验证涨价函原件、执行时间、覆盖品类、客户接受度和同行是否跟进。"
    if event_type == "order":
        return "验证订单公告、客户名称、金额、交付周期、收入确认节奏。"
    return "继续寻找一手来源、交叉媒体报道、产业链反馈和后续市场确认。"


def suggest_risk_notes(evidence_class: str, event_type: str) -> str:
    if evidence_class == "rumor":
        return "传闻可能来自情绪扩散、二次转述或短线资金叙事。"
    if event_type == "demand_update":
        return "需求改善可能偏定性，需防止直接外推为价格上涨或利润弹性。"
    return "关注反向证据：降价、库存上升、需求疲软、订单延后、竞争加剧。"


def confidence_score(grade: str, evidence_class: str) -> float:
    base = {"S1_OFFICIAL_PRIMARY":0.82,"S2_AUTHORIZED_OR_REPUTABLE":0.72,"S3_RESEARCH_OR_DATA_VENDOR":0.58,"S4_SOCIAL_DIFFUSION":0.35,"S5_UNKNOWN_OR_UNVERIFIED":0.18}.get(grade,0.2)
    if evidence_class == "risk_disconfirming":
        return min(0.9, base + 0.05)
    if evidence_class == "rumor":
        return min(base, 0.4)
    return base


def dedupe_events(new_events: List[Dict[str, Any]], existing: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen_ids = {e.get("event_id") for e in existing}
    seen_urls = {e.get("source", {}).get("url") for e in existing}
    out = []
    for e in new_events:
        url = e.get("source", {}).get("url")
        if e["event_id"] in seen_ids or (url and url in seen_urls):
            continue
        out.append(e)
    return out


def source_row_from_event(e: Dict[str, Any]) -> Dict[str, Any]:
    s=e["source"]
    return {
        "source_id": stable_id("src", s.get("url",""), s.get("title","")),
        "grade": e["source_grade"],
        "publisher": s.get("publisher"),
        "title": s.get("title"),
        "url": s.get("url"),
        "evidence_class": e["evidence_class"],
        "captured_at": s.get("captured_at"),
        "summary": e["evidence_summary"],
    }


def update_state(state: Dict[str, Any], events: List[Dict[str, Any]], date: str, alerts_count: int) -> Dict[str, Any]:
    state.setdefault("version", 1)
    state.setdefault("themes", {})
    for e in events:
        tid=e["theme_id"]
        rec=state["themes"].setdefault(tid, {"name": e.get("theme_name"), "current_stage":"S0_watch", "support_event_ids":[], "open_questions":[]})
        if e["stage_to"] != rec.get("current_stage"):
            rec["previous_stage"] = rec.get("current_stage")
            rec["current_stage"] = e["stage_to"]
            rec["last_stage_change_date"] = date
        ids=rec.setdefault("support_event_ids", [])
        if e["event_id"] not in ids:
            ids.append(e["event_id"])
        oq=rec.setdefault("open_questions", [])
        if e.get("next_verification") and e["next_verification"] not in oq:
            oq.append(e["next_verification"])
    state["last_run"]={
        "run_id": stable_id("run", date, now_iso()),
        "date": date,
        "status":"completed",
        "events_appended": len(events),
        "alerts_generated": alerts_count,
        "updated_at": now_iso(),
    }
    return state


def load_alert_rules() -> Dict[str, Any]:
    return load_yaml(ROOT/"alert-rules.yml", {"alerts": {}})


def event_matches_alert(e: Dict[str, Any], name: str, rule: Dict[str, Any]) -> Optional[str]:
    if not rule.get("enabled", True):
        return None
    tw = rule.get("trigger_when", {})
    if "evidence_class_any" in tw and e["evidence_class"] not in tw["evidence_class_any"]:
        return None
    if "source_grade_any" in tw and e["source_grade"] not in tw["source_grade_any"]:
        return None
    if "event_type_any" in tw and e["event_type"] not in tw["event_type_any"]:
        return None
    if name == "stage_upgrade":
        # Risk/fade is a status transition, not a positive upgrade alert.
        if e.get("evidence_class") == "risk_disconfirming" or e.get("stage_to") == "S5_risk_or_fade":
            return None
        try:
            if STAGE_ORDER.index(e["stage_to"]) <= STAGE_ORDER.index(e["stage_from"]):
                return None
        except Exception:
            return None
    if name == "strong_rumor":
        if e["evidence_class"] != "rumor":
            return None
        # If intake provides counts, enforce them. If absent, allow manual/social sample to trigger only when keyword matched.
        meta = e.get("metadata", {}) or {}
        mentions = int(meta.get("social_mentions", 0) or 0)
        independent = int(meta.get("independent_social_sources", 0) or 0)
        if mentions and mentions < int(tw.get("social_mentions_min", 0) or 0):
            return None
        if independent and independent < int(tw.get("independent_social_sources_min", 0) or 0):
            return None
        kws = tw.get("contains_keywords_any", []) or []
        hay = (e.get("evidence_summary", "") + " " + e.get("source", {}).get("title", "")).lower()
        if kws and not any(str(k).lower() in hay for k in kws):
            return None
    return f"命中告警规则 {name}：{rule.get('severity','watch')}。"


def render_template(path: Path, ctx: Dict[str, Any]) -> str:
    text = path.read_text(encoding="utf-8")
    for k,v in ctx.items():
        text = text.replace("{{"+k+"}}", str(v))
    return text


def generate_alerts(events: List[Dict[str, Any]], date: str) -> List[Path]:
    rules = load_alert_rules().get("alerts", {})
    out=[]
    for e in events:
        for name, rule in rules.items():
            reason = event_matches_alert(e, name, rule)
            if not reason:
                continue
            s=e["source"]
            content=render_template(ROOT/"templates"/"alert.md", {
                "alert_type": name,
                "date": date,
                "trigger_reason": reason,
                "source_grade": e["source_grade"],
                "evidence_class": e["evidence_class"],
                "source_title": s.get("title"),
                "source_url": s.get("url"),
                "evidence_summary": e["evidence_summary"],
                "theme_name": e["theme_name"],
                "stage_from": e["stage_from"],
                "stage_to": e["stage_to"],
                "stage_impact": e["stage_impact"],
                "next_verification": e["next_verification"],
                "risk_notes": e["risk_notes"],
            })
            path=ROOT/"alerts"/f"{date}-{name}-{e['event_id']}.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            out.append(path)
    return out


def generate_report(events: List[Dict[str, Any]], state: Dict[str, Any], date: str, alerts: List[Path]) -> Path:
    facts=[e for e in events if e["evidence_class"]=="fact"]
    inf=[e for e in events if e["evidence_class"] in ["inference","research_view"]]
    rumors=[e for e in events if e["evidence_class"] in ["rumor","market_confirmation"]]
    risks=[e for e in events if e["evidence_class"]=="risk_disconfirming"]
    def short(es):
        return "；".join([f"{e['theme_name']}：{e['evidence_summary']}" for e in es]) or "无新增。"
    stage_rows=[]
    for tid, rec in state.get("themes", {}).items():
        stage_rows.append(f"| {rec.get('name', tid)} | {rec.get('previous_stage') or '-'} | {rec.get('current_stage')} | {', '.join(rec.get('open_questions', [])[-1:]) or '-'} | {', '.join(rec.get('support_event_ids', [])[-3:])} |")
    events_md=[]
    for e in events:
        events_md.append(f"### {e['event_id']}\n- 题材：{e['theme_name']}\n- 证据类别：{e['evidence_class']}\n- 来源等级：{e['source_grade']}\n- 事件类型：{e['event_type']}\n- 摘要：{e['evidence_summary']}\n- 阶段影响：{e['stage_from']} → {e['stage_to']}；{e['stage_impact']}\n- 下一步验证：{e['next_verification']}\n- 风险：{e['risk_notes']}\n")
    source_rows=[]
    for e in events:
        s=e["source"]
        source_rows.append(f"| {e['source_grade']} | {s.get('publisher')} | {s.get('title')} | {e['evidence_class']} | {e['evidence_summary']} | {s.get('url')} |")
    ctx={
        "date": date,
        "fact_summary": short(facts),
        "inference_research_summary": short(inf),
        "rumor_diffusion_summary": short(rumors),
        "risk_summary": short(risks),
        "stage_table": "\n".join(stage_rows) or "| 无 | - | - | - | - |",
        "events_section": "\n".join(events_md) or "无新增结构化事件。",
        "sources_table": "\n".join(source_rows) or "| - | - | - | - | - | - |",
        "next_verification": "\n".join([f"- {e['next_verification']}" for e in events]) or "- 无。",
        "run_id": state.get("last_run",{}).get("run_id"),
        "state_updated": "yes",
        "events_appended": len(events),
        "alerts_generated": len(alerts),
    }
    path=ROOT/"reports"/f"{date}-daily.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_template(ROOT/"templates"/"dailyreport.md", ctx), encoding="utf-8")
    return path


def update_sqlite(events: List[Dict[str, Any]]) -> None:
    db=ROOT/"state"/"events.sqlite"
    db.parent.mkdir(parents=True, exist_ok=True)
    conn=sqlite3.connect(db)
    conn.execute("""create table if not exists events(
        event_id text primary key,
        date text,
        theme_id text,
        evidence_class text,
        source_grade text,
        event_type text,
        stage_from text,
        stage_to text,
        source_url text,
        payload_json text
    )""")
    for e in events:
        conn.execute("insert or ignore into events values(?,?,?,?,?,?,?,?,?,?)", (
            e["event_id"], e["date"], e["theme_id"], e["evidence_class"], e["source_grade"], e["event_type"], e["stage_from"], e["stage_to"], e.get("source",{}).get("url"), json.dumps(e, ensure_ascii=False)
        ))
    conn.commit(); conn.close()


def run(date: str, use_sample: bool=False, sqlite: bool=True) -> Dict[str, Any]:
    watch=load_yaml(ROOT/"watchlist.yml", {})
    state=load_yaml(ROOT/"state"/"state.yml", {"version":1,"themes":{}})
    themes=watch.get("themes", [])
    intake = load_sample_intake() if use_sample else load_manual_intake(date)
    if not intake and use_sample is False:
        print("No intake found. Add intake/YYYY-MM-DD.yml or run with --sample.", file=sys.stderr)
    candidates=[]
    for item in intake:
        theme=match_theme(item, themes)
        if not theme:
            continue
        candidates.append(build_event(item, theme, state, date))
    existing=read_jsonl(ROOT/"state"/"events.jsonl")
    new_events=dedupe_events(candidates, existing)
    alerts=generate_alerts(new_events, date)
    new_state=update_state(state, new_events, date, len(alerts))
    append_jsonl(ROOT/"state"/"events.jsonl", new_events)
    append_jsonl(ROOT/"state"/"sources.jsonl", [source_row_from_event(e) for e in new_events])
    save_yaml(ROOT/"state"/"state.yml", new_state)
    if sqlite:
        update_sqlite(new_events)
    report=generate_report(new_events, new_state, date, alerts)
    return {"date": date, "events": len(new_events), "alerts": [str(p) for p in alerts], "report": str(report)}


def main(argv=None):
    ap=argparse.ArgumentParser()
    ap.add_argument("--date", default=today_str())
    ap.add_argument("--sample", action="store_true", help="Use bundled MLCC/Fenghua sample intake")
    ap.add_argument("--no-sqlite", action="store_true", help="Skip optional SQLite mirror")
    args=ap.parse_args(argv)
    result=run(args.date, use_sample=args.sample, sqlite=not args.no_sqlite)
    print(json.dumps(result, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
