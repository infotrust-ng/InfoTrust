# Recording guide

InfoTrust can answer five common election questions in the voice of a real person. This guide has one page for each
language: Pidgin, Hausa, Yoruba and Igbo. Print or send only the page that the speaker needs. English has no page,
because InfoTrust already speaks it with a computer voice.

## For the team, before anybody records

1. **The words must be approved first.** Right now a native speaker has checked none of them. A recording of words that
   change later cannot be used, and has to be made again. See `VOICE_PREPARED_ANSWERS.md`.
2. **The form must be signed first.** Give every speaker a number. Files and lists use the number, never the name.
3. **Keep recordings and signed forms out of GitHub, chat groups and shared folders.** Agree on one private way to send them.
4. **Listen to every recording with a second native speaker**, with the words in front of you. Every word, date and time must be right.
5. Put the files in InfoTrust's private storage. The tool refuses words that are not approved, a missing form, and files that
   are silent, distorted, too short or too long:

   ```
   cd backend
   python scripts/voice_recordings.py add FOLDER --speaker 7 --consent FORM.pdf --signed 2027-01-02
   python scripts/voice_recordings.py list
   ```

6. A recording stops being used by itself when its words change, when INEC's page changes, or when its day has passed.
   If a speaker changes their mind, run `python scripts/voice_recordings.py remove --speaker 7` the same day.

**The five questions** (`ask-president` and so on) are different. InfoTrust never plays them. They only test whether ElevenLabs, the
company that turns speech into text for InfoTrust, understands that language.

- Keep them in a folder of their own, and add the speaker's number to each name: `ask-president.ha.7.m4a`.
- First sign in to ElevenLabs and switch off the use of your data for training: "Terms and Privacy", then "Data use". The form
  promises that nobody trains a computer voice with these recordings.
- Send only the recordings of speakers who said yes to that company on the form. The tool needs their numbers:

  ```
  python scripts/voice_hearing.py --recordings FOLDER --agreed 7 8 9          # counts the cost, sends nothing
  ```

A recording does not switch a language on. That needs three real speakers who have tried all five questions, with no wrong
answer (see `PHONE_TEST.md`).

The consent form is a plain starting point, not legal advice. Before you use it, please let somebody who knows Nigerian data
protection law read it.

This file is printed by `python scripts/recording_guide.py`. Do not change it by hand.

<div style="page-break-before: always"></div>

## Pidgin

Thank you for lending InfoTrust your voice. Please sign the form at the end of this page first.

**How to record with your phone** (about 20 minutes)

1. Read all the sentences aloud once. If one sounds wrong to you, **stop and tell us**. Do not record it and do not change it yourself.
2. Sit in a small, quiet room. Turn off the fan, the generator, the TV and the radio. Put the phone on "Do not disturb".
3. Use the recorder app of your phone ("Voice Memos" on an iPhone, "Recorder" on most others). Do not use a voice note in a chat app: it sounds worse.
4. Hold the phone one hand away from your mouth, a little to the side. Do not cover the microphone.
5. Make **one recording for each sentence**. Wait one second, speak, wait one second, stop.
6. Speak as you would to an older neighbour: friendly, clear and not fast. Say every date and time exactly. Do not add a greeting or your name.
7. Listen to it. If you hear noise or a mistake, record it again. Use no filters, effects or music.
8. Give each file the name in the table. The phone adds the ending itself, such as `.m4a`. If you cannot rename files, send them in the order of the table.

**Say these 16 sentences in Pidgin.** The English is only there to show what they mean.

