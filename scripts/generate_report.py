#!/usr/bin/env python3
"""Generate the BD intelligence report (Markdown + self-contained HTML + SVG bubble chart).

Usage:
  python3 scripts/generate_report.py --run RUN_DIR [--out-md report.md] [--out-html report.html]
         [--out-svg bd_mapping.svg] [--lang zh|en] [--shortlist 15] [--title TITLE]

Reads scores.json and buyers.json (required) and, when present, deals.json, market.json,
pipeline_snapshot.json, asset_profile.yaml, narrative.json, radar.json, backtest_results.json
and evidence.jsonl from RUN_DIR. Standard library only. The HTML file has inline CSS and inline
SVG, no scripts, fonts or network requests. Judgment text comes only from narrative.json; when it
is missing, a clearly marked data-only fallback built from the structured data is rendered.

Exit codes: 0 ok, 1 invalid input data, 2 usage error / missing required file.
"""
from __future__ import annotations

import argparse
import html as _html
import json
import math
import re
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
DIMS = ["strategy_fit", "pipeline_gap", "tech_complementarity", "deal_history",
        "intent_signal", "financial_capacity", "commercial_reach"]
NEED_TAGS = ["efficacy", "gi_tolerability", "muscle_preservation", "weight_maintenance",
             "oral_or_convenient_dosing", "low_cogs", "cv_metabolic_benefit", "adherence"]
SECTION_KEYS = ["exec", "map", "short", "long", "strat", "radar", "market", "deals",
                "backtest", "method", "sources"]


class ReportError(Exception):
    pass


# --------------------------------------------------------------------------- i18n
I18N = {
    "zh": {
        "default_title": "药企 BD 买方情报报告",
        "h_exec": "执行摘要", "h_map": "BD 图谱(BD Mapping)", "h_short": "买方短名单(Buyer Shortlist)",
        "h_long": "买方长名单(Buyer Longlist)", "h_strat": "可执行的 BD 策略(Actionable BD Strategy)",
        "h_radar": "机会雷达(Opportunity Radar)", "h_market": "市场需求与差异化",
        "h_deals": "可比交易", "h_backtest": "回测摘要", "h_method": "方法与局限", "h_sources": "来源列表",
        "unknown": "未知", "undisclosed": "未披露", "none_found": "未找到公开证据",
        "toc": "目录", "skip": "正文",
        "fallback_label": "仅数据摘要(自动生成,非分析师判断):该部分的分析师叙述未提供",
        "f_assessed": "评估公司数", "f_ranked": "已排名", "f_shortlisted": "短名单",
        "f_evidence": "证据对象数", "f_unknown": "未知维度占比", "f_scenario": "所用情景", "f_asof": "截止日期",
        "scenario_none": "基线(未设情景;技术互补性为未知)",
        "asset_block": "资产概况(来自 asset_profile.yaml)",
        "a_public_description": "资产描述", "a_benchmark_product": "对标产品", "a_positioning": "定位",
        "a_development_stage": "开发阶段", "a_modality": "类型", "a_target_mechanism": "靶点/机制",
        "a_route_and_frequency": "给药途径与频率", "a_territories_available": "可授权地区",
        "a_therapeutic_area": "治疗领域",
        "fb_counts": "共评估 {n} 家公司,其中 {r} 家进入排名,{s} 家进入短名单;{u} 家因证据覆盖不足未排名。",
        "fb_top": "得分最高的买方", "fb_tags": "买方公开表达过的需求(need_tags)出现频次",
        "fb_buy": "代表性购买理由(why_buy)", "fb_not": "代表性拒绝理由(why_not)",
        "fb_market_counts": "market.json 含 {d} 条需求信号、{a} 条差异化维度、{c} 个竞品管线条目;可比交易 {t} 笔。",
        "fb_market_none": "未提供 market.json,无市场数据可汇总。",
        "fb_pos_tags": "买方需求标签与资产差异化假设的对应(仅反映买方公开表述,不代表资产已具备该优势)",
        "fb_pos_none": "买方 need_tags 为空。资产的差异化均为未验证假设。",
        "fb_comp": "已知竞品管线(摘自 market.json)",
        "market_narr": "市场机会", "comp_narr": "竞争格局", "pos_narr": "定位",
        "map_intro": "横轴为产品—买方战略契合度(0-100),纵轴为当前交易意向强度(0-100),气泡面积为交易能力(1-5),"
                     "颜色与描边样式为证据置信度。仅标注短名单买方,其余为无标签圆点。坐标完全相同的买方已在原位置周围小幅错开显示,精确数值见下表。",
        "map_x": "产品—买方战略契合度 →", "map_y": "当前交易意向强度 →",
        "q_tr": "优先接洽", "q_tl": "机会型", "q_br": "培育关系", "q_bl": "观察",
        "lg_conf": "证据置信度", "lg_size": "气泡面积 = 交易能力(1-5)", "lg_unknown_size": "未知",
        "chart_alt": "BD 图谱:战略契合度对交易意向的气泡图",
        "not_plotted": "未绘制:证据不足(缺少横轴或纵轴数据)",
        "map_table": "图谱数据表", "map_none": "没有可绘制的买方。",
        "tt_score": "得分", "tt_conf": "置信度",
        "conf_High": "高", "conf_Medium": "中", "conf_Low": "低", "conf_Unknown": "未知",
        "c_company": "公司", "c_country": "国家", "c_type": "类型", "c_position": "肥胖领域定位",
        "c_score": "优先级得分", "c_coverage": "覆盖度", "c_conf": "证据置信度", "c_x": "契合度 x",
        "c_y": "意向 y", "c_bubble": "交易能力", "c_flag": "主要标记", "c_rank": "排名", "c_reason": "未排名原因",
        "c_pipeline": "相关管线", "c_strategy": "策略", "c_why_buy": "可能购买的理由",
        "c_why_not": "可能拒绝的理由", "c_deals": "历史交易", "c_signals": "最新意向信号",
        "c_contact": "公开 BD 联系渠道", "c_structure": "建议交易结构", "c_dims": "分维度评分",
        "c_neg": "负面因素", "c_flags": "标记", "c_sources": "来源与日期",
        "c_asset": "资产", "c_mech": "机制", "c_phase": "阶段", "c_origin": "来源", "c_date": "日期",
        "c_strength": "强度", "c_signal": "信号", "c_dim": "维度", "c_dscore": "评分(0-5)",
        "c_weight": "权重", "c_contrib": "贡献(分)", "c_evidence": "证据", "c_rationale": "理由",
        "c_factor": "因素", "c_sev": "严重度", "c_penalty": "扣分", "c_total_penalty": "总扣分(含上限)",
        "str_strong": "强", "str_medium": "中", "str_weak": "弱",
        "unranked_cov": "覆盖度 {c} 低于排名门槛 {m}", "unranked_other": "证据不足,未计算得分",
        "no_flags": "无",
        "longlist_intro": "共 {n} 家公司:已排名 {r} 家(按排名),未排名 {u} 家(附原因)。",
        "short_intro": "按优先级得分取前 {n} 名。得分是相对排名,不是成交概率。",
        "strat_entry": "切入点", "strat_value": "价值主张", "strat_data": "所需数据包",
        "strat_obstacles": "主要障碍", "strat_structure": "建议交易结构",
        "fb_entry": "官方 BD 渠道与最新信号", "fb_value": "买方自身的购买理由(why_buy)",
        "fb_data": "买方公开表达的需求标签(资产对应数据:未知)", "fb_obst": "拒绝理由与负面因素",
        "radar_baseline": "本次为基线运行(无上一轮运行可比),因此没有机会雷达变化项。",
        "market_h": "市场需求与差异化", "benchmark": "对标基准", "demand": "按人群划分的需求信号",
        "diff": "差异化维度", "c_tag": "维度", "c_unmet": "未满足需求", "c_bar": "需要超越的门槛",
        "c_competing": "竞品资产", "diff_missing": "market.json 未覆盖的差异化维度:{t}",
        "trend": "主题热度趋势(PubMed 文献量)", "c_topic": "主题", "c_total": "合计", "limits": "局限",
        "competitive": "竞争格局数据", "c_company2": "公司",
        "c_segment": "人群", "c_finding": "发现",
        "deals_intro": "仅列出肥胖领域交易,按日期由新到旧;首付款与潜在总额分列(单位:百万美元)。",
        "deals_other": "另有 {n} 笔非肥胖领域交易未列出。", "deals_none": "未提供可比交易。",
        "c_buyer": "买方", "c_seller": "卖方", "c_stage": "交易时阶段", "c_dtype": "交易类型",
        "c_territory": "地区", "c_upfront": "首付款(百万美元)", "c_equity": "股权(百万美元)",
        "c_near": "近期付款(百万美元)", "c_miles": "里程碑(百万美元)", "c_totalpot": "潜在总额(百万美元)",
        "backtest_intro": "回测在历史交易发生前的时点重建证据,检验各模型能否把后来的买方排在前面。",
        "backtest_none": "未提供回测结果。", "c_model": "模型", "bt_caveats": "回测注意事项",
        "m_weights": "实际使用的权重", "m_formula": "公式",
        "m_formula_text": "机会得分 = 100 × Σ(权重 × 评分/5)(仅对已知维度)/ Σ权重(已知维度)− 扣分;"
                          "扣分 = min(上限, 每级严重度扣分 × Σ严重度);覆盖度 = 已知维度权重之和;"
                          "证据置信度 = 100 × Σ(权重 × 该维度最佳(来源层级权重 × 时效系数)),覆盖所有维度。",
        "m_relative": "得分是相对排名,不是校准过的成交概率。",
        "m_weak": "弱信号(招聘、论文、会议发言、媒体关注)不算买入意向,仅凭弱信号意向维度最高 2 分。",
        "m_unknown": "未知(Unknown)维度不按 0 分处理:它不参与得分的分子和分母,但会拉低覆盖度和证据置信度;"
                     "覆盖度低于 {m} 的买方列出但不排名。",
        "m_penalty": "负面因素扣分:每级严重度 {p} 分,总扣分上限 {c} 分。",
        "m_scenario": "情景:{s}。",
        "m_company_size": "公司规模本身不是评分项。",
        "m_pipeline_snap": "管线快照:{s}",
        "m_pipeline_none": "未提供 pipeline_snapshot.json。",
        "m_caveats": "分析师提示", "m_weight_src": "权重来源:{s}",
        "src_run": "本次运行 scores.json", "src_config": "config/scoring.json(运行文件未记录权重)",
        "src_none": "未记录", "sources_intro": "正文中的 [n] 链接到此处。每个证据网址只出现一次。",
        "c_title": "标题", "c_stype": "来源类型", "c_url": "网址",
        "money_m": "{v}", "pct": "{v}%",
        "dim_strategy_fit": "战略契合", "dim_pipeline_gap": "管线缺口", "dim_tech_complementarity": "技术互补",
        "dim_deal_history": "交易历史", "dim_intent_signal": "意向信号", "dim_financial_capacity": "资金能力",
        "dim_commercial_reach": "商业化覆盖",
        "back_top": "返回顶部", "generated_by": "由 generate_report.py 生成",
        "narrative_caveats": "分析师提示(caveats)",
    },
    "en": {
        "default_title": "Pharma BD Buyer Intelligence Report",
        "h_exec": "Executive Summary", "h_map": "BD Mapping", "h_short": "Buyer Shortlist",
        "h_long": "Buyer Longlist", "h_strat": "Actionable BD Strategy",
        "h_radar": "Opportunity Radar", "h_market": "Market demand and differentiation",
        "h_deals": "Comparable deals", "h_backtest": "Back-test summary", "h_method": "Method and limitations",
        "h_sources": "Sources",
        "unknown": "Unknown", "undisclosed": "undisclosed", "none_found": "No public evidence found",
        "toc": "Contents", "skip": "Skip to content",
        "fallback_label": "Data-only fallback (auto-generated, not analyst judgment): no analyst narrative was supplied for this part",
        "f_assessed": "Companies assessed", "f_ranked": "Ranked", "f_shortlisted": "Shortlisted",
        "f_evidence": "Evidence objects", "f_unknown": "Dimensions Unknown", "f_scenario": "Scenario used",
        "f_asof": "As of",
        "scenario_none": "Baseline (no scenario; tech complementarity Unknown)",
        "asset_block": "Asset profile (from asset_profile.yaml)",
        "a_public_description": "Description", "a_benchmark_product": "Benchmark", "a_positioning": "Positioning",
        "a_development_stage": "Development stage", "a_modality": "Modality", "a_target_mechanism": "Target / mechanism",
        "a_route_and_frequency": "Route and frequency", "a_territories_available": "Territories available",
        "a_therapeutic_area": "Therapeutic area",
        "fb_counts": "{n} companies were assessed; {r} are ranked, {s} are shortlisted; {u} are unranked for insufficient evidence coverage.",
        "fb_top": "Top-ranked buyers", "fb_tags": "Needs buyers have publicly voiced (need_tags), by frequency",
        "fb_buy": "Representative reasons to buy (why_buy)", "fb_not": "Representative reasons to decline (why_not)",
        "fb_market_counts": "market.json holds {d} demand signals, {a} differentiation axes and {c} competitor pipeline entries; {t} comparable deals.",
        "fb_market_none": "market.json was not supplied; there is no market data to summarise.",
        "fb_pos_tags": "Buyer need tags set against the asset's differentiation hypotheses (buyer statements only; this does not mean the asset has the advantage)",
        "fb_pos_none": "Buyer need_tags are empty. All asset differentiation claims are unverified hypotheses.",
        "fb_comp": "Known competitor pipeline (from market.json)",
        "market_narr": "Market opportunity", "comp_narr": "Competitive landscape", "pos_narr": "Positioning",
        "map_intro": "X is product-buyer strategic fit (0-100), Y is current deal-intent strength (0-100), bubble area is deal capacity (1-5); "
                     "colour plus outline style is evidence confidence. Only shortlisted buyers are labelled; the rest are unlabelled dots. Buyers with identical coordinates are fanned out slightly around the true position; exact values are in the table below.",
        "map_x": "Product-buyer strategic fit →", "map_y": "Current deal-intent strength →",
        "q_tr": "Engage first", "q_tl": "Opportunistic", "q_br": "Nurture", "q_bl": "Watch",
        "lg_conf": "Evidence confidence", "lg_size": "Bubble area = deal capacity (1-5)", "lg_unknown_size": "Unknown",
        "chart_alt": "BD mapping bubble chart: strategic fit against deal intent",
        "not_plotted": "Not plotted: insufficient evidence (x or y missing)",
        "map_table": "Chart data table", "map_none": "No buyer can be plotted.",
        "tt_score": "score", "tt_conf": "confidence",
        "conf_High": "High", "conf_Medium": "Medium", "conf_Low": "Low", "conf_Unknown": "Unknown",
        "c_company": "Company", "c_country": "Country", "c_type": "Type", "c_position": "Obesity position",
        "c_score": "Priority score", "c_coverage": "Coverage", "c_conf": "Evidence confidence", "c_x": "Fit x",
        "c_y": "Intent y", "c_bubble": "Deal capacity", "c_flag": "Top flag", "c_rank": "Rank", "c_reason": "Why unranked",
        "c_pipeline": "Relevant pipeline", "c_strategy": "Strategy", "c_why_buy": "Why they might buy",
        "c_why_not": "Why they might decline", "c_deals": "Historical deals", "c_signals": "Latest intent signals",
        "c_contact": "Public BD contact channel", "c_structure": "Suggested deal structure", "c_dims": "Per-dimension scores",
        "c_neg": "Negative factors", "c_flags": "Flags", "c_sources": "Sources with dates",
        "c_asset": "Asset", "c_mech": "Mechanism", "c_phase": "Phase", "c_origin": "Origin", "c_date": "Date",
        "c_strength": "Strength", "c_signal": "Signal", "c_dim": "Dimension", "c_dscore": "Score (0-5)",
        "c_weight": "Weight", "c_contrib": "Contribution (pts)", "c_evidence": "Evidence", "c_rationale": "Rationale",
        "c_factor": "Factor", "c_sev": "Severity", "c_penalty": "Penalty pts", "c_total_penalty": "Total penalty (after cap)",
        "str_strong": "strong", "str_medium": "medium", "str_weak": "weak",
        "unranked_cov": "Coverage {c} is below the ranking threshold {m}", "unranked_other": "Insufficient evidence; no score computed",
        "no_flags": "none",
        "longlist_intro": "{n} companies: {r} ranked (in rank order), then {u} unranked (with reason).",
        "short_intro": "Top {n} by priority score. Scores are relative rankings, not deal probabilities.",
        "strat_entry": "Entry point", "strat_value": "Value proposition", "strat_data": "Data package",
        "strat_obstacles": "Obstacles", "strat_structure": "Suggested structure",
        "fb_entry": "Official BD channel and latest signal", "fb_value": "Buyer's own reasons to buy (why_buy)",
        "fb_data": "Need tags the buyer has voiced (matching asset data: Unknown)", "fb_obst": "Reasons to decline and negative factors",
        "radar_baseline": "This is the baseline run (no earlier run to compare), so there are no Opportunity Radar changes yet.",
        "market_h": "Market demand and differentiation", "benchmark": "Benchmark facts", "demand": "Demand signals by segment",
        "diff": "Differentiation axes", "c_tag": "Axis", "c_unmet": "Unmet need", "c_bar": "Bar to beat",
        "c_competing": "Competing assets", "diff_missing": "Differentiation axes not covered by market.json: {t}",
        "trend": "Topic trend (PubMed publication counts)", "c_topic": "Topic", "c_total": "Total", "limits": "Limits",
        "competitive": "Competitor data", "c_company2": "Company",
        "c_segment": "Segment", "c_finding": "Finding",
        "deals_intro": "Obesity deals only, newest first; upfront and total potential are separate columns (USD million).",
        "deals_other": "{n} non-obesity deals are not listed.", "deals_none": "No comparable deals supplied.",
        "c_buyer": "Buyer", "c_seller": "Seller", "c_stage": "Stage at deal", "c_dtype": "Deal type",
        "c_territory": "Territory", "c_upfront": "Upfront (USD m)", "c_equity": "Equity (USD m)",
        "c_near": "Near-term (USD m)", "c_miles": "Milestones (USD m)", "c_totalpot": "Total potential (USD m)",
        "backtest_intro": "The back-test rebuilds evidence as of a date before known deals and checks whether each model ranked the eventual buyers high.",
        "backtest_none": "No back-test results supplied.", "c_model": "Model", "bt_caveats": "Back-test caveats",
        "m_weights": "Weights actually used", "m_formula": "Formula",
        "m_formula_text": "opportunity = 100 x sum(weight x rating/5 over known dimensions) / sum(weight over known dimensions) - penalty; "
                          "penalty = min(cap, points per severity x sum of severities); coverage = sum of weights of known dimensions; "
                          "evidence confidence = 100 x sum(weight x best(source tier weight x recency factor)) over all dimensions.",
        "m_relative": "Scores are relative rankings, not calibrated deal probabilities.",
        "m_weak": "Weak signals (hiring, papers, conference talks, media attention) are not buying intent; on their own they cap the intent dimension at 2.",
        "m_unknown": "Unknown dimensions are not treated as zero: they leave both numerator and denominator of the score, "
                     "but lower coverage and evidence confidence. Buyers with coverage below {m} are listed but not ranked.",
        "m_penalty": "Negative factors: {p} points per severity level, total penalty capped at {c} points.",
        "m_scenario": "Scenario: {s}.",
        "m_company_size": "Company size is not a scoring dimension.",
        "m_pipeline_snap": "Pipeline snapshot: {s}",
        "m_pipeline_none": "pipeline_snapshot.json was not supplied.",
        "m_caveats": "Analyst caveats", "m_weight_src": "Weights taken from: {s}",
        "src_run": "this run's scores.json", "src_config": "config/scoring.json (the run file did not record weights)",
        "src_none": "not recorded", "sources_intro": "[n] links in the text point here. Each evidence URL appears once.",
        "c_title": "Title", "c_stype": "Source type", "c_url": "URL",
        "money_m": "{v}", "pct": "{v}%",
        "dim_strategy_fit": "Strategy fit", "dim_pipeline_gap": "Pipeline gap", "dim_tech_complementarity": "Tech complementarity",
        "dim_deal_history": "Deal history", "dim_intent_signal": "Intent signal", "dim_financial_capacity": "Financial capacity",
        "dim_commercial_reach": "Commercial reach",
        "back_top": "Back to top", "generated_by": "Generated by generate_report.py",
        "narrative_caveats": "Analyst caveats",
    },
}

