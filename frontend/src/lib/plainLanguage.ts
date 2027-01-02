/**
 * The simple wording that the site shows by default.
 *
 * There is one website with two wordings; the accessibility window has a switch to
 * the technical one. Each key is the standard text exactly
 * as a page passes it to `say()`; its value is the simple version. Text with no
 * entry stays as it is.
 *
 * Only InfoTrust's own page text belongs here. Findings approved by a reviewer,
 * quotes from INEC and answers to questions are never reworded: they get an
 * explanation beside them instead (`labelMeaning`, `termsIn`).
 */
export const PLAIN: Record<string, string> = {
  // Hero and search
  'Nigerian election verification & integrity': 'Check election news in Nigeria',
  'Nigerian election verification, INEC record grounding & cryptographic integrity':
    'Check election news in Nigeria against what INEC has published',
  'VERIFY ANY ELECTION CLAIM': 'CHECK WHAT YOU HEARD',
  'Ask anything about Nigerian elections, voter education or electoral procedures — or paste a claim/link to check...':
    'Ask about voting, or paste something you heard...',
  'Grounded answers are not configured on this deployment.': 'We cannot answer questions right now.',
  'You can still search published reports below, or submit a claim for human review. No answer will be guessed.':
    'You can still look through our reports below, or send us something to check. We will never guess an answer.',

  'You can still search published reports below. No answer will be guessed.':
    'You can still look through our reports below. We will never guess an answer.',
  'Get evidence-backed answers with sources.': 'We show you where every answer came from.',
  'Or paste a claim to verify.': 'Or paste something you heard, and we will look into it.',
  'Universal Ingestion & Verification Across All Media Channels': 'Heard it on any of these? Check it here',
  'Hover to pause & inspect': 'Hold your mouse here to pause',
  'Audit Proofs': 'Report Seals',
  Transparency: 'Our Rules',

  // Answers
  'Verified Records': 'Reports we found',
  'Searching approved official sources and published human-reviewed findings.':
    'Looking in official documents and in reports that a person has checked.',
  'Grounded Electoral Intelligence': 'Your answer',
  'Partially Answered from Records': 'We found part of the answer',
  'Grounded in Official Records': 'From official documents',
  'Strict Evidence Guardrail': 'We never guess',
  'Primary Document Citations': 'Where this came from',
  'Official Electoral Registry': 'Official election source',
  'Published Reviewed Report': 'Report checked by a person',
  'Superseded — shown for history only': 'Old information, replaced by a newer one',
  'Clarification Needed': 'Please tell us more',
  'Under Review': 'A person is checking this',
  'Conflicting Evidence': 'Official sources do not agree',
  'Out of Electoral Scope': 'This is not about elections',
  'Insufficient Official Evidence': 'We could not find this in official documents',
  'No published report matches this claim': 'We have no report about this yet',
  'No verified reports matching query': 'We have no report about this yet',
  'AI answering is offline on this deployment, so this claim cannot be assessed automatically yet. You can still submit it for human review.':
    'We cannot check this automatically right now. You can still send it to us, and a person will look at it.',
  'This claim has not yet been processed. Submit it to our multi-agent pipeline for immediate analysis.':
    'Nobody has checked this yet. Send it to us. A person must approve the result before we publish it.',
  'Sending claims for human review is not open yet.':
    'You cannot send us things to check yet. We are working on it.',
  'Submit for Verification': 'Send it to be checked',
  'Audit Trail & Proofs': 'See the full report',

  // When an answer cannot be given
  'Published-report search remains available.': 'You can still look through our reports.',
  'Grounded answers are not configured on this deployment. You can still search published reports or submit a claim for human review.':
    'We cannot answer questions right now. You can still send us something to check.',
  'Grounded answers are not configured on this deployment. You can still search published reports.':
    'We cannot answer questions right now. You can still look through our reports.',
  'The evidence search took too long. No answer was guessed; please try again.':
    'This took too long. We did not guess an answer. Please try again.',
  'Evidence retrieval is temporarily unavailable. No answer was guessed; please try again.':
    'We cannot look through the official documents right now. We did not guess an answer. Please try again.',
  'The answer service could not be reached. Check your connection and try again; no answer was guessed.':
    'We could not connect. Check your internet and try again. We did not guess an answer.',
  'The grounded-answer service is temporarily unavailable. No answer was guessed; you can still search published reports or submit a claim for human review.':
    'We cannot answer right now. We did not guess an answer. You can still send us something to check.',
  'The grounded-answer service is temporarily unavailable. No answer was guessed; you can still search published reports.':
    'We cannot answer right now. We did not guess an answer. You can still look through our reports.',
  'This is taking too long, so we stopped waiting. No answer was guessed; please try again.':
    'Sorry, this is taking too long. We did not guess an answer. Please try again.',
  'Many people are asking questions right now. No answer was guessed; please try again in a few seconds.':
    'Sorry, many people are asking right now. Please try again in a few seconds.',
  'No Answer Right Now': 'We cannot answer right now',

  // While an answer is being looked up
  'This can take up to 30 seconds. There is no need to ask again.':
    'Please wait. This can take up to 30 seconds. You do not need to ask again.',

  // Saved questions and answers, read without the internet
  'You are offline.': 'You have no internet now.',
  'We could not reach InfoTrust.': 'We could not connect to InfoTrust.',
  'The answer is taking longer than usual. Still checking for a newer answer.': 'This is taking long. Still checking for a newer answer.',
  'InfoTrust has no newer answer right now.': 'We have no newer answer right now.',
  'The answer has changed. Please use this new one.': 'The answer has changed. Use this new one.',
  'The answer has changed: the approved sources no longer give the saved one. Please do not use it.':
    'The answer has changed. Our sources no longer say what you saved. Do not use the old answer.',
  'The answer has changed in its wording. Its dates and numbers are the same.':
    'The words of the answer have changed. The dates and numbers are the same.',
  'This is the newest answer. It has not changed.': 'This is the newest answer. It has not changed.',
  'This is an answer that you got before.': 'You got this answer before.',
  'This is a saved common answer.': 'This is an answer that we saved for you.',
  'There is no saved answer to this question on this device. No answer was guessed.':
    'We have no saved answer to this question. We will not guess one.',
  'Your question is kept on this device. Once you are online again, one tap sends it.':
    'We kept your question. When your internet is back, tap once to send it.',
  'Your question is not saved, because it seems to contain a phone number, NIN or voter card number. Keep this page open to send it later.':
    'We did not save your question. It looks like it has a phone number, NIN or voter card number. Keep this page open to send it later.',
  'Your question cannot be saved on this device. Keep this page open to send it later.':
    'We could not save your question here. Keep this page open to send it later.',
  'You have a question without an answer:': 'You still need an answer to this question:',
  'A saved answer was removed, because it may be wrong now. You can ask again:':
    'We removed an old answer. It may be wrong now. Ask again:',
  'The old answer was removed, because it may be wrong now.': 'We removed the old answer. It may be wrong now.',
  'The last day in this answer has passed:': 'The last day in this answer is over:',
  'The date in this answer has passed:': 'The date in this answer is over:',
  'Please check INEC for new information.': 'Please check with INEC for any new date.',
  'Saved on this device, so you can also read it offline.': 'We saved this here. You can read it without internet.',
  'Your browser did not allow saving. You can read this answer until you close the page.':
    'We could not save this here. You can read it until you close this page.',
  'This was not saved, because it seems to contain a phone number, NIN or voter card number.':
    'We did not save this. It looks like it has a phone number, NIN or voter card number.',
  'This answer was not saved, because its date may be out of date. Please check INEC.':
    'We did not save this answer. Its date may be old. Please check with INEC.',
  'Your browser does not allow saving, or its storage is full. This list is lost when you close the page.':
    'We cannot save on this device. You will lose this list when you close the page.',
  'You have no saved questions yet. When you get an answer, it is saved here, and you can read it offline.':
    'You have no saved questions yet. We save your answers here, so you can read them without internet.',
  'Saving is off, so new questions are not listed here.': 'Saving is off. We do not save your questions.',
  'This list is stored on this device only. Anyone who uses this device can read it.':
    'This list is only on this device. Anyone who uses this device can read it.',
  'New questions are not saved. The ones in this list stay until you delete them.':
    'We will not save new questions. The old ones stay here until you delete them.',
  'Your choice could not be stored. It counts until you close the page.':
    'We could not save your choice. It works until you close this page.',
  'Your saved questions and answers were deleted.': 'We deleted your saved questions and answers.',
  'Deleting did not work. Please delete the site data in your browser settings.':
    'We could not delete them. Please delete the data of this site in your browser settings.',
  'Hearing a new question needs the internet. Offline, you can type your question or open “My past questions”.':
    'We need the internet to hear a new question. You can type it, or open “My past questions”.',

  // Why infoTrust
  'Cryptographic Integrity in an Age of Disinformation': 'Why you can trust what you read here',
  'infoTrust combines automated claim extraction and evidence search, approval by an authorised human reviewer, and integrity hashes for published reports anchored on Arbitrum.':
    'A computer finds the facts to check and looks for proof. Then a person decides. We also put a digital seal on each report, so nobody can change it in secret.',
  'Tamper-Proof Anchoring': 'Secret changes can be spotted',
  'Every published fact-check is canonicalised via RFC 8785 and its hash is anchored on Arbitrum, so anyone can check offline that a published report has not been altered.':
    'Every report we publish gets a digital seal, like a fingerprint. If anyone changes the report later, the seal no longer matches.',
  'Multimodal Claim Checks': 'Send almost anything',
  'Accepts text statements, links, images, PDFs, voice notes, and video, and extracts the claims they contain. It checks claims, not whether media is genuine, and abstains when evidence is missing.':
    'Send text, a link, a picture, a voice note or a video. We check what it says. We cannot tell you if a picture or video is fake. If we have no proof, we say so.',
  'Human Editorial Rigor': 'A person always decides',
  'Automated checks are preliminary. An authorised InfoTrust reviewer checks the evidence and approves the finding before anything is published.':
    'The computer only does the first check. An InfoTrust reviewer reads the proof and approves the result before we publish it.',
  'Nationwide Reach': 'Ask in your language',
  'Speak or type in English, Nigerian Pidgin, Hausa, Yorùbá or Igbo, and InfoTrust replies in that language. Translations are automatic, so the English answer is shown too.':
    'Talk or type in English, Pidgin, Hausa, Yorùbá or Igbo. We answer in your language. A computer translates it, so we show the English too.',

  // Services
  'Core Capabilities': 'What we do',
  'Select any card or number to inspect service capabilities': 'Choose a card to read more',
  'Comprehensive Verification Services': 'What we can check for you',
  'Enterprise and citizen solutions built for speed, evidentiary rigor, and complete transparency.':
    'Pick what you have, and we will show you how to check it.',
  'Election Statement Fact-Check': 'Check something you heard or read',
  'INEC Gazettes & Electoral Record Cross-Reference': 'We compare it with INEC documents',
  'Cross-references electoral statements, candidate claims, and viral rumors against INEC gazettes, Electoral Act provisions, and official collation records.':
    'Heard something about the election? We compare it with the official documents we have approved, such as INEC notices.',
  'TEXT & SPEECHES': 'WORDS',
  'Statements, quotes & speeches': 'Messages, posts and speeches',
  'Verify Statement': 'Check it',
  'Election Media Claim Checks': 'Check a picture or video',
  'Claims in Images, Screenshots, Documents & Video': 'We check what it says',
  'Extracts the factual claims shown or spoken in screenshots, PDFs and videos, with page regions or timestamps, and checks each one against reviewed official evidence. It does not determine whether media is genuine, edited or AI-generated.':
    'We read or listen to what your file says, and check each fact against official documents. We cannot tell you if the file is real, edited or made by AI.',
  'VISION & MULTIMODAL': 'PICTURES & VIDEO',
  'Not an authenticity test': 'Not a test for fakes',
  'Analyze Media': 'Check a file',
  'Election Voice Notes': 'Check a voice note',
  'Regional Multilingual Speech Transcription': 'We turn speech into text',
  'Transcribes uploaded voice notes and audio recordings online and isolates the verifiable election claims, with timestamps. English is verified; other languages are experimental.':
    'Send a voice note. We write down what it says and pick out the facts to check. English works best. Other languages are still being tested.',
  'AUDIO & VOICE': 'VOICE',
  'Verified voice language': 'Works best in this language',
  'Verify Voice Note': 'Check a voice note',
  'Observer & Newsroom API': 'For newsrooms and observers',
  'Institutional Election Verification Infrastructure': 'Connect your own website or app',
  'REST endpoints for election observation desks, newsrooms, and civic platforms to submit claims and read published, human-reviewed fact-checks.':
    'Newsrooms and election observers can connect their own systems to send us claims and read our published reports.',
  'DEVELOPER INFRASTRUCTURE': 'FOR DEVELOPERS',
  'Published reports only': 'Published reports only, nothing private',
  'View API Reference': 'See how',

  // How it works
  'Verification Pipeline': 'Step by step',
  'How infoTrust Verifies Information': 'How we check things',
  'A multi-stage process in which automated checks are preliminary and an authorised reviewer approves every finding before it is published.':
    'Five steps. The computer helps, but a person approves every result before we publish it.',
  INGESTION: 'SEND',
  'Omnichannel Ingestion': 'You send it to us',
  'Citizens, Web & API Submissions': 'Anyone can send something',
  'Citizens, newsrooms, and civil observers submit statements, links, voice notes, screenshots, PDFs, or video clips through the web app or the API.':
    'Send a message, link, voice note, picture, document or video.',
  'Citizens, newsrooms, and civil observers will be able to submit statements, links, voice notes, screenshots, PDFs, or video clips. This is not open yet.':
    'Soon you can send a message, link, voice note, picture, document or video. This is not open yet.',
  'Private, validated uploads': 'Your files stay private',
  TRIAGE: 'SORT',
  'Atomic Claim Extraction': 'We pick out the facts',
  'Multimodal Disaggregation': 'Facts on one side, opinions on the other',
  'Extracts verifiable factual claims from rhetorical noise. Safely abstains if ambiguous or purely subjective opinion.':
    'We separate facts that can be checked from opinions. We do not judge opinions.',
  'Quotes checked against the source': 'We check the exact words',
  RETRIEVAL: 'SEARCH',
  'Evidentiary Retrieval': 'We look for proof',
  'Official Repositories & Archives': 'Official documents',
  'Searches only source documents that an InfoTrust reviewer has approved, such as INEC notices, timetables and official records.':
    'We only look in documents that a reviewer has approved, such as INEC notices and timetables.',
  'Approved sources only': 'Approved documents only',
  REVIEW: 'DECIDE',
  'Authorised Reviewer Approval': 'A reviewer approves it',
  'Automated checks are only preliminary. An authorised InfoTrust reviewer checks the evidence and approves the finding before anything is published.':
    'The computer only does the first check. A reviewer reads the proof and decides.',
  'Reviewer approval required': 'A person must approve',
  ANCHOR: 'SEAL',
  'On-Chain Merkle Proof': 'We seal the report',
  'Arbitrum Commitment': 'So secret changes can be spotted',
  'After approval, the published report (finding, citations, canonical RFC 8785 JSON) is hashed and the hash is anchored on Arbitrum. Each proof names its network (Arbitrum Sepolia test network or Arbitrum One).':
    'We give the report a digital seal and save the seal on a public record. Some seals are saved on a test record. Each report says which one.',
  'Arbitrum · RFC 8785': 'Digital seal',

  STAGE: 'STEP',
  'ACTIVE STAGE': 'STEP',
  'Active Step Demo': 'This step',
  'Inspect Step': 'Look at this step',

  // Published report proofs
  'Verifiable Published Reports': 'Check that a report was not changed',
  "Each published, reviewer-approved report is serialised as canonical RFC 8785 JSON and hashed, and the hashes are batched into Merkle roots for anchoring on Arbitrum (the Arbitrum Sepolia test network or Arbitrum One; each proof names its network). Anyone can recompute a report's hash to check it has not changed since publication.":
    'Every report we publish gets a digital seal, like a fingerprint. Your phone or computer can make the seal again and compare the two. If they match, the report has not been changed.',
  'Evidentiary Notice: Cryptographic Integrity vs. Factual Truth': 'Please note: "not changed" does not mean "true"',
  'Open Audit Explorer': 'Check a report',
  'View Cryptographic Charter': 'Read more about the seal',
  'Arbitrum Sepolia 421614 (test) · Arbitrum One 42161': 'Digital seals for reports',
  'Live Published Report': 'Our newest report',
  'Recalculate Hash in Browser': 'Check it was not changed',
  'Awaiting Initial Editorial Publication': 'No reports yet',
  'No published reports are available on this instance yet. Once an authorised InfoTrust reviewer approves and publishes a report, its integrity hash and anchoring details will appear here.':
    'We have not published a report yet. When a reviewer approves one, you will see it here.',
  'Status: Pending Editorial Dispatch': 'Waiting for the first report',

  // Principles
  'Editorial Standards': 'Our rules',
  'Nonpartisan Verification Principles': 'We do not take sides',
  'infoTrust operates under strict nonpartisan evidentiary guidelines:':
    'We treat every party and every candidate the same. These are our rules:',
  'EVIDENTIARY RIGOR': 'PROOF FIRST',
  'Evidence Grounding': 'We always show our proof',
  'Primary Documents & Archival Records Only': 'Official documents only',
  'Every published conclusion must cite official records or approved source documents. Anonymous or uncorroborated sources are not used as evidence.':
    'Every result must show the document it came from. We do not use gossip or unnamed sources as proof.',
  'Inspect Standards': 'Read our rules',
  'PROCEDURAL FAIRNESS': 'FAIRNESS',
  'Right of Reply & Correction': 'You can ask us to fix a mistake',
  'Transparent Revision History Trails': 'We show what we changed',
  'Any subject of a fact-check can request a formal review. Updated reports publish append-only cryptographic version histories anchored on Arbitrum.':
    'If a report is about you, you can ask us to look again. When we update a report, we keep the old version so everyone can see what changed.',
  'Append-only version history': 'Old versions are kept',
  'Review Policy': 'Read how',
  'INTEGRITY FIRST': 'HONESTY',
  'Safe Abstention': 'We say when we do not know',
  'Zero Guesswork or Forced Verdicts': 'No guessing',
  'When evidence is insufficient or contradictory, the claim is labelled as having insufficient evidence or sent to a human reviewer, rather than forcing a verdict.':
    'If there is not enough proof, or the proof does not agree, we say so or ask a person to look. We do not make up an answer.',
  'Not enough evidence is said plainly': 'We tell you clearly',
  'View Criteria': 'Read when',
  'OPEN METHODOLOGY': 'OPEN TO ALL',
  'Deterministic Auditing': 'Anyone can check our reports',
  'Offline Verification & RFC 8785 JSON': 'Even without internet',
  "Published reports are serialised as canonical RFC 8785 JSON, so anyone can recompute a report's integrity hash offline and compare it with the published one.":
    'Anyone with a copy of a report can make its digital seal again and compare it with ours.',
  'Canonical Hash Standard': 'The rule we use to make the seal',
  'Audit Specs': 'Read how',

  // Short words on the cards
  REST: 'Connect',
  Claims: 'Facts',
  Cited: 'Shown',
  'Arbitrum L2': 'Kept',
  Abstain: 'Honest',
  'RFC 8785': 'Open',

  // Call to action and footer
  'Your Next Unforgettable Truth Journey Awaits': 'Heard something about the election?',
  "Don't just consume news—check the claims in it against approved official sources, with every published finding approved by a human reviewer and protected by a verifiable integrity hash.":
    'Check it before you share it. We compare it with official documents, and a person approves every report we publish.',
  'Open Verification Workspace': 'Start checking',
  'Evidence-based checks of Nigerian election claims, approved by human reviewers, with verifiable integrity hashes for published reports.':
    'We check election news in Nigeria. A person approves every report.',
  'RFC 8785 Proofs': 'Anyone can check them',
  'Arbitrum anchoring': 'Digital seals',
  'Editorial Guidelines': 'Our rules',
  'Cryptographic Assurance': 'How the seal works',

  // Report page
  'Evidentiary Summary': 'What we found',
  Evidence: 'Proof',
  Versions: 'Old versions',
  'Tamper Verification': 'Was it changed?',
  'Raw JSON': 'For developers',
  Context: 'Background',
  Notes: 'What we are not sure about',
  supports: 'agrees with the claim',
  contradicts: 'does not agree with the claim',
  context: 'background',
  'No citations attached.': 'No proof has been added.',
  'Cryptographic Hash Verified': 'This report has not been changed',
  'Integrity Mismatch (Tamper Detected)': 'This text has been changed',
  'The calculated SHA-256 matches the published ledger hash. No content was altered.':
    'We made the digital seal again and it matches the one we published.',
  'A character was modified. Collision-resistant hashing detected the discrepancy.':
    'The digital seal no longer matches the one we published.',
  'Anchored Hash': 'Seal we published',
  'Recalculated Hash': 'Seal made just now',
  'Test Tampering': 'Try it: change the text and watch the seal',
  'Alter Text': 'Change it',
  Restore: 'Put it back',

  // Seal badge and window
  'Blockchain PENDING': 'Seal: waiting',
  'Blockchain SUBMITTED': 'Seal: being saved',
  'Blockchain CONFIRMED': 'Seal: saved',
  'Blockchain FAILED': 'Seal: not saved',
  'Blockchain UNAVAILABLE': 'Seal: not available',
  'Blockchain Integrity Proof': 'Digital seal',
  'Integrity confirms publication history; it does not prove that a claim is true.':
    'The seal shows if a report was changed. It does not show that a claim is true.',
  'The report is published while its anchor waits for batching.': 'The report is published. Its seal is waiting to be saved.',
  'The Merkle root was submitted and is awaiting confirmation depth.': 'The seal was sent and is being saved.',
  'The anchoring attempt failed and requires an operator retry.': 'The seal was not saved. Our team needs to try again.',
  'Blockchain proof data is currently unavailable.': 'We cannot show the seal right now.',
  'Verify this report': 'Check this report',
  'Recompute the manifest hash and validate its stored Merkle proof.': 'Make the seal again and see if it matches.',
  'Verify Report': 'Check now',
  'Proof and manifest hash match': 'The seal matches. The report was not changed.',
  'Verification did not pass': 'The check did not pass',
};

