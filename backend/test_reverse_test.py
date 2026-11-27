import json
import unittest
from pathlib import Path

from pydantic import ValidationError

from .reverse_test import ReverseTestRequest, evaluate_offer


CASES_PATH = Path(__file__).resolve().parents[1] / "frontend" / "app" / "demo-cases.json"
CASES = json.loads(CASES_PATH.read_text(encoding="utf-8"))
NO_CHARGE = {"type": "no_recurring_charge"}


def review(case, rules=None, **overrides):
    payload = {
        "advertisement": case["advertisement"]["text"],
        "terms": case["terms"]["text"],
        "offer_context": case["context"],
        "rules": rules if rules is not None else [NO_CHARGE],
        **overrides,
    }
    return evaluate_offer(ReverseTestRequest.model_validate(payload))


class ReverseTestTests(unittest.TestCase):
    def test_real_offers_evaluate_differently(self):
        self.assertEqual(review(CASES[0]).results[0].status, "conflicts")
        self.assertEqual(review(CASES[1]).results[0].status, "meets")
        self.assertIn("7,66 €", review(CASES[0]).results[0].explanation)

    def test_changing_price_cap_recomputes_the_result(self):
        for amount, expected in [("5", "conflicts"), ("7.66", "meets"), ("8", "meets")]:
            with self.subTest(amount=amount):
                cap = {"type": "monthly_price_cap", "max_monthly_eur": amount}
                self.assertEqual(review(CASES[0], [cap]).results[0].status, expected)

    def test_changed_terms_are_used_instead_of_the_case_name(self):
        text = CASES[0]["terms"]["text"].replace("7,66", "0,00")
        self.assertEqual(review(CASES[0], terms=text).results[0].status, "meets")

    def test_every_excerpt_matches_the_input_in_browser_offsets(self):
        for case in CASES:
            advertisement = "📄 " + case["advertisement"]["text"]
            terms = "  🔎 " + case["terms"]["text"]
            result = review(case, advertisement=advertisement, terms=terms).results[0]
            texts = {"advertisement": advertisement, "terms": terms}
            self.assertTrue(result.evidence)
            for item in result.evidence:
                data = texts[item.source].encode("utf-16-le")
                self.assertEqual(data[item.start * 2:item.end * 2].decode("utf-16-le"), item.quote)

    def test_missing_or_unrelated_price_remains_unknown(self):
        for terms in [
            "",
            "След изтичане на безплатния период е възможна такса.",
            "След промоцията основният мобилен план струва 23,99 € на месец.",
            "След промоцията се начислява такса за активиране от 5 €.",
            "След промоцията основният мобилен план се деактивира автоматично.",
            "След промоцията не се начислява месечна такса от 7,66 €.",
        ]:
            with self.subTest(terms=terms):
                self.assertEqual(review(CASES[0], terms=terms).results[0].status, "insufficient_evidence")

    def test_different_variants_and_periods_remain_unknown(self):
        terms = "Unlimited MAX. След промоцията услугата струва 7,66 € на месец."
        self.assertEqual(review(CASES[0], terms=terms).results[0].status, "insufficient_evidence")
        terms = "След първите 6 месеца услугата струва 7,66 € на месец."
        self.assertEqual(review(CASES[0], terms=terms).results[0].status, "insufficient_evidence")

    def test_conditional_or_negated_termination_remains_unknown(self):
        for terms in [
            "След промоцията услугата се деактивира автоматично, ако изпратиш заявка.",
            "След промоцията услугата не се деактивира автоматично.",
            "След промоцията месечната цена е 7,66 € или 9,99 €.",
            "След промоцията месечната цена е 7–9 €.",
        ]:
            with self.subTest(terms=terms):
                self.assertEqual(review(CASES[0], terms=terms).results[0].status, "insufficient_evidence")

    def test_contradictory_prices_remain_unknown(self):
        ad = "2 месеца безплатно. След промоцията услугата струва 5,00 € на месец."
        self.assertEqual(review(CASES[0], advertisement=ad).results[0].status, "insufficient_evidence")

    def test_euro_prefix_and_terminal_punctuation(self):
        terms = "След промоцията месечната цена е €7.66."
        self.assertEqual(review(CASES[0], terms=terms).results[0].status, "conflicts")

    def test_english_terms_and_price_cap(self):
        result = review(
            CASES[0],
            [{"type": "monthly_price_cap", "max_monthly_eur": "5"}],
            advertisement="Try it free for two months with Unlimited 200.",
            terms="After the free trial, the add-on costs €7.66 per month unless you cancel.",
        )
        self.assertEqual(result.comparison.kind, "qualification")
        self.assertEqual(result.comparison.reason, "monthly_charge")
        self.assertEqual(result.results[0].status, "conflicts")
        self.assertEqual(str(result.results[0].monthly_eur), "7.66")

    def test_english_automatic_end_and_mixed_sources(self):
        result = review(
            CASES[1],
            terms="After the first 24 months, the subscription ends automatically.",
        )
        self.assertEqual(result.comparison.reason, "automatic_end")
        self.assertEqual(result.results[0].status, "meets")

    def test_same_price_and_conflicting_price_have_different_findings(self):
        ad = "Free trial. After the trial, the add-on costs EUR 7.66 per month."
        result = review(CASES[0], advertisement=ad)
        self.assertEqual(result.comparison.kind, "matches")
        result = review(CASES[0], advertisement=ad.replace("7.66", "5.00"))
        self.assertEqual(result.comparison.kind, "contradiction")
        self.assertEqual(result.results[0].status, "insufficient_evidence")
        self.assertIn("5.00", result.comparison.advertisement[-1].quote)
        self.assertIn("7,66", result.comparison.terms[-1].quote)

    def test_english_uncertainty_and_period_mismatch(self):
        ad = "7-day free trial."
        for terms in [
            "After 6 months, the add-on costs EUR 7.66 per month.",
            "After the trial, the add-on may be billed at EUR 7.66 monthly.",
            "After the trial, the add-on will not automatically end.",
            "After the trial, the add-on costs USD 7.66 per month.",
        ]:
            with self.subTest(terms=terms):
                result = review(CASES[0], advertisement=ad, terms=terms)
                self.assertEqual(result.comparison.kind, "insufficient_evidence")
                self.assertEqual(result.results[0].status, "insufficient_evidence")

    def test_review_without_personal_rules(self):
        result = review(CASES[0], [])
        self.assertEqual(result.comparison.kind, "qualification")
        self.assertEqual(result.results, [])

    def test_invalid_cap_is_rejected(self):
        cap = {"type": "monthly_price_cap", "max_monthly_eur": "5.999"}
        with self.assertRaises(ValidationError):
            review(CASES[0], [cap])


if __name__ == "__main__":
    unittest.main()
