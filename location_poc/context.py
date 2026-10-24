"""Conservative parent-country checks for explicit possessive place phrases."""
import re


def check_parent_context(result):
    locations = result["locations"]
    for location in locations:
        for parent in locations:
            if parent is location:
                continue
            # e.g. Duhok’s Badinan region: Duhok is an explicit parent.
            if parent["end"] > location["start"]:
                continue
            gap = result["message"]["text"][parent["end"]:location["start"]]
            if not re.fullmatch(r"[’']s\s+", gap):
                continue
            countries = {c.get("country_code") for c in parent["candidates"]}
            countries.discard(None)
            if len(countries) != 1:
                continue
            country = next(iter(countries))
            candidates = location["candidates"]
            accepted = [c for c in candidates if c.get("country_code") == country]
            location["parent_context"] = {"text": parent["text"], "country_code": country,
                                          "method": "explicit_possessive"}
            location["rejected_candidates"] = [c for c in candidates if c not in accepted]
            location["candidates"] = accepted
            location["coordinates"] = None
            if len(accepted) == 1:
                location.update(status="matched", coordinates=accepted[0]["coordinates"])
            elif accepted:
                location["status"] = "ambiguous"
            elif candidates:
                location["status"] = "context_conflict"
            break
    return result
