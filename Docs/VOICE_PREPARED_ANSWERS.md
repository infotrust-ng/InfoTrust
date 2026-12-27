# Plan: common answers prepared in advance

**A plan. Nothing here is built, and nothing has been paid for.** Written 2026-12-27.

InfoTrust now needs roughly 10 to 17 seconds for a question that nobody has asked before. Most of that is writing,
translating and speaking the answer. For the 20 questions people are most likely to ask, all three can be done beforehand.

## What it would give

| | Now (estimate) | With prepared answers (estimate) |
|---|---|---|
| One of the 20, in a wording on the list | 10 to 17 s | about 1.5 s: only the listening is left |
| One of the 20, in other words | 10 to 17 s | about 3.5 s: listening, and understanding the question |
| Any other question | 10 to 17 s | no change; "Let me check" fills the first seconds |

There is a second gain. An answer that is made beforehand can be **read and heard by a native speaker before any voter
hears it**. Answers made on the spot never can.

## The 20 questions

This is a judgement, not a count: there is no record of what people ask. After a month of use, replace the least asked.

1. When is the presidential election?
2. When is the governorship election?
3. When are the National Assembly elections?
4. When are the State House of Assembly elections?
5. What time does voting start and end?
6. How do I find my polling unit?
7. What must I bring to vote?
8. Can I vote without a PVC?
9. Can somebody else vote for me?
10. Can I vote at another polling unit, or in another state?
11. Am I registered? How do I check?
12. Can I still register to vote?
13. How do I collect my PVC?
14. My PVC is lost or damaged. What do I do?
15. How do I vote, step by step?
16. What happens if the BVAS machine does not recognise me?
17. What help is there for voters who are blind, disabled, old or pregnant?
18. What is not allowed at a polling unit? Can I take my phone in?
19. How are results announced, and where can I see them?
20. How do I report a problem, or somebody buying votes?

- **A question without an approved page is not prepared.** It is answered as today: "not found". Which of the 20 have a page
  must be checked first; that needs the list of approved pages, not this plan.
- **Never prepared:** who won, any count of votes, who is ahead, whether a rumour is true, lists of candidates, anything about
  one state. These change too fast, or a mistake does too much harm.
- An answer never says "in 20 days". That sentence is added fresh, as today.

## How one is made

Nothing is written by hand. Each question goes through **the same steps as a question from a voter**, in the same code:

1. search the approved pages, and apply the same evidence check;
2. write the English answer, with the same checks of source, date and number;
3. translate it four times, with the same checks of numbers, names and "not". **If a translation fails, that language gets no
   prepared answer.** English is not put in its place;
4. speak it, with the same check that the recording is not longer than its text;
5. listen to the recording once. A changed number, or a lost "not", means it is thrown away. *(This check is new. It only counts
   in languages the listening service hears well: not yet in Yoruba.)*
6. a native speaker reads and hears it, and says yes. Until then it can be used in tests only.

It is started by hand at first, with the spending limit of part C, and run again after a page changes. The backend has no background workers
today, and this plan does not need them.

## How a voter's question finds its answer

**Never by "this looks similar".** That is how a wrong answer would get out. There are two ways only:

- **the exact wording is on the list.** Five to ten wordings of each question in each language, checked by a native speaker.
  Capital letters, tone marks and the question mark do not count. Any other extra word ("in Kano", "not", "was") means no match;
- **the question is understood as today**, and the search and the evidence check choose **exactly the same approved passages** as when
  the answer was made, for the same kind of question. This extends what `same_question_key` already does for election dates.

In every other case the answer is made on the spot, as today.

## How it is thrown away

Each prepared answer keeps the identity of what it came from: each page's number, the fingerprint of its text, the time of its
approval, and the versions of the model, the instructions and the voice.

1. **Before every use** these are compared with the database, in the same request. If a page was changed, corrected, withdrawn or
   replaced, or its source was switched off, the answer is **not used and is deleted**, with its sound. This does not
   depend on any message arriving, so there is no moment in which an old answer can still go out.
2. **At once, when a reviewer changes a page**, everything made from it is deleted, in all five languages together.
3. **When a new page is approved**, no answer is used until the search has run again for the 20 questions. That costs nothing and takes
   under a second or so. Where it chooses other passages, the answer is deleted.
4. **By date.** "The election will hold on 16 January" ends at midnight on that day, Nigerian time. Nothing is kept longer than 7 days without
   passing steps 1 to 4 again.
5. A switch turns all prepared answers off at once.

What cannot be taken back is a sentence that is already playing. The sound is sent with "do not store", as today, so no phone or
network keeps a copy.

## Cost

Measured in the trial: a text request costs $0.0004, and speech runs at about 13.5 characters a second. Assumed: 150 characters for an answer, which is
11 seconds.

| Filling it once: 20 questions, 5 languages | Amount | Cost |
|---|---|---|
| Understanding, answering, translating | 120 requests | $0.05 |
| Speaking English and Pidgin | 6,000 characters | $0.60 |
| Speaking Hausa and Yoruba | 6,000 characters | $0.48 |
| Speaking Igbo | 3,000 characters | $0.10 |
| Listening to each once | 18 minutes | $0.06 |
| **All** | | **$1.29** |
| With one in five made again | | **about $1.60** |

One page that changes and is behind two questions: 10 answers, about **$0.16**. Ten such changes in a month: about $1.60. Each use of a prepared answer costs
only the listening, about $0.0002, and, in other words than the list, one text request. Today it can cost up to about 2 cents.

## Storage

| 100 answers | Size |
|---|---|
| Text, sources and fingerprints, in the database | under 1 MB |
| Sound as it is now (WAV) | about 53 MB |
| The same sound as MP3 | about 7 MB |

**Advice: a new table in the existing database, with the sound as MP3 in it.** Then the text and its sound are deleted in one step and can never
come apart. It also survives a restart, which the present memory does not: that is 32 MB, for each process, and empty after every
deployment. The length check needs the WAV, so it is done before the sound is made smaller.

## Order of work

1. Check which of the 20 have an approved page. *No code.*
2. The table, the comparison before every use, and deleting. **The tests for throwing away come first:** change, correct, withdraw, replace and
   expire a page, and switch off a source, each while an answer is in use.
3. Making the answers, with scripted services.
4. Matching. All 225 test questions, and the look-alike pages, must give the same answer with and without prepared answers.
5. One paid fill, after a separate yes.
6. Native speakers read and listen. Each language is switched on by itself.

## While a new answer is being made: "Let me check"

| Language | Phrase | About |
|---|---|---|
| English | Let me check. | 1 s |
| Pidgin | Make I check am. | 1 s |
| Hausa | Bari in duba. | 1 s |
| Yoruba | Ẹ jẹ́ kí n yẹ̀ ẹ́ wò. | 1.5 s |
| Igbo | Ka m lelee. | 1 s |

**NOT NATIVE-REVIEWED.** The four translations are a suggestion for the reviewers.

- It promises nothing. "I have found it" or "Yes" could be followed by "not found".
- It is not "one moment" or "hold on". InfoTrust obeys those as commands, so it could stop itself if its microphone picked them up.
  None of the five is taken for a command (checked with the app's own list).
- It is played from the phone, so it costs nothing and needs no network. Making the five once costs under 2 cents.
- It is said in the language the question was heard in. So it starts when the listening is done, about 1 second after the person stops
  speaking, not before.
- Only if no answer is ready by then; at most once for a question; never after "stop", "thank you" or "say it again".
- The person can talk over it like over any other sentence.
