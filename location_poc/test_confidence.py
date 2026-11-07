import unittest
from location_poc.confidence import score_result


def result(text, name, status="matched", candidates=None):
    start = text.index(name)
    return {"message": {"text": text}, "locations": [{"text": name, "start": start,
        "end": start + len(name), "status": status,
        "coordinates": [1, 2] if status == "matched" else None,
        "relation_hint": "in", "candidates": candidates if candidates is not None else
        [{"coordinates": [1, 2], "geonames_id": 1, "feature_code": "PPLA"}]}]}


class ConfidenceTests(unittest.TestCase):
    def test_event_and_background_are_distinct(self):
        event = score_result(result("An explosion occurred in Example.", "Example"))
        background = score_result(result("He was born in Example.", "Example"))
        a, b = event["locations"][0]["confidence"], background["locations"][0]["confidence"]
        self.assertEqual(a["coordinate_match_percent"], b["coordinate_match_percent"])
        self.assertGreater(a["current_event_location_percent"], b["current_event_location_percent"])
        self.assertFalse(a["calibrated"])
        assessment = event["locations"][0]["location_assessment"]
        self.assertEqual(assessment["percent"], a["current_event_location_percent"])
        self.assertEqual(assessment["precision"], "city")
        self.assertFalse(assessment["calibrated"])
        self.assertNotIn("geometry", assessment)

    def test_ambiguous_and_missing_are_unassessed(self):
        for status in ["ambiguous", "not_found", "context_conflict", "geocode_error"]:
            scored = score_result(result("Attack in Example", "Example", status))
            self.assertIsNone(scored["confidence"]["percent"])
            self.assertIsNone(scored["locations"][0]["confidence"]["coordinate_match_percent"])

    def test_archive_and_denial_lower_current_event_score(self):
        for text in ["Archives: Explosion in Example.", "Reports of an explosion in Example were denied as false."]:
            scored = score_result(result(text, "Example"))
            self.assertLessEqual(scored["confidence"]["percent"], 25)

    def test_event_in_another_sentence_does_not_boost_location(self):
        scored = score_result(result("Attack occurred yesterday. Example is a city.", "Example"))
        self.assertEqual(scored["locations"][0]["role_hint"], "unknown")
        self.assertLessEqual(scored["confidence"]["percent"], 35)

    def test_facility_type_conflict_and_empty_messages(self):
        scored = score_result(result("Attack at Example Airport.", "Example Airport"))
        self.assertEqual(scored["locations"][0]["confidence"]["coordinate_match_percent"], 40)
        empty = score_result({"message": {"text": ""}, "locations": []})
        self.assertIsNone(empty["confidence"]["percent"])

    def test_comparative_note_is_not_promoted_to_event_site(self):
        item = result("Note: Forces carried out deforestation in Example as well.", "Example")
        item["locations"][0]["context_text"] = item["message"]["text"]
        scored = score_result(item)
        self.assertEqual(scored["locations"][0]["role_hint"], "comparison")
        self.assertLessEqual(scored["confidence"]["percent"], 20)
