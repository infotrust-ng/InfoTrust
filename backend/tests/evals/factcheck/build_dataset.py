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
* Claims and questions about collecting voter cards keep the day on INEC's page of December
  2026 (31 December). INEC later extended it to 7 January 2027, after this snapshot.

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
from snapshot_source import load_snapshot, quote_ref, resolve_quote  # noqa: E402  (needs the private full text)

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

# Quotes are stored as (document, start, length, sha256) references into the private
# INEC text (licence unconfirmed); quote_text() rebuilds and hash-checks them.
Q = {
    "CAL_PRES": (CAL, 1005, 115, "5ffec3f3922667a53339675a71b81bcebce78cb3981bcab547c9d6892feac01f"),
    "CAL_GOV": (CAL, 1129, 132, "7db5cf775c6658f2563e24d620aadc7547635606bb269582361ed9471098640c"),
    "CAL_HOURS": (CAL, 1316, 99, "ec74b15a7aeeb4a0dc02f07f5005aa0fc86d4d5ca69baa6130cc76e8fcf74e29"),
    "CAL_PVC": (CAL, 1416, 124, "7667122385e996976d94295488efee488048ef346b19ae1e7b35742360b4ef70"),
    "CAL_GOMBE": (CAL, 446, 142, "782f1838516b31e1069359822733d026228ece0a583e3b37090be4d85d1e3641"),
    "CAL_BAUCHI": (CAL, 597, 136, "56f298f56dc0df7998b6feea7fc5e64ba61d029f8233f76dd752b364f8c8a1eb"),
    "CAL_DELTA": (CAL, 742, 119, "2a5331e645368f4ad85059595c8e22f361fb795a02340955e3535479b16b80df"),
    "CAL_KANO": (CAL, 870, 126, "403486c0a90a655ab0ab88e4747ddeedeeca7a8afa93a2b03640c74fab39a55b"),
    "CAL_COUNT": (CAL, 293, 39, "7bed8d6a4b07e668af19765e5d6ba497c4af114647b3418692a8dfd1e4493661"),
    "VED_HOURS": (VED, 448, 117, "753344684ebf77809c51752fccbffda6af47a7ce62d2025b1e397645c4ae5598"),
    "VED_QUEUE": (VED, 566, 75, "edc37d70521901ec1b3748c8ed98f7348f55fe57ac1fe7d1a9517609d826ccd8"),
    "VED_NOPVC": (VED, 645, 109, "e46eaeab885496e0a7014602fd1a46ede6743382d6f5049ba3b6da203f417ad9"),
    "VED_FACE": (VED, 1187, 86, "8257ef9d2e6cc48cdd4439c6341273b85cad595733e8101d926447944a02b198"),
    "VED_APO2": (VED, 954, 130, "cfc1749fc3851d01f151188aeefa4e004dd5769bbb29d1195fdb693801ed6ab8"),
    "VED_APO1": (VED, 1315, 160, "99abdef736388137e4811ff9bc37e9083a5ca4fc1b422d08839c2bedc3645e1c"),
    "VED_THUMB": (VED, 1546, 106, "fa93a1246bbbb058f8cd371d2af91890bfd141c5744113efe573bde5580bc1ce"),
    "VED_300": (VED, 1793, 99, "b14da2cc2b85b0d814d581796af2f7c2fc656f6115d30bfb62dbfe60329ad3aa"),
    "MOCK_CHAIR": (MOCK, 165, 96, "d658bf549ab5e46c103cd43455f7234024d5493c1d9fc55e25404abd372e9433"),
    "MOCK_CH": (MOCK, 523, 78, "9d6cd1c431e1fa014bd3b4a9d2b2dd04cc9677a3f5f389e2df31c219cb914eb7"),
    "MOCK_TRUST": (MOCK, 1072, 126, "c2bb6b47f92621730c8baa7cfdf8fa91a78e05a71362a0ca5594d59f763ecf5d"),
    "MOCK_TRUSTME": (MOCK, 1775, 81, "38e14b4ab5f7c4d1e2fc34e034348a255b0203ed382b429610f16b4bd73c7a68"),
    "MOCK_ANAMBRA": (MOCK, 2192, 63, "9f4f04f8286e645417221a15d8b9abc8ed17024cf8b885ed15e97c83e1558782"),
    "MOCK_DAYAFTER": (MOCK, 2257, 94, "aa18964b9bda05f882a5e45f1fbe76e1bd8c3d5057d5142645dd7809d1f6ae41"),
    "MOCK_PRIOR": (MOCK, 2352, 105, "bf600b274ab24c472f692ddf23b02297ebd58f0de612b23ca83b769ff59c5649"),
    "MOCK_AUDIT": (MOCK, 2482, 113, "a42ca554fae5174152164853760886c0914d0b21d71867f26ee75af1a01392cf"),
    "MOCK_IREV": (MOCK, 2597, 208, "77e7b6110cf9c8dcdb528b809eb7992d8ff1244b5d547f4a7a9d9e9eb83d4936"),
    "MOCK_IREV2": (MOCK, 3124, 79, "06a7f6b20774448ba4c8e98a27bb12158b79282b60d04db59081c3bd444a6710"),
    "MOCK_FORMALITY": (MOCK, 3287, 92, "3456d5ccce5bc6a14366d8e3961349091430a9e8943091d5fe8cc89f2465da85"),
    "MOCK_TECH": (MOCK, 3411, 202, "70802372cfcc49721108e4399d01794acb2983602c9120caf8f77291be32047a"),
    "MOCK_STORAGE": (MOCK, 3737, 81, "edda7050c4c13adcef8955a9f70149dbb5de913f5c008132f6ec779b59a4f5a4"),
    "MOCK_BVAS": (MOCK, 3819, 145, "3449d3c241c19062268cc8217e49782870aac4b2c78c5948749ab2356086334a"),
    "MOCK_MULTI": (MOCK, 3965, 100, "d094ee1a0dbc426ac4913270aa4087231f26e11be4059acbe0ae37d87836045b"),
    "MOCK_MOCK": (MOCK, 4088, 92, "3e589d234125e1d4b897ceb55e0d6b8b267c5d2eb933b0e3ef546687d1226d30"),
    "MOCK_FUND": (MOCK, 4475, 122, "f3b876682725eb8121a58f4fa6ba48990c36efd20d1c21bc4040c6da778893e2"),
    "MOCK_FUND2": (MOCK, 4679, 106, "085181b368aa601475deb1bb3e1305b2271255f5a7f497d2e86e7602b0e8c632"),
    "MOCK_X": (MOCK, 4941, 75, "cf8ff53a5977b607d0d35aa18962b8d1d628efccce2fa3e922de9401900f3aec"),
    "MOCK_XALLEG": (MOCK, 4832, 107, "ab969015fced24c41c4bbf78c6a5e64f89a351952f9c079f2ca9c5b32dd12637"),
    "MOCK_DSS": (MOCK, 5078, 125, "ff4a59022f9c4ec36d8a707015e05ef5a66798e93876287838753fcdde252d8f"),
    "MOCK_EBONYI": (MOCK, 5730, 221, "c203295d35cef653219275e369cbbc87d922895487720b08317fac600f217695"),
    "MOCK_MISINFO": (MOCK, 6371, 68, "cc29ddcfebdd69abb27c5f021997fc6be55146119e57ed878bd22c98ccf3139c"),
    "MOCK_DATES": (MOCK, 6546, 182, "b0357a55819184ac3ffd4ea9b4977f13004b99a4f7cedd83c975aab9a580b98d"),
    "CON_PHONE": (CON, 583, 60, "6f9150bb99a9c0e1ba0ebc3aa1e4ccf913e91d38a31344e7b23afda0ff9ecec7"),
    "CON_EMAIL": (CON, 644, 58, "a608e4863ac9e76414a7eb645255c28b64d286610654aa5541293ac29509c2d5"),
    "CON_HQ": (CON, 729, 98, "caa4a8b83545b58a061c5e24a21d9d9f85770a4fe0f49854399567e3fd618df5"),
    "CON_HOURS": (CON, 828, 91, "05c731ce4c7a13399de117a5376258b617e8bacd602884e7662606d716e8ca3d"),
    "CON_774": (CON, 1129, 62, "533d0cf86df3a3075e7670dbbd48f1beb35db3a6ee12bbb633f613f35ba37850"),
    "PRESS_WARD": (PRESS, 941, 171, "6c2578fed65db6c6465c5a99fa7973b02a1192b3e96fc44af834c660ccb5e7c9"),
    "PRESS_LGA": (PRESS, 1113, 235, "f7db667b10c1e8b5be728fc36e081b276eba0f4336b123204940a094be7dfc65"),
    "PRESS_DL": (PRESS, 473, 186, "b9951f11def9fcb90d4e5a5171525f8b43e57ea28ece44b4697e09c8f796378b"),
    "PRESS_DL2": (PRESS, 660, 123, "32cc9c60f6412ec631a5c3357de8a062c7fe0b375524ae3b5a65d925ecb5367f"),
    "PRESS_OSUN": (PRESS, 4140, 87, "b52210eddf16e58e5360a401623ec8d21025fcb693a28e964f77de0b9295c62a"),
    "PRESS_AJALA": (PRESS, 4373, 203, "9f0081aec8a2d2b7d827f9a50a49daef35b8a221d9d4fdc329d2624acb28a886"),
    "PRESS_RESTORE": (PRESS, 3726, 161, "3b490f73b780d167b4281d40d8b3b93653c1604e69e25616d88f164f8994aeb5"),
    "PRESS_NDC": (PRESS, 3353, 191, "27ef880ca87eec2228ce63ed050cd48ed25f538ea7fea15749afca1e1227475d"),
    "PRESS_MOCKREL": (PRESS, 1504, 90, "bccb40ecd325ea7013eaaa1412f6910810e28462217e4f9a818edfa7ed739d51"),
    "PRESS_MOCKPU": (PRESS, 1385, 100, "69232f046dfc2a535c25711226328f7b3c1231850d600a65218cd703a017d54e"),
    "PARTY_22": (PARTY, 146, 74, "95f5a18e00b3e36500ca49f0fcc78ffb0c45f8614bb82b2e8745a912d5009d52"),
    "PARTY_APC": (PARTY, 1508, 77, "75c9d042a2b48585522351bf8387b777d551173b8e2a51905b2a99fe4f3eaca5"),
    "PARTY_APC_ADDR": (PARTY, 1605, 87, "4588a2b8b8a8169da78670abd1cf7fc166ebb343485c55c176d160684ee06637"),
    "PARTY_PDP": (PARTY, 3495, 72, "51c2f7339e2293a6e6229c11f1c911185f8ce083d9eb4f530d0de76302a5d031"),
    "PARTY_PDP_ADDR": (PARTY, 3587, 89, "4107e726ed15720fec74fe0e1b1a75f3d96d08f40e9f20dd0592ef769813db8a"),
    "PARTY_LP": (PARTY, 2498, 54, "5fca67fbe43b92e28880df94bf6beec0e73bc39e610c85bd6e3fcdbed3aff7b9"),
    "PARTY_ADC": (PARTY, 1329, 107, "dd4d47f1d8048c0d3e28eef98ac135b14b7df726f801c20210a3b4b9939aff97"),
    "PARTY_NNPP": (PARTY, 3060, 71, "722f3eff043520a3e1ffa582cd674a5a98d5a8bfefc8a8d8adaffd908e46ab50"),
    "PARTY_APGA": (PARTY, 1713, 84, "0a31624c633ffcf2b1ac28398fc6ea73942f5bf88b9e16c68fe93083340adada"),
    "PARTY_SDP": (PARTY, 3905, 77, "cf5d48604e7c6e9b2612b88b22b803329405026b4d6122549d8768e275d45eec"),
    "PARTY_AAC": (PARTY, 1058, 60, "ba28ce0d05e1886f1e68c969da2f3b512c878a575a23eb92faab83ae0628f1ab"),
    "STATE_774": (STATE, 113, 119, "5045934a4e0b5598c9228c8484aaa9cf2547592a3300edc57a24f9baf09b4809"),
    "STATE_37": (STATE, 274, 28, "28284cbadbe370d151271cc7633559ec8c61bbda1ea86bcc43a6fc16f03edd5a"),
    "STATE_LAGOS": (STATE, 5276, 64, "c69c4b8c0d2cd19f62808a2aafac78e27317f5f3c748536c2ff920a09dd3eb60"),
    "STATE_LAGOS_HQ": (STATE, 5222, 65, "5f7ad0a98773c6ed9c7d39cf0900f92fef42cc433889b864c44127c3eb407398"),
    "STATE_KANO": (STATE, 4277, 78, "c1029a299ad085d22f5ebbe1fbaa6890c11cab10865a95a35ac0017fb1df5122"),
    "STATE_RIVERS": (STATE, 6912, 72, "1e7f3788a36bd86c94b1106a8808ccdd22e5e75a732f28df9968481bb820097b"),
    "STATE_KADUNA": (STATE, 3899, 73, "6e8e6fbb4a3cd55e9600e0c1f27f9f071c466a9fa7e9bbadeae6c66cbd304930"),
}