_LANG = "zh"


def T(key, **kw):
    s = I18N[_LANG].get(key)
    if s is None:
        s = I18N["en"].get(key, key)
    return s.format(**kw) if kw else s


# --------------------------------------------------------------------------- helpers
def esc(s) -> str:
    return _html.escape("" if s is None else str(s), quote=True)


def is_blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, float) and math.isnan(v))


def txt(v, missing=None) -> str:
    """Reader-safe text: never 'None'/'null'."""
    if is_blank(v):
        return missing if missing is not None else T("unknown")
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (list, tuple)):
        return "; ".join(txt(x) for x in v if not is_blank(x)) or (missing if missing is not None else T("unknown"))
    if isinstance(v, dict):
        return "; ".join(f"{k}: {txt(x)}" for k, x in v.items() if not is_blank(x)) or T("unknown")
    s = str(v).strip()
    return T("unknown") if s in ("None", "null") else s


def num(v, d=1, missing=None):
    if v is None or isinstance(v, bool) or not isinstance(v, (int, float)):
        return missing if missing is not None else T("unknown")
    if d == 0 or float(v).is_integer() and d is None:
        return f"{v:,.0f}"
    return f"{v:,.{d}f}"


def money(v):
    if v is None or isinstance(v, bool) or not isinstance(v, (int, float)):
        return T("undisclosed")
    return f"{v:,.0f}" if float(v).is_integer() else f"{v:,.1f}"


def pct(v, d=0):
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return T("unknown")
    return f"{v * 100:.{d}f}%"


def date_key(d):
    return d if isinstance(d, str) and re.match(r"\d{4}", d) else ""


def date_txt(d):
    return d if isinstance(d, str) and re.match(r"\d{4}", d) else T("unknown")


def load_json(path: Path, required=False):
    if not path.exists():
        if required:
            raise ReportError(f"required file not found: {path}")
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        if required:
            raise ReportError(f"{path.name} is not valid JSON: {exc}")
        print(f"warning: ignoring {path.name}: {exc}", file=sys.stderr)
        return None


def load_jsonl(path: Path):
    out = []
    if not path.exists():
        return out
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            print(f"warning: evidence.jsonl line {i} skipped (invalid JSON)", file=sys.stderr)
            continue
        if isinstance(obj, dict):
            out.append(obj)
    return out


def parse_asset_yaml(path: Path) -> dict:
    """Tiny `key: value` line parser for a handful of simple keys (no YAML library)."""
    wanted = ["public_description", "benchmark_product", "positioning", "development_stage", "modality",
              "target_mechanism", "route_and_frequency", "territories_available", "therapeutic_area"]
    out = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\s*([A-Za-z_]+)\s*:\s*(.*)$", line)
        if not m or m.group(1) not in wanted or m.group(1) in out:
            continue
        val = m.group(2).strip()
        if val[:1] in "\"'" and len(val) > 1:
            q = val[0]
            end = val.find(q, 1)
            val = val[1:end] if end > 0 else val[1:]
        else:
            val = re.sub(r"\s+#.*$", "", val).strip()
        if val and not val.startswith(("{", "[")):
            out[m.group(1)] = val
    return out


def as_list(v):
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def dim_label(d):
    key = "dim_" + d
    return T(key) if key in I18N["en"] else d


# --------------------------------------------------------------------------- sources registry
class Sources:
    def __init__(self):
        self.order = []
        self.info = {}

    def add(self, url, title=None, date=None, stype=None):
        if is_blank(url):
            return None
        url = str(url).strip()
        rec = self.info.get(url)
        if rec is None:
            rec = {"n": len(self.order) + 1, "url": url, "title": None, "date": None, "stype": None}
            self.info[url] = rec
            self.order.append(url)
        if not is_blank(title) and not rec["title"]:
            rec["title"] = str(title)
        if not is_blank(date) and not rec["date"]:
            rec["date"] = str(date)
        if not is_blank(stype) and not rec["stype"]:
            rec["stype"] = str(stype)
        return rec["n"]

    def add_ev(self, ev):
        if isinstance(ev, dict):
            return self.add(ev.get("url"), ev.get("title"), ev.get("date"), ev.get("source_type"))
        return None


