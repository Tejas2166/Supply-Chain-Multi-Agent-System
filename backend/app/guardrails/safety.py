import json
import re
import logging
import requests
from pydantic import ValidationError
from app.config import USE_LLM, OLLAMA_URL, OLLAMA_MODEL
from app.schemas.contracts import AlertExtraction
from app.db.cache import AlertCache

DISRUPTION_KEYWORDS = ("strike", "delay", "shortage", "port", "halt", "flood", "bankrupt")
logger = logging.getLogger(__name__)

class MissingDelayError(ValueError):
    pass

def explicit_delay_days(text: str) -> int:
    words = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
             "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
             "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
             "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
             "nineteen": 19, "twenty": 20}
    number = r"(?:\d+|" + "|".join(words) + r")"
    lowered = text.lower()
    range_pattern = r"(?<![\w.])" + number + r"(?:\s*days?)?\s*(?:-|–|to|and)\s*" + number + r"\s*-?\s*days?\b"
    if re.search(range_pattern, lowered) or re.search(r"(?<![\w])-\s*\d+\s*days?\b", lowered):
        raise MissingDelayError("Disruption alert must state one unambiguous delay in days")
    matches = re.findall(r"(?<![\w.])(" + number + r")\s*-?\s*days?\b", lowered)
    values = {int(value) if value.isdigit() else words[value] for value in matches}
    if len(values) != 1:
        raise MissingDelayError("Disruption alert must state one unambiguous delay in days")
    return values.pop()

def has_disruption(text: str) -> bool:
    lowered = text.lower()
    return any(word in lowered for word in DISRUPTION_KEYWORDS)

def deterministic_extract(text: str, region: str = "") -> AlertExtraction:
    lowered = text.lower()
    category = "port" if "port" in lowered or "strike" in lowered else "supply"
    severity = 5 if "extreme" in lowered or "bankrupt" in lowered else 4 if "strike" in lowered or "halt" in lowered else 3 if "shortage" in lowered else 2
    days = explicit_delay_days(text)
    return AlertExtraction(reg=region or "unknown", cat=category, sev=severity, d_days=days)

def extract_alert(text: str, region: str = "", cache: AlertCache | None = None) -> tuple[AlertExtraction, bool, int, int, int, int]:
    days = explicit_delay_days(text)
    cache = cache or AlertCache()
    cached = cache.get(text)
    if cached:
        try:
            value = AlertExtraction.model_validate(cached)
            if (value.d_days == days and value.cat in {"port", "supply"}
                    and (not region or value.reg.casefold() == region.casefold())):
                return value, True, 0, 0, 0, 0
        except ValidationError:
            pass
    if not USE_LLM:
        value = deterministic_extract(text, region)
        cache.put(text, value.model_dump())
        return value, False, 0, 0, 0, 0

    prompt = (f'JSON keys reg (region),cat (port or supply),sev (integer 1-5),'
              f'd_days (integer). region:{region}; text:{text[:300]}')
    prompt_tokens = completion_tokens = calls = unmeasured = 0
    for attempt in range(2):
        calls += 1
        accounted = False
        try:
            response = requests.post(
                f"{OLLAMA_URL}/api/generate",
                json={"model": OLLAMA_MODEL, "prompt": prompt if attempt == 0 else prompt + " Previous JSON invalid.",
                      "format": "json", "stream": False,
                      "options": {"temperature": 0.0, "num_predict": 120}},
                timeout=20,
            )
            response.raise_for_status()
            body = response.json()
            if all(isinstance(body.get(key), int) and body[key] >= 0
                   for key in ("prompt_eval_count", "eval_count")):
                prompt_tokens += body["prompt_eval_count"]
                completion_tokens += body["eval_count"]
            else:
                unmeasured += 1
            accounted = True
            value = AlertExtraction.model_validate_json(body["response"])
            if region and value.reg.casefold() != region.casefold():
                raise ValueError("Extracted region does not match the supplier region")
            if value.d_days != days:
                raise ValueError("Extracted delay does not match the alert")
            if value.cat not in {"port", "supply"}:
                raise ValueError("Extracted category must be port or supply")
            cache.put(text, value.model_dump())
            return value, False, prompt_tokens, completion_tokens, calls, unmeasured
        except (requests.RequestException, ValidationError, KeyError, ValueError) as exc:
            if not accounted:
                unmeasured += 1
            logger.warning("Alert extraction attempt %s failed: %s", attempt + 1, exc)
            continue
    value = deterministic_extract(text, region)
    cache.put(text, value.model_dump())
    return value, False, prompt_tokens, completion_tokens, calls, unmeasured

def explanation_template(plan: dict) -> str:
    if plan["status"] == "INFEASIBLE":
        partial = sum(split["qty"] for split in plan.get("partial_splits", []))
        return f"No feasible full PO. Partial sourcing can cover {partial:.2f} units; {plan.get('unfilled_qty', 0):.2f} remain unfilled."
    bullets = [
        f"Allocate {sum(s['qty'] for s in plan['splits']):.2f} units across {len(plan['splits'])} suppliers.",
        f"Total PO cost is {plan['total_cost']:.2f}.",
        f"Risk-adjusted score is {plan['risk_score']:.3f}.",
    ]
    return "\n".join(f"- {item}" for item in bullets)

def verify_explanation(text: str, plan: dict) -> str:
    template = explanation_template(plan)
    try:
        parsed = json.loads(text)
        order = parsed["order"]
        if plan["status"] == "OPTIMAL" and isinstance(order, list) and sorted(order) == ["allocation", "cost", "risk"]:
            bullets = dict(zip(("allocation", "cost", "risk"), template.splitlines()))
            return "\n".join(bullets[key] for key in order)
    except (ValueError, TypeError, KeyError):
        logger.warning("Invalid explanation response; using deterministic template")
    return template
