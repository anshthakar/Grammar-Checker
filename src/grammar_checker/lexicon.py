"""Every word list the rules consult, in one place.

The parse supplies structure; these lists supply the facts about individual
words that structure cannot (that "each" is singular, that streets don't walk).
"""
from __future__ import annotations

from functools import cache
from importlib.resources import files


def _w(words: str) -> frozenset[str]:
    return frozenset(words.split())


# --- Agreement ------------------------------------------------------------
SINGULAR_INDEFINITES = _w(
    "each everyone everybody someone somebody anyone anybody nobody "
    "everything something anything nothing either neither one"
)
PLURAL_PRONOUNS = _w("we they these those both many few several")
SINGULAR_PRONOUNS = _w("he she it this that")

# "a lot of X", "most of X": number comes from X, not from the quantifier.
TRANSPARENT_QUANTIFIERS = _w("lot lots plenty most some all")
# Either agreement is defensible, or number can't be read from the form.
UNCERTAIN_NOUNS = _w(
    "majority minority half rest percent percentage % couple variety range handful dozen "
    "pair fraction part portion host array bunch group set series mix "
    "kind type sort none any all some more most enough such other another lot lots plenty "
    "data media sheep deer fish species aircraft headquarters means crossroads barracks "
    "mathematics physics economics politics statistics ethics linguistics athletics "
    "gymnastics acoustics electronics dynamics analytics logistics graphics "
    "committee team family staff crew audience jury government public board "
    "band club company council faculty army navy class crowd generation "
    "management department party press military livestock folk total cent bulk agenda sera population youth trio duo quartet pack herd offspring"
)
PLURAL_ONLY_NOUNS = _w("people police cattle")
SINGULAR_S_NOUNS = _w("news")
# "Ten dollars is enough": an amount treated as one thing.
MEASURE_NOUNS = _w(
    "dollar euro pound cent yen rupee second minute hour day week month year decade century "
    "mile kilometer kilometre meter metre inch foot yard acre gallon liter litre "
    "gram kilogram ounce ton degree percent point ml mm cm km kg mg lb oz"
)
# One dish or genre, though the second noun is plural. (Pairs of bare singular
# nouns, such as "bread and butter", are never flagged, so they aren't listed.)
FIXED_PAIRS = frozenset({("fish", "chip"), ("rhythm", "blue"), ("spaghetti", "meatball"), ("bacon", "egg")})
# "I insist that he leave": the base form is correct in the complement.
MANDATIVES = _w(
    "insist suggest recommend demand require propose request ask urge order mandate advise "
    "prefer move stipulate specify direct command desire intend vote "
    "essential important vital crucial necessary imperative critical advisable desirable "
    "requirement recommendation suggestion proposal insistence condition"
)
# "I saw him leave": a bare infinitive, sometimes mis-tagged as present tense.
BARE_INFINITIVE_GOVERNORS = _w("see watch hear listen let make help have feel notice observe bid")
# Past tense and base form are spelled alike, so the tag can't be trusted.
SAME_PAST_FORM = _w(
    "put read let cost hit set cut shut hurt quit spread split burst cast bet bid rid shed "
    "thrust upset beat broadcast forecast lay fell saw found bore wound ground"
)
IRREALIS_MARKS = _w("if though as whether unless lest")
IRREALIS_VERBS = _w("wish suppose imagine")

# Verbs that take a whole clause as object: "he said it was late".
CLAUSE_TAKERS = _w(
    "say think know believe hope feel guess suppose claim hear tell see mean wish write explain "
    "suggest realize realise assume imagine remember forget add argue report insist pretend find show"
)

# --- Modifiers ------------------------------------------------------------
# Participles used as prepositions or sentence adverbs: they need no subject.
DETACHED_PARTICIPLES = _w(
    "considering given regarding concerning including excluding following barring "
    "depending according owing judging assuming supposing granted provided providing "
    "speaking seeing notwithstanding pending failing based compared starting beginning"
)
# Actions whose doer has to be a person or animal.
SENTIENT_VERBS = _w(
    "walk stroll hike jog wander tiptoe sprint swim dance kneel sneeze yawn "
    "read study skim think wonder ponder hope wish want try decide realize realise remember "
    "forget believe imagine worry enjoy dread expect know learn notice regret "
    "look watch listen hear smell taste glance stare gaze peer squint see "
    "talk chat shout whisper laugh cry weep smile frown argue complain joke "
    "eat drink chew sip cook bake dine sleep nap doze dream wake "
    "drive cycle ride commute travel shop dress shower shave bathe "
    "write graduate marry apologize apologise practise practice rehearse climb relax"
)
# These take a thing as doer when transitive ("Driving growth, the policy ...")
# unless the object has a determiner ("Driving the car, ...").
OBJECT_SENSITIVE = _w("drive ride travel wake climb look taste smell see know expect learn read dress cook bake")
PSYCH_PARTICIPLES = _w(
    "exhausted tired excited bored frustrated annoyed worried confused thrilled delighted "
    "disappointed determined terrified frightened scared embarrassed surprised "
    "amazed astonished puzzled motivated intrigued fascinated irritated devastated convinced"
)
OPENING_PREPOSITIONS = _w("after before while when by without upon on since")
# "To summarize, ...": comments on the text itself, so nobody's goal is missing.
DISCOURSE_INFINITIVES = _w("summarize summarise conclude begin start recap illustrate clarify repeat sum")
INANIMATE_PRONOUNS = _w("it this that there something everything nothing anything")
LIMITERS = _w("only almost nearly merely")

# --- Passive --------------------------------------------------------------
# be + participle describing a state or a fixed expression, not an action.
STATIVE_PARTICIPLES = _w(
    "closed open located situated married engaged divorced born supposed bound involved "
    "interested based concerned related dressed seated gone done finished stuck lost "
    "retired tired used accustomed inclined allowed prepared qualified scared worried "
    "excited bored pleased satisfied convinced committed dedicated devoted determined "
    "limited mistaken crowded deserted known expected entitled "
    "composed comprised associated connected opposed obliged meant"
)
# "by hand", "by law": a manner, not a doer.
NON_AGENT_BY = _w(
    "hand law accident mistake email mail post phone car bus train plane default design "
    "definition name nature chance force means way virtue"
)

# --- Fragments ------------------------------------------------------------
SUBORDINATORS = _w(
    "because although though if unless while whereas since until till after before when "
    "whenever once as"
)
SOCIAL_FORMULAS = _w(
    "thanks thank congratulations congrats sorry welcome greetings cheers regards "
    "apologies morning afternoon evening night problem luck wishes birthday"
)


@cache
def _load(name: str) -> frozenset[str]:
    raw = files("grammar_checker").joinpath("data", f"nouns_{name}.txt").read_text(encoding="utf-8")
    return frozenset(line for line in raw.splitlines() if line and not line.startswith("#"))


def noun_animacy(lemma: str) -> bool | None:
    """True = person/animal/group, False = thing, None = not in WordNet."""
    lemma = lemma.lower()
    if lemma in _load("animate"):
        return True
    if lemma in _load("inanimate"):
        return False
    return None