def refs(ns):
    ns = sorted({n for n in ns if n})
    return [("refs", ns)] if ns else []


# --------------------------------------------------------------------------- inline rendering
def inline_md(parts) -> str:
    if parts is None or isinstance(parts, (int, float)):
        return md_cell_escape(txt(parts))
    if isinstance(parts, str):
        return md_cell_escape(parts if parts.strip() else T("unknown"))
    out = []
    for p in parts:
        if isinstance(p, str):
            out.append(md_cell_escape(p))
        elif p[0] == "refs":
            out.append(" ".join(f"[[{n}]](#src-{n})" for n in p[1]))
        elif p[0] == "link":
            out.append(f"[{md_cell_escape(p[1])}]({p[2]})" if safe_url(p[2]) else md_cell_escape(p[1]))
        elif p[0] == "b":
            out.append(f"**{md_cell_escape(p[1])}**")
    return "".join(out)


def md_cell_escape(s):
    return str(s).replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ").replace("<", "&lt;").replace(">", "&gt;")


def inline_html(parts) -> str:
    if parts is None or isinstance(parts, (int, float)):
        return esc(txt(parts))
    if isinstance(parts, str):
        return esc(parts if parts.strip() else T("unknown"))
    out = []
    for p in parts:
        if isinstance(p, str):
            out.append(esc(p))
        elif p[0] == "refs":
            out.append('<sup class="ref">' + "".join(f'<a href="#src-{n}">[{n}]</a>' for n in p[1]) + "</sup>")
        elif p[0] == "link":
            out.append(f'<a href="{esc(p[2])}" rel="noopener noreferrer">{esc(p[1])}</a>' if safe_url(p[2]) else esc(p[1]))
        elif p[0] == "b":
            out.append(f"<b>{esc(p[1])}</b>")
    return "".join(out)


def safe_url(u):
    return isinstance(u, str) and re.match(r"^(https?://|#|[A-Za-z0-9_./-]+$)", u.strip()) is not None


def plain(parts) -> str:
    if isinstance(parts, str):
        return parts
    if parts is None:
        return T("unknown")
    return "".join(p if isinstance(p, str) else (" ".join(f"[{n}]" for n in p[1]) if p[0] == "refs" else p[1])
                   for p in parts)


# --------------------------------------------------------------------------- narrative markdown -> HTML
def md_inline_to_html(s: str) -> str:
    s = esc(s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<![*\w])\*([^*\s][^*]*)\*(?!\*)", r"<i>\1</i>", s)

    def link(m):
        url = _html.unescape(m.group(2))
        if not re.match(r"^(https?://|#)", url):
            return m.group(1)
        return f'<a href="{esc(url)}" rel="noopener noreferrer">{m.group(1)}</a>'
    return re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, s)


def md_to_html(text: str, base: int = 4) -> str:
    lines = str(text).replace("\r\n", "\n").split("\n")
    out, i = [], 0
    para = []

    def flush():
        if para:
            out.append("<p>" + md_inline_to_html(" ".join(para)) + "</p>")
            para.clear()

    def cells(line):
        line = line.strip().strip("|")
        return [c.strip() for c in re.split(r"(?<!\\)\|", line)]

    while i < len(lines):
        ln = lines[i]
        if not ln.strip():
            flush(); i += 1; continue
        m = re.match(r"^(#{1,6})\s+(.*)$", ln)
        if m:
            flush()
            lvl = min(6, base + len(m.group(1)) - 1)
            out.append(f"<h{lvl}>{md_inline_to_html(m.group(2))}</h{lvl}>"); i += 1; continue
        if re.match(r"^\s*([-*+]|\d+[.)])\s+", ln):
            flush()
            ordered = bool(re.match(r"^\s*\d+[.)]\s+", ln))
            items = []
            while i < len(lines) and re.match(r"^\s*([-*+]|\d+[.)])\s+", lines[i]):
                items.append(re.sub(r"^\s*([-*+]|\d+[.)])\s+", "", lines[i])); i += 1
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}>" + "".join(f"<li>{md_inline_to_html(x)}</li>" for x in items) + f"</{tag}>")
            continue
        if "|" in ln and i + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$", lines[i + 1]):
            flush()
            head = cells(ln); i += 2
            rows = []
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(cells(lines[i])); i += 1
            out.append('<div class="tablewrap"><table><thead><tr>' + "".join(f"<th>{md_inline_to_html(h)}</th>" for h in head)
                       + "</tr></thead><tbody>" + "".join("<tr>" + "".join(f"<td>{md_inline_to_html(c)}</td>" for c in r) + "</tr>" for r in rows)
                       + "</tbody></table></div>")
            continue
        para.append(ln.strip()); i += 1
    flush()
    return "\n".join(out)


# --------------------------------------------------------------------------- block renderers
def cell_text(c):
    return c


def render_blocks_md(blocks) -> str:
    out = []
    for b in blocks:
        k = b[0]
        if k == "h":
            out.append("#" * b[1] + " " + md_cell_escape(b[2]).replace("\\|", "|"))
        elif k == "p":
            out.append(inline_md(b[1]))
        elif k == "note":
            out.append("*" + inline_md(b[1]) + "*")
        elif k == "md":
            out.append(str(b[1]).strip())
        elif k == "ul":
            out.append("\n".join("- " + inline_md(x) for x in b[1]))
        elif k == "facts":
            out.append("\n".join(f"- **{md_cell_escape(l)}**: {inline_md(v)}" for l, v in b[1]))
        elif k == "chips":
            out.append(", ".join(inline_md(x) for x in b[1]))
        elif k == "table":
            head, rows = b[1], b[2]
            lines = ["| " + " | ".join(md_cell_escape(h) for h in head) + " |",
                     "|" + "|".join("---:" if j in b[3].get("num", ()) else "---" for j in range(len(head))) + "|"]
            for r in rows:
                lines.append("| " + " | ".join(inline_md(c) for c in r) + " |")
            out.append("\n".join(lines))
        elif k == "fallback":
            inner = render_blocks_md(b[2])
            out.append("\n".join("> " + l if l else ">" for l in (f"**{T('fallback_label')}**\n\n" + inner).split("\n")))
        elif k == "svg":
            out.append(f"![{md_cell_escape(b[3])}]({b[2]})")
        elif k == "open":
            pass
        elif k == "close":
            out.append("---")
        elif k == "details":
            out.append(render_blocks_md(b[2]))
    return "\n\n".join(x for x in out if x != "")


def render_blocks_html(blocks) -> str:
    out = []
    for b in blocks:
        k = b[0]
        if k == "h":
            hid = f' id="{esc(b[3])}"' if len(b) > 3 and b[3] else ""
            out.append(f"<h{b[1]}{hid}>{esc(b[2])}</h{b[1]}>")
        elif k == "p":
            out.append(f"<p>{inline_html(b[1])}</p>")
        elif k == "note":
            out.append(f'<p class="note">{inline_html(b[1])}</p>')
        elif k == "md":
            out.append(f'<div class="narr">{md_to_html(b[1])}</div>')
        elif k == "ul":
            out.append("<ul>" + "".join(f"<li>{inline_html(x)}</li>" for x in b[1]) + "</ul>")
        elif k == "facts":
            out.append('<dl class="facts">' + "".join(f"<div><dt>{esc(l)}</dt><dd>{inline_html(v)}</dd></div>" for l, v in b[1]) + "</dl>")
        elif k == "chips":
            out.append('<p class="chips">' + "".join(f'<span class="chip">{inline_html(x)}</span>' for x in b[1]) + "</p>")
        elif k == "table":
            head, rows, opts = b[1], b[2], b[3]
            nums = opts.get("num", ())
            cls = ' class="' + opts["cls"] + '"' if opts.get("cls") else ""
            t = ['<div class="tablewrap"><table' + cls + "><thead><tr>"]
            t += [f'<th scope="col"{" class=num" if j in nums else ""}>{esc(h)}</th>' for j, h in enumerate(head)]
            t.append("</tr></thead><tbody>")
            for r in rows:
                t.append("<tr>" + "".join(f'<td{" class=num" if j in nums else ""}>{inline_html(c)}</td>' for j, c in enumerate(r)) + "</tr>")
            t.append("</tbody></table></div>")
            out.append("".join(t))
        elif k == "fallback":
            out.append(f'<div class="fallback"><p class="fb-label">{esc(T("fallback_label"))}</p>{render_blocks_html(b[2])}</div>')
        elif k == "svg":
            out.append(f'<figure class="chart" role="img" aria-label="{esc(b[3])}">{b[1]}</figure>')
        elif k == "open":
            out.append(f'<article class="{esc(b[1])}">')
        elif k == "close":
            out.append("</article>")
        elif k == "details":
            out.append(f"<details><summary>{esc(b[1])}</summary>{render_blocks_html(b[2])}</details>")
    return "\n".join(out)


# --------------------------------------------------------------------------- SVG bubble chart
CONF_STYLE = {
    # label: (css class, fill-opacity, dash)
    "High": ("c-high", 0.85, ""),
    "Medium": ("c-med", 0.55, "5 2.5"),
    "Low": ("c-low", 0.30, "1.5 2.5"),
    "Unknown": ("c-unk", 0.30, "1 3"),
}
SVG_W, SVG_H = 900, 640
PX0, PX1, PY0, PY1 = 66, 884, 24, 508
DOM_LO, DOM_HI = -3.0, 103.0


def sx(v):
    return PX0 + (v - DOM_LO) / (DOM_HI - DOM_LO) * (PX1 - PX0)


def sy(v):
    return PY1 - (v - DOM_LO) / (DOM_HI - DOM_LO) * (PY1 - PY0)


def bubble_r(b):
    if not isinstance(b, (int, float)) or isinstance(b, bool):
        return 3.5
    return 5.5 * math.sqrt(max(1.0, min(5.0, float(b))))  # area proportional to capacity


def text_w(s, size=15.5):
    return sum(size * 1.0 if ord(c) > 0x2E7F else size * 0.56 for c in s) + 4


def short_name(s, n=26):
    return s if len(s) <= n else s[: n - 1] + "…"


SVG_CSS = """
.bdmap{--bg:#ffffff;--ink:#191919;--muted:#666666;--grid:#e3e3e3;--guide:#9a9a9a;
--c-high:#257de0;--c-med:#f47230;--c-low:#00a888;--c-unk:#8a8a8a;
font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei","Noto Sans CJK SC","Noto Sans SC",Roboto,Helvetica,Arial,sans-serif}
@media (prefers-color-scheme:dark){.bdmap{--bg:#191919;--ink:#efefef;--muted:#a8a8a8;--grid:#333333;--guide:#7a7a7a;
--c-high:#338ced;--c-med:#e76624;--c-low:#00a888;--c-unk:#9a9a9a}}
.bdmap .bgrect{fill:var(--bg)}
.bdmap .grid{stroke:var(--grid);stroke-width:1}
.bdmap .guide{stroke:var(--guide);stroke-width:1;stroke-dasharray:6 4}
.bdmap .frame{fill:none;stroke:var(--muted);stroke-width:1}
.bdmap text{fill:var(--ink);font-size:15.5px}
.bdmap .tick,.bdmap .axt{fill:var(--muted)}
.bdmap .tick{font-size:14px}
.bdmap .axt{font-size:16px;font-weight:600}
.bdmap .quad{fill:var(--muted);font-size:16.5px;font-weight:600;opacity:.75}
.bdmap .lbl{paint-order:stroke;stroke:var(--bg);stroke-width:3px;stroke-linejoin:round}
.bdmap .leader{stroke:var(--muted);stroke-width:.8}
.bdmap .bubble{stroke:var(--ink);stroke-width:1.4}
.bdmap .c-high{fill:var(--c-high)}.bdmap .c-med{fill:var(--c-med)}.bdmap .c-low{fill:var(--c-low)}.bdmap .c-unk{fill:var(--c-unk)}
.bdmap .hollow{fill:var(--bg);stroke:var(--ink);stroke-width:1.4}
.bdmap .lg{stroke:var(--ink);stroke-width:1.4}
""".strip()


