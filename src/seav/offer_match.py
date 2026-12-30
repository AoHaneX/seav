"""How well an item of the library answers a job offer: local, deterministic, every point explained (ADR 0026).

No model, no network. A text is reduced to *concepts*: the technologies and practices of a small lexicon (with their
spellings: PostgreSQL = Postgres, JavaScript = JS, API REST = REST API, tests unitaires = unit testing…), then the other
words, which count for much less. Spellings that look alike but are not (Java and JavaScript, C, C++ and C#, SQL and
NoSQL, React and React Native, Docker and Kubernetes) are different concepts. The score of an item has parts you can read:

- `direct`: the concepts of the offer the item names (the offer's own spelling is the one told back);
- `transferable`: concepts of the offer a *neighbour* technology points at (JUnit for Java): never a claim of mastery,
  told as « proche de … » and weighed far below a direct match;
- `complementarity`: the item brings concepts the CV does not print yet;
- `redundancy`: the item says what the CV already prints (taken off).

Qt-free; `coverage.suggest` ranks with it and `ops_improve` explains it.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

# spelling (accents and case ignored) -> concept
ALIASES: dict[str, str] = {
    "postgres": "postgresql",
    "postgresql": "postgresql",
    "psql": "postgresql",
    "javascript": "javascript",
    "js": "javascript",
    "ecmascript": "javascript",
    "typescript": "typescript",
    "ts": "typescript",
    "node": "nodejs",
    "nodejs": "nodejs",
    "vue": "vue",
    "vuejs": "vue",
    "react": "react",
    "reactjs": "react",
    "react native": "react-native",
    "angular": "angular",
    "drf": "django-rest-framework",
    "django rest framework": "django-rest-framework",
    "rest api": "rest-api",
    "api rest": "rest-api",
    "restful": "rest-api",
    "api restful": "rest-api",
    "poo": "oop",
    "oop": "oop",
    "programmation orientee objet": "oop",
    "object oriented programming": "oop",
    "orientee objet": "oop",
    "test unitaire": "unit-testing",
    "unit test": "unit-testing",
    "unit testing": "unit-testing",
    "tests unitaires": "unit-testing",
    "test d integration": "integration-testing",
    "integration test": "integration-testing",
    "integration testing": "integration-testing",
    "ci cd": "ci-cd",
    "cicd": "ci-cd",
    "ci": "ci-cd",
    "integration continue": "ci-cd",
    "continuous integration": "ci-cd",
    "github actions": "github-actions",
    "gitlab ci": "gitlab-ci",
    "s3": "s3",
    "amazon s3": "s3",
    "aws s3": "s3",
    "back end": "backend",
    "backend": "backend",
    "cote serveur": "backend",
    "server side": "backend",
    "front end": "frontend",
    "frontend": "frontend",
    "cpp": "cpp",
    "csharp": "csharp",
    "dotnet": "dotnet",
    "k8s": "kubernetes",
    "kubernetes": "kubernetes",
    "docker": "docker",
    "dockerfile": "docker",
    "docker compose": "docker",
    "nosql": "nosql",
    "mongodb": "mongodb",
    "sql": "sql",
    "mysql": "mysql",
    "mariadb": "mariadb",
    "oracle": "oracle",
    "pl sql": "plsql",
    "plsql": "plsql",
    "sqlite": "sqlite",
    "java": "java",
    "kotlin": "kotlin",
    "spring": "spring",
    "spring boot": "spring",
    "junit": "junit",
    "mockito": "mockito",
    "maven": "maven",
    "gradle": "gradle",
    "hibernate": "hibernate",
    "jpa": "hibernate",
    "python": "python",
    "django": "django",
    "flask": "flask",
    "fastapi": "fastapi",
    "pytest": "pytest",
    "pyside6": "pyside6",
    "pyside": "pyside6",
    "pyqt": "pyqt",
    "qt": "qt",
    "php": "php",
    "wordpress": "wordpress",
    "html": "html",
    "css": "css",
    "git": "git",
    "github": "github",
    "gitlab": "gitlab",
    "jenkins": "jenkins",
    "linux": "linux",
    "bash": "bash",
    "aws": "aws",
    "azure": "azure",
    "selenium": "selenium",
    "cypress": "cypress",
    "playwright": "playwright",
    "robot framework": "robot-framework",
    "test automation": "test-automation",
    "automatisation de test": "test-automation",
    "test automatise": "test-automation",
    "qa": "qa",
    "tdd": "tdd",
    "osint": "osint",
    "open source intelligence": "osint",
    "scraping": "scraping",
    "web scraping": "scraping",
    "crawler": "scraping",
    "collecte de donnee": "data-collection",
    "data collection": "data-collection",
    "openapi": "openapi",
    "swagger": "openapi",
    "agile": "agile",
    "scrum": "agile",
}
DISPLAY = {
    "postgresql": "PostgreSQL",
    "javascript": "JavaScript",
    "typescript": "TypeScript",
    "nodejs": "Node.js",
    "vue": "Vue.js",
    "react": "React",
    "react-native": "React Native",
    "django-rest-framework": "Django REST Framework",
    "rest-api": "API REST",
    "oop": "POO",
    "unit-testing": "tests unitaires",
    "integration-testing": "tests d’intégration",
    "ci-cd": "CI/CD",
    "github-actions": "GitHub Actions",
    "gitlab-ci": "GitLab CI",
    "s3": "S3",
    "backend": "back-end",
    "frontend": "front-end",
    "cpp": "C++",
    "csharp": "C#",
    "dotnet": ".NET",
    "nosql": "NoSQL",
    "mongodb": "MongoDB",
    "sql": "SQL",
    "mysql": "MySQL",
    "mariadb": "MariaDB",
    "plsql": "PL/SQL",
    "sqlite": "SQLite",
    "junit": "JUnit",
    "pyside6": "PySide6",
    "pyqt": "PyQt",
    "qt": "Qt",
    "php": "PHP",
    "html": "HTML",
    "css": "CSS",
    "aws": "AWS",
    "robot-framework": "Robot Framework",
    "test-automation": "automatisation des tests",
    "qa": "QA",
    "tdd": "TDD",
    "osint": "OSINT",
    "scraping": "scraping",
    "data-collection": "collecte de données",
    "openapi": "OpenAPI",
    "fastapi": "FastAPI",
    "github": "GitHub",
    "gitlab": "GitLab",
    "mockito": "Mockito",
    "wordpress": "WordPress",
    "kubernetes": "Kubernetes",
    "agile": "Agile",
}
# neighbours: a technology the item names that points at another the offer asks for (symmetric). Never "knows how to".
NEIGHBOURS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("java", ("spring", "junit", "maven", "gradle", "kotlin", "mockito", "hibernate")),
    ("python", ("django", "flask", "fastapi", "pytest", "django-rest-framework")),
    ("django", ("django-rest-framework",)),
    ("javascript", ("typescript", "nodejs", "vue", "react", "angular")),
    ("sql", ("postgresql", "mysql", "oracle", "sqlite", "plsql", "mariadb")),
    ("oracle", ("plsql",)),
    ("docker", ("kubernetes",)),
    ("ci-cd", ("github-actions", "gitlab-ci", "jenkins")),
    ("git", ("github", "gitlab")),
    ("unit-testing", ("junit", "pytest", "mockito", "tdd")),
    ("test-automation", ("selenium", "cypress", "playwright", "robot-framework", "pytest")),
    ("rest-api", ("django-rest-framework", "fastapi", "flask", "spring", "openapi")),
    ("backend", ("java", "python", "nodejs", "spring", "django", "rest-api")),
    ("frontend", ("javascript", "typescript", "vue", "react", "angular", "html", "css")),
    ("osint", ("scraping", "data-collection")),
    ("scraping", ("data-collection",)),
    ("qt", ("pyside6", "pyqt")),
    ("aws", ("s3",)),
)
NEIGHBOUR_WEIGHT = 0.5  # a neighbour counts for this share of a direct match, at most
KNOWN, GENERIC = 1.0, 0.35  # a concept of the lexicon, any other word
DIRECT_MAX, TRANSFERABLE_MAX, COMPLEMENT_MAX, REDUNDANCY_MAX = 70.0, 20.0, 10.0, 25.0
SOFTNESS = 1.5  # points of weight at which a share reaches half of its maximum (one match never says 100 %)
STOP = frozenset(
    "le la les un une des du de d l et ou au aux en dans par pour sur avec sans sous ce ces cet cette son sa ses leur "
    "leurs nos vos notre votre nous vous ils elles il elle on est sont etre avoir ont qui que quoi dont ne pas plus "
    "ainsi comme afin entre vers chez the and or of to in for at by with from is are be as an our your you we will "
    "this that these those it its their they have has not but if mise place projet projets equipe experience "
    "developpement developpeur developpeuse poste mission missions annee annees entreprise client clients "
    "outils outil travail realisation realisations gestion sein cadre profil recherche junior senior confirme debutant "
    "stage alternance cdi cdd concepteur conception".split()
)
_SPECIAL = (
    (re.compile(r"c\+\+"), "cpp"),
    (re.compile(r"c#"), "csharp"),
    (re.compile(r"\.net\b"), "dotnet"),
    (re.compile(r"\b(node|vue|react|next|express)\.js\b"), r"\1js"),
    (re.compile(r"ci/cd"), "ci cd"),
    (re.compile(r"pl/sql"), "plsql"),
)
_TOKEN = re.compile(r"[a-z0-9]+")
_MAX_PHRASE = 3


def _word(token: str) -> str:
    """One word as it is compared: a plural loses its s (« tests », « APIs »)."""
    return token[:-1] if len(token) > 3 and token.endswith("s") else token


def _tokens(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", str(text or "").replace("’", "'")).casefold()
    plain = "".join(char for char in plain if not unicodedata.combining(char))
    for pattern, replacement in _SPECIAL:
        plain = pattern.sub(replacement, plain)
    return [_word(token) for token in _TOKEN.findall(plain)]


PHRASES: dict[tuple[str, ...], str] = {tuple(_tokens(spelling)): concept for spelling, concept in ALIASES.items()}
_LINKS: dict[str, dict[str, float]] = {}
for _head, _near in NEIGHBOURS:
    for _other in _near:
        _LINKS.setdefault(_head, {})[_other] = NEIGHBOUR_WEIGHT
        _LINKS.setdefault(_other, {})[_head] = NEIGHBOUR_WEIGHT
KNOWN_CONCEPTS = frozenset(ALIASES.values())


def name_of(concept: str) -> str:
    return DISPLAY.get(concept) or concept.removeprefix("w:").replace("-", " ").title()


AFTER_CI = frozenset(
    _word(word) for word in "dessus dessous joint joints apres contre inclus".split()
)  # « ci-joint » is not continuous integration


def _scan(text: str) -> list[tuple[str, str]]:
    """(concept, the words it was read from) in order: the longest spelling of the lexicon at each place first, then the
    other words (`w:` + the word, six letters: développeur and développement meet)."""
    tokens = _tokens(text)
    found: list[tuple[str, str]] = []
    at = 0
    while at < len(tokens):
        for size in range(min(_MAX_PHRASE, len(tokens) - at), 0, -1):
            concept = PHRASES.get(tuple(tokens[at : at + size]))
            if concept and not (
                concept == "ci-cd" and tokens[at] == "ci" and tokens[at + 1 : at + 2] and tokens[at + 1] in AFTER_CI
            ):
                found.append((concept, " ".join(tokens[at : at + size])))
                at += size
                break
        else:
            word = tokens[at]
            if len(word) >= 3 and word not in STOP and not word.isdigit():
                found.append(("w:" + word[:6], word))
            at += 1
    return found


def concepts(text: str) -> Counter[str]:
    """The concepts a text names, with how many times."""
    return Counter(concept for concept, _ in _scan(text))


def _weight(concept: str, proper: frozenset[str] = frozenset()) -> float:
    return KNOWN if concept in KNOWN_CONCEPTS or concept in proper else GENERIC


_SENTENCE = re.compile(r"[.!?\n]+\s*")
_CAPITAL = re.compile(r"(?<![\w+#])[A-Z][A-Za-z0-9+#]{2,}")


def proper_terms(text: str) -> frozenset[str]:
    """The words a text capitalises in the middle of a sentence (Rust, Terraform, Tokio): a name, in an offer, is the
    thing asked for, even when the lexicon does not list it (shortcut: a French proper noun counts too, and a name that
    opens a sentence is missed)."""
    found = set()
    for sentence in _SENTENCE.split(text or ""):
        for word in _CAPITAL.findall(sentence.split(None, 1)[1] if len(sentence.split(None, 1)) > 1 else ""):
            tokens = _tokens(word)
            if tokens and tokens[0] not in STOP and len(tokens[0]) >= 3:
                found.add("w:" + tokens[0][:6])
    return frozenset(found)


@dataclass(frozen=True)
class Aim:
    """What an item is read against: the weighted concepts of the offer (or, without one, of the CV's title and what it
    prints), the job title, and the concepts the CV already prints."""

    weights: Mapping[str, float]
    names: Mapping[str, str]  # concept -> how the offer says it
    printed: frozenset[str] = frozenset()
    offered: bool = False
    proper: frozenset[str] = frozenset()  # names the offer capitalises: they count like the lexicon's technologies
    title: frozenset[str] = frozenset()  # what the CV's title says: never read as the offer's, only reported (ADR 0027)

    def knows(self, concept: str) -> bool:
        return concept in KNOWN_CONCEPTS or concept in self.proper

    @property
    def empty(self) -> bool:
        return not self.weights


def _written(text: str, surface: str) -> str:
    """The word of `text` that was read as `surface` (« devops » for « devop »): the reports tell the offer's spelling."""
    return next((raw for raw in re.findall(r"[\w-]+", str(text or "")) if _tokens(raw) == [surface]), surface)


