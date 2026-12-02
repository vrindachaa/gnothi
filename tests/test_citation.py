"""Tests for verify_citation — the provenance check.

verify_claim asks "is the number right?"; verify_citation asks the separate
question "does the cited source exist and actually contain it?". The key
distinction, mirroring unverifiable != false, is that a fabricated or
misattributed citation is a PROVENANCE failure and is not the same as the claim
being false — a correct value can still point at a source that is not there.
"""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _bootstrap import tools, core  # noqa: E402


CORPUS = [
    {"id": "cell 42", "text": "The accuracy rate for the training data is 0.998 and the test is 0.995."},
    {"id": "cell 55", "text": "Momentum reached 1.0 training accuracy on the pair."},
    {"id": "cell 80", "text": "Conjugate gradient took 185.34 seconds on the harder pair."},
]


class FabricatedCitationIsNotFalse(unittest.TestCase):
    """The MNIST case: a correct value cited to a source that does not exist."""

    def test_fabricated_citation_when_cited_cell_absent(self):
        out = json.loads(tools.verify_citation({
            "claim": "training accuracy 0.998", "cited_location": "cell 1069", "corpus": CORPUS,
        }))
        self.assertEqual(out["verdict"], "fabricated_citation")
        self.assertFalse(out["location_exists"])

    def test_fabricated_citation_reports_where_the_value_really_is(self):
        out = json.loads(tools.verify_citation({
            "claim": "training accuracy 0.998", "cited_location": "cell 1069", "corpus": CORPUS,
        }))
        # right number, wrong source: the value is locatable elsewhere
        self.assertIn("0.998", out["values_located_elsewhere"])
        self.assertIn("cell 42", out["values_located_elsewhere"]["0.998"])

    def test_fabricated_is_distinct_from_false(self):
        out = json.loads(tools.verify_citation({
            "claim": "training accuracy 0.998", "cited_location": "cell 1069", "corpus": CORPUS,
        }))
        self.assertNotEqual(out["verdict"], "false")


class SupportedCitation(unittest.TestCase):
    def test_supported_when_source_exists_and_contains_value(self):
        out = json.loads(tools.verify_citation({
            "claim": "training accuracy 0.998", "cited_location": "cell 42", "corpus": CORPUS,
        }))
        self.assertEqual(out["verdict"], "supported")
        self.assertEqual(out["values_found_in_citation"], [0.998])

    def test_citation_id_match_is_case_and_space_insensitive(self):
        out = json.loads(tools.verify_citation({
            "claim": "test accuracy 0.995", "cited_location": "  CELL   42 ", "corpus": CORPUS,
        }))
        self.assertEqual(out["verdict"], "supported")

    def test_dict_corpus_form_is_accepted(self):
        out = json.loads(tools.verify_citation({
            "claim": "runtime 185.34 seconds", "cited_location": "cell 80",
            "corpus": {"cell 80": "Conjugate gradient took 185.34 seconds."},
        }))
        self.assertEqual(out["verdict"], "supported")


class MisattributedCitation(unittest.TestCase):
    def test_misattributed_when_source_exists_but_lacks_value(self):
        out = json.loads(tools.verify_citation({
            "claim": "training accuracy 0.998", "cited_location": "cell 55", "corpus": CORPUS,
        }))
        self.assertEqual(out["verdict"], "misattributed")
        self.assertTrue(out["location_exists"])
        self.assertIn("cell 42", out["values_located_elsewhere"]["0.998"])

    def test_value_nowhere_is_still_misattributed_not_false(self):
        out = json.loads(tools.verify_citation({
            "claim": "accuracy 0.777", "cited_location": "cell 55", "corpus": CORPUS,
        }))
        self.assertEqual(out["verdict"], "misattributed")
        self.assertEqual(out["values_located_elsewhere"], {})


class Unverifiable(unittest.TestCase):
    def test_no_corpus_is_unverifiable_not_fabricated(self):
        out = json.loads(tools.verify_citation({
            "claim": "accuracy 0.998", "cited_location": "cell 42", "corpus": {},
        }))
        self.assertEqual(out["verdict"], "unverifiable")

    def test_no_checkable_value_is_unverifiable(self):
        out = json.loads(tools.verify_citation({
            "claim": "the method converges nicely", "cited_location": "cell 42", "corpus": CORPUS,
        }))
        self.assertEqual(out["verdict"], "unverifiable")


class ExplicitValuesAndTolerance(unittest.TestCase):
    def test_explicit_string_token_must_be_present(self):
        out = json.loads(tools.verify_citation({
            "claim": "uses the Adam optimizer", "cited_location": "cell 55",
            "claimed_values": ["momentum"], "corpus": CORPUS,
        }))
        self.assertEqual(out["verdict"], "supported")

    def test_numeric_tolerance_allows_near_match(self):
        out = json.loads(tools.verify_citation({
            "claim": "runtime 185.3 seconds", "cited_location": "cell 80",
            "claimed_values": [185.34], "corpus": CORPUS, "tolerance": 0.1,
        }))
        self.assertEqual(out["verdict"], "supported")

    def test_tight_tolerance_rejects_near_match(self):
        out = json.loads(tools.verify_citation({
            "claim": "runtime 185.30 seconds", "cited_location": "cell 80",
            "claimed_values": [185.30], "corpus": CORPUS, "tolerance": 0.0,
        }))
        self.assertEqual(out["verdict"], "misattributed")


class HandlerNeverRaises(unittest.TestCase):
    """DEV-04: wrappers always return JSON, never raise."""

    def test_bad_corpus_type_returns_structured_error(self):
        out = json.loads(tools.verify_citation({
            "claim": "x 1", "cited_location": "a", "corpus": 123,
        }))
        self.assertIn("error", out)
        self.assertEqual(out["verdict"], "unverifiable")

    def test_duplicate_corpus_id_is_rejected(self):
        out = json.loads(tools.verify_citation({
            "claim": "x 1", "cited_location": "a",
            "corpus": [{"id": "a", "text": "one"}, {"id": "A", "text": "two"}],
        }))
        self.assertIn("error", out)

    def test_empty_claim_is_structured_error(self):
        out = json.loads(tools.verify_citation({
            "claim": "", "cited_location": "cell 42", "corpus": CORPUS,
        }))
        self.assertIn("error", out)

    def test_boolean_claimed_value_rejected(self):
        out = json.loads(tools.verify_citation({
            "claim": "flag", "cited_location": "cell 42", "claimed_values": [True], "corpus": CORPUS,
        }))
        self.assertIn("error", out)


class Determinism(unittest.TestCase):
    def test_same_inputs_same_output(self):
        args = {"claim": "accuracy 0.998", "cited_location": "cell 1069", "corpus": CORPUS}
        self.assertEqual(tools.verify_citation(dict(args)), tools.verify_citation(dict(args)))


if __name__ == "__main__":
    unittest.main()