def fmt_tip(b):
    sc = b.get("opportunity_score")
    sc_t = num(sc, 1) if isinstance(sc, (int, float)) else T("unknown")
    cl = b.get("confidence_label") if b.get("confidence_label") in CONF_STYLE else "Unknown"
    cs = b.get("evidence_confidence")
    cs_t = f" ({num(cs, 0)})" if isinstance(cs, (int, float)) else ""
    return f"{b['company']} | {T('tt_score')} {sc_t} | {T('tt_conf')} {T('conf_' + cl)}{cs_t}"


def build_svg(buyers, labelled_names) -> str:
    plot = [b for b in buyers if is_num(b["map"].get("x_fit")) and is_num(b["map"].get("y_intent"))]
    items = []
    for b in plot:
        m = b["map"]
        items.append({"b": b, "cx": sx(clamp(m["x_fit"])), "cy": sy(clamp(m["y_intent"])), "r": bubble_r(m.get("bubble"))})
    # Ratings are integers, so several buyers often share exact coordinates. Fan coincident
    # points out on a small ring (deterministic order) so none is hidden; the data table
    # under the chart keeps the exact values.
    groups = {}
    for it in items:
        groups.setdefault((round(it["cx"]), round(it["cy"])), []).append(it)
    for members in groups.values():
        if len(members) < 2:
            continue
        members.sort(key=lambda it: it["b"]["company"])
        ring = 8 + 2.5 * len(members)
        for i, it in enumerate(members):
            ang = 2 * math.pi * i / len(members) - math.pi / 2
            it["cx"] = min(PX1 - 4, max(PX0 + 4, it["cx"] + ring * math.cos(ang)))
            it["cy"] = min(PY1 - 4, max(PY0 + 4, it["cy"] + ring * math.sin(ang)))
    p = []
    p.append(f'<svg xmlns="http://www.w3.org/2000/svg" class="bdmap" viewBox="0 0 {SVG_W} {SVG_H}" width="{SVG_W}" '
             f'style="max-width:100%;height:auto" role="img" aria-label="{esc(T("chart_alt"))}">')
    p.append(f"<title>{esc(T('chart_alt'))}</title><style>{SVG_CSS}</style>")
    p.append(f'<rect class="bgrect" x="0" y="0" width="{SVG_W}" height="{SVG_H}"/>')
    # grid + ticks
    for t in range(0, 101, 20):
        p.append(f'<line class="grid" x1="{sx(t):.1f}" y1="{PY0}" x2="{sx(t):.1f}" y2="{PY1}"/>')
        p.append(f'<line class="grid" x1="{PX0}" y1="{sy(t):.1f}" x2="{PX1}" y2="{sy(t):.1f}"/>')
        p.append(f'<text class="tick" x="{sx(t):.1f}" y="{PY1 + 16}" text-anchor="middle">{t}</text>')
        p.append(f'<text class="tick" x="{PX0 - 8}" y="{sy(t) + 4:.1f}" text-anchor="end">{t}</text>')
    p.append(f'<line class="guide" x1="{sx(50):.1f}" y1="{PY0}" x2="{sx(50):.1f}" y2="{PY1}"/>')
    p.append(f'<line class="guide" x1="{PX0}" y1="{sy(50):.1f}" x2="{PX1}" y2="{sy(50):.1f}"/>')
    p.append(f'<rect class="frame" x="{PX0}" y="{PY0}" width="{PX1 - PX0}" height="{PY1 - PY0}"/>')
    p.append(f'<text class="quad" x="{PX1 - 8}" y="{PY0 + 18}" text-anchor="end">{esc(T("q_tr"))}</text>')
    p.append(f'<text class="quad" x="{PX0 + 8}" y="{PY0 + 18}">{esc(T("q_tl"))}</text>')
    p.append(f'<text class="quad" x="{PX1 - 8}" y="{PY1 - 8}" text-anchor="end">{esc(T("q_br"))}</text>')
    p.append(f'<text class="quad" x="{PX0 + 8}" y="{PY1 - 8}">{esc(T("q_bl"))}</text>')
    p.append(f'<text class="axt" x="{(PX0 + PX1) / 2:.0f}" y="{PY1 + 38}" text-anchor="middle">{esc(T("map_x"))}</text>')
    p.append(f'<text class="axt" transform="translate(18 {(PY0 + PY1) / 2:.0f}) rotate(-90)" text-anchor="middle">{esc(T("map_y"))}</text>')
    # bubbles: large first so small ones stay on top
    for it in sorted(items, key=lambda i: (-i["r"], i["b"]["company"])):
        b = it["b"]
        cl = b.get("confidence_label") if b.get("confidence_label") in CONF_STYLE else "Unknown"
        cls, op, dash = CONF_STYLE[cl]
        hollow = not is_num(b["map"].get("bubble"))
        da = f' stroke-dasharray="{dash}"' if dash and not hollow else ""
        if hollow:
            p.append(f'<circle class="bubble hollow" cx="{it["cx"]:.1f}" cy="{it["cy"]:.1f}" r="{it["r"]:.1f}"{da}>'
                     f'<title>{esc(fmt_tip(b))}</title></circle>')
        else:
            p.append(f'<circle class="bubble {cls}" fill-opacity="{op}" cx="{it["cx"]:.1f}" cy="{it["cy"]:.1f}" r="{it["r"]:.1f}"{da}>'
                     f'<title>{esc(fmt_tip(b))}</title></circle>')
    # labels with collision avoidance
    placed = []
    lab_items = [it for it in items if it["b"]["company"] in labelled_names]
    lab_items.sort(key=lambda i: labelled_names[i["b"]["company"]])
    h = 18.0
    for it in lab_items:
        name = short_name(it["b"]["company"])
        w = text_w(name)
        best = None
        for d_extra in (3, 15, 30, 48):
            d = it["r"] + d_extra
            cx, cy = it["cx"], it["cy"]
            k = d * 0.72
            cands = [(cx + d, cy - h / 2), (cx - d - w, cy - h / 2), (cx - w / 2, cy - d - h), (cx - w / 2, cy + d),
                     (cx + k, cy - k - h), (cx + k, cy + k), (cx - k - w, cy - k - h), (cx - k - w, cy + k)]
            for rx, ry in cands:
                cost = rect_cost(rx, ry, w, h, placed, items, it)
                if best is None or cost < best[0]:
                    best = (cost, rx, ry, d_extra)
                if cost == 0:
                    break
            if best and best[0] == 0:
                break
        _, rx, ry, d_extra = best
        placed.append((rx, ry, w, h))
        if d_extra > 3:
            nx, ny = min(max(it["cx"], rx), rx + w), min(max(it["cy"], ry), ry + h)
            ang = math.atan2(ny - it["cy"], nx - it["cx"])
            x1, y1 = it["cx"] + it["r"] * math.cos(ang), it["cy"] + it["r"] * math.sin(ang)
            p.append(f'<line class="leader" x1="{x1:.1f}" y1="{y1:.1f}" x2="{nx:.1f}" y2="{ny:.1f}"/>')
        p.append(f'<text class="lbl" x="{rx:.1f}" y="{ry + h - 3:.1f}">{esc(name)}</text>')
    # legend
    ly = PY1 + 58
    p.append(f'<text class="axt" x="{PX0}" y="{ly + 4}" style="font-weight:600">{esc(T("lg_conf"))}</text>')
    x = PX0 + 130
    for lab in ("High", "Medium", "Low"):
        cls, op, dash = CONF_STYLE[lab]
        da = f' stroke-dasharray="{dash}"' if dash else ""
        p.append(f'<circle class="lg {cls}" fill-opacity="{op}" cx="{x}" cy="{ly}" r="8"{da}/>')
        p.append(f'<text x="{x + 14}" y="{ly + 4}">{esc(T("conf_" + lab))}</text>')
        x += 90
    if any((it["b"].get("confidence_label") not in CONF_STYLE) for it in items):
        cls, op, dash = CONF_STYLE["Unknown"]
        p.append(f'<circle class="lg {cls}" fill-opacity="{op}" cx="{x}" cy="{ly}" r="8" stroke-dasharray="{dash}"/>')
        p.append(f'<text x="{x + 14}" y="{ly + 4}">{esc(T("conf_Unknown"))}</text>')
    ly2 = ly + 34
    p.append(f'<text class="axt" x="{PX0}" y="{ly2 + 4}" style="font-weight:600">{esc(T("lg_size"))}</text>')
    x = PX0 + 300
    for v in (1, 3, 5):
        r = bubble_r(v)
        p.append(f'<circle class="lg" fill="none" cx="{x + 12}" cy="{ly2}" r="{r:.1f}"/>')
        p.append(f'<text x="{x + 12 + r + 5:.0f}" y="{ly2 + 4}">{v}</text>')
        x += 56
    p.append(f'<circle class="lg hollow" cx="{x + 12}" cy="{ly2}" r="3.5"/>')
    p.append(f'<text x="{x + 24}" y="{ly2 + 4}">{esc(T("lg_unknown_size"))}</text>')
    p.append("</svg>")
    return "\n".join(p)


def rect_cost(rx, ry, w, h, placed, items, own):
    cost = 0
    if rx < 2 or ry < 2 or rx + w > SVG_W - 2 or ry + h > PY1 + 2:
        cost += 50
    for (qx, qy, qw, qh) in placed:
        if rx < qx + qw and qx < rx + w and ry < qy + qh and qy < ry + h:
            cost += 10
    for it in items:
        if it is own:
            continue
        nx, ny = min(max(it["cx"], rx), rx + w), min(max(it["cy"], ry), ry + h)
        if (nx - it["cx"]) ** 2 + (ny - it["cy"]) ** 2 < it["r"] ** 2:
            cost += 1
    return cost


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and not math.isnan(v)


def clamp(v, lo=0.0, hi=100.0):
    return max(lo, min(hi, float(v)))


