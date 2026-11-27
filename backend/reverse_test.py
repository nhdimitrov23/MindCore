import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field


Source = Literal["advertisement", "terms"]
Status = Literal["meets", "conflicts", "insufficient_evidence"]
RuleType = Literal["no_recurring_charge", "monthly_price_cap"]
ComparisonKind = Literal["matches", "qualification", "contradiction", "insufficient_evidence"]
Reason = Literal[
    "different_scope", "missing_claim", "unclear_billing", "different_price",
    "missing_terms", "automatic_end", "no_charge", "monthly_charge",
]

WORD_COUNTS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "fourteen": 14, "thirty": 30,
}
COUNT = r"(?:\d{1,3}|" + "|".join(WORD_COUNTS) + ")"
UNIT = r"(?:месец(?:а|и|ите)?|дни|дена|ден|седмиц[а-я]*|months?|weeks?|days?)"
DURATION = COUNT + r"(?:[-‑–](?:те|та|ия))?[-‑–\s]+(?:(?:безплатни|free)\s+)?" + UNIT
PERIOD = re.compile(
    r"\b(?P<count>" + COUNT + r")(?:[-‑–](?:те|та|ия))?[-‑–\s]+"
    r"(?:(?:безплатни|free)\s+)?(?P<unit>" + UNIT + r")\b",
    re.IGNORECASE,
)
PROMOTION = re.compile(
    r"\b(?:безплатн[а-я]+|промоционалн[а-я]+|промопериод[а-я]*|проб[еон][а-я]*"
    r"|без\s+допълнителн[а-я]+\s+(?:такса|заплащане)"
    r"|free\s+(?:trial|period|for|with|access)|(?:trial|promotional|introductory)\s+(?:period|offer|pricing)"
    r"|promotion|at no (?:extra|additional) (?:cost|charge)|no (?:extra|additional) charge"
    r"|" + DURATION + r"\s+(?:free|trial|at no (?:extra|additional) cost))\b",
    re.IGNORECASE,
)
END_OF_PROMOTION = re.compile(
    r"\b(?:"
    r"(?:след\s+(?:(?:изтичане(?:то)?|края)\s+на\s+)?|(?:при|с)\s+изтичане(?:то)?\s+на\s+)"
    r"(?:първите\s+)?(?:"
    + DURATION
    + r"|(?:безплатн[а-я]+|промоционалн[а-я]+|проб[еон][а-я]*)\s+период[а-я]*"
    r"|промопериод[а-я]*|промоция(?:та)?)"
    r"|(?:after|once|when|following|at the end of)\s+(?:(?:the|your|a)\s+)?(?:first\s+)?"
    r"(?:"
    + DURATION
    + r"(?:\s+(?:free\s+)?(?:trial|period|promotion))?"
    r"|(?:(?:free|introductory|promotional)\s+)?(?:trial(?:\s+period)?|period|promotion|offer))"
    r"(?:\s+(?:ends?|expires?))?"
    r")\b",
    re.IGNORECASE,
)
CLAUSE_END = re.compile(r"\r?\n+|[!?;](?=\s|$)|\.(?=\s+[А-ЯA-Z„]|$)")
PLAN = re.compile(
    r"\b(?:unlimited\s+(?:\d{1,3}|max|ultra|mini|start|[smlx])|"
    r"(?:smart|surf)\s+(?:ucha\.se|уча\.се)\s+unlimited)\b",
    re.IGNORECASE,
)
MONTHLY = re.compile(
    r"\b(?:месеч[а-я]+|месечно|(?:на|в)\s+месец|monthly|(?:per|a|each|every)\s+month)\b"
    r"|/\s*(?:мес\.?|mo\b|month\b)",
    re.IGNORECASE,
)
NUMBER = r"\d{1,5}(?:[,.]\d{1,2})?(?!\d|[.,]\d)"
EURO = re.compile(
    r"(?<![\d.,-])(?P<first>" + NUMBER + r")\s*(?:€|EUR\b|евро\b)"
    r"|(?:€|EUR\b)\s*(?P<second>" + NUMBER + r")",
    re.IGNORECASE,
)
CANCEL_EXCEPTION = re.compile(
    r"\b(?:unless\s+(?:you\s+)?cancel|if\s+you\s+do\s+not\s+cancel"
    r"|if\s+you\s+don['’]t\s+cancel|ако\s+не\s+(?:отмениш|отмените|деактивираш|деактивирате))\b",
    re.IGNORECASE,
)
CONDITIONAL = re.compile(
    r"\b(?:ако|освен|евентуално|между|в\s+зависимост|в\s+случай"
    r"|може\s+да\s+(?:(?:се|бъде)\s+)?(?:начисл|таксув)"
    r"|if|unless|depending on|between|(?:may|might|could)\s+(?:be\s+)?(?:charge|bill|pay))",
    re.IGNORECASE,
)
AUTO_END = re.compile(
    r"\b(?:автоматично\s+(?:се\s+)?(?:деактивира|закрива|прекратява|изтича)"
    r"|(?:деактивира|закрива|прекратява|изтича)\s+автоматично"
    r"|automatically\s+(?:(?:be|is|will be)\s+)?(?:end[s]?|stops?|expires?|deactivates?|deactivated|cancels?|cancelled|canceled)"
    r"|(?:end[s]?|stops?|expires?|deactivates?|deactivated|cancels?|cancelled|canceled)\s+automatically)\b",
    re.IGNORECASE,
)
NEGATED_END = re.compile(
    r"\b(?:не\s+(?:се\s+)?(?:деактивира|закрива|прекратява|изтича|автоматично)"
    r"|(?:not|never)\s+(?:be\s+)?(?:automatically|end|stop|expire|deactivat|cancel))",
    re.IGNORECASE,
)
NO_FEE = re.compile(
    r"\b(?:без\s+допълнителн[а-я]+\s+(?:такса|заплащане)"
    r"|(?:не\s+се\s+начислява|няма(?:\s+да\s+има)?)\s+(?:месечна\s+|допълнителна\s+)?такса"
    r"|no\s+(?:(?:recurring|monthly|additional|extra|add-on)\s+){0,3}(?:fee|fees|charge|charges|cost)"
    r"|free\s+of\s+charge)\b",
    re.IGNORECASE,
)
BILLING = re.compile(
    r"\b(?:таксува|начислява|заплаща|струва|цена|такса|абонамент"
    r"|charges?|charged|billed|costs?|price|fees?|pay(?:s|ments?)?|subscriptions?|renews?)\b",
    re.IGNORECASE,
)
UNRELATED_CHARGE = re.compile(
    r"\b(?:основн[а-я]+\s+(?:мобил[а-я]+\s+)?(?:план|услуга)|такса\s+за\s+активиране|неустойка"
    r"|(?:base|main)\s+(?:mobile\s+)?(?:plan|service)|activation fee|(?:early )?termination fee"
    r"|cancellation fee|penalt(?:y|ies)|upfront charge)\b",
    re.IGNORECASE,
)
NEGATED_PRICE = re.compile(
    r"\b(?:не\s+(?:се\s+)?(?:таксува|начислява|заплаща)|not\s+(?:be\s+)?(?:charged|billed|pay))",
    re.IGNORECASE,
)
UNCERTAIN_PRICE = re.compile(
    r"\b(?:отстъпка|приблизително|най-малко|до|around|about|up to|at least|starting at)\s+[€\d]",
    re.IGNORECASE,
)


