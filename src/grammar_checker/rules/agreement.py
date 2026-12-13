"""SVA001-SVA005: subject-verb agreement.

Two questions are kept apart: what number is the subject (`subject_number`),
and does the verb's form fit it (`corrected_form`). The first returns None
whenever the grammar or the parse leaves the answer open, and then nothing is
reported.
"""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from spacy.tokens import Span, Token

from .. import lexicon as lx
from ..models import Edit, Evidence, Finding, Severity
from ..tree import CLAUSAL_SUBJECTS, FINITE_TAGS, SUBJECTS, arc, child, children, feature, finite_verb, lexical
from . import RULES

SG, PL, FIRST = "singular", "plural", "first person singular"
APOSTROPHES = ("'", "’")


@dataclass(frozen=True)
class Number:
    value: str
    rule_id: str
    evidence: tuple[Evidence, ...]


def detect(sent: Span) -> Iterator[Finding]:
    for verb in sent:
        carrier = finite_verb(verb)
        if carrier is None or carrier.tag_ == "MD" or carrier.lower_ == "ai":  # "ain't"
            continue
        if carrier.tag_ == "VBD" and carrier.lower_ not in ("was", "were"):
            continue  # other past forms don't vary
        subject = _postponed_subject(verb) or child(verb, *SUBJECTS)
        if subject is None or child(verb, *CLAUSAL_SUBJECTS) is not None or _form_is_unreliable(verb, carrier, subject):
            continue
        number = _number_for(verb, subject)
        fixed = corrected_form(number.value, carrier) if number else None
        if fixed is not None:
            yield _finding(number, carrier, fixed, subject)


def _finding(number: Number, carrier: Token, fixed: str, subject: Token) -> Finding:
    severity = RULES[number.rule_id].severity
    noun = subject.head.head if number.rule_id == "SVA005" else subject
    message = f"The subject “{noun.text}” is {number.value}, so “{carrier.text}” should be “{fixed}”."
    if number.rule_id == "SVA002":
        message = f"The compound subject is {number.value} here, so “{carrier.text}” should be “{fixed}”."
    if carrier.i < subject.i and carrier.text[0] in APOSTROPHES:
        # "There's two left" and "Where's the keys" are standard in speech.
        severity = Severity.SUGGESTION
        message += " This contraction is common in speech; change it in formal writing."
    span = (carrier.idx, carrier.idx + len(carrier))
    form = feature(carrier, carrier.tag_, f"the verb form is {_form_number(carrier)}")
    return Finding(number.rule_id, severity, *span, message, (*number.evidence, form), (Edit(*span, fixed),))


# --- What number is the subject? -------------------------------------------

def _postponed_subject(verb: Token) -> Token | None:
    """The real subject in "There are reasons"."""
    expl = child(verb, "expl")
    if expl is None or expl.lower_ != "there":
        return None
    return next((c for c in children(verb, "attr", "nsubj", "nsubjpass", "dobj") if c.i > expl.i), None)


def _number_for(verb: Token, subject: Token) -> Number | None:
    expl = child(verb, "expl")
    if expl is not None:
        if expl.lower_ != "there" or children(subject, "conj"):
            return None  # "There is a cat and a dog" is accepted usage
        inner = subject_number(subject)
        if inner is None:
            return None
        return Number(inner.value, "SVA003", (
            arc(expl, "“there” only fills the subject slot"),
            arc(subject, "the real subject follows the verb"),
            *inner.evidence[1:],
        ))
    if subject.tag_ in ("WDT", "WP"):
        return _relative_number(verb, subject)
    if subject.i > verb.i and subject.conjuncts:
        return None  # "On the table are a book and a pen"
    chain = _chain(verb, subject)
    return _compound_number(verb, chain) if len(chain) > 1 else subject_number(subject)