def quote_text(name):
    key, start, length, digest = Q[name]
    return resolve_quote(DOCS[key]["text"], {"start": start, "length": length, "sha256": digest})


def ev(*names):
    return [{"document_key": Q[n][0], "document_id": DOCS[Q[n][0]]["id"], "quote": quote_text(n)} for n in names]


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


QUOTE_POLICY = ("Evidence quotes are stored as quote_ref (start, length, sha256) into the private document text; "
                "see snapshot_source.py.")


def public(rows):
    """Rows as published: each quote replaced by a hash-checked reference."""
    out = []
    for row in rows:
        evidence = []
        for item in row["expected_evidence"]:
            ref = quote_ref(DOCS[item["document_key"]]["text"], item["quote"])
            evidence.append({**{k: v for k, v in item.items() if k != "quote"}, "quote_ref": ref})
        out.append({**row, "expected_evidence": evidence})
    return out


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
    (HERE / "claims.json").write_text(json.dumps(
        {**common, "cases": public(CLAIMS), "quote_policy": QUOTE_POLICY}, ensure_ascii=False, indent=1) + "\n")
    (HERE / "questions.json").write_text(json.dumps(
        {**common, "cases": public(QUESTIONS), "quote_policy": QUOTE_POLICY}, ensure_ascii=False, indent=1) + "\n")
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