| | File name | Say exactly this | In English |
|---|---|---|---|
| 1 | `president.pcm` | INEC talk say presidential election go hold on 16 January 2027. | According to INEC, the presidential election is on 16 January 2027. |
| 2 | `governor.pcm` | INEC talk say governorship election go hold on 6 February 2027, for the states wey dey take part. | According to INEC, the governorship election is on 6 February 2027, in the states that are taking part. |
| 3 | `hours.pcm` | INEC talk say voting dey start 8:30 for morning and e dey end 2:30 for afternoon. If you don dey for queue by 2:30, you still fit vote. | According to INEC, voting starts at 8:30 in the morning and ends at 2:30 in the afternoon. If you are already in the queue by 2:30, you can still vote. |
| 4 | `pvc.pcm` | You must carry your Permanent Voter Card, the PVC. INEC talk say nobody fit vote without am. | You must bring your Permanent Voter Card, the PVC. INEC says that nobody can vote without it. |
| 5 | `fingerprint.pcm` | INEC talk say if the BVAS machine no fit read your fingerprint, e go check your face instead. | According to INEC, if the BVAS machine cannot read your fingerprint, it checks your face instead. |
| 6 | `check-president.pcm` | Na this one you dey ask: “When dem go do presidential election?” | Did you mean: “When is the presidential election?” |
| 7 | `check-governor.pcm` | Na this one you dey ask: “When governorship election go be?” | Did you mean: “When is the governorship election?” |
| 8 | `check-hours.pcm` | Na this one you dey ask: “Wetin time voting dey start and end?” | Did you mean: “What time does voting start and end?” |
| 9 | `check-pvc.pcm` | Na this one you dey ask: “Wetin I go carry go vote?” | Did you mean: “What must I bring to vote?” |
| 10 | `check-fingerprint.pcm` | Na this one you dey ask: “If the machine no read my fingerprint nko?” | Did you mean: “What if the machine does not read my fingerprint?” |
| 11 | `say-again.pcm` | Abeg, I no hear you well. Ask me one more time. | Sorry, I didn't hear you well. Please ask again. |
| 12 | `offer-typing.pcm` | Abeg, I still no hear you well. You fit type your question instead. | Sorry, I still can't hear you well. You can type your question instead. |
| 13 | `switched.pcm` | Okay. I dey hear you. | Okay. I am listening. |
| 14 | `thanks.pcm` | You welcome. You fit ask another question anytime. | You are welcome. You can ask another question at any time. |
| 15 | `which-language.pcm` | Abeg, which language you wan make we talk? | Please, which language would you like us to speak? |
| 16 | `languages.pcm` | You fit ask me for English, Pidgin, Hausa, Yoruba or Igbo. Which one you want? | You can ask me in English, Pidgin, Hausa, Yoruba or Igbo. Which one would you like? |

**Then ask these 5 questions**, as you would ask a neighbour, but in exactly these words. InfoTrust does not play them to anybody. They test whether it understands you. Leave them out if you do not want them sent to a speech company (see the form).

| | File name | Ask exactly this | In English |
|---|---|---|---|
| 17 | `ask-president.pcm` | When dem go do presidential election? | When is the presidential election? |
| 18 | `ask-governor.pcm` | When governorship election go be? | When is the governorship election? |
| 19 | `ask-hours.pcm` | Wetin time voting dey start and end? | What time does voting start and end? |
| 20 | `ask-pvc.pcm` | Wetin I go carry go vote? | What must I bring to vote? |
| 21 | `ask-fingerprint.pcm` | If the machine no read my fingerprint nko? | What if the machine does not read my fingerprint? |

**Consent form** (a person fills this in and signs it before recording)

InfoTrust gives sourced information about Nigerian elections. It is not INEC and not a political party.

- I am 18 or older, and the voice on the recordings is mine.
- InfoTrust may play my recordings **in public**: in its app and website, in its AI4Elections submission, and in its demo video.
- InfoTrust may cut silence and change the file format. It will not change my words.
- InfoTrust will **not** clone or imitate my voice, will not use it to train a computer voice, and will not let others do so.
- **Test of the five questions.** Only if I say yes below, InfoTrust may send my recordings of the five questions to a speech company,
  which turns them into text. This shows whether InfoTrust understands my language. That company may keep them under its own terms.
  My other recordings are not sent to any speech company.
- My recordings and this form are kept in private storage. My name is not published unless I ask for it in writing.
- I may change my mind at any time, without giving a reason. InfoTrust then stops using my recordings and deletes them. It cannot
  take back copies that other people have already made, or a video that has already been handed in.