# --------------------------------------------------------------------------- data model
class Data:
    def __init__(self, run: Path, shortlist_n: int):
        self.run = run
        scores = load_json(run / "scores.json", required=True)
        buyers_raw = load_json(run / "buyers.json", required=True)
        if not isinstance(scores, dict) or not isinstance(scores.get("buyers"), list):
            raise ReportError("scores.json must be an object with a 'buyers' array")
        if not isinstance(buyers_raw, list):
            raise ReportError("buyers.json must be a JSON array")
        self.meta = scores.get("meta") if isinstance(scores.get("meta"), dict) else {}
        self.profiles = {b.get("company"): b for b in buyers_raw if isinstance(b, dict) and b.get("company")}
        self.cfg = load_json(SKILL_ROOT / "config" / "scoring.json") or {}
        self.deals = [d for d in (load_json(run / "deals.json") or []) if isinstance(d, dict)]
        self.market = load_json(run / "market.json") if isinstance(load_json(run / "market.json"), dict) else None
        self.snapshot = load_json(run / "pipeline_snapshot.json")
        self.narrative = load_json(run / "narrative.json")
        if not isinstance(self.narrative, dict):
            self.narrative = {}
        self.radar = load_json(run / "radar.json")
        self.backtest = load_json(run / "backtest_results.json")
        self.evidence = load_jsonl(run / "evidence.jsonl")
        self.asset = parse_asset_yaml(run / "asset_profile.yaml")
        self.sources = Sources()

        by_company = {}
        for s in scores["buyers"]:
            if isinstance(s, dict) and s.get("company"):
                by_company[s["company"]] = s
        names = list(by_company)
        for n in self.profiles:
            if n not in by_company:
                names.append(n)
        self.buyers = []
        for n in names:
            s = by_company.get(n, {"company": n})
            prof = self.profiles.get(n, {})
            row = dict(s)
            row["company"] = n
            row["map"] = s.get("map") if isinstance(s.get("map"), dict) else {}
            row["dimensions"] = s.get("dimensions") if isinstance(s.get("dimensions"), dict) else {}
            row["flags"] = [flag_text(f) for f in as_list(s.get("flags")) if not is_blank(f)]
            row["profile"] = prof
            self.buyers.append(row)
        self.ranked = sorted([b for b in self.buyers if isinstance(b.get("rank"), int) and not isinstance(b.get("rank"), bool)],
                             key=lambda b: (b["rank"], b["company"]))
        self.unranked = sorted([b for b in self.buyers if b not in self.ranked], key=lambda b: b["company"])
        self.shortlist_n = max(10, min(20, shortlist_n))
        self.shortlist = self.ranked[: self.shortlist_n]
        self.deals_by_id = {d.get("id"): d for d in self.deals if d.get("id")}

        w = self.meta.get("weights")
        if isinstance(w, dict) and w:
            self.weights, self.weight_src = w, "run"
        elif isinstance(self.cfg.get("weights"), dict):
            self.weights, self.weight_src = self.cfg["weights"], "config"
        else:
            self.weights, self.weight_src = {}, "none"
        self.min_cov = first_num(self.meta.get("min_coverage_for_ranking"), self.cfg.get("min_coverage_for_ranking"))
        pen = self.meta.get("penalty") if isinstance(self.meta.get("penalty"), dict) else (self.cfg.get("penalty") or {})
        self.pps = pen.get("points_per_severity")
        self.pcap = pen.get("cap")
        self.need_tags = self.cfg.get("need_tags") or NEED_TAGS

    # -- derived facts
    def asof(self):
        for k in ("as_of", "asof", "generated", "generated_at", "date"):
            v = self.meta.get(k)
            if isinstance(v, str) and re.match(r"\d{4}-\d{2}-\d{2}", v):
                return v[:10]
        m = re.search(r"\d{4}-\d{2}-\d{2}", self.run.name)
        if m:
            return m.group(0)
        dates = [p.get("researched_on") for p in self.profiles.values() if isinstance(p.get("researched_on"), str)]
        return max(dates) if dates else T("unknown")

    def scenario_text(self):
        s = self.meta.get("scenario")
        if is_blank(s) or s in ([], {}):
            return T("scenario_none")
        if isinstance(s, dict):
            name = s.get("name") or s.get("id")
            tags = s.get("tags") or s.get("scenario_tags")
            parts = [str(name)] if name else []
            if tags:
                parts.append("tags: " + ", ".join(map(str, as_list(tags))))
            return " ".join(parts) if parts else json.dumps(s, ensure_ascii=False, sort_keys=True)
        if isinstance(s, list):
            return "tags: " + ", ".join(map(str, s))
        return str(s)

    def unknown_share(self):
        total = unk = 0
        for b in self.buyers:
            dims = b["dimensions"]
            if dims:
                for d in dims.values():
                    total += 1
                    unk += 0 if is_num((d or {}).get("score")) else 1
            elif b["profile"]:
                for d in DIMS:
                    total += 1
                    unk += 0 if is_num((b["profile"].get("ratings", {}).get(d) or {}).get("score")) else 1
        return None if total == 0 else unk / total

    def evidence_count(self):
        if self.evidence:
            return len(self.evidence)
        seen = set()
        for ev in self.all_buyer_evidence():
            seen.add((ev.get("url"), ev.get("claim")))
        return len(seen)

    def all_buyer_evidence(self):
        for p in self.profiles.values():
            yield from buyer_evidence(p)


def first_num(*vals):
    for v in vals:
        if is_num(v):
            return v
    return None


def flag_text(f):
    if isinstance(f, dict):
        return str(f.get("flag") or f.get("code") or f.get("name") or json.dumps(f, ensure_ascii=False, sort_keys=True))
    return str(f)


def buyer_evidence(p):
    for d, r in (p.get("ratings") or {}).items():
        for ev in as_list((r or {}).get("evidence")):
            if isinstance(ev, dict):
                yield ev
    for t in as_list(p.get("need_tags")):
        for ev in as_list((t or {}).get("evidence")):
            if isinstance(ev, dict):
                yield ev
    for n in as_list(p.get("negative_factors")):
        for ev in as_list((n or {}).get("evidence")):
            if isinstance(ev, dict):
                yield ev


# --------------------------------------------------------------------------- sections
def position_label(v):
    return txt(v)


def conf_text(b):
    cl = b.get("confidence_label")
    cl = cl if cl in CONF_STYLE else None
    cs = b.get("evidence_confidence")
    if cl is None and not is_num(cs):
        return T("unknown")
    return (T("conf_" + cl) if cl else T("unknown")) + (f" ({num(cs, 0)})" if is_num(cs) else "")


def narrative_md(data, key):
    v = data.narrative.get(key)
    if isinstance(v, list):
        v = "\n".join("- " + str(x) for x in v if not is_blank(x))
    return v.strip() if isinstance(v, str) and v.strip() else None


def sec_exec(data):
    bl = []
    n_assessed = len(data.buyers)
    facts = [
        (T("f_assessed"), str(n_assessed)),
        (T("f_ranked"), str(len(data.ranked))),
        (T("f_shortlisted"), str(len(data.shortlist))),
        (T("f_evidence"), str(data.evidence_count())),
        (T("f_unknown"), pct(data.unknown_share())),
        (T("f_scenario"), data.scenario_text()),
        (T("f_asof"), data.asof()),
    ]
    bl.append(("facts", facts))
    nar = narrative_md(data, "executive_summary")
    if nar:
        bl.append(("md", nar))
    else:
        inner = [("p", T("fb_counts", n=n_assessed, r=len(data.ranked), s=len(data.shortlist), u=len(data.unranked)))]
        top = data.ranked[:5]
        if top:
            inner.append(("h", 3, T("fb_top")))
            inner.append(("ul", [f"{b['rank']}. {b['company']} ({txt(b['profile'].get('country'))}) | {T('c_score')} {num(b.get('opportunity_score'))} | "
                                 f"{T('c_conf')} {conf_text(b)}" for b in top]))
        tags = tag_counts(data)
        if tags:
            inner.append(("h", 3, T("fb_tags")))
            inner.append(("ul", [f"{t} x{c}" for t, c in tags[:6]]))
        buys = [(b["company"], first_text(b["profile"].get("why_buy"))) for b in top[:3]]
        buys = [x for x in buys if x[1]]
        if buys:
            inner.append(("h", 3, T("fb_buy")))
            inner.append(("ul", [f"{c}: {t}" for c, t in buys]))
        nots = [(b["company"], first_text(b["profile"].get("why_not"))) for b in top[:3]]
        nots = [x for x in nots if x[1]]
        if nots:
            inner.append(("h", 3, T("fb_not")))
            inner.append(("ul", [f"{c}: {t}" for c, t in nots]))
        bl.append(("fallback", None, inner))
    if data.asset:
        keys = ["public_description", "benchmark_product", "positioning", "development_stage", "modality",
                "target_mechanism", "route_and_frequency", "territories_available"]
        rows = [(T("a_" + k), localize_unknown(data.asset.get(k))) for k in keys if k in data.asset]
        if rows:
            bl.append(("h", 3, T("asset_block")))
            bl.append(("facts", rows))
    cav = [str(c) for c in as_list(data.narrative.get("caveats")) if not is_blank(c)]
    if cav:
        bl.append(("h", 3, T("narrative_caveats")))
        bl.append(("ul", cav))
    return bl


def localize_unknown(v):
    return T("unknown") if is_blank(v) or str(v).strip().lower() in ("unknown", "none", "null") else str(v)


def first_text(v):
    for x in as_list(v):
        if not is_blank(x):
            return str(x)
    return None


def tag_counts(data):
    cnt = {}
    for b in data.buyers:
        for t in as_list(b["profile"].get("need_tags")):
            if isinstance(t, dict) and t.get("tag"):
                cnt[t["tag"]] = cnt.get(t["tag"], 0) + 1
    return sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))


def plottable(b):
    return is_num(b["map"].get("x_fit")) and is_num(b["map"].get("y_intent"))


def sec_map(data, svg, svg_rel):
    bl = [("p", T("map_intro"))]
    plot = [b for b in data.buyers if plottable(b)]
    if plot:
        bl.append(("svg", svg, svg_rel, T("chart_alt")))
    else:
        bl.append(("p", T("map_none")))
    nonplot = sorted([b for b in data.buyers if not plottable(b)], key=lambda b: b["company"])
    if nonplot:
        bl.append(("h", 3, T("not_plotted")))
        bl.append(("ul", [b["company"] for b in nonplot]))
    head = [T("c_company"), T("c_x"), T("c_y"), T("c_bubble"), T("c_conf"), T("c_score")]
    rows = []
    for b in sorted(data.buyers, key=lambda b: (b.get("rank") is None, b.get("rank") or 0, b["company"])):
        m = b["map"]
        rows.append([b["company"], num(m.get("x_fit")), num(m.get("y_intent")), num(m.get("bubble"), 0),
                     conf_text(b), num(b.get("opportunity_score"))])
    tbl = ("table", head, rows, {"num": (1, 2, 3, 5)})
    bl.append(("details", T("map_table"), [tbl]))
    return bl


def ev_ref_parts(data, evs):
    return refs([data.sources.add_ev(e) for e in as_list(evs)])


def dim_rows(data, b):
    prof = b["profile"]
    ratings = prof.get("ratings") or {}
    names = [d for d in (list(data.weights) or DIMS)]
    for d in list(b["dimensions"]) + list(ratings):
        if d not in names:
            names.append(d)
    rows = []
    for d in names:
        sd = b["dimensions"].get(d) or {}
        pr = ratings.get(d) or {}
        score = sd.get("score") if "score" in sd else pr.get("score")
        weight = sd.get("weight", data.weights.get(d))
        evs = as_list(pr.get("evidence"))
        rows.append([
            dim_label(d),
            f"{score}/5" if is_num(score) else T("unknown"),
            pct(weight) if is_num(weight) else T("unknown"),
            num(sd.get("contribution")) if is_num(score) else T("unknown"),
            ev_ref_parts(data, evs) or [T("none_found")],
            txt(pr.get("rationale"), missing="-"),
        ])
    return rows


def deal_line(data, did):
    d = data.deals_by_id.get(did)
    if not d:
        return [txt(did)]
    s = f"{date_txt(d.get('date'))} {txt(d.get('buyer'))} <- {txt(d.get('seller'))}: {txt(d.get('asset'))} ({txt(d.get('deal_type'))}); " \
        f"{T('c_upfront')} {money(d.get('upfront_usd_m'))} / {T('c_totalpot')} {money(d.get('total_potential_usd_m'))}"
    return [s] + ref_for_sources(data, d.get("sources"))


def ref_for_sources(data, srcs):
    return refs([data.sources.add(s.get("url"), s.get("title"), s.get("date"), s.get("source_type")) for s in as_list(srcs) if isinstance(s, dict)])


