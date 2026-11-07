"""Explainable POC evidence scores, not calibrated probabilities."""
import re

VERSION = "location-evidence-v1"
EVENT = re.compile(r"\b(explosion|strike|strikes|struck|attack|attacked|clash|clashed|"
                   r"arrest|arrested|logging|deforestation|looting|burned|burning|"
                   r"protest|protests|boycotting|smoke|killed)\b", re.I)
BACKGROUND = re.compile(r"\b(born|birthplace|headquartered|headquarters|registered office)\b", re.I)
HISTORICAL = re.compile(r"\b(archives|historical|previously|earlier strike)\b", re.I)
NEGATED = re.compile(r"\b(denied|false|unconfirmed|alleged|rumou?r|claims?)\b", re.I)


def sentence_for(text, start, end):
    separators = ".!?\n"
    left = max(text.rfind(char, 0, start) for char in separators)
    rights = [text.find(char, end) for char in separators]
    right = min((p for p in rights if p >= 0), default=len(text))
    return text[left + 1:right + 1].strip()


def score_result(result):
    text = result["message"].get("text") or ""
    historical = text.lstrip().casefold().startswith("archives:")
    event_scores = []
    for location in result["locations"]:
        reasons = []
        candidates = location.get("candidates", [])
        status = location["status"]
        # No resolved coordinate is available to judge: null rather than a fake
        # probability that the message itself contains no valid place.
        coordinate = None
        if status == "matched" and location.get("coordinates") is not None:
            coordinate = 60
            reasons.append("One lookup candidate; not independently verified (+60)")
            candidate = candidates[0]
            if candidate.get("geonames_id"):
                coordinate += 10
                reasons.append("Exact canonical/alternate GeoNames name (+10)")
            if location.get("parent_context"):
                coordinate += 10
                reasons.append("Explicit parent-country agreement (+10)")
            # Feature compatibility is useful even when no street parser runs.
            suffix = text[location["end"]:location["end"] + 24]
            mention = location["text"] + suffix
            code = candidate.get("feature_code", "")
            mismatch = ((re.search(r"\b(city|village|town)\b", suffix, re.I) and code and not code.startswith("PPL"))
                        or (re.search(r"\b(airport|airbase)\b", mention, re.I) and code and not code.startswith("AIR"))
                        or (re.search(r"\b(province|governorate)\b", mention, re.I) and code and not code.startswith("ADM")))
            if mismatch:
                coordinate -= 30
                reasons.append("Place description conflicts with GeoNames feature type (-30)")
        elif status == "ambiguous":
            reasons.append(f"{len(candidates)} candidates; no coordinate selected")
        else:
            reasons.append(f"No usable selected coordinate: {status}")
        sentence = sentence_for(text, location["start"], location["end"])
        role = "unknown"
        event = None
        if BACKGROUND.search(sentence):
            role = "background"
        elif location.get("context_text", "").lstrip().casefold().startswith("note:") and re.search(r"\bas well\b", sentence, re.I):
            role = "comparison"
        elif location.get("relation_hint") == "affiliation":
            role = "affiliation"
        elif location.get("relation_hint") in {"from", "toward", "towards"}:
            role = "origin_or_destination"
        elif EVENT.search(sentence):
            role = "possible_event_location"
        if coordinate is not None:
            event = min(coordinate, 35)
            if role == "possible_event_location":
                event = min(coordinate, 55)
                reasons.append("Event word in the same sentence")
                if location.get("relation_hint") in {"in", "at", "near"}:
                    event = coordinate
                    reasons.append("Explicit in/at/near location relation")
            elif role in {"background", "affiliation"}:
                event = min(event, 10)
                reasons.append("Background/affiliation mention, not event-site evidence")
            elif role == "origin_or_destination":
                event = min(event, 25)
                reasons.append("Origin/destination mention may differ from event site")
            elif role == "comparison":
                event = min(event, 20)
                reasons.append("Place occurs in a comparative note")
            if historical or HISTORICAL.search(sentence):
                event = min(event, 15)
                reasons.append("Historical reference; score concerns current-event location")
            if NEGATED.search(sentence):
                event = min(event, 25)
                reasons.append("Denial/uncertainty language requires review")
            event_scores.append(event)
        location["role_hint"] = role
        location["evidence_sentence"] = sentence
        location["confidence"] = {"coordinate_match_percent": coordinate,
                                  "current_event_location_percent": event,
                                  "kind": "heuristic_evidence_score",
                                  "calibrated": False, "version": VERSION,
                                  "reasons": reasons}
        code = candidates[0].get("feature_code", "") if len(candidates) == 1 else ""
        precision = "city" if code.startswith("PPL") else "administrative_area" if code.startswith("ADM") else "unknown"
        # Optional event-storage metadata consumed by the map. No boundary or
        # radius can be deduced from these evidence scores. Exporters must keep
        # latitude/longitude order conversion separate from this metadata.
        location["location_assessment"] = {
            "percent": event, "calibrated": False,
            "kind": "heuristic_evidence_score", "version": VERSION,
            "precision": precision,
            "note": "; ".join(reasons),
        }
    result["confidence"] = {
        "percent": max(event_scores) if event_scores else None,
        "scope": "strongest selected current-event location in this message",
        "kind": "heuristic_evidence_score", "calibrated": False,
        "version": VERSION,
        "reason": "Maximum of available per-location event scores; does not assess every mention"
                  if event_scores else "No selected coordinates to assess"}
    result["review_required"] = True
    return result