def subject_number(noun: Token) -> Number | None:
    """Number of a simple (uncoordinated) subject. The first evidence item is its arc."""
    word, lemma = noun.lower_, noun.lemma_.lower()
    subj = arc(noun, "this is the verb's subject")
    of_object = _of_object(noun)

    def basic(value: str, why: str) -> Number:
        return Number(value, "SVA001", (subj, feature(noun, noun.tag_, why), *_distractor(noun, value)))

    if noun.tag_ == "PRP" and word == "i":
        return basic(FIRST, "“I” takes “am” or “was”, and otherwise the base form")
    if word == "you" or word in lx.PLURAL_PRONOUNS:
        return basic(PL, f"“{noun.text}” takes a plural verb")
    if word in lx.SINGULAR_PRONOUNS and noun.tag_ in ("PRP", "DT"):
        return basic(SG, f"“{noun.text}” is singular")

    if word in lx.SINGULAR_INDEFINITES and noun.tag_ in ("DT", "NN", "CD", "PRP"):
        no_one = any(c.lower_ == "no" for c in noun.children)
        if word == "one" and not no_one and of_object is None:
            return None
        return Number(SG, "SVA004", (
            subj, lexical(noun, "singular indefinites", f"“{noun.text}” always takes a singular verb"),
            *_distractor(noun, SG),
        ))

    if lemma == "number" and noun.tag_ == "NN" and of_object is not None:
        det = child(noun, "det")
        if det is not None and det.lower_ == "a":
            return basic(PL, "“a number of” means “several”")
        return basic(SG, "“the number of” names one figure") if det is not None and det.lower_ == "the" else None
    if word in lx.TRANSPARENT_QUANTIFIERS and of_object is not None:
        inner = None if children(of_object, "conj") else subject_number(of_object)
        if inner is None or inner.rule_id != "SVA001" or inner.value == FIRST:
            return None
        return Number(inner.value, "SVA001", (
            subj, lexical(noun, "quantifiers", f"“{noun.text} of” takes its number from the noun after “of”"),
            arc(of_object, f"that noun is {inner.value} ({of_object.tag_})"),
        ))
    if lemma in lx.UNCERTAIN_NOUNS or word in lx.UNCERTAIN_NOUNS:
        return None
    if word in lx.PLURAL_ONLY_NOUNS:
        return basic(PL, f"“{noun.text}” is plural despite having no -s")
    if word in lx.SINGULAR_S_NOUNS:
        return basic(SG, f"“{noun.text}” is singular despite its -s")
    if noun.tag_ in ("NN", "NNS") and not _tag_is_reliable(noun):
        return None
    if noun.tag_ == "NNS":
        return None if lemma in lx.MEASURE_NOUNS else basic(PL, "plural noun")
    if _is_really_coordinated(noun):
        return None
    if noun.tag_ == "NN":
        return basic(SG, "singular noun")
    if noun.tag_ == "NNP" and noun.ent_type_ == "PERSON" and not word.endswith(("s", "men")):
        return basic(SG, "one person's name")
    return None


def _tag_is_reliable(noun: Token) -> bool:
    """Does the spelling support the singular/plural tag? Rare words are often mis-tagged."""
    word = noun.lower_
    if word.endswith("ics"):
        return False  # "phonemics is"
    if noun.tag_ == "NN":
        return not word.endswith("s") or word.endswith(("ss", "us", "is"))
    if noun.text[0].isupper() and not noun.is_sent_start:
        return False  # a surname or title: "Dr. Keys has", "The Watchers is"
    return noun.lemma_.lower() != word


def _is_really_coordinated(noun: Token) -> bool:
    """Coordination the parse files elsewhere: "Mr. and Mrs. Hall", "A, B, and C" as appositives."""
    has_appositive = child(noun, "appos") is not None
    return any(
        t.dep_ == "cc" and t.lower_ in ("and", "&") and (t.i < noun.i or has_appositive)
        for t in noun.subtree
    )


def _of_object(noun: Token) -> Token | None:
    of = next((c for c in children(noun, "prep") if c.lower_ == "of"), None)
    return child(of, "pobj") if of is not None else None