def card(data, b):
    p = b["profile"]
    bl = [("open", "card"), ("h", 3, f"#{b['rank']} {b['company']}", f"buyer-{b['rank']}")]
    cc = p.get("contact_channel")
    if isinstance(cc, dict) and not is_blank(cc.get("url")):
        data.sources.add(cc["url"], cc.get("label"), None, None)
        contact = [("link", txt(cc.get("label"), missing=cc["url"]), cc["url"])]
    else:
        contact = T("unknown")
    bl.append(("facts", [
        (T("c_country"), txt(p.get("country"))), (T("c_type"), txt(p.get("type"))),
        (T("c_position"), position_label(p.get("obesity_position"))),
        (T("c_score"), num(b.get("opportunity_score"))), (T("c_coverage"), pct(b.get("coverage"))),
        (T("c_conf"), conf_text(b)), (T("c_contact"), contact),
        (T("c_structure"), txt(p.get("suggested_deal_structure"))),
    ]))
    bl.append(("h", 4, T("c_pipeline")))
    pipe = [x for x in as_list(p.get("pipeline")) if isinstance(x, dict)]
    if pipe:
        rows = [[txt(x.get("asset")), txt(x.get("mechanism")), txt(x.get("phase")), txt(x.get("origin")),
                 refs([data.sources.add(x.get("url"))]) or [""]] for x in pipe]
        bl.append(("table", [T("c_asset"), T("c_mech"), T("c_phase"), T("c_origin"), "#"], rows, {}))
    else:
        bl.append(("p", T("none_found")))
    bl.append(("h", 4, T("c_strategy")))
    bl.append(("p", txt(p.get("strategy_summary"))))
    bl.append(("h", 4, T("c_why_buy")))
    wb = [str(x) for x in as_list(p.get("why_buy")) if not is_blank(x)]
    bl.append(("ul", wb) if wb else ("p", T("none_found")))
    bl.append(("h", 4, T("c_why_not")))
    wn = [str(x) for x in as_list(p.get("why_not")) if not is_blank(x)]
    bl.append(("ul", wn) if wn else ("p", T("none_found")))
    bl.append(("h", 4, T("c_deals")))
    hd = [x for x in as_list(p.get("historical_deals")) if not is_blank(x)]
    bl.append(("ul", [deal_line(data, x) for x in hd]) if hd else ("p", T("none_found")))
    bl.append(("h", 4, T("c_signals")))
    sigs = sorted([s for s in as_list(p.get("recent_signals")) if isinstance(s, dict)], key=lambda s: date_key(s.get("date")), reverse=True)[:5]
    if sigs:
        rows = [[date_txt(s.get("date")), strength_text(s.get("strength")), txt(s.get("signal")),
                 refs([data.sources.add(s.get("url"), None, s.get("date"))]) or [""]] for s in sigs]
        bl.append(("table", [T("c_date"), T("c_strength"), T("c_signal"), "#"], rows, {}))
    else:
        bl.append(("p", T("none_found")))
    bl.append(("h", 4, T("c_dims")))
    bl.append(("table", [T("c_dim"), T("c_dscore"), T("c_weight"), T("c_contrib"), T("c_evidence"), T("c_rationale")],
               dim_rows(data, b), {"num": (1, 2, 3)}))
    bl.append(("h", 4, T("c_neg")))
    negs = [n for n in as_list(p.get("negative_factors")) if isinstance(n, dict)]
    if negs:
        rows = []
        for n in negs:
            sev = n.get("severity")
            pts = sev * data.pps if is_num(sev) and is_num(data.pps) else None
            rows.append([txt(n.get("factor")), txt(sev), num(pts, 0) if pts is not None else T("unknown"),
                         ev_ref_parts(data, n.get("evidence")) or [T("none_found")]])
        bl.append(("table", [T("c_factor"), T("c_sev"), T("c_penalty"), T("c_evidence")], rows, {"num": (1, 2)}))
        bl.append(("p", f"{T('c_total_penalty')}: {num(b.get('penalty_points'))}"))
    else:
        bl.append(("p", T("none_found")))
    bl.append(("h", 4, T("c_flags")))
    bl.append(("chips", b["flags"]) if b["flags"] else ("p", T("no_flags")))
    bl.append(("h", 4, T("c_sources")))
    evs, seen = [], set()
    for e in list(buyer_evidence(p)) + [{"url": s.get("url"), "date": s.get("date")} for s in as_list(p.get("recent_signals")) if isinstance(s, dict)]:
        u = e.get("url")
        if u and u not in seen:
            seen.add(u)
            evs.append(e)
    evs.sort(key=lambda e: date_key(e.get("date")), reverse=True)
    if evs:
        items = []
        for e in evs:
            n = data.sources.add_ev(e)
            rec = data.sources.info[e["url"].strip()]
            items.append(refs([n]) + [f" {txt(rec['title'], missing=rec['url'])} ({date_txt(rec['date'])})"])
        bl.append(("ul", items))
    else:
        bl.append(("p", T("none_found")))
    bl.append(("close",))
    return bl


def strength_text(s):
    return T("str_" + s) if s in ("strong", "medium", "weak") else txt(s)


def sec_short(data):
    bl = [("p", T("short_intro", n=len(data.shortlist)))]
    for b in data.shortlist:
        bl += card(data, b)
    return bl


def sec_long(data):
    bl = [("p", T("longlist_intro", n=len(data.buyers), r=len(data.ranked), u=len(data.unranked)))]
    head = [T("c_rank"), T("c_company"), T("c_country"), T("c_type"), T("c_position"), T("c_score"), T("c_coverage"),
            T("c_conf"), T("c_x"), T("c_y"), T("c_flag")]
    rows = []
    for b in data.ranked + data.unranked:
        p = b["profile"]
        if b in data.ranked:
            rk = str(b["rank"])
            flag = b["flags"][0] if b["flags"] else T("no_flags")
        else:
            cov = b.get("coverage")
            reason = T("unranked_cov", c=pct(cov), m=pct(data.min_cov)) if is_num(cov) and is_num(data.min_cov) and cov < data.min_cov \
                else T("unranked_other")
            rk = "-"
            flag = reason + (f" | {b['flags'][0]}" if b["flags"] else "")
        rows.append([rk, b["company"], txt(p.get("country")), txt(p.get("type")), position_label(p.get("obesity_position")),
                     num(b.get("opportunity_score")), pct(b.get("coverage")), conf_text(b),
                     num(b["map"].get("x_fit")), num(b["map"].get("y_intent")), flag])
    bl.append(("table", head, rows, {"num": (0, 5, 6, 8, 9)}))
    return bl


def sec_strat(data):
    bl = []
    strategies = data.narrative.get("strategies") if isinstance(data.narrative.get("strategies"), dict) else {}
    for b in data.shortlist:
        p = b["profile"]
        bl.append(("open", "card strat"))
        bl.append(("h", 3, f"#{b['rank']} {b['company']}", f"strat-{b['rank']}"))
        s = strategies.get(b["company"])
        if isinstance(s, dict) and any(not is_blank(s.get(k)) for k in
                                       ("entry_point", "value_proposition", "data_package", "obstacles", "suggested_structure")):
            rows = [(T("strat_entry"), txt(s.get("entry_point"))), (T("strat_value"), txt(s.get("value_proposition"))),
                    (T("strat_structure"), txt(s.get("suggested_structure")))]
            bl.append(("facts", rows))
            for key, lab in (("data_package", "strat_data"), ("obstacles", "strat_obstacles")):
                bl.append(("h", 4, T(lab)))
                items = [str(x) for x in as_list(s.get(key)) if not is_blank(x)]
                bl.append(("ul", items) if items else ("p", T("unknown")))
        else:
            inner = []
            cc = p.get("contact_channel")
            sigs = sorted([x for x in as_list(p.get("recent_signals")) if isinstance(x, dict)], key=lambda x: date_key(x.get("date")), reverse=True)
            entry = []
            if isinstance(cc, dict) and not is_blank(cc.get("url")):
                entry.append(("link", txt(cc.get("label"), missing=cc["url"]), cc["url"]))
            else:
                entry.append(T("unknown"))
            if sigs:
                entry.append(f" | {date_txt(sigs[0].get('date'))} {strength_text(sigs[0].get('strength'))}: {txt(sigs[0].get('signal'))}")
            tags = [t.get("tag") for t in as_list(p.get("need_tags")) if isinstance(t, dict) and t.get("tag")]
            wb = [str(x) for x in as_list(p.get("why_buy")) if not is_blank(x)][:3]
            obst = [str(x) for x in as_list(p.get("why_not")) if not is_blank(x)]
            obst += [f"{txt(n.get('factor'))} ({T('c_sev')} {txt(n.get('severity'))})" for n in as_list(p.get("negative_factors")) if isinstance(n, dict)]
            inner.append(("facts", [(T("strat_entry") + " / " + T("fb_entry"), entry),
                                    (T("strat_structure"), txt(p.get("suggested_deal_structure")))]))
            inner.append(("h", 4, T("fb_value")))
            inner.append(("ul", wb) if wb else ("p", T("none_found")))
            inner.append(("h", 4, T("fb_data")))
            inner.append(("p", ", ".join(tags) if tags else T("none_found")))
            inner.append(("h", 4, T("fb_obst")))
            inner.append(("ul", obst) if obst else ("p", T("none_found")))
            bl.append(("fallback", None, inner))
        bl.append(("close",))
    return bl


def generic_blocks(obj, level=3, depth=0):
    """Render arbitrary JSON (radar / backtest) without ever printing None/null."""
    bl = []
    if isinstance(obj, dict):
        scalars = [(str(k), generic_scalar(v)) for k, v in obj.items() if not isinstance(v, (dict, list))]
        if scalars:
            bl.append(("facts", scalars))
        for k, v in obj.items():
            if isinstance(v, (dict, list)):
                if is_blank(v) or v == [] or v == {}:
                    continue
                bl.append(("h", min(6, level), str(k)))
                bl += generic_blocks(v, level + 1, depth + 1)
    elif isinstance(obj, list):
        if all(isinstance(x, dict) for x in obj) and obj:
            cols = []
            for x in obj:
                for k in x:
                    if k not in cols:
                        cols.append(k)
            rows = [[generic_scalar(x.get(k)) for k in cols] for x in obj]
            bl.append(("table", [str(c) for c in cols], rows, {}))
        else:
            items = [generic_scalar(x) for x in obj if not is_blank(x)]
            if items:
                bl.append(("ul", items))
    else:
        bl.append(("p", generic_scalar(obj)))
    return bl


def generic_scalar(v):
    if isinstance(v, float):
        return f"{v:.3f}".rstrip("0").rstrip(".")
    if isinstance(v, (dict, list)):
        return txt(json.dumps(v, ensure_ascii=False, sort_keys=True)) if v else T("unknown")
    return txt(v)


def sec_radar(data):
    r = data.radar
    if r in (None, [], {}, ""):
        return [("p", T("radar_baseline"))]
    if isinstance(r, dict) and isinstance(r.get("markdown"), str) and r["markdown"].strip():
        return [("md", r["markdown"])]
    return generic_blocks(r)


def sec_market(data):
    bl = []
    m = data.market
    narr_specs = [("market_opportunity", "market_narr"), ("competitive_landscape", "comp_narr"), ("positioning", "pos_narr")]
    for key, lab in narr_specs:
        bl.append(("h", 3, T(lab)))
        nar = narrative_md(data, key)
        if nar:
            bl.append(("md", nar))
        else:
            bl.append(("fallback", None, fallback_market(data, key)))
        if key == "competitive_landscape" and m and as_list(m.get("competitive_landscape")):
            rows = [[txt(x.get("asset")), txt(x.get("company")), txt(x.get("mechanism")), txt(x.get("phase")),
                     refs([data.sources.add(x.get("url"))]) or [""]] for x in as_list(m.get("competitive_landscape")) if isinstance(x, dict)]
            bl.append(("h", 4, T("competitive")))
            bl.append(("table", [T("c_asset"), T("c_company2"), T("c_mech"), T("c_phase"), "#"], rows, {}))
    if not m:
        bl.append(("p", T("fb_market_none")))
        return bl
    facts = [x for x in as_list((m.get("benchmark") or {}).get("facts")) if isinstance(x, dict)]
    bl.append(("h", 3, f"{T('benchmark')}: {txt((m.get('benchmark') or {}).get('name'))}"))
    if facts:
        bl.append(("ul", [[txt(f.get("claim"))] + ev_ref_parts(data, f) for f in facts]))
    else:
        bl.append(("p", T("none_found")))
    sig = [x for x in as_list(m.get("demand_signals")) if isinstance(x, dict)]
    bl.append(("h", 3, T("demand")))
    if sig:
        bl.append(("table", [T("c_segment"), T("c_finding"), T("c_evidence")],
                   [[txt(s.get("segment")), txt(s.get("finding")), ev_ref_parts(data, s.get("evidence")) or [T("none_found")]] for s in sig], {}))
    else:
        bl.append(("p", T("none_found")))
    diff = [x for x in as_list(m.get("differentiation")) if isinstance(x, dict)]
    bl.append(("h", 3, T("diff")))
    if diff:
        rows = [[txt(d.get("tag")), txt(d.get("unmet_need")), txt(d.get("bar_to_beat")),
                 txt(d.get("competing_assets"), missing=T("none_found")), ev_ref_parts(data, d.get("evidence")) or [T("none_found")]] for d in diff]
        bl.append(("table", [T("c_tag"), T("c_unmet"), T("c_bar"), T("c_competing"), T("c_evidence")], rows, {}))
    covered = {d.get("tag") for d in diff}
    missing = [t for t in data.need_tags if t not in covered]
    if missing:
        bl.append(("note", T("diff_missing", t=", ".join(missing))))
    tr = m.get("topic_trends")
    series = tr.get("series") if isinstance(tr, dict) and isinstance(tr.get("series"), dict) else {}
    if series:
        years = sorted({y for s in series.values() if isinstance(s, dict) for y in s})
        rows = []
        for topic in sorted(series):
            s = series[topic] if isinstance(series[topic], dict) else {}
            vals = [s.get(y) for y in years]
            rows.append([topic] + [num(v, 0) if is_num(v) else T("unknown") for v in vals]
                        + [num(sum(v for v in vals if is_num(v)), 0)])
        bl.append(("h", 3, T("trend") if not tr.get("source") else f"{T('trend')} | {txt(tr.get('source'))}"))
        bl.append(("table", [T("c_topic")] + years + [T("c_total")], rows, {"num": tuple(range(1, len(years) + 2))}))
    lim = [str(x) for x in as_list(m.get("limits")) if not is_blank(x)]
    if lim:
        bl.append(("h", 3, T("limits")))
        bl.append(("ul", lim))
    return bl


