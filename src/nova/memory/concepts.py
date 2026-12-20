"""Offline English concepts. Expansion is only for retrieval, never for evidence."""
from __future__ import annotations

import re
from dataclasses import dataclass

# Each row is one feature. A multiword name must not cast several votes.
_GROUPS = (
    "automobile automobiles car cars", "gasoline petrol", "consume consumes use uses",
    "generate generates produce produces", "electricity electric_power power",
    "fuel fuels", "photovoltaic_panel photovoltaic_panels solar_panel solar_panels",
    "moon moons natural_satellite natural_satellites", "ocean marine oceanic",
    "physician physicians doctor doctors", "heart_attack heart_attacks myocardial_infarction",
    "study studies studying researching", "ai artificial_intelligence",
    "cpu central_processing_unit central_processing_units", "gpu graphics_processing_unit graphics_processing_units",
    "ml machine_learning", "nlp natural_language_processing", "llm large_language_model large_language_models llms",
    "ram random_access_memory", "ssd solid_state_drive solid_state_drives",
    "database databases data_base", "software_bug software_bugs software_defect software_defects",
    "latency response_time", "speed velocity", "storage disk_space", "memory_usage ram_usage",
    "reduce reduces reduction lower lowers decrease decreases", "increase increases raise raises",
    "purchase purchases buy buys", "price prices cost costs", "revenue sales_revenue",
    "aircraft airplane airplanes aeroplane aeroplanes", "bicycle bicycles bike bikes",
    "railway railroad railways railroads", "electric_vehicle electric_vehicles ev evs",
    "water h2o", "carbon_dioxide co2", "oxygen o2", "sodium_chloride table_salt",
    "earthquake earthquakes seismic_event seismic_events", "rainfall precipitation",
    "temperature temperatures", "sunlight sunshine", "wind_energy wind_power",
    "solar_energy solar_power", "renewable_energy renewables", "climate_change global_climate_change",
    "star stars stellar",
    "spacecraft spaceship spaceships", "planet planets planetary", "orbit orbits orbiting",
    "hypertension high_blood_pressure", "diabetes diabetes_mellitus",
    "medicine medication medications medicines", "disease diseases illness illnesses",
    "influenza flu", "cancer malignant_tumor", "brain cerebral", "infant infants baby babies",
    "kidney kidneys renal", "heart cardiac",
    "feline cat cats", "canine dog dogs", "forest forests woodland woodlands",
    "protect protects safeguard safeguards", "prevent prevents prevention",
    "cause causes causing", "benefit benefits advantage advantages",
    "danger dangers hazard hazards", "effect effects impact impacts",
    "city cities urban", "country countries nation nations", "population inhabitants",
    "begin begins start starts", "founded established",
    "build builds construct constructs", "largest biggest", "smallest tiniest",
    "fast rapid quick", "explore explores investigate investigates",
)
_ALIASES = {word: group.split()[0].replace("_", "") for group in _GROUPS for word in group.split()}
_PHRASES = re.compile(r"\b(?:" + "|".join(
    key.replace("_", r"[\s-]+") for key in sorted(_ALIASES, key=len, reverse=True)
) + r")\b")
_SEPARATORS = re.compile(r"[\s-]+")


# Directional expansion. A specific record can answer a broader question.
_CATEGORIES = {
    "fuel": {"gasoline", "diesel", "kerosene", "ethanol"},
    "vehicle": {"automobile", "electricvehicle", "bicycle", "aircraft"},
    "planet": {"mercury", "venus", "earth", "mars", "jupiter", "saturn", "uranus", "neptune"},
    "renewableenergy": {"solarenergy", "windenergy", "hydropower", "geothermal"},
    "animal": {"feline", "canine", "mammal", "bird", "reptile"},
    "disease": {"influenza", "diabetes", "cancer", "hypertension"},
    "processor": {"cpu", "gpu"},
}


def shared_phrases(text: str, other: str) -> set[str]:
    """A shared word inside two different phrases is not a literal phrase match."""
    def forms(value: str) -> set[str]:
        return {_SEPARATORS.sub("_", match[0]) for match in _PHRASES.finditer(value.casefold())}

    return {_ALIASES[form] for form in forms(text) & forms(other)}


def normalize(text: str) -> str:
    """Keep word order, negation and quantities intact for contradiction checks."""
    return _PHRASES.sub(lambda m: _ALIASES[_SEPARATORS.sub("_", m[0])], text.casefold())


@dataclass(frozen=True)
class Query:
    terms: tuple[str, ...]
    initials: tuple[str, ...]
    names: tuple[tuple[str, str], ...]

    def overlap(self, features: set[str]) -> set[str]:
        return {term for term in self.terms
                if term in features or features.intersection(_CATEGORIES.get(term, ()))}

    def pattern(self) -> str:
        """SQLAlchemy binds this pattern to SQLite REGEXP before the row limit."""
        targets = set(self.terms)
        for term in self.terms:
            targets.update(_CATEGORIES.get(term, ()))
        probes = {re.escape(word) + "s?" for word in targets}
        probes.update(re.escape(alias).replace("_", r"[\s-]+")
                      for alias, canonical in _ALIASES.items() if canonical in targets)
        probes.update(abbr for abbr, _ in self.names)
        probes.update(r"\s+".join(c + "[a-z]+" for c in abbr) for abbr in self.initials)
        return r"(?i)\b(?:" + "|".join(sorted(probes)) + r")\b"

    def expand(self, claim: str) -> str:
        """Recognize initialisms in capitalized names with a separate topic anchor."""
        if len(self.terms) > 1:
            for acronym in self.initials:
                pattern = r"\b" + r"\s+".join(c.upper() + r"[a-z]+" for c in acronym) + r"\b"
                claim = re.sub(pattern, acronym, claim)
            for abbr, name in self.names:
                claim = re.sub(r"\b" + abbr + r"\b", name, claim)
        return normalize(claim)


def conflict_forms(claims: list[str]) -> list[str]:
    """Fold names only when the candidate evidence itself also contains the acronym."""
    acronyms = {m[0] for text in claims for m in re.finditer(r"\b[A-Z]{3,6}\b", text)}
    if not acronyms:
        return [normalize(text) for text in claims]

    def contract(match: re.Match[str]) -> str:
        words = match[0].split()
        # Preserve a leading determiner, e.g. "The Very Large Telescope".
        for start in range(len(words) - 2):
            short = "".join(word[0] for word in words[start:])
            if short in acronyms:
                return " ".join(words[:start] + [short])
        return match[0]

    title = re.compile(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+){2,6}\b")
    return [normalize(title.sub(contract, text)) for text in claims]


def query(terms: list[str], prior: list[str], text: str) -> Query:
    words = tuple(dict.fromkeys(prior + terms))[:8]
    capitals = {m[0].lower() for m in re.finditer(r"\b[A-Z]{3,6}\b", text)}
    initials = tuple(t for t in words if t in capitals and t not in _ALIASES)
    names = []
    for match in re.finditer(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+){2,5}\b", text):
        parts = [p for p in match[0].split() if p.lower() in words]
        if 3 <= len(parts) < len(words):
            names.append(("".join(p[0] for p in parts), " ".join(parts)))
            if len(names) == 4:
                break
    return Query(words, initials, tuple(names))
