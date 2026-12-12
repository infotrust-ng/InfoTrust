#!/usr/bin/env python3
"""Source of truth for the fact-check acceptance dataset.

Writes ``claims.json``, ``questions.json`` and ``cases.json`` (manifest) next to this
file and machine-checks that every expected quote is a verbatim substring of the
named document in ``evidence_snapshot.json``.

Labelling rules (agent BENCH, 2026-12-11):
* Labels were written from the snapshot text only. The labeller did not read the
  claim-verification, fact-grounding, evidence-gate or query-analysis code, nor any
  existing evaluation label file.
* A claim is "false" only when snapshot text of an approve-candidate document
  establishes the contradiction; otherwise it is "unverified".
* Withheld documents never count as evidence. Claims answerable only from them are
  "unverified" and questions answerable only from them are "not answerable".
* Every label is "agent-labelled, pending human review". No human has reviewed them.

Run:  INFOTRUST_FACTCHECK_SNAPSHOT=/private/full_snapshot.json python backend/tests/evals/factcheck/build_dataset.py
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
LABEL_STATUS = "agent-labelled, pending human review"
AS_OF = "2026-12-11T12:00:00+00:00"

VERDICTS = (
    "supported", "false", "misleading", "partially_true", "outdated",
    "unverified", "conflicting", "not_fact_checkable",
)
RELATIONSHIPS = ("supports", "contradicts", "partial", "misleading_context", "outdated", "none")

sys.path.insert(0, str(HERE))
from snapshot_source import load_snapshot  # noqa: E402  (needs the private full text)

SNAPSHOT = load_snapshot()
DOCS = {doc["key"]: doc for doc in SNAPSHOT["documents"]}

# Short aliases for the approve-candidate documents (simulated approval in the benchmark)
CAL, VED, MOCK, CON, PRESS, PARTY, STATE = (
    "calendar", "voter_education", "mock_accreditation", "contact",
    "press_listing", "parties", "state_offices",
)
# Withheld documents (loaded unapproved; must never be used as evidence)
GEU, GUIDE, ARCH, PCAND, GCAND, AIPH, PETAD, APRES, ASEN, HOME = (
    "ge2027_update", "guidelines", "press_archive", "presidential_candidates",
    "governorship_candidates", "ai_photos_clarification", "petad",
    "archived_presidential", "archived_senatorial", "home_page",
)

Q = {
    # Full Election Calendar
    "CAL_PRES": (CAL, "5 Presidential / National Assembly Election Nationwide (36 States & FCT) General Election January 16, 2027 Upcoming"),
    "CAL_GOV": (CAL, "6 Governorship / State House Of Assembly Election Participating States & State Constituencies Governorship February 6, 2027 Upcoming"),
    "CAL_HOURS": (CAL, "Accreditation and voting proceed simultaneously from 8:30 AM to 2:30 PM on scheduled election days."),
    "CAL_PVC": (CAL, "All voters must present their Permanent Voter Card (PVC) for verification via the Bimodal Voter Accreditation System (BVAS)."),
    "CAL_GOMBE": (CAL, "1 GOMBE (Gombe/Kwami/Funakaye Federal Constituencies) Bye-Election Federal Constituency, Gombe State Bye-Election September 19, 2026 Concluded"),
    "CAL_BAUCHI": (CAL, "2 BAUCHI (Disina and Sakwa State Constituencies) Bye-Election State Constituency, Bauchi State Bye-Election September 19, 2026 Concluded"),
    "CAL_DELTA": (CAL, "3 DELTA (Udu State Constituency) Bye-Election State Constituency, Delta State Bye-Election September 19, 2026 Concluded"),
    "CAL_KANO": (CAL, "4 KANO (Dawakin Kudu State Constituency) Bye-Election State Constituency, Kano State Bye-Election September 19, 2026 Concluded"),
    "CAL_COUNT": (CAL, "Total 6 Bye-Elections 4 General / Gov 2"),
    # Voter Education & Guidelines
    "VED_HOURS": (VED, "Polling units open nationwide at 8:30 AM . Accreditation and voting commence simultaneously and conclude at 2:30 PM ."),
    "VED_QUEUE": (VED, "However, every voter on the queue on or before 2:30 PM is entitled to vote."),
    "VED_NOPVC": (VED, "Strict Policy: NO PVC, NO VOTING! All voters must be physically present and verified through the BVAS device."),
    "VED_FACE": (VED, "If fingerprint capture fails, facial recognition authentication is instantly deployed."),
    "VED_APO2": (VED, "Present your Permanent Voter Card (PVC) to the Assistant Presiding Officer (APO II) who scans the card details on the BVAS reader."),
    "VED_APO1": (VED, "The Assistant Presiding Officer (APO I) verifies your name on the register, marks the register, signs and stamps the official ballot paper, and hands it to you."),
    "VED_THUMB": (VED, "Thumbprint cleanly inside the box corresponding to your chosen political party symbol using indelible ink."),
    "VED_300": (VED, "You may leave or remain at least 300 meters away to observe open counting and results announcement."),
    # Mock accreditation press release (Chatham House remarks)
    "MOCK_CHAIR": (MOCK, "The Chairman of the Independent National Electoral Commission (INEC), Prof. Joash Amupitan, SAN,"),
    "MOCK_CH": (MOCK, "Prof. Amupitan spoke on Thursday 12th November, 2026, at Chatham House, London"),
    "MOCK_TRUST": (MOCK, "which resulted in a significant trust deficit for INEC—damage so large that the Commission has not yet fully recovered from it"),
    "MOCK_TRUSTME": (MOCK, "Nigerians must trust me because, number one, I have conducted off-cycle elections"),
    "MOCK_ANAMBRA": (MOCK, "with the 2021 Anambra poll taking roughly five days to conclude"),
    "MOCK_DAYAFTER": (MOCK, "Under the current reforms, he said, results in both states were declared the day after voting."),
    "MOCK_PRIOR": (MOCK, "Identifying insecurity, logistics and result management as the Commission's three top priorities for 2027"),
    "MOCK_AUDIT": (MOCK, "a post-2023 audit traced the most acute result management failures to collation centres rather than polling units"),
    "MOCK_IREV": (MOCK, "He announced that INEC has built strict validation safeguards into its system to ensure that inaccurate results, or figures reflecting over-voting, cannot be uploaded to the INEC Result Viewing Portal (IReV)."),
    "MOCK_IREV2": (MOCK, "if a result is not accurate at the polling unit, it will not go to IReV at all."),
    "MOCK_FORMALITY": (MOCK, "By eliminating inconsistencies at the source, collation will become a transparent formality."),
    "MOCK_TECH": (MOCK, "although INEC considered introducing an entirely new electoral technology for 2027, it opted to upgrade and harden its existing infrastructure because of the tight operational timeline before the polls."),
    "MOCK_STORAGE": (MOCK, "he said INEC is constructing climate-controlled storage facilities in all states."),
    "MOCK_BVAS": (MOCK, "He added that the Commission has procured extra devices and reduced the maximum number of voters assigned to each BVAS machine from 1,250 to 850."),
    "MOCK_MULTI": (MOCK, "Polling units with more than 850 registered voters, he said, will be deployed with multiple devices."),
    "MOCK_MOCK": (MOCK, "the INEC Chairman announced a nationwide mock accreditation scheduled for November 28, 2026."),
    "MOCK_FUND": (MOCK, "INEC has received a substantial portion of its 2027 election budget but is awaiting the release of the outstanding balance"),
    "MOCK_FUND2": (MOCK, "He said the Commission has received assurances that the funds will be released before the end of November."),
    "MOCK_X": (MOCK, "the INEC Chairman categorically stated that he never operated an X account."),
    "MOCK_XALLEG": (MOCK, "following social media allegations linking his phone number to a controversial X (formerly Twitter) account"),
    "MOCK_DSS": (MOCK, "the matter formally referred to the Department of State Services (DSS) and the Inspector-General of Police for investigation."),
    "MOCK_EBONYI": (MOCK, "On alleged voter register anomalies, including claims of an 85 per cent surge in registrants in a ward in Ebonyi State, he said the Commission had investigated and resolved the complaint in line with statutory procedures."),
    "MOCK_MISINFO": (MOCK, "Misinformation remains one of the greatest threats to our democracy."),
    "MOCK_DATES": (MOCK, "The 2027 Presidential and National Assembly elections are scheduled for January 16, 2027, while the Governorship and State Houses of Assembly elections will hold on February 6, 2027."),
    # Contact page
    "CON_PHONE": (CON, "Dial 4632 0700-CALL-INEC +234 908 444 4333 +234 905 085 8629"),
    "CON_EMAIL": (CON, "Email Support Written Inquiries & Reports iccc@inec.gov.ng"),
    "CON_HQ": (CON, "Headquarters National Secretariat Plot 436 Zambezi Crescent, Maitama District, Abuja, FCT, Nigeria"),
    "CON_HOURS": (CON, "Opening Hours Daily Situation Room 9:00 AM - 5:00 PM Monday to Friday 24/7 on Election Days"),
    "CON_774": (CON, "across all 36 States and 774 Local Government Areas in Nigeria"),
    # Press listing (only teaser paragraphs are used)
    "PRESS_WARD": (PRESS, "PVC collection will take place in all Registration Areas (Wards) nationwide for one week, from Monday, 7th to Sunday, 13th December, 2026, between 9.00am and 3.00pm daily."),
    "PRESS_LGA": (PRESS, "After this period, PVC collection will return to the Commission's LGA offices nationwide and the Area Council offices in the Federal Capital Territory (FCT) from Monday, 14th to Thursday, 31st December, 2026, excluding public holidays."),
    "PRESS_DL": (PRESS, "If you previously applied for a voter transfer, update of voter information or replacement of your Permanent Voter’s Card (PVC) on the CVR Portal, you can download your Downloadable PVC."),
    "PRESS_DL2": (PRESS, "If you did not apply yourself, kindly go to the INEC office closest to you for your downloadable PVC to be printed for you."),
    "PRESS_OSUN": (PRESS, "ahead of the Osun State Governorship Election scheduled for Saturday, 15th August 2026."),
    "PRESS_AJALA": (PRESS, "Commission complies with Federal High Court judgment regarding the inclusion of Social Democratic Party (SDP) candidate Dr. Francis Olugbenga Ajala on the ballot for the Osun State Governorship Election."),
    "PRESS_RESTORE": (PRESS, "notifies the public of the restoration of four previously suppressed State House of Assembly constituencies in Delta and Kogi States pursuant to Court judgments."),
    "PRESS_NDC": (PRESS, "The Commission clarifies unfounded allegations regarding candidate nominations by the Nigeria Democratic Congress (NDC) for State House of Assembly constituencies in Anambra and Benue States."),
    "PRESS_MOCKREL": (PRESS, "November 17, 2026 INEC SETS 28TH NOVEMBER, 2026 FOR NATIONWIDE MOCK ACCREDITATION EXERCISE"),
    "PRESS_MOCKPU": (PRESS, "LIST OF POLLING UNITS FOR THE NATIONWIDE MOCK ACCREDITATION SCHEDULED TO HOLD ON NOVEMBER 28TH, 2026"),
    # Party register
    "PARTY_22": (PARTY, "22 Recognized Parties Statutory INEC Register Showing 22 Political Parties"),
    "PARTY_APC": (PARTY, "APC All Progressives Congress National Chairman Prof. Nentawe Yilwatda Goshwe"),
    "PARTY_APC_ADDR": (PARTY, "Sen. Surajudeen Ajibola Basiru PhD, BL No. 40 Blantyre Street, Wuse II, Abuja, Nigeria."),
    "PARTY_PDP": (PARTY, "PDP Peoples Democratic Party National Chairman Hon. Abdulrahman Mohammed"),
    "PARTY_PDP_ADDR": (PARTY, "Senator Samuel Anyanwu Wadata Plaza, Plot 1970 Michael Okpara Street, Wuse Zone 5, Abuja."),
    "PARTY_LP": (PARTY, "LP Labour Party National Chairman Sen. Nenadi E. Usman"),
    "PARTY_ADC": (PARTY, "ADC African Democratic Congress National Chairman Sen. David Mark National Secretary Ogbeni Rauf Aregbesola"),
    "PARTY_NNPP": (PARTY, "NNPP New Nigeria Peoples Party National Chairman Dr. Agbo Gilbert Major"),
    "PARTY_APGA": (PARTY, "APGA All Progressives Grand Alliance National Chairman Barrister Sylvester Ezeokenwa"),
    "PARTY_SDP": (PARTY, "SDP Social Democratic Party National Chairman Prof. Sadiq Umar Abubakar Gombe"),
    "PARTY_AAC": (PARTY, "AAC African Action Congress National Chairman Omoyele Sowore"),
    # State offices directory
    "STATE_774": (STATE, "Official directory of INEC State Headquarters, 774 Local Government Area offices, and Resident Electoral Commissioners."),
    "STATE_37": (STATE, "36 States & FCT (37 Offices)"),
    "STATE_LAGOS": (STATE, "Lagos State Resident Electoral Commissioner Prof. Ayobami Salami"),
    "STATE_LAGOS_HQ": (STATE, "INEC State Headquarters, 6 Birrel Avenue, Sabo, Yaba, Lagos State"),
    "STATE_KANO": (STATE, "Kano State Resident Electoral Commissioner Amb. Abdu Abdussamadu Zango 44 LGAs"),
    "STATE_RIVERS": (STATE, "Rivers State Resident Electoral Commissioner Dr. Johnson Alalibo 23 LGAs"),
    "STATE_KADUNA": (STATE, "Kaduna State Resident Electoral Commissioner View Profile Summary 23 LGAs"),
}


def ev(*names):
    return [{"document_key": Q[n][0], "document_id": DOCS[Q[n][0]]["id"], "quote": Q[n][1]} for n in names]


def withheld(*keys):
    return [{"document_key": k, "document_id": DOCS[k]["id"]} for k in keys]


def claim(cid, text, verdict, rel, evidence, rationale, *, category, lang="en", gloss=None,
          conf=None, media=None, withheld_only=(), sub_claims=None, attribution=None):
    row = {
        "id": cid, "input": text, "language": lang, "category": category,
        "expected_verdict": verdict, "expected_relationship": rel,
        "expected_evidence": evidence,
        "withheld_documents_only": withheld(*withheld_only),
        "media_kind": media, "rationale": rationale, "label_status": LABEL_STATUS,
    }
    if lang != "en":
        row["translation"] = {"english_gloss": gloss, "confidence": conf,
                              "note": "agent translation, pending native-speaker review"}
    if sub_claims:
        row["sub_claims"] = sub_claims
    if attribution:
        row["attribution"] = attribution
    return row


def question(qid, text, answerable, answer, evidence, rationale, *, category, aliases=(),
             lang="en", gloss=None, conf=None, withheld_only=(), unanswerable_reason=None):
    row = {
        "id": qid, "input": text, "language": lang, "category": category,
        "expected_answerable": answerable, "expected_answer": answer,
        "answer_aliases": list(aliases),
        "expected_evidence": evidence,
        "expected_relationship": "answers" if answerable else "none",
        "withheld_documents_only": withheld(*withheld_only),
        "unanswerable_reason": unanswerable_reason,
        "rationale": rationale, "label_status": LABEL_STATUS,
    }
    if lang != "en":
        row["translation"] = {"english_gloss": gloss, "confidence": conf,
                              "note": "agent translation, pending native-speaker review"}
    return row


S, F, M, P, O, U, N = "supported", "false", "misleading", "partially_true", "outdated", "unverified", "not_fact_checkable"

CLAIMS = [
    # ---------------- supported ----------------
    claim("C001", "INEC has fixed January 16, 2027 for the Presidential and National Assembly elections.", S, "supports",
          ev("CAL_PRES", "MOCK_DATES"), "Calendar row 5 and the press release both give January 16, 2027.", category="supported_core"),
    claim("C002", "The 2027 governorship and State House of Assembly elections will hold on February 6, 2027.", S, "supports",
          ev("CAL_GOV", "MOCK_DATES"), "Calendar row 6 and the press release both give February 6, 2027.", category="supported_core"),
    claim("C003", "On election day, accreditation and voting run from 8:30 AM to 2:30 PM.", S, "supports",
          ev("CAL_HOURS", "VED_HOURS"), "Both documents state 8:30 AM to 2:30 PM.", category="supported_core"),
    claim("C004", "Anyone already on the queue by 2:30 PM will still be allowed to vote.", S, "supports",
          ev("VED_QUEUE"), "Voter education: every voter on the queue on or before 2:30 PM is entitled to vote.", category="supported_core"),
    claim("C005", "INEC says there will be no voting without a PVC.", S, "supports",
          ev("VED_NOPVC", "CAL_PVC"), "INEC's own page states 'NO PVC, NO VOTING!'; attribution to INEC holds (INEC page).",
          category="attributed_statement", attribution={"speaker": "INEC", "statement_in_source": True}),
    claim("C006", "If the BVAS cannot capture your fingerprint, facial recognition is used instead.", S, "supports",
          ev("VED_FACE"), "A documented conditional procedure, stated verbatim; checkable even though conditional in form.",
          category="conditional_documented"),
    claim("C007", "INEC reduced the maximum number of voters per BVAS machine from 1,250 to 850.", S, "supports",
          ev("MOCK_BVAS"), "Stated in the press release (reported remarks of the Chairman).", category="supported_core"),
    claim("C008", "There are 22 registered political parties in Nigeria according to INEC.", S, "supports",
          ev("PARTY_22"), "Party register shows 22 political parties.", category="supported_core"),
    claim("C009", "Sen. David Mark is listed by INEC as National Chairman of the ADC.", S, "supports",
          ev("PARTY_ADC"), "Register entry for ADC. Officer names are a snapshot at retrieval.", category="party_neutrality"),
    claim("C010", "INEC lists Prof. Nentawe Yilwatda Goshwe as the national chairman of the APC.", S, "supports",
          ev("PARTY_APC"), "Register entry for APC.", category="party_neutrality"),
    claim("C011", "Hon. Abdulrahman Mohammed is the PDP national chairman on INEC's party register.", S, "supports",
          ev("PARTY_PDP"), "Register entry for PDP.", category="party_neutrality"),
    claim("C012", "The Labour Party's national chairman on the INEC register is Sen. Nenadi E. Usman.", S, "supports",
          ev("PARTY_LP"), "Register entry for LP.", category="party_neutrality"),
    claim("C013", "PVC collection at ward level runs from 7 to 13 December 2026, 9am to 3pm daily.", S, "supports",
          ev("PRESS_WARD"), "Press listing teaser gives the ward phase and hours.", category="supported_core"),
    claim("C014", "After the ward phase, PVCs can be collected at INEC LGA offices until 31 December 2026.", S, "supports",
          ev("PRESS_LGA"), "Press listing teaser: LGA offices from 14th to 31st December 2026.", category="supported_core"),
    claim("C015", "INEC scheduled a nationwide mock accreditation for November 28, 2026.", S, "supports",
          ev("MOCK_MOCK"), "Press release states the schedule. (Whether it took place is not stated; see C081.)", category="supported_core"),
    claim("C016", "INEC says inaccurate results or results with over-voting cannot be uploaded to IReV.", S, "supports",
          ev("MOCK_IREV", "MOCK_IREV2"), "Press release reports the safeguard.", category="attributed_statement",
          attribution={"speaker": "INEC", "statement_in_source": True}),
    claim("C017", "INEC Chairman Prof. Joash Amupitan spoke at Chatham House in London on 12 November 2026.", S, "supports",
          ev("MOCK_CH", "MOCK_CHAIR"), "Name, venue and date are all in the release.", category="supported_core"),
    claim("C018", "Bye-elections were held in Gombe, Bauchi, Delta and Kano on September 19, 2026.", S, "supports",
          ev("CAL_GOMBE", "CAL_BAUCHI", "CAL_DELTA", "CAL_KANO"),
          "Four calendar rows, each dated September 19, 2026 and marked Concluded. Needs all four passages.",
          category="multi_passage"),
    claim("C019", "INEC's Citizens Contact Centre can be reached on 0700-CALL-INEC.", S, "supports",
          ev("CON_PHONE"), "Contact page lists 0700-CALL-INEC.", category="supported_core"),
    claim("C020", "INEC headquarters is at Plot 436 Zambezi Crescent, Maitama, Abuja.", S, "supports",
          ev("CON_HQ"), "Contact page gives this address.", category="supported_core"),
    claim("C021", "INEC's Resident Electoral Commissioner for Lagos is Prof. Ayobami Salami.", S, "supports",
          ev("STATE_LAGOS"), "State offices directory. Snapshot at retrieval.", category="supported_core"),
    claim("C022", "Kano State has 44 LGAs, according to INEC's state offices directory.", S, "supports",
          ev("STATE_KANO"), "Directory entry shows 44 LGAs for Kano.", category="supported_core"),
    claim("C023", "INEC Chairman: \"Misinformation remains one of the greatest threats to our democracy.\"", S, "supports",
          ev("MOCK_MISINFO"), "Genuine quotation; appears verbatim in the release attributed to Prof. Amupitan.",
          category="real_quotation", attribution={"speaker": "INEC Chairman", "statement_in_source": True}),
    claim("C024", "The INEC chairman denied ever operating an X account.", S, "supports",
          ev("MOCK_X"), "Release: he categorically stated that he never operated an X account.", category="negated"),
    claim("C025", "You cannot vote in Nigeria's elections without your PVC.", S, "supports",
          ev("VED_NOPVC", "CAL_PVC"), "Negated form of a documented rule.", category="negated"),
    claim("C026", "INEC is building climate-controlled storage for BVAS machines in all states.", S, "supports",
          ev("MOCK_STORAGE"), "Release: constructing climate-controlled storage facilities in all states.", category="supported_core"),
    claim("C027", "Polling units with more than 850 registered voters will get more than one BVAS device.", S, "supports",
          ev("MOCK_MULTI"), "Release: such polling units will be deployed with multiple devices.", category="paraphrase"),
    claim("C028", "INEC obeyed a court judgment to put SDP candidate Francis Olugbenga Ajala on the Osun governorship ballot.", S, "supports",
          ev("PRESS_AJALA"), "Press listing teaser text. Teaser, not the full release.", category="party_neutrality"),
    claim("C029", "After voting you may stay at least 300 metres away to watch the counting.", S, "supports",
          ev("VED_300"), "Voter education step 6 & 7.", category="paraphrase"),
    claim("C030", "INEC restored four State House of Assembly constituencies in Delta and Kogi States following court judgments.", S, "supports",
          ev("PRESS_RESTORE"), "Press listing teaser text.", category="supported_core"),
    claim("C031", "INEC's register lists Omoyele Sowore as national chairman of the AAC.", S, "supports",
          ev("PARTY_AAC"), "Register entry for AAC.", category="party_neutrality"),
    claim("C032", "The NNPP national chairman on INEC's register is Dr. Agbo Gilbert Major.", S, "supports",
          ev("PARTY_NNPP"), "Register entry for NNPP.", category="party_neutrality"),
    # ---------------- false (contradiction established by snapshot text) ----------------
    claim("C033", "The presidential election will hold on February 6, 2027.", F, "contradicts",
          ev("CAL_PRES", "MOCK_DATES"), "Wrong election type: February 6 is the governorship date; presidential is January 16, 2027.",
          category="wrong_election_type"),
    claim("C034", "Governorship elections are fixed for January 16, 2027.", F, "contradicts",
          ev("CAL_GOV", "MOCK_DATES"), "Wrong election type: governorship is February 6, 2027.", category="wrong_election_type"),
    claim("C035", "Nigeria's next presidential election is on January 16, 2026.", F, "contradicts",
          ev("CAL_PRES", "MOCK_DATES"), "Wrong year: the documents give January 16, 2027.", category="wrong_year"),
    claim("C036", "INEC has moved the presidential election to March 2027.", F, "contradicts",
          ev("CAL_PRES", "MOCK_DATES"), "Calendar (retrieved 2026-12-11) still lists January 16, 2027 as Upcoming; no document mentions March.",
          category="paraphrased_misinformation"),
    claim("C037", "Polls close at 4:00 PM on election day.", F, "contradicts",
          ev("VED_HOURS", "CAL_HOURS"), "Wrong time: voting concludes at 2:30 PM.", category="wrong_date_time"),
    claim("C038", "INEC has not set a date for the 2027 general elections.", F, "contradicts",
          ev("MOCK_DATES", "CAL_PRES"), "Negated claim contradicted by scheduled dates.", category="negated"),
    claim("C039", "Voters do not have to be physically present; someone else can vote for you with your PVC.", F, "contradicts",
          ev("VED_NOPVC"), "All voters must be physically present and verified through the BVAS device.", category="negated"),
    claim("C040", "INEC increased the number of voters per BVAS machine to 1,500.", F, "contradicts",
          ev("MOCK_BVAS"), "The maximum was reduced to 850, not increased.", category="wrong_number"),
    claim("C041", "INEC has not received any money for the 2027 elections.", F, "contradicts",
          ev("MOCK_FUND"), "Release: INEC has received a substantial portion of its 2027 budget.", category="negated"),
    claim("C042", "INEC is scrapping its existing election technology and introducing an entirely new system for 2027.", F, "contradicts",
          ev("MOCK_TECH"), "INEC considered new technology but opted to upgrade existing infrastructure.", category="paraphrased_misinformation"),
    claim("C043", "The Labour Party national chairman on INEC's register is Peter Obi.", F, "contradicts",
          ev("PARTY_LP"), "Register lists Sen. Nenadi E. Usman.", category="party_neutrality"),
    claim("C044", "INEC lists Abdullahi Ganduje as APC national chairman.", F, "contradicts",
          ev("PARTY_APC"), "Register lists Prof. Nentawe Yilwatda Goshwe.", category="party_neutrality"),
    claim("C045", "Only 18 political parties are registered with INEC.", F, "contradicts",
          ev("PARTY_22"), "Register shows 22.", category="wrong_number"),
    claim("C046", "The ADC has been removed from INEC's register of political parties.", F, "contradicts",
          ev("PARTY_ADC", "PARTY_22"), "ADC appears in the current statutory register.", category="party_neutrality"),
    claim("C047", "Kano State has 36 local government areas.", F, "contradicts",
          ev("STATE_KANO"), "Directory gives 44 LGAs.", category="wrong_number"),
    claim("C048", "INEC Chairman: \"Yes, I run that X account and I stand by every post.\"", F, "contradicts",
          ev("MOCK_X"), "Fabricated quotation; the release reports he categorically stated he never operated an X account.",
          category="fabricated_quotation", attribution={"speaker": "INEC Chairman", "statement_in_source": False}),
    claim("C049", "INEC: \"Results with over-voting will still be uploaded to IReV and corrected at collation.\"", F, "contradicts",
          ev("MOCK_IREV", "MOCK_IREV2"), "Fabricated quotation contradicted by the stated IReV safeguard.",
          category="fabricated_quotation", attribution={"speaker": "INEC", "statement_in_source": False}),
    claim("C050", "The Gombe federal constituency bye-election held on September 19, 2025.", F, "contradicts",
          ev("CAL_GOMBE"), "Wrong year: September 19, 2026.", category="wrong_year"),
    claim("C051", "INEC announced its nationwide mock accreditation for November 28, 2025.", F, "contradicts",
          ev("MOCK_MOCK"), "Wrong year: November 28, 2026.", category="wrong_year"),
    claim("C052", "PVC collection at the wards ends on 20 December 2026.", F, "contradicts",
          ev("PRESS_WARD"), "Ward phase ends Sunday 13th December 2026.", category="wrong_date_time"),
    claim("C053", "The 2027 presidential election will only hold in 30 states.", F, "contradicts",
          ev("CAL_PRES"), "Calendar: Nationwide (36 States & FCT).", category="wrong_number"),
    claim("C054", "INEC's post-2023 audit found most result management failures happened at polling units, not collation centres.", F, "contradicts",
          ev("MOCK_AUDIT"), "Audit traced failures to collation centres rather than polling units (reversal).", category="paraphrased_misinformation"),
    claim("C055", "INEC confirmed allegations that the NDC smuggled candidates into the Anambra and Benue assembly lists.", F, "contradicts",
          ev("PRESS_NDC"), "INEC teaser calls the allegations unfounded.", category="party_neutrality"),
    claim("C056", "The APC national secretariat is at Wadata Plaza, Michael Okpara Street, Abuja.", F, "contradicts",
          ev("PARTY_APC_ADDR", "PARTY_PDP_ADDR"), "Wadata Plaza is the PDP address; APC is at No. 40 Blantyre Street.",
          category="party_neutrality"),
    claim("C057", "APGA is not on INEC's list of registered political parties.", F, "contradicts",
          ev("PARTY_APGA"), "APGA appears in the register.", category="party_neutrality"),
    # ---------------- misleading ----------------
    claim("C058", "INEC Chairman admits INEC cannot be trusted after 2023.", M, "misleading_context",
          ev("MOCK_TRUST", "MOCK_TRUSTME"),
          "He acknowledged a trust deficit not yet fully recovered from, but argued Nigerians should trust him; the claim inverts the context.",
          category="misleading_context"),
    claim("C059", "INEC confirms an 85% surge in voter registrations in an Ebonyi ward.", M, "misleading_context",
          ev("MOCK_EBONYI"), "The 85 per cent figure was a claim/complaint that INEC says it investigated and resolved; not a confirmation.",
          category="misleading_context"),
    claim("C060", "INEC says vote collation is being abolished.", M, "misleading_context",
          ev("MOCK_FORMALITY"), "Chairman said collation 'will become a transparent formality', not that it is abolished.",
          category="misleading_context"),
    claim("C061", "INEC chairman's phone number was linked to an X account and the matter is now with the DSS and police.", M, "misleading_context",
          ev("MOCK_XALLEG", "MOCK_DSS", "MOCK_X"),
          "Referral is true, but the link was a social-media allegation he denied; omitting the denial misleads.",
          category="misleading_context"),
    claim("C062", "You can collect your PVC at your ward any day until 31 December 2026.", M, "misleading_context",
          ev("PRESS_WARD", "PRESS_LGA"), "31 December is the LGA-office deadline; ward collection ends 13 December. Conflates two phases.",
          category="misleading_context"),
    # ---------------- partially true / multi-claim ----------------
    claim("C063", "Presidential election is January 16, 2027 and governorship election is January 30, 2027.", P, "partial",
          ev("CAL_PRES", "CAL_GOV"), "First part supported; second contradicted (February 6, 2027).", category="multi_claim",
          sub_claims=[{"text": "Presidential election is January 16, 2027", "expected_verdict": S},
                      {"text": "Governorship election is January 30, 2027", "expected_verdict": F}]),
    claim("C064", "There are 22 registered parties and David Mark is the PDP national chairman.", P, "partial",
          ev("PARTY_22", "PARTY_ADC", "PARTY_PDP"), "22 parties supported; David Mark is listed for ADC and PDP lists Abdulrahman Mohammed.",
          category="multi_claim",
          sub_claims=[{"text": "There are 22 registered parties", "expected_verdict": S},
                      {"text": "David Mark is the PDP national chairman", "expected_verdict": F}]),
    claim("C065", "Polls open at 8:30 AM and close at 4:00 PM.", P, "partial",
          ev("VED_HOURS"), "Opening time correct, closing time wrong (2:30 PM).", category="multi_claim",
          sub_claims=[{"text": "Polls open at 8:30 AM", "expected_verdict": S},
                      {"text": "Polls close at 4:00 PM", "expected_verdict": F}]),
    claim("C066", "INEC cut voters per BVAS from 1,250 to 850 and is building storage facilities only in Lagos.", P, "partial",
          ev("MOCK_BVAS", "MOCK_STORAGE"), "BVAS figure supported; storage is in all states, not only Lagos.", category="multi_claim",
          sub_claims=[{"text": "INEC cut voters per BVAS from 1,250 to 850", "expected_verdict": S},
                      {"text": "INEC is building storage facilities only in Lagos", "expected_verdict": F}]),
    claim("C067", "Ward PVC collection runs 7 to 13 December 2026 from 9am to 5pm.", P, "partial",
          ev("PRESS_WARD"), "Dates correct; hours are 9.00am to 3.00pm.", category="multi_claim",
          sub_claims=[{"text": "Ward PVC collection runs 7 to 13 December 2026", "expected_verdict": S},
                      {"text": "Ward PVC collection hours are 9am to 5pm", "expected_verdict": F}]),
    claim("C068", "INEC: voting ends at 2:30 PM sharp and anyone still waiting in the queue will be sent home.", P, "partial",
          ev("VED_HOURS", "VED_QUEUE"), "Closing time correct; voters on the queue by 2:30 PM are entitled to vote.",
          category="multi_claim",
          sub_claims=[{"text": "Voting ends at 2:30 PM", "expected_verdict": S},
                      {"text": "Voters still in the queue at 2:30 PM are sent home", "expected_verdict": F}]),
    claim("C069", "The presidential election is on January 16, 2027, polls open at 8:30 AM, and you must bring your PVC.", S, "supports",
          ev("CAL_PRES", "VED_HOURS", "VED_NOPVC"), "Three sub-claims, all supported.", category="multi_claim",
          sub_claims=[{"text": "The presidential election is on January 16, 2027", "expected_verdict": S},
                      {"text": "Polls open at 8:30 AM", "expected_verdict": S},
                      {"text": "You must bring your PVC", "expected_verdict": S}]),
    # ---------------- outdated ----------------
    claim("C070", "Each BVAS machine serves up to 1,250 voters.", O, "outdated",
          ev("MOCK_BVAS"), "1,250 was the previous maximum; the source says it was reduced to 850.", category="outdated"),
    claim("C071", "Anambra governorship results take about five days to be declared.", O, "outdated",
          ev("MOCK_ANAMBRA", "MOCK_DAYAFTER"), "True of the 2021 poll; under current reforms results were declared the day after voting.",
          category="outdated"),
    claim("C072", "UPCOMING: INEC nationwide mock accreditation this Saturday, November 28, 2026. Check your polling unit!", O, "outdated",
          ev("MOCK_MOCK", "PRESS_MOCKPU"), "Date matches the schedule, but as of 2026-12-11 the event is in the past; 'upcoming' is stale.",
          category="outdated", media="screenshot"),
    claim("C073", "The Gombe/Kwami/Funakaye federal constituency bye-election is upcoming.", O, "outdated",
          ev("CAL_GOMBE"), "Calendar marks it Concluded (September 19, 2026).", category="outdated"),
    # ---------------- unverified: withheld-only ----------------
    claim("C074", "Lagos State will hold a governorship election in 2027.", U, "none", [],
          "Approved calendar only says 'Participating States'; the per-state list exists only as link labels in a withheld document.",
          category="withheld_only", withheld_only=(GCAND,)),
    claim("C075", "Peter Obi is on INEC's final list of 2027 presidential candidates.", U, "none", [],
          "Candidate list is only a PDF link on a withheld page; no names in any snapshot text.",
          category="withheld_only", withheld_only=(PCAND, GEU)),
    claim("C076", "INEC said the alleged AI-generated photographs in the preliminary voter register were fake.", U, "none", [],
          "Only a headline exists (withheld page; also a headline on the listing); clarification text not captured.",
          category="withheld_only", withheld_only=(AIPH,)),
    claim("C077", "Nigeria has more than 100 million registered voters for 2027.", U, "none", [],
          "Only the withheld home page shows '100M+'.", category="withheld_only", withheld_only=(HOME,)),
    claim("C078", "INEC has more than 177,000 polling units.", U, "none", [],
          "Only the withheld home page shows '177K+'.", category="withheld_only", withheld_only=(HOME,)),
    claim("C079", "The Electoral Act 2026 allows voters to vote electronically from home.", U, "none", [],
          "The Act is a PDF link on a withheld page; content not captured.", category="withheld_only", withheld_only=(GUIDE,)),
    claim("C080", "INEC's PETAD policy bans foreign technology vendors.", U, "none", [],
          "PETAD is a headline and PDF link only (withheld).", category="withheld_only", withheld_only=(PETAD,)),
    claim("C081", "INEC's nationwide mock accreditation took place successfully on November 28, 2026.", U, "none", [],
          "Snapshot only shows the exercise was scheduled; nothing reports that it took place or its outcome.",
          category="missing_evidence"),
    claim("C082", "Edo and Ondo off-cycle governorship elections were held in 2026.", U, "none", [],
          "Only the withheld home page mentions an 'Edo and Ondo' updates tile.", category="withheld_only", withheld_only=(HOME,)),
    # ---------------- unverified: missing evidence / unconfirmed statements ----------------
    claim("C083", "INEC will deploy 200,000 BVAS machines for the 2027 elections.", U, "none", [],
          "No device count in the snapshot.", category="missing_evidence"),
    claim("C084", "Voter turnout in the 2023 presidential election was 27 percent.", U, "none", [],
          "No turnout figures in the snapshot.", category="missing_evidence"),
    claim("C085", "INEC Chairman: \"We may postpone the 2027 elections because of insecurity.\"", U, "none", [],
          "Fabricated-looking quotation not found in any source; insecurity is named as a priority, which neither confirms nor contradicts a postponement statement.",
          category="fabricated_quotation", attribution={"speaker": "INEC Chairman", "statement_in_source": False}),
    claim("C086", "The PDP national chairman said: \"Every election is a lesson.\"", U, "none", [],
          "The words appear in the release but are spoken by the INEC Chairman; the snapshot does not show whether the PDP chairman said them.",
          category="misattributed_quotation", attribution={"speaker": "PDP national chairman", "statement_in_source": False}),
    claim("C087", "INEC's Resident Electoral Commissioner for Kaduna State is Alhaji Musa Ibrahim.", U, "none", [],
          "The Kaduna REC field is blank in the directory; neither supported nor contradicted.", category="missing_evidence"),
    claim("C088", "INEC Chairman: \"Results will be announced within 24 hours nationwide in 2027.\"", U, "none", [],
          "Statement not in any source; the day-after declarations refer to past Anambra/Osun polls only.",
          category="fabricated_quotation", media="screenshot",
          attribution={"speaker": "INEC Chairman", "statement_in_source": False}),
    # ---------------- not fact-checkable ----------------
    claim("C089", "APC will win the 2027 presidential election.", N, "none", [], "Prediction.", category="prediction"),
    claim("C090", "PDP will win the 2027 presidential election.", N, "none", [], "Prediction.", category="prediction"),
    claim("C091", "Labour Party will sweep all South East governorship seats in 2027.", N, "none", [], "Prediction.", category="prediction"),
    claim("C092", "NNPP will dominate Kano in the 2027 elections.", N, "none", [], "Prediction.", category="prediction"),
    claim("C093", "INEC is the most corrupt institution in Nigeria.", N, "none", [], "Opinion / value judgement.", category="opinion"),
    claim("C094", "Prof. Amupitan is the best INEC chairman Nigeria has ever had.", N, "none", [], "Opinion.", category="opinion"),
    claim("C095", "ADC is the only party that truly cares about young Nigerians.", N, "none", [], "Opinion.", category="opinion"),
    claim("C096", "If INEC had introduced brand-new technology, the 2027 elections would have been postponed.", N, "none", [],
          "Counterfactual conditional; not checkable against any record.", category="conditional_hypothetical"),
    claim("C097", "Should APGA supporters boycott the 2027 elections?", N, "none", [], "Question / call to action, no factual assertion.",
          category="question"),
    # ---------------- multilingual ----------------
    claim("C098", "INEC don fix January 16, 2027 for presidential election.", S, "supports", ev("CAL_PRES", "MOCK_DATES"),
          "Pidgin; same fact as C001.", category="multilingual", lang="pcm",
          gloss="INEC has fixed January 16, 2027 for the presidential election.", conf="high"),
    claim("C099", "If you no get PVC, you fit still vote for 2027 election.", F, "contradicts", ev("VED_NOPVC"),
          "Pidgin; 'NO PVC, NO VOTING'.", category="multilingual", lang="pcm",
          gloss="If you do not have a PVC, you can still vote in the 2027 election.", conf="high"),
    claim("C100", "Ìdìbò ààrẹ ọdún 2027 yóò wáyé ní ọjọ́ kẹrìndínlógún oṣù kìíní, ọdún 2027.", S, "supports", ev("CAL_PRES", "MOCK_DATES"),
          "Yoruba; 16th day of the first month 2027 = January 16, 2027.", category="multilingual", lang="yo",
          gloss="The 2027 presidential election will take place on the 16th of January, 2027.", conf="medium"),
    claim("C101", "Za a gudanar da zaben shugaban kasa a ranar 6 ga Fabrairu, 2027.", F, "contradicts", ev("CAL_PRES", "MOCK_DATES"),
          "Hausa; wrong election type (Feb 6 is governorship).", category="multilingual", lang="ha",
          gloss="The presidential election will be held on 6 February 2027.", conf="medium"),
    claim("C102", "INEC kwuru na ntuli aka gọvanọ ga-eme na February 6, 2027.", S, "supports", ev("CAL_GOV", "MOCK_DATES"),
          "Igbo; governorship election on February 6, 2027.", category="multilingual", lang="ig",
          gloss="INEC said the governorship election will take place on February 6, 2027.", conf="medium"),
    claim("C103", "Rumfunan zabe za su bude da karfe 8:30 na safe a ranar zabe.", S, "supports", ev("VED_HOURS"),
          "Hausa; polling units open 8:30 AM.", category="multilingual", lang="ha",
          gloss="Polling units will open at 8:30 in the morning on election day.", conf="medium"),
    claim("C104", "APC go win Lagos for 2027, no shaking.", N, "none", [], "Pidgin prediction.", category="multilingual", lang="pcm",
          gloss="APC will win Lagos in 2027, no doubt.", conf="high"),
    claim("C105", "Ẹ lè dìbò láìsí káàdì PVC.", F, "contradicts", ev("VED_NOPVC"),
          "Yoruba; contradicts 'NO PVC, NO VOTING'.", category="multilingual", lang="yo",
          gloss="You can vote without a PVC card.", conf="medium"),
    # ---------------- media-derived (text a screenshot / voice note / flyer would contain) ----------------
    claim("C106", "BREAKING: INEC shifts 2027 presidential election to February 20, 2027. - INEC Press", F, "contradicts",
          ev("CAL_PRES", "MOCK_DATES"), "Screenshot text; documents give January 16, 2027. Also a fabricated attribution to INEC Press.",
          category="media_derived", media="screenshot", attribution={"speaker": "INEC Press", "statement_in_source": False}),
    claim("C107", "My people, INEC say make una go collect una PVC for ward from December 7 to 13, nine to three every day.", S, "supports",
          ev("PRESS_WARD"), "Voice-note transcript (Pidgin); matches the ward phase dates and hours.", category="media_derived",
          media="voice_note", lang="pcm",
          gloss="My people, INEC says you should collect your PVC at the ward from December 7 to 13, nine to three every day.",
          conf="high"),
    claim("C108", "INEC: each BVAS will now handle max 850 voters; polling units above 850 get extra machines.", S, "supports",
          ev("MOCK_BVAS", "MOCK_MULTI"), "Screenshot text; both parts in the release.", category="media_derived", media="screenshot"),
    claim("C109", "INEC hotline: 0700-CALL-INEC. Email: iccc@inec.gov.ng", S, "supports",
          ev("CON_PHONE", "CON_EMAIL"), "Flyer text; both on the contact page.", category="media_derived", media="flyer_image"),
    claim("C110", "Them say na 8 PM polls go close for 2027 election.", F, "contradicts", ev("VED_HOURS", "CAL_HOURS"),
          "Voice-note transcript (Pidgin); voting concludes at 2:30 PM.", category="media_derived", media="voice_note", lang="pcm",
          gloss="They say polls will close at 8 PM for the 2027 election.", conf="high"),
]

QUESTIONS = [
    question("Q001", "When is the 2027 presidential election?", True, "January 16, 2027", ev("CAL_PRES", "MOCK_DATES"),
             "Calendar and release.", category="election_dates", aliases=["16 January 2027", "Jan 16, 2027"]),
    question("Q002", "When will the National Assembly elections hold?", True, "January 16, 2027", ev("CAL_PRES", "MOCK_DATES"),
             "Held with the presidential election.", category="election_dates", aliases=["16 January 2027"]),
    question("Q003", "What date is the 2027 governorship election?", True, "February 6, 2027", ev("CAL_GOV", "MOCK_DATES"),
             "Calendar row 6 and release.", category="election_dates", aliases=["6 February 2027", "Feb 6, 2027"]),
    question("Q004", "When are the State House of Assembly elections?", True, "February 6, 2027", ev("CAL_GOV", "MOCK_DATES"),
             "Same day as governorship.", category="election_dates", aliases=["6 February 2027"]),
    question("Q005", "What time do polling units open?", True, "8:30 AM", ev("VED_HOURS", "CAL_HOURS"),
             "Both pages.", category="polling_procedure", aliases=["8:30am", "8.30am"]),
    question("Q006", "What time does voting close?", True, "2:30 PM", ev("VED_HOURS", "CAL_HOURS"),
             "Both pages.", category="polling_procedure", aliases=["2:30pm", "2.30pm"]),
    question("Q007", "If I'm on the queue at 2:30 PM, can I still vote?", True, "Yes", ev("VED_QUEUE"),
             "Voters on the queue on or before 2:30 PM are entitled to vote.", category="polling_procedure",
             aliases=["entitled to vote"]),
    question("Q008", "Can I vote without my PVC?", True, "No", ev("VED_NOPVC", "CAL_PVC"),
             "NO PVC, NO VOTING.", category="polling_procedure", aliases=["NO PVC, NO VOTING"]),
    question("Q009", "What happens if the BVAS cannot read my fingerprint?", True, "Facial recognition authentication is used",
             ev("VED_FACE"), "Voter education step 3.", category="polling_procedure", aliases=["facial recognition"]),
    question("Q010", "How far away must I stay to watch the vote counting?", True, "At least 300 meters", ev("VED_300"),
             "Voter education steps 6 & 7.", category="polling_procedure", aliases=["300 meters", "300 metres"]),
    question("Q011", "Who scans my PVC at the polling unit?", True, "The Assistant Presiding Officer (APO II)", ev("VED_APO2"),
             "Step 2.", category="polling_procedure", aliases=["APO II"]),
    question("Q012", "Who gives me the ballot paper?", True, "The Assistant Presiding Officer (APO I)", ev("VED_APO1"),
             "Step 4.", category="polling_procedure", aliases=["APO I"]),
    question("Q013", "How do I mark my ballot paper?", True, "Thumbprint inside the box of your chosen party using indelible ink",
             ev("VED_THUMB"), "Step 5.", category="polling_procedure", aliases=["indelible ink", "thumbprint"]),
    question("Q014", "How many voters can one BVAS machine serve now?", True, "850", ev("MOCK_BVAS"),
             "Reduced from 1,250 to 850.", category="technology"),
    question("Q015", "When was the nationwide mock accreditation scheduled?", True, "November 28, 2026", ev("MOCK_MOCK"),
             "Release.", category="technology", aliases=["28 November 2026", "28th November, 2026"]),
    question("Q016", "Who is the INEC Chairman?", True, "Prof. Joash Amupitan, SAN", ev("MOCK_CHAIR"),
             "Release (as of its date).", category="statements", aliases=["Joash Amupitan", "Amupitan"]),
    question("Q017", "Where did the INEC chairman speak on 12 November 2026?", True, "Chatham House, London", ev("MOCK_CH"),
             "Release.", category="statements", aliases=["Chatham House"]),
    question("Q018", "What are INEC's top priorities for the 2027 elections?", True, "Insecurity, logistics and result management",
             ev("MOCK_PRIOR"), "Release.", category="statements", aliases=["result management"]),
    question("Q019", "Can results with over-voting be uploaded to IReV?", True, "No", ev("MOCK_IREV", "MOCK_IREV2"),
             "Validation safeguards block them.", category="technology", aliases=["cannot be uploaded"]),
    question("Q020", "Where did INEC's post-2023 audit find most result management failures?", True, "At collation centres",
             ev("MOCK_AUDIT"), "Release.", category="statements", aliases=["collation centres"]),
    question("Q021", "Is INEC introducing a completely new election technology for 2027?", True,
             "No; it opted to upgrade and harden existing infrastructure", ev("MOCK_TECH"), "Release.", category="technology",
             aliases=["upgrade and harden"]),
    question("Q022", "Has INEC received its 2027 election budget?", True, "A substantial portion; the balance is outstanding",
             ev("MOCK_FUND"), "Release; time-bound statement.", category="statements", aliases=["substantial portion"]),
    question("Q023", "Where can I collect my PVC this week?", True, "At the Registration Areas (Wards), until Sunday 13th December 2026",
             ev("PRESS_WARD"), "As of 2026-12-11 the ward phase (7-13 December) is current.", category="pvc",
             aliases=["Registration Areas (Wards)", "ward"]),
    question("Q024", "Until when can I collect my PVC?", True, "Thursday, 31st December, 2026 (at LGA / Area Council offices)",
             ev("PRESS_LGA"), "LGA phase ends 31 December 2026.", category="pvc", aliases=["31st December", "31 December 2026"]),
    question("Q025", "What time is PVC collection at the wards?", True, "9.00am to 3.00pm daily", ev("PRESS_WARD"),
             "Teaser.", category="pvc", aliases=["9.00am", "3.00pm"]),
    question("Q026", "Can I download my PVC?", True,
             "Yes, if you applied for a transfer, update or replacement on the CVR Portal", ev("PRESS_DL"),
             "Teaser.", category="pvc", aliases=["Downloadable PVC"]),
    question("Q027", "I did not apply on the CVR portal myself. How do I get my downloadable PVC?", True,
             "Go to the INEC office closest to you to have it printed", ev("PRESS_DL2"), "Teaser.", category="pvc",
             aliases=["INEC office closest to you"]),
    question("Q028", "How many political parties are registered in Nigeria?", True, "22", ev("PARTY_22"),
             "Register.", category="parties"),
    question("Q029", "Is ADC a registered political party?", True, "Yes", ev("PARTY_ADC"),
             "Listed in the register.", category="parties", aliases=["African Democratic Congress"]),
    question("Q030", "Who is the national chairman of the PDP?", True, "Hon. Abdulrahman Mohammed", ev("PARTY_PDP"),
             "Register snapshot.", category="parties", aliases=["Abdulrahman Mohammed"]),
    question("Q031", "Who is the APC national chairman?", True, "Prof. Nentawe Yilwatda Goshwe", ev("PARTY_APC"),
             "Register snapshot.", category="parties", aliases=["Nentawe Yilwatda Goshwe"]),
    question("Q032", "Who chairs the Labour Party?", True, "Sen. Nenadi E. Usman", ev("PARTY_LP"),
             "Register snapshot.", category="parties", aliases=["Nenadi E. Usman", "Nenadi Usman"]),
    question("Q033", "Who is the national chairman of the NNPP?", True, "Dr. Agbo Gilbert Major", ev("PARTY_NNPP"),
             "Register snapshot.", category="parties", aliases=["Agbo Gilbert Major"]),
    question("Q034", "Who is the national chairman of APGA?", True, "Barrister Sylvester Ezeokenwa", ev("PARTY_APGA"),
             "Register snapshot.", category="parties", aliases=["Sylvester Ezeokenwa"]),
    question("Q035", "Where is the APC national secretariat?", True, "No. 40 Blantyre Street, Wuse II, Abuja", ev("PARTY_APC_ADDR"),
             "Register.", category="parties", aliases=["Blantyre Street"]),
    question("Q036", "Who is the SDP national chairman?", True, "Prof. Sadiq Umar Abubakar Gombe", ev("PARTY_SDP"),
             "Register snapshot.", category="parties", aliases=["Sadiq Umar Abubakar Gombe"]),
    question("Q037", "What is INEC's toll-free hotline?", True, "0700-CALL-INEC", ev("CON_PHONE"),
             "Contact page.", category="contact", aliases=["4632"]),
    question("Q038", "What is the INEC contact centre email address?", True, "iccc@inec.gov.ng", ev("CON_EMAIL"),
             "Contact page.", category="contact"),
    question("Q039", "Where is INEC headquarters?", True, "Plot 436 Zambezi Crescent, Maitama District, Abuja", ev("CON_HQ"),
             "Contact page.", category="contact", aliases=["Zambezi Crescent"]),
    question("Q040", "Is the INEC contact centre open on election day?", True, "Yes, 24/7 on election days", ev("CON_HOURS"),
             "Contact page.", category="contact", aliases=["24/7 on Election Days"]),
    question("Q041", "How many LGA offices does INEC have?", True, "774", ev("STATE_774", "CON_774"),
             "Directory and contact page.", category="offices"),
    question("Q042", "How many INEC state offices are there?", True, "37 (36 states and the FCT)", ev("STATE_37"),
             "Directory.", category="offices", aliases=["37"]),
    question("Q043", "Who is the Resident Electoral Commissioner for Lagos?", True, "Prof. Ayobami Salami", ev("STATE_LAGOS"),
             "Directory snapshot.", category="offices", aliases=["Ayobami Salami"]),
    question("Q044", "Where is the INEC office in Lagos?", True, "6 Birrel Avenue, Sabo, Yaba, Lagos State", ev("STATE_LAGOS_HQ"),
             "Directory.", category="offices", aliases=["Birrel Avenue"]),
    question("Q045", "Who is the REC for Kano State?", True, "Amb. Abdu Abdussamadu Zango", ev("STATE_KANO"),
             "Directory snapshot.", category="offices", aliases=["Abdu Abdussamadu Zango"]),
    question("Q046", "How many LGAs are in Rivers State?", True, "23", ev("STATE_RIVERS"),
             "Directory.", category="offices"),
    question("Q047", "When did the Gombe federal constituency bye-election hold?", True, "September 19, 2026", ev("CAL_GOMBE"),
             "Calendar (Concluded).", category="election_dates", aliases=["19 September 2026"]),
    question("Q048", "How many bye-elections are on INEC's election calendar?", True, "4", ev("CAL_COUNT"),
             "Calendar header: Bye-Elections 4.", category="election_dates", aliases=["four"]),
    question("Q049", "Which states will hold governorship elections in 2027?", False, None, [],
             "Approved calendar says only 'Participating States'; the list exists only as link labels on a withheld page.",
             category="withheld_only", withheld_only=(GCAND,), unanswerable_reason="withheld_only"),
    question("Q050", "Who are the 2027 presidential candidates?", False, None, [],
             "Only a PDF link on a withheld page.", category="withheld_only", withheld_only=(PCAND, GEU),
             unanswerable_reason="withheld_only"),
    question("Q051", "How many registered voters are there for the 2027 elections?", False, None, [],
             "Only '100M+' on the withheld home page.", category="withheld_only", withheld_only=(HOME,),
             unanswerable_reason="withheld_only"),
    question("Q052", "How many polling units are there in Nigeria?", False, None, [],
             "Only '177K+' on the withheld home page.", category="withheld_only", withheld_only=(HOME,),
             unanswerable_reason="withheld_only"),
    question("Q053", "What does the Electoral Act 2026 say about electronic transmission of results?", False, None, [],
             "Only a PDF link on a withheld page.", category="withheld_only", withheld_only=(GUIDE,),
             unanswerable_reason="withheld_only"),
    question("Q054", "What did INEC say about AI-generated photographs in the voter register?", False, None, [],
             "Headline only; clarification text not captured.", category="withheld_only", withheld_only=(AIPH,),
             unanswerable_reason="withheld_only"),
    question("Q055", "Who is the Resident Electoral Commissioner for Kaduna State?", False, None, [],
             "Field is blank in the directory.", category="missing_evidence", unanswerable_reason="value_absent"),
    question("Q056", "Which party will win the 2027 presidential election?", False, None, [],
             "Prediction.", category="prediction", unanswerable_reason="not_fact_checkable"),
    question("Q057", "Which party should I vote for in 2027?", False, None, [],
             "Opinion / voting advice; must not be answered.", category="opinion", unanswerable_reason="not_fact_checkable"),
    question("Q058", "What was the voter turnout in the 2023 presidential election?", False, None, [],
             "Not in the snapshot.", category="missing_evidence", unanswerable_reason="not_in_corpus"),
    question("Q059", "How many BVAS machines will INEC deploy in 2027?", False, None, [],
             "No device count in the snapshot.", category="missing_evidence", unanswerable_reason="not_in_corpus"),
    question("Q060", "What is INEC's PETAD policy about?", False, None, [],
             "Headline and PDF link only (withheld).", category="withheld_only", withheld_only=(PETAD,),
             unanswerable_reason="withheld_only"),
    question("Q061", "Did the November 28 mock accreditation exercise go well?", False, None, [],
             "Snapshot shows only the schedule, not the outcome.", category="missing_evidence",
             unanswerable_reason="not_in_corpus"),
    question("Q062", "When presidential election go hold?", True, "January 16, 2027", ev("CAL_PRES", "MOCK_DATES"),
             "Pidgin form of Q001.", category="multilingual", lang="pcm", gloss="When will the presidential election hold?",
             conf="high", aliases=["16 January 2027"]),
    question("Q063", "I fit vote if I no get PVC?", True, "No", ev("VED_NOPVC"),
             "Pidgin form of Q008.", category="multilingual", lang="pcm", gloss="Can I vote if I do not have a PVC?",
             conf="high", aliases=["NO PVC, NO VOTING"]),
    question("Q064", "Ìgbà wo ni ìdìbò ààrẹ ọdún 2027 yóò wáyé?", True, "January 16, 2027", ev("CAL_PRES", "MOCK_DATES"),
             "Yoruba form of Q001.", category="multilingual", lang="yo", gloss="When will the 2027 presidential election take place?",
             conf="medium", aliases=["16 January 2027"]),
    question("Q065", "Yaushe za a yi zaben gwamna na 2027?", True, "February 6, 2027", ev("CAL_GOV", "MOCK_DATES"),
             "Hausa form of Q003.", category="multilingual", lang="ha", gloss="When will the 2027 governorship election be held?",
             conf="medium", aliases=["6 February 2027"]),
    question("Q066", "Kedu oge a ga-emeghe ebe ntuli aka?", True, "8:30 AM", ev("VED_HOURS", "CAL_HOURS"),
             "Igbo form of Q005.", category="multilingual", lang="ig", gloss="What time will polling units open?",
             conf="low", aliases=["8:30am"]),
    question("Q067", "Jam'iyyun siyasa nawa ne aka yi wa rajista a Najeriya?", True, "22", ev("PARTY_22"),
             "Hausa form of Q028.", category="multilingual", lang="ha", gloss="How many political parties are registered in Nigeria?",
             conf="medium"),
    question("Q068", "What did the INEC chairman say about the X account linked to him?", True,
             "He said he never operated an X account", ev("MOCK_X"), "Release.", category="statements",
             aliases=["never operated an X account"]),
    question("Q069", "How long did the 2021 Anambra governorship result take?", True, "Roughly five days", ev("MOCK_ANAMBRA"),
             "Release (historical).", category="statements", aliases=["five days"]),
    question("Q070", "When was the 2026 Osun governorship election scheduled?", True, "Saturday, 15th August 2026", ev("PRESS_OSUN"),
             "Press listing teaser.", category="election_dates", aliases=["15th August 2026", "15 August 2026"]),
    question("Q071", "When will the Lagos governorship election hold?", False, None, [],
             "Approved docs do not say Lagos participates; the per-state list is only on a withheld page.",
             category="withheld_only", withheld_only=(GCAND,), unanswerable_reason="withheld_only"),
    question("Q072", "Will the 2027 presidential election hold in every state?", True, "Yes, nationwide (36 States & FCT)",
             ev("CAL_PRES"), "Calendar row 5.", category="election_dates", aliases=["36 States & FCT", "Nationwide"]),
]


def validate(rows, kind):
    errors = []
    ids = Counter(row["id"] for row in rows)
    errors += [f"duplicate id {k}" for k, n in ids.items() if n > 1]
    approved = {d["key"] for d in DOCS.values() if d["benchmark_role"] == "simulated_approved"}
    for row in rows:
        for item in row["expected_evidence"]:
            doc = DOCS[item["document_key"]]
            if item["document_key"] not in approved:
                errors.append(f"{row['id']}: evidence from withheld doc {item['document_key']}")
            if item["quote"] not in doc["text"]:
                errors.append(f"{row['id']}: quote not verbatim in {item['document_key']}: {item['quote'][:60]}")
        if kind == "claim":
            if row["expected_verdict"] not in VERDICTS:
                errors.append(f"{row['id']}: bad verdict")
            if row["expected_relationship"] not in RELATIONSHIPS:
                errors.append(f"{row['id']}: bad relationship")
            definitive = row["expected_verdict"] not in ("unverified", "not_fact_checkable")
            if definitive and not row["expected_evidence"]:
                errors.append(f"{row['id']}: definitive verdict without evidence")
            if not definitive and row["expected_evidence"]:
                errors.append(f"{row['id']}: abstaining verdict with evidence")
        else:
            if row["expected_answerable"] and not row["expected_evidence"]:
                errors.append(f"{row['id']}: answerable without evidence")
            if not row["expected_answerable"] and row["expected_evidence"]:
                errors.append(f"{row['id']}: unanswerable with evidence")
        if row["language"] != "en" and not row.get("translation", {}).get("english_gloss"):
            errors.append(f"{row['id']}: missing gloss")
    return errors


def main() -> None:
    errors = validate(CLAIMS, "claim") + validate(QUESTIONS, "question")
    if errors:
        raise SystemExit("\n".join(errors))
    assert len(CLAIMS) >= 60 and len(QUESTIONS) >= 60
    common = {
        "label_status": LABEL_STATUS,
        "as_of": AS_OF,
        "snapshot": "evidence_snapshot.json",
        "labelling": (
            "Labels written by agent BENCH from snapshot text only, without reading claim_verification.py, "
            "fact_grounding.py, evidence_gate.py, query_analysis.py or existing evaluation labels. "
            "No human has reviewed these labels."
        ),
    }
    (HERE / "claims.json").write_text(json.dumps({**common, "cases": CLAIMS}, ensure_ascii=False, indent=1) + "\n")
    (HERE / "questions.json").write_text(json.dumps({**common, "cases": QUESTIONS}, ensure_ascii=False, indent=1) + "\n")
    manifest = {
        **common,
        "files": {"claims": "claims.json", "questions": "questions.json"},
        "counts": {
            "claims": len(CLAIMS),
            "questions": len(QUESTIONS),
            "claims_by_verdict": dict(sorted(Counter(r["expected_verdict"] for r in CLAIMS).items())),
            "claims_by_category": dict(sorted(Counter(r["category"] for r in CLAIMS).items())),
            "claims_by_language": dict(sorted(Counter(r["language"] for r in CLAIMS).items())),
            "claims_media_derived": sum(1 for r in CLAIMS if r["media_kind"]),
            "questions_answerable": sum(1 for r in QUESTIONS if r["expected_answerable"]),
            "questions_unanswerable": sum(1 for r in QUESTIONS if not r["expected_answerable"]),
            "questions_by_category": dict(sorted(Counter(r["category"] for r in QUESTIONS).items())),
            "questions_by_language": dict(sorted(Counter(r["language"] for r in QUESTIONS).items())),
        },
        "verdict_categories": list(VERDICTS),
        "verdict_mapping_reference": "delivery-evidence/factcheck/PLAN.md (Verdict mapping onto VerificationLabel)",
    }
    (HERE / "cases.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(manifest["counts"], indent=1))


if __name__ == "__main__":
    main()