- If I change my mind, InfoTrust still keeps this signed form, in private, as proof of what was agreed.
- I was not told whom to vote for, and I may say no without any disadvantage.
- Payment, if any, was agreed as: ______________________________

| | |
|---|---|
| Speaker number (from the team) | |
| Full name | |
| Phone or email, only for questions about this form | |
| Language recorded | Pidgin |
| I have read this form, or it was read to me in a language I understand (yes or no) | |
| I agree to the public use described above (yes or no) | |
| My five questions may be sent to ElevenLabs, a company in the United States, for the test (yes or no) | |
| My five questions may also be sent to Spitch, another speech company, for the same test (yes or no) | |
| Signature and date | |
| Name and signature of the team member | |

<div style="page-break-before: always"></div>

## Hausa

Thank you for lending InfoTrust your voice. Please sign the form at the end of this page first.

**How to record with your phone** (about 20 minutes)

1. Read all the sentences aloud once. If one sounds wrong to you, **stop and tell us**. Do not record it and do not change it yourself.
2. Sit in a small, quiet room. Turn off the fan, the generator, the TV and the radio. Put the phone on "Do not disturb".
3. Use the recorder app of your phone ("Voice Memos" on an iPhone, "Recorder" on most others). Do not use a voice note in a chat app: it sounds worse.
4. Hold the phone one hand away from your mouth, a little to the side. Do not cover the microphone.
5. Make **one recording for each sentence**. Wait one second, speak, wait one second, stop.
6. Speak as you would to an older neighbour: friendly, clear and not fast. Say every date and time exactly. Do not add a greeting or your name.
7. Listen to it. If you hear noise or a mistake, record it again. Use no filters, effects or music.
8. Give each file the name in the table. The phone adds the ending itself, such as `.m4a`. If you cannot rename files, send them in the order of the table.

**Say these 16 sentences in Hausa.** The English is only there to show what they mean.

| | File name | Say exactly this | In English |
|---|---|---|---|
| 1 | `president.ha` | A cewar INEC, za a gudanar da zaɓen shugaban ƙasa ranar 16 ga Janairu, 2027. | According to INEC, the presidential election is on 16 January 2027. |
| 2 | `governor.ha` | A cewar INEC, za a gudanar da zaɓen gwamna ranar 6 ga Fabrairu, 2027, a jihohin da za su shiga zaɓen. | According to INEC, the governorship election is on 6 February 2027, in the states that are taking part. |
| 3 | `hours.ha` | A cewar INEC, ana fara kaɗa ƙuri'a da ƙarfe 8:30 na safe, a ƙare da ƙarfe 2:30 na rana. Idan kun riga kun shiga layi zuwa ƙarfe 2:30, za ku iya kaɗa ƙuri'a. | According to INEC, voting starts at 8:30 in the morning and ends at 2:30 in the afternoon. If you are already in the queue by 2:30, you can still vote. |
| 4 | `pvc.ha` | Dole ne ku zo da katin zaɓe na dindindin, wato PVC. INEC ta ce babu wanda zai iya kaɗa ƙuri'a ba tare da shi ba. | You must bring your Permanent Voter Card, the PVC. INEC says that nobody can vote without it. |
| 5 | `fingerprint.ha` | A cewar INEC, idan na'urar BVAS ba ta iya karanta zanen yatsanku ba, za ta duba fuskarku maimakon haka. | According to INEC, if the BVAS machine cannot read your fingerprint, it checks your face instead. |
| 6 | `check-president.ha` | Shin kana nufin: “Yaushe ne zaɓen shugaban ƙasa?” | Did you mean: “When is the presidential election?” |
| 7 | `check-governor.ha` | Shin kana nufin: “Yaushe ne zaɓen gwamna?” | Did you mean: “When is the governorship election?” |
| 8 | `check-hours.ha` | Shin kana nufin: “Da ƙarfe nawa ake fara zaɓe kuma a ƙare?” | Did you mean: “What time does voting start and end?” |
| 9 | `check-pvc.ha` | Shin kana nufin: “Me zan zo da shi domin kaɗa ƙuri'a?” | Did you mean: “What must I bring to vote?” |
| 10 | `check-fingerprint.ha` | Shin kana nufin: “Idan na'urar ba ta karanta zanen yatsana ba fa?” | Did you mean: “What if the machine does not read my fingerprint?” |
| 11 | `say-again.ha` | Yi haƙuri, ban ji sosai ba. Don Allah a sake tambaya. | Sorry, I didn't hear you well. Please ask again. |
| 12 | `offer-typing.ha` | Yi haƙuri, har yanzu ban ji sosai ba. Kana iya rubuta tambayarka. | Sorry, I still can't hear you well. You can type your question instead. |
| 13 | `switched.ha` | To. Ina sauraro. | Okay. I am listening. |
| 14 | `thanks.ha` | Babu komai. Kana iya sake yin wata tambaya a kowane lokaci. | You are welcome. You can ask another question at any time. |
| 15 | `which-language.ha` | Yi haƙuri, da wane harshe kake so mu yi magana? | Please, which language would you like us to speak? |
| 16 | `languages.ha` | Kana iya tambaya ta da Turanci, Pidgin, Hausa, Yarbanci ko Igbo. Wanne kake so? | You can ask me in English, Pidgin, Hausa, Yoruba or Igbo. Which one would you like? |

