"""
Independent thesis generator.

Architecture note: generate_thesis() receives metadata with NO price field.
This is enforced by api.get_market_metadata_only(). The thesis is documented
before price is ever compared, eliminating anchoring bias.
"""

import json
import logging
import os
from typing import Optional

log = logging.getLogger(__name__)

_client = None
_MODEL = os.environ.get("THESIS_MODEL", "claude-sonnet-4-6")

THESIS_PROMPT = """\
You are an expert superforecaster. Analyze the following prediction market \
and estimate the probability that it resolves YES.

IMPORTANT: You are documenting your independent thesis BEFORE any market \
price is revealed. Base your estimate purely on your knowledge and reasoning.

Market Question: {question}
Description: {description}
Resolution Source: {resolution_source}
Resolution Date: {end_date}
Category: {category}

Instructions:
1. Consider base rates, reference classes, and analogous historical events
2. Identify key factors pushing probability toward YES and toward NO
3. Estimate your probability for YES resolution (clamp between 0.02 and 0.98)
4. Assess confidence:
   - "high"  : clear situation, strong evidence, good base rate analogs
   - "medium": some uncertainty, mixed signals, limited data
   - "low"   : high novelty, ambiguous resolution criteria, poor information

Respond with ONLY valid JSON (no markdown, no explanation outside JSON):
{{
  "probability": <float 0.0–1.0>,
  "confidence": "high"|"medium"|"low",
  "reasoning": "<2–4 sentences summarising your estimate>",
  "key_factors_yes": ["<factor>", ...],
  "key_factors_no":  ["<factor>", ...],
  "risks_to_thesis": ["<thing that could make you wrong>", ...]
}}"""


def _get_client():
    global _client
    if _client is None:
        try:
            import anthropic
            api_key = os.environ.get("ANTHROPIC_API_KEY")
            if not api_key:
                log.warning("ANTHROPIC_API_KEY not set — using stub thesis (p=0.5, confidence=low)")
                return None
            _client = anthropic.Anthropic(api_key=api_key)
        except ImportError:
            log.warning("anthropic package not installed — using stub thesis")
            return None
    return _client


def generate_thesis(metadata: dict) -> dict:
    """
    Generate an independent probability estimate for a market.

    Args:
        metadata: Output of api.get_market_metadata_only() — no price field.

    Returns:
        dict with keys: probability, confidence, reasoning,
        key_factors_yes, key_factors_no, risks_to_thesis
    """
    client = _get_client()
    if client is None:
        return _stub_thesis("API client unavailable")

    prompt = THESIS_PROMPT.format(
        question=metadata.get("question", ""),
        description=metadata.get("description", "N/A"),
        resolution_source=metadata.get("resolution_source", "N/A"),
        end_date=metadata.get("end_date", "Unknown"),
        category=metadata.get("category", "General"),
    )

    try:
        response = client.messages.create(
            model=_MODEL,
            max_tokens=1024,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text.strip()

        # Strip markdown code fences if present
        if "```" in raw:
            start = raw.find("{")
            end = raw.rfind("}") + 1
            raw = raw[start:end]

        thesis = json.loads(raw)
        thesis["probability"] = max(0.02, min(0.98, float(thesis["probability"])))
        thesis.setdefault("key_factors_yes", [])
        thesis.setdefault("key_factors_no", [])
        thesis.setdefault("risks_to_thesis", [])
        return thesis

    except json.JSONDecodeError as e:
        log.warning(f"Thesis JSON parse error: {e}")
        return _stub_thesis(f"JSON parse error: {e}")
    except Exception as e:
        log.warning(f"Thesis generation error: {e}")
        return _stub_thesis(str(e))


def _stub_thesis(reason: str) -> dict:
    return {
        "probability": 0.5,
        "confidence": "low",
        "reasoning": f"Stub thesis (no API): {reason[:120]}. Using 0.5 as uninformative prior.",
        "key_factors_yes": [],
        "key_factors_no": [],
        "risks_to_thesis": ["Thesis could not be generated — treat as unverified"],
    }