def aim_of(offer: str = "", title: str = "", printed: str = "") -> Aim:
    """The offer is the only source of what is asked when there is one: its concepts weigh by how often it repeats them
    (at most 1.6 times). The CV's title may be old or meant to be replaced, so it never becomes a keyword of the offer
    (it is kept in `title`, to be told apart). Without an offer the title and what the CV prints stand in for it (the CV
    is read against itself). What the CV prints is also kept, to tell what an item would only repeat."""
    own, mine, shown = _scan(offer), _scan(title), _scan(printed)
    proper = proper_terms(offer) | proper_terms(title)
    asked_text = f"{offer} {title}"
    weights: dict[str, float] = {}
    names: dict[str, str] = {}

    def add(found: list[tuple[str, str]], factor: float) -> None:
        for concept, count in Counter(concept for concept, _ in found).items():
            weights[concept] = max(
                weights.get(concept, 0.0), _weight(concept, proper) * factor * min(1.6, 1 + 0.3 * (count - 1))
            )
        for concept, surface in found:
            raw = _written(asked_text, surface) if concept.startswith("w:") else surface
            shown = raw if raw.isupper() else raw.capitalize() if concept in proper else raw
            names.setdefault(concept, shown if concept.startswith("w:") else name_of(concept))

    if own:
        add(own, 1.0)
        for concept, surface in mine:  # how the title says it, for the reports only
            names.setdefault(concept, surface.capitalize() if concept in proper else name_of(concept))
    else:
        add(mine, 1.0)
        add(shown, 0.5)
    return Aim(
        weights,
        names,
        frozenset(concept for concept, _ in shown),
        offered=bool(own),
        proper=proper,
        title=frozenset(concept for concept, _ in mine),
    )