class NoRecurringChargeRule(BaseModel):
    type: Literal["no_recurring_charge"]


class MonthlyPriceCapRule(BaseModel):
    type: Literal["monthly_price_cap"]
    max_monthly_eur: Decimal = Field(ge=0, le=10000, decimal_places=2)


Rule = Annotated[NoRecurringChargeRule | MonthlyPriceCapRule, Field(discriminator="type")]


class ReverseTestRequest(BaseModel):
    advertisement: str = Field(max_length=20000)
    terms: str = Field(max_length=20000)
    rules: list[Rule] = Field(max_length=2)
    offer_context: str = Field(default="", max_length=160)


class Evidence(BaseModel):
    source: Source
    quote: str
    start: int
    end: int


class RuleResult(BaseModel):
    type: RuleType
    status: Status
    explanation: str
    evidence: list[Evidence]
    reason: Reason
    monthly_eur: Decimal | None = None
    limit_eur: Decimal | None = None


class Comparison(BaseModel):
    kind: ComparisonKind
    reason: Reason
    advertisement: list[Evidence]
    terms: list[Evidence]
    advertised_monthly_eur: Decimal | None = None
    terms_monthly_eur: Decimal | None = None


class ReverseTestResponse(BaseModel):
    comparison: Comparison
    results: list[RuleResult]