def fallback_market(data, key):
    m = data.market or {}
    if key == "market_opportunity":
        if not data.market:
            return [("p", T("fb_market_none"))]
        return [("p", T("fb_market_counts", d=len(as_list(m.get("demand_signals"))), a=len(as_list(m.get("differentiation"))),
                        c=len(as_list(m.get("competitive_landscape"))), t=len([d for d in data.deals if d.get("area") == "obesity"])))]
    if key == "competitive_landscape":
        comp = [x for x in as_list(m.get("competitive_landscape")) if isinstance(x, dict)]
        if not comp:
            return [("p", T("none_found"))]
        return [("h", 4, T("fb_comp")),
                ("ul", [f"{txt(x.get('asset'))} | {txt(x.get('company'))} | {txt(x.get('phase'))}" for x in comp[:8]])]
    tags = tag_counts(data)
    if not tags:
        return [("p", T("fb_pos_none"))]
    return [("h", 4, T("fb_pos_tags")), ("ul", [f"{t} x{c}" for t, c in tags])]


def sec_deals(data):
    obes = sorted([d for d in data.deals if d.get("area") == "obesity"], key=lambda d: date_key(d.get("date")), reverse=True)
    other = len(data.deals) - len(obes)
    if not obes:
        return [("p", T("deals_none"))]
    bl = [("p", T("deals_intro"))]
    head = [T("c_date"), T("c_buyer"), T("c_seller"), T("c_asset"), T("c_mech"), T("c_stage"), T("c_dtype"), T("c_territory"),
            T("c_upfront"), T("c_equity"), T("c_near"), T("c_miles"), T("c_totalpot"), T("c_evidence")]
    rows = [[date_txt(d.get("date")), txt(d.get("buyer")), txt(d.get("seller")), txt(d.get("asset")), txt(d.get("mechanism")),
             txt(d.get("stage_at_deal")), txt(d.get("deal_type")), txt(d.get("territory")),
             money(d.get("upfront_usd_m")), money(d.get("equity_usd_m")), money(d.get("near_term_usd_m")),
             money(d.get("milestones_usd_m")), money(d.get("total_potential_usd_m")),
             ref_for_sources(data, d.get("sources")) or [T("none_found")]] for d in obes]
    bl.append(("table", head, rows, {"num": (8, 9, 10, 11, 12)}))
    if other:
        bl.append(("note", T("deals_other", n=other)))
    return bl


def _bt_cell(m, key, digits=2):
    v = m.get(key) if isinstance(m, dict) else None
    if not isinstance(v, dict) or not is_num(v.get("estimate")):
        return T("unknown")
    out = f"{v['estimate']:.{digits}f}"
    ci = v.get("ci95")
    if isinstance(ci, list) and len(ci) == 2 and all(is_num(x) for x in ci):
        out += f" [{ci[0]:.{digits}f}, {ci[1]:.{digits}f}]"
    return out


def _backtest_native(r):
    """Render the structure written by scripts/backtest.py; None if the file has another shape."""
    if not isinstance(r, dict) or not isinstance(r.get("metrics"), dict):
        return None
    subsets = {k: v for k, v in r["metrics"].items() if isinstance(v, dict) and isinstance(v.get("models"), dict)}
    if not subsets:
        return None
    zh = _LANG == "zh"
    bl = []
    meta = r.get("meta") if isinstance(r.get("meta"), dict) else {}
    if is_num(meta.get("n_deals_evaluated")):
        bl.append(("p", (f"评估交易 {meta.get('n_deals_evaluated')} 笔(输入 {meta.get('n_deals_input', '?')} 笔,剔除 {meta.get('n_deals_excluded', '?')} 笔),"
                         f"候选池 {meta.get('universe_size', '?')} 家。方括号内为 95% 自助法置信区间。样本很小,区间重叠时不能判断模型优劣。") if zh else
                   (f"{meta.get('n_deals_evaluated')} deals evaluated ({meta.get('n_deals_input', '?')} input, {meta.get('n_deals_excluded', '?')} excluded), "
                    f"universe of {meta.get('universe_size', '?')} companies. Brackets are 95% bootstrap intervals. The sample is small: overlapping intervals mean the models cannot be told apart.")))
    names = {"all_deals": "全部已评估交易" if zh else "All evaluated deals",
             "excluding_category_leaders_as_buyers": "剔除两家品类龙头作为买方的交易" if zh else "Excluding the two category leaders as buyers"}
    for key, sub in subsets.items():
        k = sub.get("k", 10)
        bl.append(("h", 3, f"{names.get(key, key)} (n = {sub.get('n_deals', '?')}, k = {k})"))
        head = [T("c_model"), f"Recall@{k}", f"Precision@{k}" + ("(下界)" if zh else " (lower bound)"), "MRR",
                "平均排名" if zh else "Mean rank", "中位排名" if zh else "Median rank",
                "MRR 相对规模基线的差值" if zh else "MRR difference vs size baseline"]
        rows = []
        for name, m in sub["models"].items():
            rows.append([name, _bt_cell(m, "recall_at_k"), _bt_cell(m, "precision_at_k_lower_bound", 3), _bt_cell(m, "mrr"),
                         _bt_cell(m, "mean_rank", 1), _bt_cell(m, "median_rank", 1),
                         _bt_cell(m, "diff_mrr_vs_M0", 3) if isinstance(m.get("diff_mrr_vs_M0"), dict) else "-"])
        bl.append(("table", head, rows, {"num": tuple(range(1, len(head)))}))
    ab = r.get("ablation")
    if isinstance(ab, dict) and ab.get("evaluable"):
        d1, d2 = ab.get("delta_mrr") or {}, ab.get("delta_recall_at_k") or {}
        def fmt(d):
            if not is_num(d.get("estimate")):
                return T("unknown")
            ci = d.get("ci95") or [None, None]
            return f"{d['estimate']:+.3f}" + (f" [{ci[0]:+.3f}, {ci[1]:+.3f}]" if all(is_num(x) for x in ci) else "")
        bl.append(("p", (f"消融检验(关注度代理是否为综合模型带来增益):MRR 变化 {fmt(d1)},Recall@k 变化 {fmt(d2)}。区间包含 0 即表示数据无法证明有增益。") if zh else
                   (f"Ablation (does the attention proxy add anything to the multi-signal model?): MRR change {fmt(d1)}, Recall@k change {fmt(d2)}. An interval that includes 0 means the data cannot show a gain.")))
    cav = [str(x) for x in (r.get("caveats") or []) if not is_blank(x)]
    if cav:
        bl.append(("h", 3, T("bt_caveats")))
        bl.append(("ul", cav))
    return bl


def sec_backtest(data):
    r = data.backtest
    if not r:
        return [("p", T("backtest_none"))]
    bl = [("p", T("backtest_intro"))]
    native = _backtest_native(r)
    if native is not None:
        return bl + native
    caveats, models = [], None
    if isinstance(r, dict):
        for k in ("caveats", "limitations", "notes"):
            if isinstance(r.get(k), list):
                caveats = [str(x) for x in r[k] if not is_blank(x)]
                break
            if isinstance(r.get(k), str) and r[k].strip():
                caveats = [r[k]]
                break
        for k in ("models", "results", "metrics", "per_model"):
            if isinstance(r.get(k), (dict, list)) and r.get(k):
                models = r[k]
                break
        if models is None:
            cand = {k: v for k, v in r.items() if isinstance(v, dict) and k not in ("meta",)}
            models = cand or None
    elif isinstance(r, list):
        models = r
    rows, cols = [], []
    if isinstance(models, dict):
        recs = [{"model": k, **(v if isinstance(v, dict) else {"value": v})} for k, v in sorted(models.items())]
    elif isinstance(models, list):
        recs = [x if isinstance(x, dict) else {"value": x} for x in models]
    else:
        recs = []
    for rec in recs:
        flat = {}
        for k, v in rec.items():
            if isinstance(v, dict):
                for k2, v2 in v.items():
                    flat[f"{k}.{k2}"] = v2
            elif not isinstance(v, list):
                flat[k] = v
        for k in flat:
            if k not in cols:
                cols.append(k)
        rows.append(flat)
    if rows:
        lead = "model" if "model" in cols else (cols[0] if cols else "model")
        cols = [lead] + [c for c in cols if c != lead]
        bl.append(("table", [T("c_model") if c == "model" else c for c in cols],
                   [[generic_scalar(r_.get(c)) for c in cols] for r_ in rows], {"num": tuple(range(1, len(cols)))}))
    elif not caveats:
        bl += generic_blocks(r)
    if caveats:
        bl.append(("h", 3, T("bt_caveats")))
        bl.append(("ul", caveats))
    return bl


def sec_method(data):
    bl = []
    if data.weights:
        src = {"run": T("src_run"), "config": T("src_config"), "none": T("src_none")}[data.weight_src]
        bl.append(("h", 3, T("m_weights")))
        bl.append(("p", T("m_weight_src", s=src)))
        names = list(data.weights)
        bl.append(("table", [T("c_dim"), T("c_weight")], [[dim_label(d), pct(data.weights[d])] for d in names], {"num": (1,)}))
    bl.append(("h", 3, T("m_formula")))
    bl.append(("p", T("m_formula_text")))
    items = [T("m_relative"), T("m_weak"), T("m_unknown", m=pct(data.min_cov) if data.min_cov is not None else T("unknown")),
             T("m_company_size"), T("m_scenario", s=data.scenario_text())]
    if is_num(data.pps) and is_num(data.pcap):
        items.append(T("m_penalty", p=num(data.pps, 0), c=num(data.pcap, 0)))
    snap = data.snapshot
    if isinstance(snap, dict) and isinstance(snap.get("meta"), dict):
        mm = snap["meta"]
        items.append(T("m_pipeline_snap", s=f"{txt(mm.get('source'))}, {txt(mm.get('retrieved'))}, "
                                            f"{len(snap.get('companies') or {})} companies"))
    else:
        items.append(T("m_pipeline_none"))
    bl.append(("ul", items))
    return bl


def sec_sources(data):
    s = data.sources
    for ev in data.evidence:  # evidence.jsonl objects not cited in the text still get listed once
        s.add_ev(ev)
    for p in sorted(data.profiles):
        for ev in buyer_evidence(data.profiles[p]):
            s.add_ev(ev)
    bl = [("p", T("sources_intro"))]
    rows = []
    for u in s.order:
        r = s.info[u]
        rows.append((r["n"], r))
    bl.append(("sources", rows))
    return bl


def render_sources_md(rows):
    lines = []
    for n, r in rows:
        t = txt(r["title"], missing=r["url"])
        link = f"[{md_cell_escape(t)}]({r['url']})" if safe_url(r["url"]) else md_cell_escape(t)
        lines.append(f'{n}. <a id="src-{n}"></a>{link} - {date_txt(r["date"])}' + (f" - {md_cell_escape(r['stype'])}" if r["stype"] else ""))
    return "\n".join(lines)


def render_sources_html(rows):
    out = ['<ol class="sources">']
    for n, r in rows:
        t = txt(r["title"], missing=r["url"])
        link = f'<a href="{esc(r["url"])}" rel="noopener noreferrer">{esc(t)}</a>' if safe_url(r["url"]) else esc(t)
        out.append(f'<li id="src-{n}" value="{n}">{link} <span class="meta">{esc(date_txt(r["date"]))}'
                   + (f" | {esc(r['stype'])}" if r["stype"] else "") + f'</span><br><span class="url">{esc(r["url"])}</span></li>')
    out.append("</ol>")
    return "".join(out)


# patch block renderers for the "sources" block
_old_md, _old_html = render_blocks_md, render_blocks_html


def render_blocks_md(blocks):  # noqa: F811
    parts = []
    for b in blocks:
        parts.append(render_sources_md(b[1]) if b[0] == "sources" else _old_md([b]))
    return "\n\n".join(x for x in parts if x)


def render_blocks_html(blocks):  # noqa: F811
    parts = []
    for b in blocks:
        parts.append(render_sources_html(b[1]) if b[0] == "sources" else _old_html([b]))
    return "\n".join(x for x in parts if x)


