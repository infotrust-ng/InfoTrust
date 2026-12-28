"""Other ways to ask the same thing, put in the words that official pages use.

Voters, and models that write a Hausa or Igbo question in English, say "what day do we elect a
president", "vote in my name" or "cast a ballot". The pages say "presidential election", "vote
for another person" and "vote". Nothing here adds a fact, and the evidence checks that follow
are the same for every wording.
"""

from __future__ import annotations

import re

_CASTS = re.compile(
    r"\b(?:cast(?:s|ing)?|thumb[- ]?print(?:s|ing)?)\s+(?:(?:a|an|the|my|his|her|their|your|our|one's)\s+)?"
    r"(?:ballots?(?:\s+papers?)?|votes?)\b", re.IGNORECASE)
_HOW_SOON = re.compile(r"\bhow\s+soon\b", re.IGNORECASE)
_ASKS_WHICH_DAY = re.compile(
    r"\bwhen\b|\b(?:what|which|the)\s+(?:(?:exact|scheduled|official|fixed|chosen|right)\s+)*(?:day|date|month|week)\b",
    re.IGNORECASE)
_OFFICES = {"president": "presidential", "governor": "governorship", "senator": "senatorial"}
_ELECTS = re.compile(
    r"\b(?:elect(?:s|ing)?|choos(?:e|es|ing)|pick(?:s|ing)?|vot(?:e|es|ing)\s+(?:for|in))"
    r"(?:\s+(?:a|an|the|our|their|its|new|next|state))*\s+(president|governor|senator)s?\b", re.IGNORECASE)
_IS_ELECTED = re.compile(
    r"\b(?:(?:a|the|our|new|next|state)\s+)*(president|governor|senator)s?\s+(?:will\s+)?(?:be|get|is|are)\s+(?:elected|chosen|picked"
    r"|voted\s+(?:for|in))\b", re.IGNORECASE)
_VOTES_IN = re.compile(r"\bvot(?:e|es|ing)\s+(?:in|at|during)\s+(?=(?:\w+\s+){0,4}elections?\b)", re.IGNORECASE)
# "Has INEC announced a date for the election?" asks for the date. "When will INEC announce
# it?" does not, and neither does a question about a date that was changed.
_IS_THERE_A_DATE = re.compile(
    r"^\W*(?:has|have|did|is|are)\b(?=.*\b(?:day|date)s?\b)(?=.*\belections?\b)"
    r"(?!.*\b(?:chang|mov|postpon|cancel|shift|reschedul|results?|campaign|registration|primar|list|before|after|petition|tribunal"
    r"|court|same|new)\w*)"
    # A question that names a day itself keeps its words: the day may be wrong.
    r"(?!.*\b(?:\d{1,2}(?:st|nd|rd|th)?|(?:mon|tues|wednes|thurs|fri|satur|sun)day|today|tonight|tomorrow|yesterday"
    r"|(?:this|next|last)\s+\w+|january|february|march|april|may|june|july|august|september|october|november|december)\b)",
    re.IGNORECASE)
_SETS_A_DATE = re.compile(
    r"\b(?:been\s+)?(?:announc(?:ed?|ing)|chosen|choose|fix(?:ed)?|set|decided?|picked|pick|released?|scheduled?|confirmed|given|got)\b",
    re.IGNORECASE)


# A party choosing somebody, a governor who becomes a minister and the Senate's president are
# not elections by voters.
_NOT_BY_VOTERS = re.compile(
    r"\bpart(?:y|ies)\b|\bdelegates?\b|\bprimar(?:y|ies)\b|\bcandidates?\b|\bflag\s*bearers?\b|\bnomin\w+|\bappoint\w*"
    r"|\b(?:chosen|picked|elected|choose|pick|elect)\b.*\bas\b|\bministers?\b|\bcourts?\b|\btribunals?\b"
    r"|\b(?:president|governor)s?\s+of\s+(?:the\s+)?(?!nigeria|federa|country|nation|state|\w+\s+state)\w+", re.IGNORECASE)