**Then ask these 5 questions**, as you would ask a neighbour, but in exactly these words. InfoTrust does not play them to anybody. They test whether it understands you. Leave them out if you do not want them sent to a speech company (see the form).

| | File name | Ask exactly this | In English |
|---|---|---|---|
| 17 | `ask-president.ha` | Yaushe ne zaɓen shugaban ƙasa? | When is the presidential election? |
| 18 | `ask-governor.ha` | Yaushe ne zaɓen gwamna? | When is the governorship election? |
| 19 | `ask-hours.ha` | Da ƙarfe nawa ake fara zaɓe kuma a ƙare? | What time does voting start and end? |
| 20 | `ask-pvc.ha` | Me zan zo da shi domin kaɗa ƙuri'a? | What must I bring to vote? |
| 21 | `ask-fingerprint.ha` | Idan na'urar ba ta karanta zanen yatsana ba fa? | What if the machine does not read my fingerprint? |

**Consent form** (a person fills this in and signs it before recording)

InfoTrust gives sourced information about Nigerian elections. It is not INEC and not a political party.

- I am 18 or older, and the voice on the recordings is mine.
- InfoTrust may play my recordings **in public**: in its app and website, in its AI4Elections submission, and in its demo video.
- InfoTrust may cut silence and change the file format. It will not change my words.
- InfoTrust will **not** clone or imitate my voice, will not use it to train a computer voice, and will not let others do so.
- **Test of the five questions.** Only if I say yes below, InfoTrust may send my recordings of the five questions to a speech company,
  which turns them into text. This shows whether InfoTrust understands my language. That company may keep them under its own terms.
  My other recordings are not sent to any speech company.
- My recordings and this form are kept in private storage. My name is not published unless I ask for it in writing.
- I may change my mind at any time, without giving a reason. InfoTrust then stops using my recordings and deletes them. It cannot
  take back copies that other people have already made, or a video that has already been handed in.
- If I change my mind, InfoTrust still keeps this signed form, in private, as proof of what was agreed.
- I was not told whom to vote for, and I may say no without any disadvantage.
- Payment, if any, was agreed as: ______________________________

| | |
|---|---|
| Speaker number (from the team) | |
| Full name | |
| Phone or email, only for questions about this form | |
| Language recorded | Hausa |
| I have read this form, or it was read to me in a language I understand (yes or no) | |
| I agree to the public use described above (yes or no) | |
| My five questions may be sent to ElevenLabs, a company in the United States, for the test (yes or no) | |
| My five questions may also be sent to Spitch, another speech company, for the same test (yes or no) | |
| Signature and date | |
| Name and signature of the team member | |

<div style="page-break-before: always"></div>