@dataclass(frozen=True)
class Fit:
    relevance: int  # 0-100
    matched: tuple[str, ...] = ()  # what the item says that the aim asks (the aim's words)
    related: tuple[str, ...] = ()  # what the aim asks and the item only comes near (through a neighbour technology)
    around: tuple[str, ...] = ()  # what only the item it belongs to says (its job, its group of skills)
    parts: Mapping[str, float] = field(default_factory=dict)
    confidence: str = "low"  # high | medium | low
    reason: str = ""
    concepts: frozenset[str] = frozenset()
    title: tuple[str, ...] = ()  # what the item says that the CV's title says (not the offer): told, never counted


def _share(weight: float, top: float) -> float:
    return top * weight / (weight + SOFTNESS)


CONTEXT_WEIGHT = (
    0.3  # what the item it belongs to says counts for this share (a mission of a Java job, a chip of a group)
)


def fit(text: str, aim: Aim, context: str = "") -> Fit:
    """How well `text` answers `aim`, and why. `context`: the item it belongs to, which counts for much less (it is the
    mission's own words that answer an offer, not those of its employer). 0 when it names nothing the aim asks for or
    comes near."""
    held = concepts(text)
    around = {c: n for c, n in concepts(context).items() if c not in held} if context else {}
    known = {concept for concept in held if concept in KNOWN_CONCEPTS}
    direct = sorted((c for c in held if c in aim.weights), key=lambda c: -aim.weights[c])
    nearby = [c for c in around if c in aim.weights and aim.knows(c)]
    reached: dict[str, float] = {}
    for concept in known:
        for neighbour, weight in _LINKS.get(concept, {}).items():
            if neighbour in aim.weights and neighbour not in held and neighbour in KNOWN_CONCEPTS:
                reached[neighbour] = max(reached.get(neighbour, 0.0), weight * aim.weights[neighbour])
    asks_known = any(aim.knows(c) for c in aim.weights)
    if asks_known and not reached and not nearby and not any(aim.knows(c) for c in direct):
        direct_weight = sum(aim.weights[c] for c in direct) / 2  # only common words in common: a weak sign
    else:
        direct_weight = sum(aim.weights[c] for c in direct)
    direct_weight += CONTEXT_WEIGHT * sum(aim.weights[c] for c in nearby)
    parts = {
        "direct": round(_share(direct_weight, DIRECT_MAX), 1),
        "transferable": round(_share(sum(reached.values()), TRANSFERABLE_MAX), 1),
        "complementarity": 0.0,
        "redundancy": 0.0,
    }
    said_title = tuple(aim.names[c] for c in held if aim.offered and c in aim.title and c not in aim.weights)[:3]
    if not direct and not reached and not nearby:
        return Fit(0, parts=parts, concepts=frozenset(known), title=said_title)
    said = [c for c in direct if aim.knows(c)]  # what the item repeats or adds is read on what it answers
    if said:
        new = [c for c in said if c not in aim.printed]
        parts["complementarity"] = round(COMPLEMENT_MAX * len(new) / len(said), 1)
        parts["redundancy"] = round(REDUNDANCY_MAX * (1 - len(new) / len(said)), 1)
    total = parts["direct"] + parts["transferable"] + parts["complementarity"] - parts["redundancy"]
    matched = tuple(aim.names[c] for c in (said or direct)[:4])
    related = tuple(aim.names[c] for c in sorted(reached, key=lambda c: -reached[c]))
    return Fit(
        round(max(0.0, min(100.0, total))),
        matched,
        related,
        tuple(aim.names[c] for c in nearby[:3]),
        parts,
        "high" if len(said) >= 2 else "medium" if said else "low",
        _reason(matched, related, tuple(aim.names[c] for c in nearby[:3]), parts, aim.offered),
        frozenset(known),
        said_title,
    )


