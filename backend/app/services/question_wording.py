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


def usual_words(text: str) -> str:
    text = _HOW_SOON.sub("when", _CASTS.sub("vote", text))
    if _IS_THERE_A_DATE.search(text) and _SETS_A_DATE.search(text):
        text = "When: " + _SETS_A_DATE.sub(" ", text)
    if _ASKS_WHICH_DAY.search(text) and not _NOT_BY_VOTERS.search(text):
        for pattern in (_ELECTS, _IS_ELECTED):
            text = pattern.sub(lambda m: f"hold the {_OFFICES[m[1].casefold()]} election", text)
        text = _VOTES_IN.sub("hold ", text)
    return text


# "In my name" is about voting for somebody, not about what somebody is called.
_WHOSE = r"(?:my|his|her|their|your|our|the|(?:some|any)(?:one|body)(?:\s+else)?(?:['’]s)?|another\s+\w+(?:['’]s)?)"
# "My brother who is abroad" does not ask who somebody is.
WHO_DESCRIBES = re.compile(
    r"\b(?:(?:my|our|his|her|their|your|an?|the)\s+(?:\w+\s+){1,2}|(?:some|any)(?:one|body)\s+|person\s+|people\s+|those\s+)who\b",
    re.IGNORECASE)
IN_THE_NAME_OF = re.compile(rf"\b(?:in|with|use|uses|using|under)\s+{_WHOSE}\s+name\b", re.IGNORECASE)
_SOMEBODY_ELSE = re.compile(
    r"\b(?:(?:(?:some|any|every|no)(?:one|body)|no\s+one)\s+else|(?:an)?other\s+(?:person|people|persons|voters?|individuals?"
    rf"|citizens?)|(?:on|in)\s+(?:{_WHOSE}\s+)?(?:behalf|stead)\b|(?:on|in)\s+(?:{_WHOSE}\s+)?(?:behalf|place|stead)\s+of"
    rf"|in\s+{_WHOSE}\s+place\b|by\s+proxy|proxy|proxies)\b", re.IGNORECASE)
_MAY_THEY = re.compile(
    r"\b(?:can|could|may|might|cannot|allow\w*|permit\w*|possible|able|let|lawful|legal|illegal|against|wrong|right|okay|ok|crime|offen[cs]e|unable"
    r"|barred|banned|forbid\w*|prevent\w*)\b|\bcan['’]t\b",
    re.IGNORECASE)
_VOTES_FOR_THEM = re.compile(
    r"\b(?:send|represent)\b.{1,40}\bvot(?:e|ing)\b"
    r"|\bvot(?:e|es|ing)\s+for\s+(?:me|us|him|her|them"
    r"|(?:my|his|her|their|your|our|an?)\s+(?!(?:\w+\s+)?(?:candidate|party|president|governor|senator|councillor|chairman|woman"
    r"|man|leader|government)\b)\w+)\b"
    r"|\b(?:with|using|use|uses)\s+(?:my|his|her|their|your|our|an?|the|some(?:one|body)|another)\s*(?:\w+\s*)?['’]s?\s+"
    r"(?:voter['’]?s?\s+)?(?:card|pvc|name|identity)\b", re.IGNORECASE)
SOMEBODY_ELSE_WORDS = frozenset(
    "someone somebody anyone anybody everyone everybody nobody else another other person people persons voter voters "
    "individual individuals citizen citizens behalf place stead name proxy proxies".split())


def about_somebody_else(text: str) -> bool:
    """Whether this is about one person doing something, such as voting, for another."""
    return bool(_SOMEBODY_ELSE.search(text) or IN_THE_NAME_OF.search(text)
                or (_MAY_THEY.search(text) and _VOTES_FOR_THEM.search(text)))