/** The simple version of a page text when simple wording is on; otherwise the text itself. */
export function plainText(text: string, on: boolean): string {
  return on ? (PLAIN[text] ?? text) : text;
}

/** Each result label in everyday words. `title` is short enough for a badge. */
export const LABEL_MEANINGS: Record<string, { title: string; meaning: string }> = {
  SUPPORTED: { title: 'Proof agrees', meaning: 'Official documents agree with this claim.' },
  CONTRADICTED: { title: 'Proof disagrees', meaning: 'Official documents say something different from this claim.' },
  PARTIALLY_SUPPORTED: {
    title: 'Only partly right',
    meaning: 'Part of this claim matches official documents. Another part does not, or we could not prove it.',
  },
  MISLEADING_CONTEXT: {
    title: 'Misleading',
    meaning: 'Some of this is real, but it is presented in a way that gives the wrong idea.',
  },
  OUTDATED: { title: 'Old information', meaning: 'This was right before, but newer official information has replaced it.' },
  UNVERIFIED: { title: 'Not proven', meaning: 'We could not prove whether this is right or wrong.' },
  INSUFFICIENT_EVIDENCE: {
    title: 'Not enough proof',
    meaning: 'We do not have enough proof to decide. This does not mean the claim is false.',
  },
  REVIEW_REQUIRED: { title: 'A person must check', meaning: 'This has not been decided yet. A reviewer still needs to look at it.' },
};

