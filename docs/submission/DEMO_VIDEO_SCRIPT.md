# InfoTrust Nigeria — demo video script

**Team NKWERA · AI4Elections · Runtime 03:00 (180 s), including the closing card.**

**Public captioned video (1280×720, 180 s):**
[InfoTrust-Captioned-NG.mp4](https://github.com/infotrust-ng/InfoTrust-AI4Elections/releases/download/demo-video/InfoTrust-Captioned-NG.mp4)
· [release page](https://github.com/infotrust-ng/InfoTrust-AI4Elections/releases/tag/demo-video)

This script describes the finished film in the InfoTrust Nigeria Kit (`InfoTrust-Nigeria-4K.mp4`, 3840 × 2160, seven
chapters). Ezinne, a synthetic Nigerian English voice (TTSFree), narrates. The family exchange is fictional and
nonpartisan: the forwards name no party, candidate, official date or endorsement. Citizen scenes are generated stills
labelled **AI illustration**; the team credits use the original portraits. Product scenes are project captures with test
data. No private messages, tracking IDs, credentials or account details appear.

Captions: `English.srt` translates the Pidgin lines, `Verbatim.srt` keeps the spoken wording, and `Described.srt` goes
with the audio-described track (audio track 2). On-screen labels are quoted as they appear in the film.

## 00:00–00:20 · The problem

| In | Picture and on-screen text | Audio |
| --- | --- | --- |
| 00:00 | AI illustration. Dawn over Lagos (**Lagos / Nigeria**), then a commuter on a yellow bus: “Which one be true?” | Information full everywhere. But how you go know which one be true? |
| 00:06.15 | Mum’s screenshot in the family group (**The family group / Fictional example**). The two fictional registration forwards arrive one at a time. Mum (**Mum / Family group**) asks her question as the music softens. | Mum sends a screenshot to the family group. One message says registration ends today. Another says the date has changed. Then she asks, “My dear, is this true?” |

## 00:20–00:40 · Introducing InfoTrust

| In | Picture and on-screen text | Audio |
| --- | --- | --- |
| 00:20 | Back on the bus: “What do you tell her?” The emerald shield forms, with “InfoTrust” and **Team NKWERA presents**. | What do you tell her? We’re Team NKWERA. We built InfoTrust, an election verification prototype for Nigeria. |
| 00:26.25 | Desktop capture (**Nigeria / Election verification**, **The prototype**): “Check the claim.” infotrust.ng. At 00:33.45 the mobile view (**InfoTrust / Mobile**) beside “Intelligence. Evidence. Accessibility.” | Start with the message you received. Look for the source. Read the original before you pass it on. |

## 00:40–01:15 · Check a claim

| In | Picture and on-screen text | Audio |
| --- | --- | --- |
| 00:40 | **Claim check / Synthetic test data** · “A message arrives”: “The polling unit list was updated last week.” Then **Mock search / Synthetic test data**: “Open infotrust.ng”, Check Claim, and the captured checking state. | Take this example. Someone says the polling unit list changed last week. Open InfoTrust, paste the message and select Check Claim. |
| 00:50.45 | **Mock answer / Synthetic test data** · “Follow the citation.” The captured answer reads “Sample answer for review. This is fixture text, not a finding.” **Sample source / Synthetic test data** · “Who published the record? And when?” AI illustration: “Does the document agree?” | In this sample answer, the little number beside the text matters. It points you to the source. Does the original document say the same thing? |
| 01:01.7 | **Local test / Separate audio upload** · Preliminary assessment: “Insufficient evidence.” (“Preliminary label (not a verdict)”). Next step: “Awaiting human review.” No final decision is shown. | In a separate upload test, the evidence fell short. The claim waited for human review. |
| 01:08.25 | AI illustration, back on the bus: “Before you forward…”, then “Check the evidence first.” | No be everything wey person hear, person suppose believe. Check the evidence first. |

## 01:15–01:55 · Accessibility

| In | Picture and on-screen text | Audio |
| --- | --- | --- |
| 01:15 | AI illustration, a listener with an earbud (**Accessibility / Voice**): “Ask a question out loud.” | What if typing is difficult? Listen to this recorded test. |
| 01:20 | **Archived voice test / Separate UI capture** · “Spoken question”, waveform of the recorded test: “The test transcript matched the question.” | **Test question (archived)** · When will polling units open for the governorship election? |
| 01:23.65 | Same labels · “Spoken reply”, waveform: “The answer service was unavailable.” | **InfoTrust (archived)** · We could not answer this safely right now. Please try again later or check the official source. |
| 01:30 | AI illustration (**Responsible AI**): “No guesswork. Check the source.” Then **Voice preferences / Test build** · “Speak. Listen.” Reading speed and read-aloud settings: “Availability depends on the device and service.” | That reply came when the service was unavailable. On supported devices, ask a question and listen to the response. |
| 01:37.75 | Typography specimen from dark-on-light to white-on-black, “Read the source” at 100%, 115% and 130%. **Reading preferences / Test build** · “More space. Less motion.” (“Plain language is a display preference.”). AI illustration, **Keyboard navigation**: Tab “Move focus”, Esc “Close the panel”, “Status updates use a polite live region.” | Choose higher contrast. Enlarge the text to a hundred and thirty percent. Space out the letters. Reduce motion. Use the keyboard to move between controls. |
| 01:48.95 | AI illustration, a listener in a wheelchair: “Trustworthy information. Accessible to everyone.” | Whether you dey read am or you dey listen, everybody deserve access to correct information. |

## 01:55–02:25 · How verification works

| In | Picture and on-screen text | Audio |
| --- | --- | --- |
| 01:55 | **Engineering / Question path** · “From a question to a source.” Question → approved record; React / TypeScript, Python / FastAPI, **PostgreSQL / Approved documents and published reports**. | When you ask a question, InfoTrust searches approved sources and published reports. The AI uses those passages to answer, with links to the evidence. |
| 02:05.1 | **Engineering / Claim path** · claim submitted, evidence collected, AI assessment, human review. Publication depends on approval. | For submitted claims, a human reviewer checks the evidence before publication. |
| 02:10.4 | **Engineering / Report history** · “A fingerprint for each version.” Report v.1 and v.2 (**Versioned reports / Cryptographic integrity**). Then **Local SHA-256 test / Sample report** · “Add one full stop.” The digest changes from `32eb7221…414c46ec` to `0bf08e90…86913099`. | Each approved version gets a digital fingerprint. Watch what happens when we add one full stop. The fingerprint changes. |
| 02:19.8 | **Integrity / Anchor design** · Blockchain anchor: “Detect edits. Check facts separately.” Report hashes rise to a Merkle root. This is a diagram; no live blockchain transaction is shown. | A blockchain anchor helps detect edits. Someone still has to check the facts. |

## 02:25–02:45 · Team NKWERA

| In | Picture and on-screen text | Audio |
| --- | --- | --- |
| 02:25 | “Team NKWERA” · **The engineers behind InfoTrust**, four small portraits. | Meet Team NKWERA. |
| 02:27 | Chibueze Charles Maxwell · Project Lead and AI Engineer. | Chibueze Charles Maxwell leads AI engineering. |
| 02:30.5 | Solomon Adebayo · Blockchain Engineer. | Solomon Adebayo builds the blockchain layer. |
| 02:34 | Ishmael Adam · Frontend Engineer. | Ishmael Adam designs the accessible interface. |
| 02:37.5 | Eyung Emmanuel · Backend Engineer. | Eyung Emmanuel builds the backend. |
| 02:41 | The four original portraits at equal size, with names and roles. | Four engineers. One shared mission. |

## 02:45–03:00 · The future

| In | Picture and on-screen text | Audio |
| --- | --- | --- |
| 02:45 | AI illustration, two women look at a phone in a market: “Back in the family group”, a voice note for Mum. | Back in the family group, you send Mum a voice note. |
| 02:49.5 | Mum reads the screen as the voice note plays; the music falls away. | “Mummy, I’m not sure yet. Let’s check together.” |
| 02:53.8 | Closing card: shield, INFOTRUST, “Intelligence. Evidence. Accessibility.”, “Trustworthy information. Accessible to everyone.”, “Built for Nigeria. Designed for Africa.”, https://infotrust.ng, https://github.com/infotrust-ng/InfoTrust-AI4Elections, **Developed by Team NKWERA / AI4Elections Hackathon**. | InfoTrust. Built for Nigeria. Designed for Africa. |

**What the film shows and does not show.** The claim check uses a mock search and fixture answer, labelled as synthetic
test data; the sample citation illustrates how to inspect a source. The separate upload ends at human review with a
preliminary label, not a verdict. The archived voice reply documents a service failure. The anchor scene is a diagram
and the SHA-256 change was computed locally on the repository’s sample report. No accuracy, speed, production readiness
or multilingual reliability is claimed. The film does not show a reviewer approving or publishing a report. The
prototype’s status (“not approved for operational electoral deployment”) is stated in the README and in
`SAFETY_AND_LIMITATIONS.md`.

# Draft: a new voice section (not filmed yet)

*Written 28 December 2026, updated 29 December. Everything above describes the film as it is today. This draft would replace 01:15–01:55. It is
2 seconds shorter, so what follows starts 2 seconds earlier and the film ends at **02:58**.*

**Film only what really happens.** Use the real app and its real answers. If an answer in the recording differs from this
script, keep what InfoTrust said and change the caption. Waiting time may be cut, but the screen must say so. A computer-made
or acted voice is labelled as such. If a step does not work, leave it out.

**The second language.** The goal is to show all four Nigerian languages, typed and spoken. A language may be *spoken* in the film only after at least
three real speakers have tried its five questions without a wrong answer; none has passed by 29 December 2026, so none is spoken here. The draft shows Pidgin, the
only other language the real speech service heard word for word (2 of 2 sentences, computer-made voice), with its answer **in writing**. Film it
only after a native Pidgin speaker has approved the text on the screen. If nobody has, ask the second question in English too, and remove the Pidgin label and
narration.

| In | Picture and on-screen text | Audio |
| --- | --- | --- |
| 01:15 | A person holds a phone; one tap opens InfoTrust Voice. **InfoTrust Voice / Real recording / Waiting time cut** | What if typing is difficult? Ask out loud. |
| 01:18 | The circle listens. Caption: the question. | **Person** · When is the presidential election? |
| 01:20.5 | The answer appears under “Verified answer”, with INEC as the source. | **InfoTrust** · According to INEC, the presidential election is on 16 January 2027. |
| 01:26.5 | The circle listens again. | **Person** · What must I bring to vote? |
| 01:28.5 | InfoTrust begins to answer. **You can talk over it** | **InfoTrust** · You must bring your Permanent Voter Card… |
| 01:31 | It goes quiet at once and listens. | **Person** · Wait. When governorship election go be? |
| 01:34 | The Pidgin answer appears in writing. **Pidgin / In writing / Checked by a native speaker** | It stops, listens, and answers in Pidgin, in writing. Only English is spoken for now. |
| 01:40 | A finger taps the INEC button under the answer. INEC's election calendar opens; the row with the date is marked. **The source** | And every answer shows its source. Open it, and check for yourself. |
| 01:45 | Reading settings: high contrast, text at 130%, less motion. **Reading preferences** | Choose higher contrast, bigger text, or less motion. |
| 01:49 | AI illustration, a listener in a wheelchair: “Trustworthy information. Accessible to everyone.” | Whether you dey read or you dey listen, everybody deserve correct information. |
| 01:53 | “How verification works” begins (was 01:55). | |

**If a language has passed and its voice is switched on before filming,** use this from 01:26.5 instead. Label the voice: “a native speaker's
recording” or “computer voice”. Same length, and the interruption
is then in that language:

| In | Picture and on-screen text | Audio |
| --- | --- | --- |
| 01:26.5 | The circle listens. | **Person** · Asks “When is the governorship election?” in that language. |
| 01:29.5 | **The language / Experimental voice** | **InfoTrust** · Begins its answer in that language. |
| 01:33 | It goes quiet at once. | **Person** · “Wait”, in that language, and a short question. |
| 01:36 | The new answer. | **InfoTrust** · Answers, spoken. Cut to the source at 01:40. |

**What the new section does not show:** how long an answer really takes (7 to 22 seconds in the test of 27 December 2026), other accents, noisy
places, or that Pidgin, Hausa, Yoruba and Igbo are ready. They are experimental and their voices are off by default.