@dataclass(frozen=True)
class BillingFact:
    monthly_eur: Decimal
    evidence: tuple[Evidence, ...]
    ends_automatically: bool = False


def excerpts(text: str, source: Source) -> list[Evidence]:
    """Return exact passages with UTF-16 offsets for browser selection."""
    boundaries = [0, *(match.end() for match in CLAUSE_END.finditer(text)), len(text)]
    utf16 = 0
    passages = []
    for start, end in zip(boundaries, boundaries[1:]):
        raw = text[start:end]
        quote = raw.strip()
        if quote:
            leading = len(raw) - len(raw.lstrip())
            quote_start = utf16 + utf16_length(raw[:leading])
            passages.append(Evidence(source=source, quote=quote, start=quote_start, end=quote_start + utf16_length(quote)))
        utf16 += utf16_length(raw)
    return passages


def utf16_length(text: str) -> int:
    return len(text.encode("utf-16-le", errors="surrogatepass")) // 2


def prices(text: str) -> set[Decimal]:
    return {
        Decimal((match["first"] or match["second"]).replace(",", "."))
        for match in EURO.finditer(text)
    }


def billing_outcome(passage: Evidence, evidence: tuple[Evidence, ...]) -> BillingFact | None:
    text = passage.quote
    if CONDITIONAL.search(CANCEL_EXCEPTION.sub("", text)) or UNRELATED_CHARGE.search(text):
        return None

    amounts = prices(text)
    if len(amounts) > 1 or re.search(r"\d\s*[-–—]\s*\d", text):
        return None
    if amounts and NEGATED_PRICE.search(text):
        return None
    automatic = bool(AUTO_END.search(text) and not NEGATED_END.search(text))
    if automatic or NO_FEE.search(text):
        if amounts - {Decimal(0)}:
            return None
        return BillingFact(Decimal(0), evidence, ends_automatically=automatic)
    if (
        amounts
        and MONTHLY.search(text)
        and BILLING.search(text)
        and not UNCERTAIN_PRICE.search(text)
    ):
        return BillingFact(amounts.pop(), evidence)
    return None


def billing_fact(passages: list[Evidence]) -> tuple[BillingFact | None, bool]:
    facts = []
    uncertain_outcome = False
    for index, passage in enumerate(passages):
        trigger = END_OF_PROMOTION.search(passage.quote)
        if trigger is None:
            continue
        fact = billing_outcome(passage, (passage,))
        tail = passage.quote[trigger.end():].strip(" .?!:;,\t")
        follow_up = passage.quote.endswith(("?", ":")) or not tail
        if fact is None and follow_up and index + 1 < len(passages):
            next_passage = passages[index + 1]
            if END_OF_PROMOTION.search(next_passage.quote) is None:
                fact = billing_outcome(next_passage, (passage, next_passage))
                uncertain_outcome |= fact is None and has_billing_signal(next_passage.quote)
        if fact is not None:
            facts.append(fact)
        elif not follow_up and has_billing_signal(passage.quote):
            uncertain_outcome = True

    distinct_prices = {fact.monthly_eur for fact in facts}
    if uncertain_outcome or len(distinct_prices) > 1:
        return None, True
    return (facts[0] if facts else None), False


def has_billing_signal(text: str) -> bool:
    return bool(EURO.search(text) or AUTO_END.search(text) or NO_FEE.search(text) or BILLING.search(text))


def named_plans(text: str) -> set[str]:
    return {" ".join(match.group().casefold().replace("уча.се", "ucha.se").split()) for match in PLAN.finditer(text)}


def periods(text: str) -> set[tuple[str, int]]:
    found = set()
    for match in PERIOD.finditer(text):
        count = match["count"].casefold()
        unit = match["unit"].casefold()
        amount = int(count) if count.isdecimal() else WORD_COUNTS[count]
        if unit.startswith(("месец", "month")):
            found.add(("month", amount))
        elif unit.startswith(("седмиц", "week")):
            found.add(("day", amount * 7))
        else:
            found.add(("day", amount))
    return found