export function labelMeaning(label: string): string | null {
  return LABEL_MEANINGS[label]?.meaning ?? null;
}

const TERMS: { match: RegExp; term: string; meaning: string }[] = [
  { match: /\bINEC\b|Independent National Electoral Commission/, term: 'INEC', meaning: 'The government body that runs elections for president, National Assembly, governors and state assemblies.' },
  { match: /\bPVCs?\b|Permanent Voter(?:['’]s|s)? Card/i, term: 'PVC', meaning: 'Permanent Voter Card: the card INEC gives you so that you can vote.' },
  { match: /\bBVAS\b|Bimodal Voter/i, term: 'BVAS', meaning: 'The machine that checks your voter card, and your fingerprint or face, before you vote.' },
  { match: /\bIReV\b/i, term: 'IReV', meaning: 'The INEC website that shows result sheets from polling units.' },
  { match: /\bCVR\b|Continuous Voter(?:['’]s|s)? Registration/i, term: 'CVR', meaning: 'Continuous Voter Registration: the period when you can sign up to vote or correct your details.' },
  { match: /\bpolling units?\b/i, term: 'Polling unit', meaning: 'The place where you go to vote.' },
  { match: /\bregistration areas?\b/i, term: 'Registration area', meaning: 'What INEC calls a ward.' },
  { match: /\bLGAs?\b|\blocal government areas?\b/i, term: 'LGA', meaning: 'Local Government Area: a part of a state with its own local council.' },
  { match: /\bFCT\b|Federal Capital Territory/, term: 'FCT', meaning: 'Federal Capital Territory: Abuja and the area around it.' },
  { match: /\baccredit(?:ed|ation)\b/i, term: 'Accreditation', meaning: 'The check that you are a registered voter, done before you vote.' },
  { match: /\bcollat(?:ion|ed|ing)\b/i, term: 'Collation', meaning: 'Adding up the results from many polling units.' },
  { match: /\bpresiding officers?\b/i, term: 'Presiding officer', meaning: 'An INEC official who runs a polling unit on voting day.' },
  { match: /\bgovernorship\b|\bgubernatorial\b/i, term: 'Governorship election', meaning: 'The vote to choose a state governor.' },
  { match: /\bNational Assembly\b/i, term: 'National Assembly', meaning: 'The Senate and the House of Representatives, which make laws for Nigeria.' },
  { match: /\bState (?:Houses? of )?Assembl(?:y|ies)\b/i, term: 'State Assembly', meaning: 'The people who make laws for a state.' },
  { match: /\bgazettes?\b/i, term: 'Gazette', meaning: 'The official paper where the government publishes notices and laws.' },
  { match: /\brun-?off\b/i, term: 'Run-off', meaning: 'A second vote, held when nobody meets the rules to win the first one.' },
  { match: /\bbiometrics?\b/i, term: 'Biometrics', meaning: 'Checking who you are with your fingerprint or face.' },
];

/** Election words in the text with their meanings, in reading order. */
export function termsIn(text: string): { term: string; meaning: string }[] {
  return TERMS.map((item) => ({ item, at: text.search(item.match) }))
    .filter(({ at }) => at >= 0)
    .sort((a, b) => a.at - b.at)
    .map(({ item }) => ({ term: item.term, meaning: item.meaning }));
}