# "The machine does not read my finger" is "fingerprint capture fails" on INEC's page.
_FINGER_AND_MACHINE = re.compile(r"(?=.*\b(?:finger|thumb)\w*)(?=.*\b(?:machine|device|scanner|bvas)\b)", re.IGNORECASE | re.DOTALL)
_MACHINE = re.compile(r"\b(?:machine|device|scanner)\b", re.IGNORECASE)
_FINGER = re.compile(r"\b(?:finger|thumb)(?:\s?prints?|s)?\b", re.IGNORECASE)
_READS = re.compile(r"\b(?:read|recogni[sz]e|scan|accept|detect|take|pick(?:\s+up)?)s?\b", re.IGNORECASE)
# "How many people registered to vote?", "the number of voters registered by INEC".
_REGISTERED = re.compile(
    r"\b(how\s+many|number\s+of)\s+(?:people|persons|nigerians|voters|citizens)\s+(?:(?:who|that)\s+)?(?:(?:are|were|is|have|has|did)\s+)?"
    r"(?:been\s+)?register(?:ed)?(?:\s+(?:to\s+vote|as\s+voters|by\s+inec))*\b", re.IGNORECASE)
_WHAT_IS_NEEDED = re.compile(
    r"\bwhat\s+(?:is|are|things\s+are)\s+(?:needed|required)\b(?=.*\b(?:vot(?:e|ing)|polling\s+units?)\b)", re.IGNORECASE)
_CONTEST = (r"(?:presidential|governorship|gubernatorial|senatorial|national\s+assembly|(?:state\s+)?houses?\s+of\s+assembly"
            r"|house\s+of\s+representatives|state\s+assembly)")
# "When is the governorship election after the presidential election?" asks for one date.
_AFTER_ANOTHER = re.compile(
    rf"(\bwhen\b.*\b{_CONTEST}\s+elections?)\s+(?:that\s+(?:is|comes)\s+)?(?:after|following)\s+(?:the\s+)?{_CONTEST}(?:\s+(?:elections?|one))?\b",
    re.IGNORECASE)


def usual_words(text: str) -> str:
    text = _HOW_SOON.sub("when", _CASTS.sub("vote", text))
    if _FINGER_AND_MACHINE.match(text):
        text = _READS.sub("capture", _FINGER.sub("fingerprint", _MACHINE.sub("BVAS", text)))
    text = _WHAT_IS_NEEDED.sub("what must I bring", _REGISTERED.sub(r"\1 registered voters", _AFTER_ANOTHER.sub(r"\1", text)))
    if _IS_THERE_A_DATE.search(text) and _SETS_A_DATE.search(text):
        text = "When: " + _SETS_A_DATE.sub(" ", text)
    if _ASKS_WHICH_DAY.search(text) and not _NOT_BY_VOTERS.search(text):
        for pattern in (_ELECTS, _IS_ELECTED):
            text = pattern.sub(lambda m: f"hold the {_OFFICES[m[1].casefold()]} election", text)
        text = _VOTES_IN.sub("hold ", text)
    return text


# "In my name" is about voting for somebody, not about what somebody is called.
_WHOSE = r"(?:my|his|her|their|your|our|the|(?:some|any)(?:one|body)(?:\s+else)?(?:['’]s)?|another\s+\w+(?:['’]s)?)"
_AN_ADDRESS = r"\s+(?:residence|birth|work|origin|abode|registration|business)"
# "My brother who is abroad" does not ask who somebody is.
WHO_DESCRIBES = re.compile(
    r"\b(?:(?:my|our|his|her|their|your|an?|the)\s+(?:\w+\s+){1,2}|(?:some|any)(?:one|body)\s+|person\s+|people\s+|those\s+)who\b",
    re.IGNORECASE)
IN_THE_NAME_OF = re.compile(rf"\b(?:in|with|use|uses|using|under)\s+{_WHOSE}\s+name\b", re.IGNORECASE)
# "In my place", but not "in my place of residence".
_INSTEAD_OF = (rf"(?:(?:on|in)\s+(?:{_WHOSE}\s+)?(?:behalf|stead)|(?:on|in)\s+(?:{_WHOSE}\s+)?place\s+of(?!{_AN_ADDRESS})"
               rf"|in\s+{_WHOSE}\s+place\b(?!\s+of{_AN_ADDRESS}))")
_SOMEBODY_ELSE = re.compile(
    r"\b(?:(?:(?:some|any|every|no)(?:one|body)|no\s+one)\s+else|(?:an)?other\s+(?:person|people|persons|voters?|individuals?"
    rf"|citizens?)|{_INSTEAD_OF}|by\s+proxy|proxy|proxies)\b", re.IGNORECASE)