## Yoruba

Thank you for lending InfoTrust your voice. Please sign the form at the end of this page first.

**How to record with your phone** (about 20 minutes)

1. Read all the sentences aloud once. If one sounds wrong to you, **stop and tell us**. Do not record it and do not change it yourself.
2. Sit in a small, quiet room. Turn off the fan, the generator, the TV and the radio. Put the phone on "Do not disturb".
3. Use the recorder app of your phone ("Voice Memos" on an iPhone, "Recorder" on most others). Do not use a voice note in a chat app: it sounds worse.
4. Hold the phone one hand away from your mouth, a little to the side. Do not cover the microphone.
5. Make **one recording for each sentence**. Wait one second, speak, wait one second, stop.
6. Speak as you would to an older neighbour: friendly, clear and not fast. Say every date and time exactly. Do not add a greeting or your name.
7. Listen to it. If you hear noise or a mistake, record it again. Use no filters, effects or music.
8. Give each file the name in the table. The phone adds the ending itself, such as `.m4a`. If you cannot rename files, send them in the order of the table.

**Say these 16 sentences in Yoruba.** The English is only there to show what they mean.

| | File name | Say exactly this | In English |
|---|---|---|---|
| 1 | `president.yo` | Gẹ́gẹ́ bí INEC ṣe sọ, ìdìbò ààrẹ yóò wáyé ní ọjọ́ 16 oṣù January, ọdún 2027. | According to INEC, the presidential election is on 16 January 2027. |
| 2 | `governor.yo` | Gẹ́gẹ́ bí INEC ṣe sọ, ìdìbò gómìnà yóò wáyé ní ọjọ́ 6 oṣù February, ọdún 2027, ní àwọn ìpínlẹ̀ tí ìdìbò náà kàn. | According to INEC, the governorship election is on 6 February 2027, in the states that are taking part. |
| 3 | `hours.yo` | Gẹ́gẹ́ bí INEC ṣe sọ, ìdìbò máa ń bẹ̀rẹ̀ ní aago 8:30 àárọ̀, ó sì máa ń parí ní aago 2:30 ọ̀sán. Tí ẹ bá ti wà lórí ìlà ní aago 2:30, ẹ ṣì lè dìbò. | According to INEC, voting starts at 8:30 in the morning and ends at 2:30 in the afternoon. If you are already in the queue by 2:30, you can still vote. |
| 4 | `pvc.yo` | Ẹ gbọ́dọ̀ mú káàdì ìdìbò alálòpẹ́ yín, ìyẹn PVC, wá. INEC sọ pé kò sí ẹni tó lè dìbò láìsí i. | You must bring your Permanent Voter Card, the PVC. INEC says that nobody can vote without it. |
| 5 | `fingerprint.yo` | Gẹ́gẹ́ bí INEC ṣe sọ, tí ẹ̀rọ BVAS kò bá lè ka ìka ọwọ́ yín, yóò yẹ ojú yín wò dípò rẹ̀. | According to INEC, if the BVAS machine cannot read your fingerprint, it checks your face instead. |
| 6 | `check-president.yo` | Ṣé ohun tí ẹ ń béèrè ni: “Ìgbà wo ni ìdìbò ààrẹ?” | Did you mean: “When is the presidential election?” |
| 7 | `check-governor.yo` | Ṣé ohun tí ẹ ń béèrè ni: “Ìgbà wo ni ìdìbò gómìnà?” | Did you mean: “When is the governorship election?” |
| 8 | `check-hours.yo` | Ṣé ohun tí ẹ ń béèrè ni: “Aago mélòó ni ìdìbò máa bẹ̀rẹ̀, aago mélòó ni yóò sì parí?” | Did you mean: “What time does voting start and end?” |
| 9 | `check-pvc.yo` | Ṣé ohun tí ẹ ń béèrè ni: “Kí ni mo gbọ́dọ̀ mú wá láti dìbò?” | Did you mean: “What must I bring to vote?” |
| 10 | `check-fingerprint.yo` | Ṣé ohun tí ẹ ń béèrè ni: “Tí ẹ̀rọ náà kò bá ka ìka ọwọ́ mi ńkọ́?” | Did you mean: “What if the machine does not read my fingerprint?” |
| 11 | `say-again.yo` | Ẹ jọ̀ọ́, mi ò gbọ́ yín dáadáa. Ẹ béèrè lẹ́ẹ̀kan sí i. | Sorry, I didn't hear you well. Please ask again. |
| 12 | `offer-typing.yo` | Ẹ jọ̀ọ́, mi ò tíì gbọ́ yín dáadáa. Ẹ lè tẹ ìbéèrè yín dípò rẹ̀. | Sorry, I still can't hear you well. You can type your question instead. |
| 13 | `switched.yo` | Ó dára. Mò ń gbọ́. | Okay. I am listening. |
| 14 | `thanks.yo` | Kò tọ́pẹ́. Ẹ lè béèrè ìbéèrè míràn nígbàkígbà. | You are welcome. You can ask another question at any time. |
| 15 | `which-language.yo` | Ẹ jọ̀ọ́, èdè wo ni ẹ fẹ́ ká sọ? | Please, which language would you like us to speak? |
| 16 | `languages.yo` | Ẹ lè bi mí ní Gẹ̀ẹ́sì, Pidgin, Hausa, Yorùbá tàbí Igbo. Èwo ni ẹ fẹ́? | You can ask me in English, Pidgin, Hausa, Yoruba or Igbo. Which one would you like? |