# --------------------------------------------------------------------------- HTML shell
CSS = """
:root{color-scheme:light dark;--bg:#ffffff;--ink:#1c1c1c;--muted:#5f6368;--line:#dadce0;--soft:#f5f6f8;--accent:#1a5fb4;--warn:#fff7e0;--warnline:#e0b84a}
@media (prefers-color-scheme:dark){:root{--bg:#16181b;--ink:#e8e8e8;--muted:#a0a4a8;--line:#363a3f;--soft:#1f2226;--accent:#7db4f5;--warn:#2b2615;--warnline:#8a7430}}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);line-height:1.7;
font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei","Noto Sans SC","Noto Sans CJK SC",Roboto,Helvetica,Arial,sans-serif;font-size:17px;
-webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility}
p,li{line-height:1.8}
a{color:var(--accent)}
.page{max-width:1120px;margin:0 auto;padding:24px 20px 64px}
header.top{border-bottom:2px solid var(--line);padding-bottom:12px;margin-bottom:16px}
h1{font-size:1.9rem;line-height:1.25;margin:.2em 0}
h2{font-size:1.4rem;margin:2.2em 0 .6em;padding-bottom:.25em;border-bottom:1px solid var(--line)}
h3{font-size:1.15rem;margin:1.6em 0 .5em}
h4{font-size:1rem;margin:1.2em 0 .35em;color:var(--muted);text-transform:none;letter-spacing:.02em}
nav.toc{background:var(--soft);border:1px solid var(--line);border-radius:8px;padding:10px 16px;margin:12px 0}
nav.toc ol{margin:.3em 0;padding-left:1.4em;columns:2;column-gap:2em}
nav.toc li{break-inside:avoid}
.skip{position:absolute;left:-999px}.skip:focus{left:8px;top:8px;background:var(--bg);padding:4px 8px}
.facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:8px;margin:.8em 0}
.facts>div{background:var(--soft);border:1px solid var(--line);border-radius:8px;padding:8px 12px}
.facts dt{font-size:.85rem;color:var(--muted)}
.facts dd{margin:2px 0 0;font-weight:600;overflow-wrap:anywhere}
.tablewrap{overflow-x:auto;margin:.6em 0;border:1px solid var(--line);border-radius:6px;-webkit-overflow-scrolling:touch}
table{border-collapse:collapse;width:100%;font-size:.92rem;line-height:1.55}
th,td{padding:8px 12px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{background:var(--soft);position:sticky;top:0;white-space:nowrap}
td{min-width:4.5em}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
tbody tr:nth-child(even){background:color-mix(in srgb,var(--soft) 60%,transparent)}
article.card{border:1px solid var(--line);border-radius:10px;padding:4px 18px 14px;margin:18px 0;background:var(--bg)}
article.card h3{margin-top:.8em}
.fallback{border:1px dashed var(--warnline);background:var(--warn);border-radius:8px;padding:6px 14px;margin:.8em 0}
.fb-label{font-size:.88rem;font-weight:700;margin:.4em 0}
.note,.meta,.url{color:var(--muted);font-size:.9rem}
.url{overflow-wrap:anywhere}
.chip{display:inline-block;border:1px solid var(--line);background:var(--soft);border-radius:999px;padding:1px 10px;margin:2px 4px 2px 0;font-size:.88rem}
sup.ref a{text-decoration:none;font-size:.78em;margin-left:1px}
figure.chart{margin:1em 0;padding:0;overflow-x:auto}
figure.chart svg{display:block;width:100%;height:auto;max-width:900px;margin:0 auto}
section[aria-labelledby="sec-map"] ul{columns:3;column-gap:2em}
details{margin:.6em 0}summary{cursor:pointer;color:var(--accent)}
ol.sources li{margin:.5em 0;overflow-wrap:anywhere}
code{background:var(--soft);padding:0 4px;border-radius:3px}
footer{margin-top:40px;color:var(--muted);font-size:.85rem}
@media (max-width:640px){body{font-size:16px}nav.toc ol{columns:1}h1{font-size:1.5rem}.page{padding:14px 10px 40px}}
@page{size:A4;margin:17mm 15mm 19mm;@bottom-center{content:counter(page) " / " counter(pages);font-size:9pt;color:#666}}
@page wide{size:A4 landscape;margin:15mm 14mm 18mm;@bottom-center{content:counter(page) " / " counter(pages);font-size:9pt;color:#666}}
@media print{
/* Any element wider than the page makes the browser shrink the WHOLE document, which is how
   print text ends up tiny. Wide-table sections therefore get landscape pages and cells may wrap. */
section[aria-labelledby="sec-map"],section[aria-labelledby="sec-long"],section[aria-labelledby="sec-deals"],section[aria-labelledby="sec-backtest"]{page:wide}
section[aria-labelledby="sec-map"] figure.chart svg{width:auto;max-width:100%;max-height:138mm}
section[aria-labelledby="sec-deals"] table{font-size:9pt}
section[aria-labelledby="sec-deals"] th,section[aria-labelledby="sec-deals"] td{padding:3pt 4pt}
section[aria-labelledby="sec-deals"] td:first-child{white-space:nowrap}
:root{--bg:#fff;--ink:#111;--muted:#444;--line:#aaa;--soft:#f0f1f3;--accent:#111}
body{font-size:12pt;line-height:1.75;background:#fff;color:#111}.page{max-width:none;padding:0}
p,li{line-height:1.8;orphans:3;widows:3}
h1{font-size:24pt}h2{font-size:17pt;margin-top:0}h3{font-size:14pt}h4{font-size:12pt;color:#222}
nav.toc,.skip{display:none}
a{color:#111;text-decoration:none}
.tablewrap{overflow:visible;border:0}
th{position:static;white-space:normal}
table{font-size:10pt;line-height:1.5}
th,td{padding:4pt 6pt}
td{min-width:0;overflow-wrap:break-word}
td.num,th.num{white-space:normal}
table{max-width:100%}
.facts{grid-template-columns:repeat(3,1fr)}
.facts dt{font-size:9.5pt}.facts dd{font-size:11.5pt}
.note,.meta,.url{font-size:10pt}.chip{font-size:10pt}
sup.ref a{font-size:.8em}
ol.sources li{font-size:10pt;margin:.35em 0}
article.card{border:0;border-top:1.5pt solid #777;border-radius:0;padding:0;margin:14pt 0 0}
tr,figure.chart,.fallback,.facts>div{break-inside:avoid}
h2,h3,h4{break-after:avoid}
h2{break-before:page}
h2:first-of-type{break-before:auto}
details>*{display:block}
}
""".strip()


def build_html(title, lang, sections, data):
    toc = "".join(f'<li><a href="#sec-{k}">{esc(T("h_" + k))}</a></li>' for k, _ in sections)
    body = []
    for i, (k, blocks) in enumerate(sections, 1):
        body.append(f'<section aria-labelledby="sec-{k}"><h2 id="sec-{k}">{i}. {esc(T("h_" + k))}</h2>\n{render_blocks_html(blocks)}</section>')
    sub = data.asset.get("public_description")
    subtitle = f'<p class="note">{esc(localize_unknown(sub))} | {esc(T("f_asof"))}: {esc(data.asof())}</p>' if sub else \
        f'<p class="note">{esc(T("f_asof"))}: {esc(data.asof())}</p>'
    return (f'<!DOCTYPE html>\n<html lang="{"zh-CN" if lang == "zh" else "en"}">\n<head>\n<meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>{esc(title)}</title>\n'
            f"<style>\n{CSS}\n</style>\n</head>\n<body>\n<a class=\"skip\" href=\"#main\">{esc(T('skip'))}</a>\n"
            f'<div class="page">\n<header class="top"><h1>{esc(title)}</h1>{subtitle}\n'
            f'<nav class="toc" aria-label="{esc(T("toc"))}"><strong>{esc(T("toc"))}</strong><ol>{toc}</ol></nav></header>\n'
            f'<main id="main">\n' + "\n".join(body) + f'\n</main>\n<footer>{esc(T("generated_by"))}</footer>\n</div>\n</body>\n</html>\n')


# --------------------------------------------------------------------------- markdown via template
def load_template():
    p = SKILL_ROOT / "templates" / "bd-report.md"
    if p.exists():
        t = p.read_text(encoding="utf-8")
        return re.sub(r"<!--.*?-->\s*", "", t, count=1, flags=re.S) if t.lstrip().startswith("<!--") else t
    out = ["# {{title}}", "{{asof_line}}"]
    for i, k in enumerate(SECTION_KEYS, 1):
        out += [f"## {i}. {{{{h_{k}}}}}", f"{{{{sec_{k}}}}}"]
    return "\n\n".join(out) + "\n"


def build_markdown(title, sections, data):
    tpl = load_template()
    repl = {"{{title}}": title, "{{asof_line}}": f"{T('f_asof')}: {data.asof()}", "{{asof}}": data.asof()}
    for i, (k, blocks) in enumerate(sections, 1):
        repl["{{h_" + k + "}}"] = T("h_" + k)
        repl["{{n_" + k + "}}"] = str(i)
        repl["{{sec_" + k + "}}"] = render_blocks_md(blocks)
    # replace headings first, then section bodies (bodies may contain '{{' text that must stay untouched)
    for k, v in repl.items():
        if k.startswith("{{sec_"):
            continue
        tpl = tpl.replace(k, v)
    marks = {}
    for k, v in repl.items():
        if k.startswith("{{sec_"):
            token = f"\x00{len(marks)}\x00"
            marks[token] = v
            tpl = tpl.replace(k, token)
    for token, v in marks.items():
        tpl = tpl.replace(token, v)
    return tpl.rstrip() + "\n"


# --------------------------------------------------------------------------- orchestration
def build_report(run_dir, lang="zh", shortlist=15, title=None, svg_rel="bd_mapping.svg"):
    global _LANG
    _LANG = lang
    data = Data(Path(run_dir), shortlist)
    title = title or T("default_title")
    labelled = {b["company"]: i for i, b in enumerate(data.shortlist)}
    svg = build_svg(data.buyers, labelled)
    secs = {
        "exec": sec_exec(data),
        "map": sec_map(data, svg, svg_rel),
        "short": sec_short(data),
        "long": sec_long(data),
        "strat": sec_strat(data),
        "radar": sec_radar(data),
        "market": sec_market(data),
        "deals": sec_deals(data),
        "backtest": sec_backtest(data),
        "method": sec_method(data),
    }
    secs["sources"] = sec_sources(data)  # last: numbering is complete
    sections = [(k, secs[k]) for k in SECTION_KEYS]
    return {"md": build_markdown(title, sections, data), "html": build_html(title, lang, sections, data),
            "svg": svg, "data": data}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Generate the BD intelligence report (Markdown, self-contained HTML, SVG).")
    ap.add_argument("--run", required=True, help="run directory with scores.json and buyers.json (plus optional files)")
    ap.add_argument("--out-md", default=None, help="Markdown output path (default RUN/report.md)")
    ap.add_argument("--out-html", default=None, help="HTML output path (default RUN/report.html)")
    ap.add_argument("--out-svg", default=None, help="SVG chart output path (default RUN/bd_mapping.svg)")
    ap.add_argument("--lang", choices=["zh", "en"], default="zh")
    ap.add_argument("--shortlist", type=int, default=15, help="shortlist size, clamped to 10-20 (default 15)")
    ap.add_argument("--title", default=None)
    a = ap.parse_args(argv)
    run = Path(a.run)
    if not run.is_dir():
        print(f"error: run directory not found: {run}", file=sys.stderr)
        return 2
    out_md = Path(a.out_md) if a.out_md else run / "report.md"
    out_html = Path(a.out_html) if a.out_html else run / "report.html"
    out_svg = Path(a.out_svg) if a.out_svg else run / "bd_mapping.svg"
    try:
        rel = Path(__import__("os").path.relpath(out_svg, out_md.parent)).as_posix()
        res = build_report(run, a.lang, a.shortlist, a.title, rel)
    except ReportError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for p, content in ((out_md, res["md"]), (out_html, res["html"]), (out_svg, res["svg"] + "\n")):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8", newline="\n")
    d = res["data"]
    print(f"wrote {out_md}, {out_html}, {out_svg} | buyers={len(d.buyers)} ranked={len(d.ranked)} "
          f"shortlist={len(d.shortlist)} sources={len(d.sources.order)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