def _distractor(noun: Token, value: str) -> tuple[Evidence, ...]:
    """Point at a nearer noun of the other number, the usual cause of the slip."""
    for prep in children(noun, "prep"):
        obj = child(prep, "pobj")
        if obj is not None and obj.tag_ in ("NN", "NNS") and (obj.tag_ == "NNS") != (value == PL):
            return (arc(obj, "nearer to the verb, but only the object of a preposition"),)
    return ()


# --- Compound subjects -----------------------------------------------------

def _chain(verb: Token, subject: Token) -> list[Token]:
    """The coordinated subject nouns that come before the verb.

    Normally subject -> conj -> conj. The models sometimes attach the nouns to
    the verb as several subjects, or the middle of "A, B, and C" as an appos
    that owns the "and", so those shapes are accepted too.
    """
    if subject.i > verb.i:
        return [subject]
    parts = {subject, *subject.conjuncts, *children(verb, *SUBJECTS)}
    parts.update(a for p in list(parts) for a in children(p, "appos") if child(a, "cc") is not None)
    return sorted((p for p in parts if p.i < verb.i), key=lambda t: t.i)


def _compound_number(verb: Token, chain: list[Token]) -> Number | None:
    ccs = [c for part in chain for c in children(part, "cc") if c.i < chain[-1].i]
    words = {c.lower_ for c in ccs}
    if not ccs or any(p.pos_ not in ("NOUN", "PROPN", "PRON") for p in chain):
        return None
    shape = tuple(arc(p, "part of the subject") for p in chain)

    if words <= {"and", "&"}:
        if any(c.lower_ in ("each", "every", "no") for p in chain for c in p.children):
            return None  # "Every man and woman is ..."
        if tuple(p.lemma_.lower() for p in chain[:2]) in lx.FIXED_PAIRS:
            return None
        if any(p.pos_ == "PROPN" and p.ent_type_ != "PERSON" for p in chain):
            return None  # "Johnson and Johnson", "Marks and Spencer"
        if all(p.tag_ == "NN" and child(p, "det", "poss") is None for p in chain):
            return None  # "Bread and butter is", "Construction and maintenance is"
        if any(c.dep_ == "prep" and c.i < ccs[0].i for c in chain[0].children):
            return None  # "A picnic with franks and a drink is": what does "and" join?
        first, *others = [child(p, "det", "poss") is not None or p.pos_ != "NOUN" for p in chain]
        if first and not all(others):
            return None  # "my friend and mentor" may be one person
        return Number(PL, "SVA002", (*shape, arc(ccs[0], f"“{ccs[0].text}” joins them into a plural")))

    if words <= {"or", "nor"}:
        nearest = chain[-1]
        inner = subject_number(nearest)
        if inner is None:
            return None
        return Number(inner.value, "SVA002", (
            *shape, arc(ccs[0], f"with “{ccs[0].text}”, the verb follows the nearest noun"),
            feature(nearest, nearest.tag_, f"the nearest one is {inner.value}"),
        ))
    return None


# --- Relative clauses ------------------------------------------------------

def _relative_number(verb: Token, pronoun: Token) -> Number | None:
    if verb.dep_ != "relcl" or pronoun.lower_ not in ("who", "that", "which"):
        return None
    if pronoun.i > 0 and pronoun.nbor(-1).text == "," and finite_verb(verb).tag_ == "VBZ":
        return None  # ", which is ..." may refer to the whole clause; ", that is," is an aside
    antecedent = verb.head
    if antecedent.pos_ != "NOUN" or children(antecedent, "conj") or antecedent.dep_ == "conj":
        return None
    inner = subject_number(antecedent)
    if inner is None:
        return None
    # "X of Y that ..." often has two possible attachments. Unless every noun the
    # clause could describe has the same number, say nothing.
    for other in _rival_antecedents(antecedent, pronoun):
        rival = subject_number(other)
        if rival is None or rival.value != inner.value:
            return None
    return Number(inner.value, "SVA005", (
        arc(pronoun, f"“{pronoun.text}” has no number of its own"),
        arc(verb, f"it stands for “{antecedent.text}”"),
        feature(antecedent, antecedent.tag_, f"which is {inner.value}"),
    ))