**Then ask these 5 questions**, as you would ask a neighbour, but in exactly these words. InfoTrust does not play them to anybody. They test whether it understands you. Leave them out if you do not want them sent to a speech company (see the form).

| | File name | Ask exactly this | In English |
|---|---|---|---|
| 17 | `ask-president.yo` | Ìgbà wo ni ìdìbò ààrẹ? | When is the presidential election? |
| 18 | `ask-governor.yo` | Ìgbà wo ni ìdìbò gómìnà? | When is the governorship election? |
| 19 | `ask-hours.yo` | Aago mélòó ni ìdìbò máa bẹ̀rẹ̀, aago mélòó ni yóò sì parí? | What time does voting start and end? |
| 20 | `ask-pvc.yo` | Kí ni mo gbọ́dọ̀ mú wá láti dìbò? | What must I bring to vote? |
| 21 | `ask-fingerprint.yo` | Tí ẹ̀rọ náà kò bá ka ìka ọwọ́ mi ńkọ́? | What if the machine does not read my fingerprint? |

**Consent form** (a person fills this in and signs it before recording)

InfoTrust gives sourced information about Nigerian elections. It is not INEC and not a political party.

- I am 18 or older, and the voice on the recordings is mine.
- InfoTrust may play my recordings **in public**: in its app and website, in its AI4Elections submission, and in its demo video.
- InfoTrust may cut silence and change the file format. It will not change my words.
- InfoTrust will **not** clone or imitate my voice, will not use it to train a computer voice, and will not let others do so.
- **Test of the five questions.** Only if I say yes below, InfoTrust may send my recordings of the five questions to a speech company,
  which turns them into text. This shows whether InfoTrust understands my language. That company may keep them under its own terms.
  My other recordings are not sent to any speech company.
- My recordings and this form are kept in private storage. My name is not published unless I ask for it in writing.
- I may change my mind at any time, without giving a reason. InfoTrust then stops using my recordings and deletes them. It cannot
  take back copies that other people have already made, or a video that has already been handed in.
- If I change my mind, InfoTrust still keeps this signed form, in private, as proof of what was agreed.
- I was not told whom to vote for, and I may say no without any disadvantage.
- Payment, if any, was agreed as: ______________________________

| | |
|---|---|
| Speaker number (from the team) | |
| Full name | |
| Phone or email, only for questions about this form | |
| Language recorded | Yoruba |
| I have read this form, or it was read to me in a language I understand (yes or no) | |
| I agree to the public use described above (yes or no) | |
| My five questions may be sent to ElevenLabs, a company in the United States, for the test (yes or no) | |
| My five questions may also be sent to Spitch, another speech company, for the same test (yes or no) | |
| Signature and date | |
| Name and signature of the team member | |