_MAY_THEY = re.compile(
    r"\b(?:can|could|may|might|cannot|allow\w*|permit\w*|possible|able|let|lawful|legal|illegal|against|wrong|right|okay|ok|crime|offen[cs]e|unable"
    r"|barred|banned|forbid\w*|prevent\w*)\b|\bcan['’]t\b",
    re.IGNORECASE)
_VOTES_FOR_THEM = re.compile(
    r"\b(?:send|represent)\b.{1,40}\bvot(?:e|ing)\b"
    # "Can my wife vote with my card?", but not "with her card".
    r"|\bmy\s+(?!(?:voter|card|pvc|vote|name|polling)\b)\w+\s+(?:\w+\s+)?vote\b.*\b(?:with|using)\s+my\s+(?:voter['’]?s?\s+)?(?:card|pvc)\b"
    r"|\bvot(?:e|es|ing)\s+for\s+(?:two|three|several|many|more\s+than\s+one)\s+(?:people|persons|voters)\b"
    r"|\bvot(?:e|es|ing)\s+for\s+(?:me|us|him|her|them"
    r"|(?:my|his|her|their|your|our|an?)\s+(?!(?:\w+\s+)?(?:candidate|party|president|governor|senator|councillor|chairman|woman"
    r"|man|leader|government)\b)\w+)\b(?!['’]s\s+(?:party|candidate)\b)"
    r"|\b(?:with|using|use|uses)\s+(?:my|his|her|their|your|our|an?|the|some(?:one|body)|another)\s*(?:\w+\s*)?['’]s?\s+"
    r"(?:voter['’]?s?\s+)?(?:card|pvc|name|identity)\b", re.IGNORECASE)
SOMEBODY_ELSE_WORDS = frozenset(
    "someone somebody anyone anybody everyone everybody nobody else another other person people persons voter voters "
    "individual individuals citizen citizens behalf place stead name proxy proxies".split())


def about_somebody_else(text: str) -> bool:
    """Whether this is about one person doing something, such as voting, for another."""
    return bool(_SOMEBODY_ELSE.search(text) or IN_THE_NAME_OF.search(text)
                or (_MAY_THEY.search(text) and _VOTES_FOR_THEM.search(text)))


_VOTING = re.compile(r"\b(?:vot(?:e|es|ing)|ballots?|poll(?:s|ing)?|elections?)\b", re.IGNORECASE)
_VOTING_OR_VOTER = re.compile(r"\b(?:vot(?:e|es|ing|ers?)|ballots?|poll(?:s|ing)?|elections?)\b", re.IGNORECASE)
_PROXY = re.compile(r"\bprox(?:y|ies)\b", re.IGNORECASE)
_ANYBODY = re.compile(r"\b(?:(?:some|any|no)(?:one|body)|another|other|else)\b", re.IGNORECASE)
_VOTES_FOR_ANOTHER = re.compile(
    r"\bvot(?:e|es|ing)\s+(?:for|as)\s+(?:(?:some|any)(?:one|body)\s+else|(?:an)?other\s+(?:person|people|persons|voters?|citizens?))\b",
    re.IGNORECASE)
_INSTEAD = re.compile(rf"\b{_INSTEAD_OF}", re.IGNORECASE)
# "Every voter must vote in person" settles it without naming anybody else. So does the rule
# about the person who may help a blind voter.
_ONESELF = re.compile(
    r"\b(?:in\s+person|personally|physically\s+present|(?:your|him|her|one)self|themsel(?:f|ves)|(?:assisted|accompanied|helped)\s+by)\b", re.IGNORECASE)


def asks_to_vote_for_another(text: str) -> bool:
    """Whether the question is if one person may vote for another. Narrower than the above."""
    if not _VOTING.search(text):
        return False
    return bool(_PROXY.search(text) or _INSTEAD.search(text) or _VOTES_FOR_ANOTHER.search(text)
                or (IN_THE_NAME_OF.search(text) and _ANYBODY.search(text))
                or (_MAY_THEY.search(text) and _VOTES_FOR_THEM.search(text)))


def settles_voting_for_another(text: str) -> bool:
    """Whether a page can answer that. Sharing "vote" or "polling unit" with it is not enough."""
    # In one sentence with voting: "if you did not apply yourself" is about something else.
    return about_somebody_else(text) or any(
        _ONESELF.search(sentence) and _VOTING_OR_VOTER.search(sentence) for sentence in re.split(r"(?<=[.!?;])\s+|\n", text))