def _rival_antecedents(noun: Token, pronoun: Token) -> Iterator[Token]:
    for t in noun.subtree:
        if noun.i < t.i < pronoun.i and t.pos_ in ("NOUN", "PROPN", "PRON"):
            yield t
    for node in noun.ancestors:
        if node.tag_ in FINITE_TAGS:
            return
        if node.pos_ in ("NOUN", "PROPN", "PRON", "NUM", "DET"):
            yield node


# --- Does the verb fit? ----------------------------------------------------

def _form_is_unreliable(verb: Token, carrier: Token, subject: Token) -> bool:
    """Forms that look like disagreement but are right, or that are often mis-tagged."""
    marks = {c.lower_ for c in children(verb, "mark")}
    governor = verb.head.lemma_.lower()
    if carrier.lower_ == "were":
        # "if I were", "I wish she were", "were it not for"
        if marks & lx.IRREALIS_MARKS or governor in lx.IRREALIS_VERBS:
            return True
        if carrier.i < subject.i and not verb.sent.text.rstrip().endswith("?"):
            return True
    # "Eggs, says Dr. Keys, are ...": the aside and its host often swap subjects.
    for v in (verb, verb.head) if verb.dep_ == "ccomp" else (verb,):
        if v.lemma_ in lx.CLAUSE_TAKERS and v.i > 0 and v.nbor(-1).text == ",":
            return True
    if carrier.i < subject.i:
        if subject.lower_ == "i" and carrier.lower_ == "are":
            return True  # "aren't I?"
        if carrier.i > 0 and carrier.nbor(-1).dep_ in SUBJECTS:
            return True  # "you have it licked": the verb belongs to "you"
    if carrier.tag_ == "VBP":
        if carrier.lower_ == "be" or carrier.lower_ in lx.SAME_PAST_FORM or "lest" in marks:
            return True
        if carrier.i == verb.i and verb.dep_ in ("ccomp", "acl", "advcl"):
            # "It is essential that she attend": the governor is the adjective beside "is".
            governors = {governor, *(c.lemma_.lower() for c in children(verb.head, "acomp", "attr"))}
            if governors & lx.MANDATIVES or (not marks and governor in lx.BARE_INFINITIVE_GOVERNORS):
                return True
    return False


def _form_number(carrier: Token) -> str:
    if carrier.lower_ in ("am", "'m", "’m"):
        return FIRST
    return SG if carrier.tag_ == "VBZ" or carrier.lower_ == "was" else PL


def corrected_form(number: str, carrier: Token) -> str | None:
    """The form the verb should have, or None if it already fits."""
    form = _form_number(carrier)
    word = carrier.lower_
    past = carrier.tag_ == "VBD"
    be = carrier.lemma_.lower() == "be" or word in ("am", "is", "are", "was", "were")
    if form == number or (number == FIRST and (form == PL and not be or form == SG and past)):
        return None
    if be:
        fixed = {
            (SG, True): "was", (PL, True): "were", (FIRST, True): "was",
            (SG, False): "is", (PL, False): "are", (FIRST, False): "am",
        }[number, past]
    else:
        fixed = _third_person(carrier) if number == SG else _base(carrier)
    if word[0] in APOSTROPHES:
        clitic = {"is": "s", "has": "s", "are": "re", "am": "m", "have": "ve"}.get(fixed)
        fixed = word[0] + clitic if clitic else fixed
        return None if fixed == word else fixed
    if carrier.text.isupper() and len(word) > 1:
        return fixed.upper()
    return fixed.capitalize() if carrier.text[0].isupper() else fixed


def _base(carrier: Token) -> str:
    irregular = {"has": "have", "does": "do", "'s": "have", "’s": "have"}
    return irregular.get(carrier.lower_, carrier.lemma_.lower())


def _third_person(carrier: Token) -> str:
    word = carrier.lower_
    if word in ("have", "'ve", "’ve"):
        return "has"
    if word.endswith(("s", "x", "z", "ch", "sh", "o")):
        return word + "es"
    if word.endswith("y") and word[-2:-1] not in tuple("aeiou"):
        return word[:-1] + "ies"
    return word + "s"