<div style="page-break-before: always"></div>

## Igbo

Thank you for lending InfoTrust your voice. Please sign the form at the end of this page first.

**How to record with your phone** (about 20 minutes)

1. Read all the sentences aloud once. If one sounds wrong to you, **stop and tell us**. Do not record it and do not change it yourself.
2. Sit in a small, quiet room. Turn off the fan, the generator, the TV and the radio. Put the phone on "Do not disturb".
3. Use the recorder app of your phone ("Voice Memos" on an iPhone, "Recorder" on most others). Do not use a voice note in a chat app: it sounds worse.
4. Hold the phone one hand away from your mouth, a little to the side. Do not cover the microphone.
5. Make **one recording for each sentence**. Wait one second, speak, wait one second, stop.
6. Speak as you would to an older neighbour: friendly, clear and not fast. Say every date and time exactly. Do not add a greeting or your name.
7. Listen to it. If you hear noise or a mistake, record it again. Use no filters, effects or music.
8. Give each file the name in the table. The phone adds the ending itself, such as `.m4a`. If you cannot rename files, send them in the order of the table.

**Say these 16 sentences in Igbo.** The English is only there to show what they mean.

| | File name | Say exactly this | In English |
|---|---|---|---|
| 1 | `president.ig` | Dịka INEC si kwuo, a ga-eme ntuli aka onyeisi ala n'abalị 16 nke ọnwa Jenụwarị, afọ 2027. | According to INEC, the presidential election is on 16 January 2027. |
| 2 | `governor.ig` | Dịka INEC si kwuo, a ga-eme ntuli aka gọvanọ n'abalị 6 nke ọnwa Febụwarị, afọ 2027, na steeti ndị so na ya. | According to INEC, the governorship election is on 6 February 2027, in the states that are taking part. |
| 3 | `hours.ig` | Dịka INEC si kwuo, ịtụ vootu na-amalite n'elekere 8:30 nke ụtụtụ ma na-akwụsị n'elekere 2:30 nke ehihie. Ọ bụrụ na ị nọrịị n'ahịrị ka ọ na-erule elekere 2:30, ị ka nwere ike ịtụ vootu. | According to INEC, voting starts at 8:30 in the morning and ends at 2:30 in the afternoon. If you are already in the queue by 2:30, you can still vote. |
| 4 | `pvc.ig` | Ị ga-ewetarịrị kaadị ntuli aka gị na-adịgide adịgide, ya bụ PVC. INEC kwuru na ọ dịghị onye nwere ike ịtụ vootu na-enweghị ya. | You must bring your Permanent Voter Card, the PVC. INEC says that nobody can vote without it. |
| 5 | `fingerprint.ig` | Dịka INEC si kwuo, ọ bụrụ na igwe BVAS enweghị ike ịgụ akara mkpịsị aka gị, ọ ga-elele ihu gị kama. | According to INEC, if the BVAS machine cannot read your fingerprint, it checks your face instead. |
| 6 | `check-president.ig` | Ọ bụ ihe a ka ị na-ajụ: “Kedu mgbe a ga-eme ntuli aka onyeisi ala?” | Did you mean: “When is the presidential election?” |
| 7 | `check-governor.ig` | Ọ bụ ihe a ka ị na-ajụ: “Kedu mgbe a ga-eme ntuli aka gọvanọ?” | Did you mean: “When is the governorship election?” |
| 8 | `check-hours.ig` | Ọ bụ ihe a ka ị na-ajụ: “Kedu elekere ịtụ vootu na-amalite na nke ọ na-akwụsị?” | Did you mean: “What time does voting start and end?” |
| 9 | `check-pvc.ig` | Ọ bụ ihe a ka ị na-ajụ: “Gịnị ka m ga-ewete iji tụọ vootu?” | Did you mean: “What must I bring to vote?” |
| 10 | `check-fingerprint.ig` | Ọ bụ ihe a ka ị na-ajụ: “Ọ bụrụ na igwe ahụ agụghị akara mkpịsị aka m?” | Did you mean: “What if the machine does not read my fingerprint?” |
| 11 | `say-again.ig` | Ndo, anụghị m gị nke ọma. Biko jụọ m ọzọ. | Sorry, I didn't hear you well. Please ask again. |
| 12 | `offer-typing.ig` | Ndo, anụbeghị m gị nke ọma. Ị nwere ike ide ajụjụ gị kama. | Sorry, I still can't hear you well. You can type your question instead. |
| 13 | `switched.ig` | Ọ dị mma. Ana m ege ntị. | Okay. I am listening. |
| 14 | `thanks.ig` | Ọ dị mma. Ị nwere ike ịjụ ajụjụ ọzọ mgbe ọ bụla. | You are welcome. You can ask another question at any time. |
| 15 | `which-language.ig` | Biko, kedu asụsụ ị chọrọ ka anyị sụọ? | Please, which language would you like us to speak? |
| 16 | `languages.ig` | Ị nwere ike ịjụ m ajụjụ na Bekee, Pidgin, Hausa, Yoruba maọbụ Igbo. Kedu nke ị chọrọ? | You can ask me in English, Pidgin, Hausa, Yoruba or Igbo. Which one would you like? |