def _reason(
    matched: tuple[str, ...],
    related: tuple[str, ...],
    around: tuple[str, ...],
    parts: Mapping[str, float],
    offered: bool,
) -> str:
    target = "l’offre" if offered else "le profil du CV"
    said = []
    if matched:
        said.append(f"Répond à {target} : {', '.join(matched[:4])}.")
    if around:
        said.append(f"Rattaché à ce que {target} demande ({', '.join(around)}).")
    if related:
        said.append(f"Proche de ce que {target} demande ({', '.join(related[:3])}), sans le dire.")
    if parts["redundancy"] >= REDUNDANCY_MAX / 2:
        said.append("Recoupe ce que le CV affiche déjà.")
    elif parts["complementarity"] >= COMPLEMENT_MAX / 2:
        said.append("Apporte ce que le CV ne dit pas encore.")
    return " ".join(said)


def readings(parts: Mapping[str, float]) -> dict[str, int]:
    """The separate readings of a fit, each 0-100 and rounded to 5 (a score of this kind has no finer truth):
    `offer_relevance` (what the item says that the offer asks), `transferable_relevance` (what it comes near without
    saying it) and `complementarity` (what it adds that the CV does not say yet). The value of an item for a career
    (duration, recency, responsibility) is not read from its words: `generate` adds it."""

    def pct(value: float, top: float) -> int:
        return int(5 * round(100 * value / top / 5))

    return {
        "offer_relevance": pct(parts["direct"], DIRECT_MAX),
        "transferable_relevance": pct(parts["transferable"], TRANSFERABLE_MAX),
        "complementarity": pct(parts["complementarity"], COMPLEMENT_MAX),
    }


def overlap(first: Iterable[str], second: Iterable[str]) -> float:
    """0 to 1: the share of the first concepts that the second also holds (how much a pick would repeat another)."""
    one, two = set(first), set(second)
    return len(one & two) / len(one) if one else 0.0


def space_value(relevance: int, lines: int, bonus: float = 0.0, line_cost: float = 3.0) -> float:
    """What an item is worth for the room it takes: its relevance and the reader's habit for its kind (`bonus`, a few
    points), less a cost that grows with the printed lines (an estimate)."""
    return relevance + bonus - line_cost * math.sqrt(lines)
