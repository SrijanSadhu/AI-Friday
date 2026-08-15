"""
ai_report.py
------------
Builds the prompt from structured supplier KPIs + qualitative stakeholder
feedback and calls Claude to generate a procurement-ready evaluation
report. Falls back to a deterministic templated report if no
ANTHROPIC_API_KEY is configured, so the app is fully runnable/demoable
without a key.
"""
import os

MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-6")

SYSTEM_PROMPT = """You are a senior procurement analyst writing supplier evaluation
reports for a manufacturing company. You are given structured KPI data
(delivery performance, defect rates, pricing trends, compliance) and
qualitative feedback from internal stakeholders (quality, plant ops,
procurement). Write a clear, decision-ready report in Markdown with these
sections:

## Executive Summary
2-3 sentences with the overall verdict and risk band.

## Performance Scorecard
A short bullet list restating the key metrics given to you (do not invent
numbers not provided).

## Strengths

## Risks & Concerns

## Stakeholder Feedback Themes
Summarize the qualitative comments into 2-4 themes.

## Recommendation
One of: Continue / Continue with monitoring / Renegotiate terms /
Reduce reliance / Discontinue — with 1-2 sentences of justification and,
where useful, a suggested next action (e.g. QBR, audit, dual-sourcing).

Be specific, concise, and grounded only in the data provided. Do not
fabricate figures."""


def _format_metrics_for_prompt(metrics: dict) -> str:
    s = metrics["summary"]
    lines = [
        f"Supplier: {metrics.get('supplier_name', '')}",
        f"Total orders analyzed: {s['total_orders']}",
        f"On-time delivery: {s['on_time_delivery_pct']}%",
        f"Average delivery time: {s['avg_delivery_days']} days",
        f"Defect rate: {s['defect_rate_pct']}%",
        f"Compliance rate: {s['compliance_pct']}%",
        f"Average negotiated unit price: ${s['avg_negotiated_price']}",
        f"Price trend (early vs. recent orders): {s['price_trend_pct']}%",
        f"Total spend analyzed: ${s['total_spend']:,.2f}",
        f"Composite risk score: {s['risk_score']} / 100 ({s['risk_band']} risk)",
    ]
    return "\n".join(lines)


def _format_feedback(feedback: list) -> str:
    if not feedback:
        return "No stakeholder feedback on file."
    return "\n".join(f"- {c}" for c in feedback)


def _fallback_report(supplier: str, metrics: dict) -> str:
    """Deterministic, template-based report used when no API key is set."""
    s = metrics["summary"]
    verdict = {
        "Low": "performing reliably and represents low procurement risk",
        "Medium": "performing adequately but shows measurable risk signals worth monitoring",
        "High": "showing significant performance and risk issues that need action",
    }[s["risk_band"]]

    recommendation = {
        "Low": "**Continue** — maintain current terms and revisit at the next scheduled QBR.",
        "Medium": "**Continue with monitoring** — flag for closer tracking and a mid-cycle check-in.",
        "High": "**Renegotiate terms / reduce reliance** — consider a corrective action plan or dual-sourcing.",
    }[s["risk_band"]]

    feedback_txt = _format_feedback(metrics["feedback"])

    return f"""## Executive Summary
{supplier} is {verdict}, with a composite risk score of {s['risk_score']}/100 ({s['risk_band']} risk) across {s['total_orders']} purchase orders analyzed.

## Performance Scorecard
- On-time delivery: {s['on_time_delivery_pct']}%
- Average delivery time: {s['avg_delivery_days']} days
- Defect rate: {s['defect_rate_pct']}%
- Compliance rate: {s['compliance_pct']}%
- Average negotiated unit price: ${s['avg_negotiated_price']}
- Price trend: {s['price_trend_pct']}%
- Total spend analyzed: ${s['total_spend']:,.2f}

## Strengths
- {'Strong on-time delivery performance.' if s['on_time_delivery_pct'] >= 85 else 'No standout strengths identified from current KPI thresholds.'}
- {'Low defect rate relative to typical manufacturing tolerances.' if s['defect_rate_pct'] <= 3 else ''}
- {'High compliance documentation rate.' if s['compliance_pct'] >= 90 else ''}

## Risks & Concerns
- {'Delivery reliability is below target; late shipments are frequent.' if s['on_time_delivery_pct'] < 85 else 'Delivery reliability is within acceptable range.'}
- {'Defect rate exceeds a healthy threshold and should be investigated with QA.' if s['defect_rate_pct'] > 3 else 'Defect rate is within an acceptable range.'}
- {'Pricing has trended upward meaningfully across the analyzed period.' if s['price_trend_pct'] > 5 else 'Pricing has been broadly stable.'}
- {'Compliance documentation gaps were observed.' if s['compliance_pct'] < 90 else 'No notable compliance gaps.'}

## Stakeholder Feedback Themes
{feedback_txt}

## Recommendation
{recommendation}

*(This report was generated using the offline template engine because no ANTHROPIC_API_KEY was configured. Set ANTHROPIC_API_KEY in your .env file for AI-generated narrative reports.)*
"""


def generate_report(supplier: str, metrics: dict, extra_context: str = None, tone: str = "professional") -> tuple[str, str]:
    """
    Returns (report_markdown, generated_with) where generated_with is
    "claude" or "offline-template".
    """
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    metrics = {**metrics, "supplier_name": supplier}

    if not api_key:
        return _fallback_report(supplier, metrics), "offline-template"

    try:
        import anthropic

        client = anthropic.Anthropic(api_key=api_key)

        user_prompt = f"""Supplier evaluation data:

{_format_metrics_for_prompt(metrics)}

Stakeholder feedback:
{_format_feedback(metrics['feedback'])}

Desired tone: {tone}
"""
        if extra_context:
            user_prompt += f"\nAdditional context from the procurement user:\n{extra_context}\n"

        response = client.messages.create(
            model=MODEL,
            max_tokens=1500,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_prompt}],
        )
        text = "".join(block.text for block in response.content if block.type == "text")
        return text, "claude"
    except Exception as e:  # noqa: BLE001
        fallback = _fallback_report(supplier, metrics)
        fallback += f"\n\n*(Note: AI generation failed with error: {e}. Showing offline template instead.)*"
        return fallback, "offline-template (error fallback)"