**Then ask these 5 questions**, as you would ask a neighbour, but in exactly these words. InfoTrust does not play them to anybody. They test whether it understands you. Leave them out if you do not want them sent to a speech company (see the form).

| | File name | Ask exactly this | In English |
|---|---|---|---|
| 17 | `ask-president.ig` | Kedu mgbe a ga-eme ntuli aka onyeisi ala? | When is the presidential election? |
| 18 | `ask-governor.ig` | Kedu mgbe a ga-eme ntuli aka gọvanọ? | When is the governorship election? |
| 19 | `ask-hours.ig` | Kedu elekere ịtụ vootu na-amalite na nke ọ na-akwụsị? | What time does voting start and end? |
| 20 | `ask-pvc.ig` | Gịnị ka m ga-ewete iji tụọ vootu? | What must I bring to vote? |
| 21 | `ask-fingerprint.ig` | Ọ bụrụ na igwe ahụ agụghị akara mkpịsị aka m? | What if the machine does not read my fingerprint? |

**Consent form** (a person fills this in and signs it before recording)

InfoTrust gives sourced information about Nigerian elections. It is not INEC and not a political party.

- I am 18 or older, and the voice on the recordings is mine.
- InfoTrust may play my recordings **in public**: in its app and website, in its AI4Elections submission, and in its demo video.
- InfoTrust may cut silence and change the file format. It will not change my words.
- InfoTrust will **not** clone or imitate my voice, will not use it to train a computer voice, and will not let others do so.
- **Test of the five questions.** Only if I say yes below, InfoTrust may send my recordings of the five questions to a speech company,
  which turns them into text. This shows whether InfoTrust understands my language. That company may keep them under its own terms.
  My other recordings are not sent to any speech company.
- My recordings and this form are kept in private storage. My name is not published unless I ask for it in writing.
- I may change my mind at any time, without giving a reason. InfoTrust then stops using my recordings and deletes them. It cannot
  take back copies that other people have already made, or a video that has already been handed in.
- If I change my mind, InfoTrust still keeps this signed form, in private, as proof of what was agreed.
- I was not told whom to vote for, and I may say no without any disadvantage.
- Payment, if any, was agreed as: ______________________________

| | |
|---|---|
| Speaker number (from the team) | |
| Full name | |
| Phone or email, only for questions about this form | |
| Language recorded | Igbo |
| I have read this form, or it was read to me in a language I understand (yes or no) | |
| I agree to the public use described above (yes or no) | |
| My five questions may be sent to ElevenLabs, a company in the United States, for the test (yes or no) | |
| My five questions may also be sent to Spitch, another speech company, for the same test (yes or no) | |
| Signature and date | |
| Name and signature of the team member | |
