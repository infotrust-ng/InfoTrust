# Problem Statement — InfoTrust

**Brief:** AI4Elections Track 1 — *AI and Trustworthy Electoral Information*
(`docs/01_technical_briefs/track1_information_integrity.md` in the public submission fork; upstream:
<https://github.com/Rise-Networks-AI-Labs/-AI4Elections-Hackathon/blob/main/docs/01_technical_briefs/track1_information_integrity.md>).
InfoTrust addresses the example problem statements
**1A claim triage**, **1B claim matching**, **1C provenance** and **1D synthetic-media screening assistant**, built around
evidence-grounded claim verification with human review.

## Who it serves
- **Fact-checkers and newsroom verification desks** who decide what to check first, what evidence applies, and what to publish.
- **Ordinary voters** who receive forwards, screenshots, voice notes and videos and want to know if an electoral claim holds up.
- **Election observers and civil-society organisations** who need dated, sourced, correctable public reports.

## The pain
1. **Volume and ordering.** Messages arrive faster than a small desk can read them, and FIFO order puts a harmless rumour
   ahead of a fake "the election has been moved to Sunday" forward that could stop people voting.
2. **Repeats.** The same claim returns in new wording, typos, Pidgin or another Nigerian language, and gets re-checked from scratch.
   A near-copy that changes one word ("postponed" vs "not postponed", Kano vs Kaduna) must *not* inherit the earlier verdict.
3. **Evidence that does not apply.** An official notice for a different election, date or state, or one later superseded,
   is easy to cite by mistake. Missing evidence is easily misread as proof of falsehood.
4. **Media.** People are asked "is this real?" about images, audio and video. Missing metadata is normal on WhatsApp
   and is not proof of manipulation, while untested "deepfake detectors" give false confidence.
5. **Trust in the published record.** Readers cannot tell whether a published fact-check was quietly edited later.

## Why current workflows fall short
Manual verification is careful but slow: each claim needs separate searches of official sources, reading of long notices,
and judgement about dates and jurisdictions. Generic chatbots answer fluently but without citations to approved sources,
abstain rarely and can repeat the false premise. Neither keeps a tamper-evident public record.

## How InfoTrust addresses it
- **Triage (1A):** a transparent priority score for the reviewer queue (harm if false, check-worthiness, reach), with the
  reasons shown. Party and candidate names are ignored. It never says whether a claim is true.
- **Matching (1B):** finds earlier *published* fact-checks of the same claim. Differences in negation, numbers, dates,
  places, names, election type or certainty veto a match (tested mainly in English and Pidgin), and a reviewer must confirm that the old report still applies.
- **Evidence verification:** extracts individual claims, retrieves only reviewer-approved evidence, checks temporal and
  jurisdictional eligibility, requires verbatim quotations, and abstains when evidence is missing or conflicting.
- **Provenance (1C):** canonical SHA-256 hashes of every published version, with Merkle anchoring on Arbitrum One when
  configured, and a public verifier. It proves the integrity of the record, not the truth of the claim.
- **Media screening (1D):** separate metadata and C2PA manifest inspection plus step-by-step investigation guidance, with no fake/real verdict.
- **Human oversight:** nothing is published without an authorised reviewer. The uploader sees only clearly labelled preliminary results.

## Intended outcomes
Reviewers see the riskiest checkable claims first, avoid repeat work, and publish faster with correct citations. Voters get
evidence and explanations, not bare labels. Corrections remain traceable.

## Scope and limits
Prototype on synthetic and public data. English is the supported language, Pidgin is partial, and Hausa, Yoruba and Igbo
are experimental. Coverage depends on which official documents reviewers have approved. There is no deepfake detection.
This prototype is not approved for operational electoral deployment, and winning the hackathon is not such approval.
