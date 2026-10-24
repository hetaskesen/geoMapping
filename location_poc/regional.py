"""Sample-derived place vocabulary; entries are mentions, not verified locations."""
PLACES = [
    "Erbil", "Kirkuk", "Duhok", "Badinan", "Berwari Bala", "Gire Biye",
    "Serzer", "Kesta", "Sere Kaniye", "Hamrin mountains", "K-1 Military Camp",
    "Sinjar", "Nineveh", "Mosul", "Hasakah", "Ghuweiran", "Idlib",
    "Taftanaz Airport", "Taftanaz Military Airport", "Taftanaz", "Abu al-Duhur",
    "Rimêlan", "Rojava", "Afrin", "Kalkandere", "Rize", "Üsküdar", "İstanbul",
    "Roodmahi", "Zahedan", "Rask", "Nukabad", "Taftan", "Gabar Mountain",
]


class RegionalExtractor:
    def __init__(self, model="en_core_web_sm"):
        from .pipeline import SpacyExtractor
        self.base = SpacyExtractor(model)
        # Exact case-insensitive token phrases avoid matching Sinjar inside a word.
        from spacy.matcher import PhraseMatcher
        self.matcher = PhraseMatcher(self.base.nlp.vocab, attr="LOWER")
        self.matcher.add("regional", list(self.base.nlp.tokenizer.pipe(PLACES)))

    def __call__(self, text):
        doc = self.base.nlp(text)
        candidates = []
        for _, start, end in self.matcher(doc):
            span = doc[start:end]
            candidates.append({"text": span.text, "start": span.start_char,
                               "end": span.end_char, "label": "LOCATION",
                               "method": "regional_dictionary"})
        candidates += [{"text": ent.text, "start": ent.start_char, "end": ent.end_char,
                        "label": ent.label_, "method": "spacy"}
                       for ent in doc.ents if ent.label_ in {"GPE", "LOC", "FAC"}]
        # Prefer the longest phrase; for equal spans prefer reviewed vocabulary.
        selected = []
        for entity in sorted(candidates, key=lambda e: -(e["end"] - e["start"])):
            if not any(entity["start"] < other["end"] and other["start"] < entity["end"]
                       for other in selected):
                selected.append(entity)
        return sorted(selected, key=lambda e: e["start"])