def scope_is_ambiguous(
    request: ReverseTestRequest, ad_passages: list[Evidence], terms_passages: list[Evidence]
) -> bool:
    plans = set().union(*(named_plans(text) for text in (request.advertisement, request.terms, request.offer_context)))
    if len(plans) > 1:
        return True

    ad_periods = set().union(*(periods(passage.quote) for passage in ad_passages))
    term_periods = set()
    for passage in terms_passages:
        match = END_OF_PROMOTION.search(passage.quote)
        if match is not None:
            term_periods.update(periods(match.group()))
    return len(ad_periods) > 1 or len(term_periods) > 1 or bool(ad_periods and term_periods and ad_periods != term_periods)


def euro_text(value: Decimal) -> str:
    return f"{value:.2f}".replace(".", ",") + " €"


BULGARIAN_PROBLEMS = {
    "different_scope": "Виждам различни планове или промоционални срокове. Избери откъси за една оферта.",
    "missing_claim": "В рекламата липсва ясен откъс за промоционалния период на добавката.",
    "unclear_billing": "Откъсите допускат различни начисления след промоцията. Нужни са точните условия за избрания пакет.",
    "different_price": "Рекламата и условията дават различни месечни цени след промоцията.",
    "missing_terms": "В условията липсва ясна месечна цена или потвърждение, че добавката спира след промоцията.",
}


def evaluate_offer(request: ReverseTestRequest) -> ReverseTestResponse:
    ad_passages = excerpts(request.advertisement, "advertisement")
    terms_passages = excerpts(request.terms, "terms")
    promo = [passage for passage in ad_passages if PROMOTION.search(passage.quote)]
    fact, ambiguous_terms = billing_fact(terms_passages)
    ad_fact, ambiguous_ad = billing_fact(ad_passages)
    problem: Reason | None = None

    if scope_is_ambiguous(request, promo, terms_passages):
        problem = "different_scope"
    elif not promo:
        problem = "missing_claim"
    elif ambiguous_terms or ambiguous_ad:
        problem = "unclear_billing"
    elif ad_fact is not None and fact is not None and ad_fact.monthly_eur != fact.monthly_eur:
        problem = "different_price"
    elif fact is None:
        problem = "missing_terms"

    shown_ad = {passage.start for passage in (*promo[:1], *(ad_fact.evidence if ad_fact else ()))}
    ad_evidence = [passage for passage in ad_passages if passage.start in shown_ad]
    terms_evidence = list(fact.evidence) if fact else [
        passage for passage in terms_passages if END_OF_PROMOTION.search(passage.quote)
    ][:2]

    kind: ComparisonKind = "qualification"
    reason: Reason
    if problem is not None:
        kind = "contradiction" if problem == "different_price" else "insufficient_evidence"
        reason = problem
    else:
        if ad_fact is not None:
            kind = "matches"
        reason = "monthly_charge"
        if fact is not None and fact.ends_automatically:
            reason = "automatic_end"
        elif fact is not None and fact.monthly_eur == 0:
            reason = "no_charge"

    comparison = Comparison(
        kind=kind,
        reason=reason,
        advertisement=ad_evidence,
        terms=terms_evidence,
        advertised_monthly_eur=ad_fact.monthly_eur if ad_fact else None,
        terms_monthly_eur=fact.monthly_eur if fact else None,
    )
    evidence = ad_evidence + terms_evidence

    results = []
    for rule in request.rules:
        limit = Decimal(0) if isinstance(rule, NoRecurringChargeRule) else rule.max_monthly_eur
        if problem or fact is None:
            results.append(RuleResult(
                type=rule.type,
                status="insufficient_evidence",
                explanation=BULGARIAN_PROBLEMS[problem or "missing_terms"],
                evidence=evidence,
                reason=reason,
                limit_eur=limit,
            ))
            continue

        status: Status = "meets" if fact.monthly_eur <= limit else "conflicts"
        if fact.ends_automatically:
            explanation = "Условията посочват, че добавката се деактивира автоматично след промоцията."
        elif fact.monthly_eur == 0:
            explanation = "Условията посочват, че след промоцията няма месечна такса за добавката."
        else:
            explanation = f"След промоцията добавката струва {euro_text(fact.monthly_eur)} на месец."
            if isinstance(rule, MonthlyPriceCapRule):
                explanation += f" Твоят лимит е {euro_text(limit)}."

        results.append(RuleResult(
            type=rule.type,
            status=status,
            explanation=explanation,
            evidence=evidence,
            reason=reason,
            monthly_eur=fact.monthly_eur,
            limit_eur=limit,
        ))

    return ReverseTestResponse(comparison=comparison, results=results)
