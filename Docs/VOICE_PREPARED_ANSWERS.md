# Five prepared answers, for native speakers to check

InfoTrust writes and translates its answers with a computer. For the five questions below, a person can check the
words **before** any voter hears them. There are 25 texts: 5 questions in 5 languages.

**No native speaker has checked any of them yet. None is approved, so InfoTrust uses none of them.**
Written 2026-12-28. This replaces the plan for 100 answers of 2026-12-27.

## For native speakers

You do not need to know anything about computers. Please find your language below. It takes about ten minutes.

1. Read each text aloud, as if to an older voter who does not know you.
2. Compare it with the English. It must say the same: no more and no less. Take special care with the date, the time and "not".
3. Write **yes**, **no** or **not sure** after "Correct?". If no, write what you would say after "Better wording".
4. Please check "Asked as" too. Is that how people really ask? A question that is asked in other words gets the usual
   computer-made answer, not a wrong one.

## For the team

**Approving.** When a native speaker has said yes, the owner says which texts are approved, for example "president.ha". Each approved
text gets one line in `APPROVED` in `backend/app/modules/ai/prepared_texts.py`, with the code shown next to it below:

```python
APPROVED = {"president.ha": "the code"}
```

**An approval ends by itself** when any of these happens. InfoTrust then gives its usual answer.

- The text, or a wording of the question, is changed. The code changes with it.
- INEC's page is changed, corrected, replaced or withdrawn, or the source is switched off. This is checked in the database
  each time, before the text is used. All five languages stop together.
- The day has passed: 16 January 2027 for the presidential election, 6 February 2027 for the others.

**What stays the same.** Every question is still searched and checked as before, and the screen shows the same sources. An approved
text only takes the place of the wording, and only if the usual answer was found on the same INEC page and holds the same
numbers. So prepared answers make the words safer, not faster.

**Speaking.** An approved text is spoken only if the voice of its language is switched on (see `VOICE_FIRST.md`). Otherwise it is shown in
writing. It is used for spoken questions only.

**The pages.** The texts were written from INEC's election calendar and voter education pages as approved on 19 December 2026. If the
live site holds another version, the server logs `voice.prepared.source_changed` and uses no text from that page. Somebody
must then compare the texts with the new page, and update its fingerprint in the same file. That cancels the old approvals.

The part below is printed by `python -m app.modules.ai.prepared_texts`. Do not change it by hand; a test compares the two.

## English

**president.en** · code `f5f876ffe7`

- Asked as: When is the presidential election? / What is the date of the presidential election?
- InfoTrust says: **According to INEC, the presidential election is on 16 January 2027.**
- Correct? (yes, no or not sure):
- Better wording:

**governor.en** · code `ef76a55573`

- Asked as: When is the governorship election? / What is the date of the governorship election?
- InfoTrust says: **According to INEC, the governorship election is on 6 February 2027, in the states that are taking part.**
- Correct? (yes, no or not sure):
- Better wording:

**hours.en** · code `4b30b47ddd`

- Asked as: What time does voting start and end? / What time do polling units open? / When do polling units open and close?
- InfoTrust says: **According to INEC, voting starts at 8:30 in the morning and ends at 2:30 in the afternoon. If you are already in the queue by 2:30, you can still vote.**
- Correct? (yes, no or not sure):
- Better wording:

**pvc.en** · code `2b8fa11c30`

- Asked as: What must I bring to vote? / What do I need to bring to vote? / Can I vote without a PVC?
- InfoTrust says: **You must bring your Permanent Voter Card, the PVC. INEC says that nobody can vote without it.**
- Correct? (yes, no or not sure):
- Better wording:

**fingerprint.en** · code `4cb57c0bda`

- Asked as: What if the machine does not read my fingerprint? / What if my fingerprint does not work?
- InfoTrust says: **According to INEC, if the BVAS machine cannot read your fingerprint, it checks your face instead.**
- Correct? (yes, no or not sure):
- Better wording:

## Pidgin

**president.pcm** · code `135b468d51`

- Asked as: When dem go do presidential election? / Wetin be the date of presidential election?
- InfoTrust says: **INEC talk say presidential election go hold on 16 January 2027.**
- In English: According to INEC, the presidential election is on 16 January 2027.
- Correct? (yes, no or not sure):
- Better wording:

**governor.pcm** · code `71058d9f47`

- Asked as: When governorship election go be? / Wetin be the date of governorship election?
- InfoTrust says: **INEC talk say governorship election go hold on 6 February 2027, for the states wey dey take part.**
- In English: According to INEC, the governorship election is on 6 February 2027, in the states that are taking part.
- Correct? (yes, no or not sure):
- Better wording:

**hours.pcm** · code `be87960619`

- Asked as: Wetin time voting dey start and end? / Wetin time polling unit dey open?
- InfoTrust says: **INEC talk say voting dey start 8:30 for morning and e dey end 2:30 for afternoon. If you don dey for queue by 2:30, you still fit vote.**
- In English: According to INEC, voting starts at 8:30 in the morning and ends at 2:30 in the afternoon. If you are already in the queue by 2:30, you can still vote.
- Correct? (yes, no or not sure):
- Better wording:

**pvc.pcm** · code `1da636b855`

- Asked as: Wetin I go carry go vote? / I fit vote without PVC?
- InfoTrust says: **You must carry your Permanent Voter Card, the PVC. INEC talk say nobody fit vote without am.**
- In English: You must bring your Permanent Voter Card, the PVC. INEC says that nobody can vote without it.
- Correct? (yes, no or not sure):
- Better wording:

**fingerprint.pcm** · code `c0487ee022`

- Asked as: If the machine no read my fingerprint nko? / Wetin go happen if BVAS no read my fingerprint?
- InfoTrust says: **INEC talk say if the BVAS machine no fit read your fingerprint, e go check your face instead.**
- In English: According to INEC, if the BVAS machine cannot read your fingerprint, it checks your face instead.
- Correct? (yes, no or not sure):
- Better wording:

**check-president.pcm** · code `81e75b7d66`

- InfoTrust says: **Na this one you dey ask: “When dem go do presidential election?”**
- In English: Did you mean: “When is the presidential election?”
- Correct? (yes, no or not sure):
- Better wording:

**check-governor.pcm** · code `6463105b7c`

- InfoTrust says: **Na this one you dey ask: “When governorship election go be?”**
- In English: Did you mean: “When is the governorship election?”
- Correct? (yes, no or not sure):
- Better wording:

**check-hours.pcm** · code `baf0bf1089`

- InfoTrust says: **Na this one you dey ask: “Wetin time voting dey start and end?”**
- In English: Did you mean: “What time does voting start and end?”
- Correct? (yes, no or not sure):
- Better wording:

**check-pvc.pcm** · code `27bdec4145`

- InfoTrust says: **Na this one you dey ask: “Wetin I go carry go vote?”**
- In English: Did you mean: “What must I bring to vote?”
- Correct? (yes, no or not sure):
- Better wording:

**check-fingerprint.pcm** · code `c204fd1383`

- InfoTrust says: **Na this one you dey ask: “If the machine no read my fingerprint nko?”**
- In English: Did you mean: “What if the machine does not read my fingerprint?”
- Correct? (yes, no or not sure):
- Better wording:

**say-again.pcm** · code `5d42ef2a76`

- InfoTrust says: **Abeg, I no hear you well. Ask me one more time.**
- In English: Sorry, I didn't hear you well. Please ask again.
- Correct? (yes, no or not sure):
- Better wording:

**offer-typing.pcm** · code `5bb095a329`

- InfoTrust says: **Abeg, I still no hear you well. You fit type your question instead.**
- In English: Sorry, I still can't hear you well. You can type your question instead.
- Correct? (yes, no or not sure):
- Better wording:

**switched.pcm** · code `e7dec17fbc`

- InfoTrust says: **Okay. I dey hear you.**
- In English: Okay. I am listening.
- Correct? (yes, no or not sure):
- Better wording:

**thanks.pcm** · code `7f4a92fe52`

- InfoTrust says: **You welcome. You fit ask another question anytime.**
- In English: You are welcome. You can ask another question at any time.
- Correct? (yes, no or not sure):
- Better wording:

**which-language.pcm** · code `d9916ffedf`

- InfoTrust says: **Abeg, which language you wan make we talk?**
- In English: Please, which language would you like us to speak?
- Correct? (yes, no or not sure):
- Better wording:

**languages.pcm** · code `0d50831b95`

- InfoTrust says: **You fit ask me for English, Pidgin, Hausa, Yoruba or Igbo. Which one you want?**
- In English: You can ask me in English, Pidgin, Hausa, Yoruba or Igbo. Which one would you like?
- Correct? (yes, no or not sure):
- Better wording:

## Hausa

**president.ha** · code `a57da440bf`

- Asked as: Yaushe ne zaɓen shugaban ƙasa? / Wace rana ce za a yi zaɓen shugaban ƙasa?
- InfoTrust says: **A cewar INEC, za a gudanar da zaɓen shugaban ƙasa ranar 16 ga Janairu, 2027.**
- In English: According to INEC, the presidential election is on 16 January 2027.
- Correct? (yes, no or not sure):
- Better wording:

**governor.ha** · code `9eebfe1ca0`

- Asked as: Yaushe ne zaɓen gwamna? / Wace rana ce za a yi zaɓen gwamna?
- InfoTrust says: **A cewar INEC, za a gudanar da zaɓen gwamna ranar 6 ga Fabrairu, 2027, a jihohin da za su shiga zaɓen.**
- In English: According to INEC, the governorship election is on 6 February 2027, in the states that are taking part.
- Correct? (yes, no or not sure):
- Better wording:

**hours.ha** · code `4192f7a8b7`

- Asked as: Da ƙarfe nawa ake fara zaɓe kuma a ƙare? / Yaushe ake buɗe rumfunan zaɓe?
- InfoTrust says: **A cewar INEC, ana fara kaɗa ƙuri'a da ƙarfe 8:30 na safe, a ƙare da ƙarfe 2:30 na rana. Idan kun riga kun shiga layi zuwa ƙarfe 2:30, za ku iya kaɗa ƙuri'a.**
- In English: According to INEC, voting starts at 8:30 in the morning and ends at 2:30 in the afternoon. If you are already in the queue by 2:30, you can still vote.
- Correct? (yes, no or not sure):
- Better wording:

**pvc.ha** · code `b5d385ca43`

- Asked as: Me zan zo da shi domin kaɗa ƙuri'a? / Zan iya kaɗa ƙuri'a ba tare da PVC ba?
- InfoTrust says: **Dole ne ku zo da katin zaɓe na dindindin, wato PVC. INEC ta ce babu wanda zai iya kaɗa ƙuri'a ba tare da shi ba.**
- In English: You must bring your Permanent Voter Card, the PVC. INEC says that nobody can vote without it.
- Correct? (yes, no or not sure):
- Better wording:

**fingerprint.ha** · code `b5acee05e9`

- Asked as: Idan na'urar ba ta karanta zanen yatsana ba fa? / Me zai faru idan BVAS ba ta karanta zanen yatsana ba?
- InfoTrust says: **A cewar INEC, idan na'urar BVAS ba ta iya karanta zanen yatsanku ba, za ta duba fuskarku maimakon haka.**
- In English: According to INEC, if the BVAS machine cannot read your fingerprint, it checks your face instead.
- Correct? (yes, no or not sure):
- Better wording:

**check-president.ha** · code `f9cf6aaac1`

- InfoTrust says: **Shin kana nufin: “Yaushe ne zaɓen shugaban ƙasa?”**
- In English: Did you mean: “When is the presidential election?”
- Correct? (yes, no or not sure):
- Better wording:

**check-governor.ha** · code `392a119c69`

- InfoTrust says: **Shin kana nufin: “Yaushe ne zaɓen gwamna?”**
- In English: Did you mean: “When is the governorship election?”
- Correct? (yes, no or not sure):
- Better wording:

**check-hours.ha** · code `02cb875e29`

- InfoTrust says: **Shin kana nufin: “Da ƙarfe nawa ake fara zaɓe kuma a ƙare?”**
- In English: Did you mean: “What time does voting start and end?”
- Correct? (yes, no or not sure):
- Better wording:

**check-pvc.ha** · code `7a89d9ffe5`

- InfoTrust says: **Shin kana nufin: “Me zan zo da shi domin kaɗa ƙuri'a?”**
- In English: Did you mean: “What must I bring to vote?”
- Correct? (yes, no or not sure):
- Better wording:

**check-fingerprint.ha** · code `2d60576105`

- InfoTrust says: **Shin kana nufin: “Idan na'urar ba ta karanta zanen yatsana ba fa?”**
- In English: Did you mean: “What if the machine does not read my fingerprint?”
- Correct? (yes, no or not sure):
- Better wording:

**say-again.ha** · code `227d30b802`

- InfoTrust says: **Yi haƙuri, ban ji sosai ba. Don Allah a sake tambaya.**
- In English: Sorry, I didn't hear you well. Please ask again.
- Correct? (yes, no or not sure):
- Better wording:

**offer-typing.ha** · code `c5770aca0f`

- InfoTrust says: **Yi haƙuri, har yanzu ban ji sosai ba. Kana iya rubuta tambayarka.**
- In English: Sorry, I still can't hear you well. You can type your question instead.
- Correct? (yes, no or not sure):
- Better wording:

**switched.ha** · code `84f843a130`

- InfoTrust says: **To. Ina sauraro.**
- In English: Okay. I am listening.
- Correct? (yes, no or not sure):
- Better wording:

**thanks.ha** · code `61dc412d85`

- InfoTrust says: **Babu komai. Kana iya sake yin wata tambaya a kowane lokaci.**
- In English: You are welcome. You can ask another question at any time.
- Correct? (yes, no or not sure):
- Better wording:

**which-language.ha** · code `2197f6e868`

- InfoTrust says: **Yi haƙuri, da wane harshe kake so mu yi magana?**
- In English: Please, which language would you like us to speak?
- Correct? (yes, no or not sure):
- Better wording:

**languages.ha** · code `24ec4eafa5`

- InfoTrust says: **Kana iya tambaya ta da Turanci, Pidgin, Hausa, Yarbanci ko Igbo. Wanne kake so?**
- In English: You can ask me in English, Pidgin, Hausa, Yoruba or Igbo. Which one would you like?
- Correct? (yes, no or not sure):
- Better wording:

## Yoruba

**president.yo** · code `e83d09ab5e`

- Asked as: Ìgbà wo ni ìdìbò ààrẹ? / Ọjọ́ wo ni wọ́n máa dìbò yan ààrẹ?
- InfoTrust says: **Gẹ́gẹ́ bí INEC ṣe sọ, ìdìbò ààrẹ yóò wáyé ní ọjọ́ 16 oṣù January, ọdún 2027.**
- In English: According to INEC, the presidential election is on 16 January 2027.
- Correct? (yes, no or not sure):
- Better wording:

**governor.yo** · code `b590c99900`

- Asked as: Ìgbà wo ni ìdìbò gómìnà? / Ọjọ́ wo ni wọ́n máa dìbò yan gómìnà?
- InfoTrust says: **Gẹ́gẹ́ bí INEC ṣe sọ, ìdìbò gómìnà yóò wáyé ní ọjọ́ 6 oṣù February, ọdún 2027, ní àwọn ìpínlẹ̀ tí ìdìbò náà kàn.**
- In English: According to INEC, the governorship election is on 6 February 2027, in the states that are taking part.
- Correct? (yes, no or not sure):
- Better wording:

**hours.yo** · code `59b21eb85c`

- Asked as: Aago mélòó ni ìdìbò máa bẹ̀rẹ̀, aago mélòó ni yóò sì parí? / Ìgbà wo ni wọ́n máa ṣí ibùdó ìdìbò?
- InfoTrust says: **Gẹ́gẹ́ bí INEC ṣe sọ, ìdìbò máa ń bẹ̀rẹ̀ ní aago 8:30 àárọ̀, ó sì máa ń parí ní aago 2:30 ọ̀sán. Tí ẹ bá ti wà lórí ìlà ní aago 2:30, ẹ ṣì lè dìbò.**
- In English: According to INEC, voting starts at 8:30 in the morning and ends at 2:30 in the afternoon. If you are already in the queue by 2:30, you can still vote.
- Correct? (yes, no or not sure):
- Better wording:

**pvc.yo** · code `0fa1f536c9`

- Asked as: Kí ni mo gbọ́dọ̀ mú wá láti dìbò? / Ṣé mo lè dìbò láìsí PVC?
- InfoTrust says: **Ẹ gbọ́dọ̀ mú káàdì ìdìbò alálòpẹ́ yín, ìyẹn PVC, wá. INEC sọ pé kò sí ẹni tó lè dìbò láìsí i.**
- In English: You must bring your Permanent Voter Card, the PVC. INEC says that nobody can vote without it.
- Correct? (yes, no or not sure):
- Better wording:

**fingerprint.yo** · code `dcae29fe3b`

- Asked as: Tí ẹ̀rọ náà kò bá ka ìka ọwọ́ mi ńkọ́? / Kí ló máa ṣẹlẹ̀ tí BVAS kò bá ka ìka ọwọ́ mi?
- InfoTrust says: **Gẹ́gẹ́ bí INEC ṣe sọ, tí ẹ̀rọ BVAS kò bá lè ka ìka ọwọ́ yín, yóò yẹ ojú yín wò dípò rẹ̀.**
- In English: According to INEC, if the BVAS machine cannot read your fingerprint, it checks your face instead.
- Correct? (yes, no or not sure):
- Better wording:

**check-president.yo** · code `a17ca684f9`

- InfoTrust says: **Ṣé ohun tí ẹ ń béèrè ni: “Ìgbà wo ni ìdìbò ààrẹ?”**
- In English: Did you mean: “When is the presidential election?”
- Correct? (yes, no or not sure):
- Better wording:

**check-governor.yo** · code `b42859ca29`

- InfoTrust says: **Ṣé ohun tí ẹ ń béèrè ni: “Ìgbà wo ni ìdìbò gómìnà?”**
- In English: Did you mean: “When is the governorship election?”
- Correct? (yes, no or not sure):
- Better wording:

**check-hours.yo** · code `d76f4a476f`

- InfoTrust says: **Ṣé ohun tí ẹ ń béèrè ni: “Aago mélòó ni ìdìbò máa bẹ̀rẹ̀, aago mélòó ni yóò sì parí?”**
- In English: Did you mean: “What time does voting start and end?”
- Correct? (yes, no or not sure):
- Better wording:

**check-pvc.yo** · code `b946485295`

- InfoTrust says: **Ṣé ohun tí ẹ ń béèrè ni: “Kí ni mo gbọ́dọ̀ mú wá láti dìbò?”**
- In English: Did you mean: “What must I bring to vote?”
- Correct? (yes, no or not sure):
- Better wording:

**check-fingerprint.yo** · code `13874d2845`

- InfoTrust says: **Ṣé ohun tí ẹ ń béèrè ni: “Tí ẹ̀rọ náà kò bá ka ìka ọwọ́ mi ńkọ́?”**
- In English: Did you mean: “What if the machine does not read my fingerprint?”
- Correct? (yes, no or not sure):
- Better wording:

**say-again.yo** · code `c325049dc4`

- InfoTrust says: **Ẹ jọ̀ọ́, mi ò gbọ́ yín dáadáa. Ẹ béèrè lẹ́ẹ̀kan sí i.**
- In English: Sorry, I didn't hear you well. Please ask again.
- Correct? (yes, no or not sure):
- Better wording:

**offer-typing.yo** · code `daeb9c3135`

- InfoTrust says: **Ẹ jọ̀ọ́, mi ò tíì gbọ́ yín dáadáa. Ẹ lè tẹ ìbéèrè yín dípò rẹ̀.**
- In English: Sorry, I still can't hear you well. You can type your question instead.
- Correct? (yes, no or not sure):
- Better wording:

**switched.yo** · code `4d3c037f17`

- InfoTrust says: **Ó dára. Mò ń gbọ́.**
- In English: Okay. I am listening.
- Correct? (yes, no or not sure):
- Better wording:

**thanks.yo** · code `e1737535e9`

- InfoTrust says: **Kò tọ́pẹ́. Ẹ lè béèrè ìbéèrè míràn nígbàkígbà.**
- In English: You are welcome. You can ask another question at any time.
- Correct? (yes, no or not sure):
- Better wording:

**which-language.yo** · code `4e85304cc7`

- InfoTrust says: **Ẹ jọ̀ọ́, èdè wo ni ẹ fẹ́ ká sọ?**
- In English: Please, which language would you like us to speak?
- Correct? (yes, no or not sure):
- Better wording:

**languages.yo** · code `b705f04694`

- InfoTrust says: **Ẹ lè bi mí ní Gẹ̀ẹ́sì, Pidgin, Hausa, Yorùbá tàbí Igbo. Èwo ni ẹ fẹ́?**
- In English: You can ask me in English, Pidgin, Hausa, Yoruba or Igbo. Which one would you like?
- Correct? (yes, no or not sure):
- Better wording:

## Igbo

**president.ig** · code `2286c4706e`

- Asked as: Kedu mgbe a ga-eme ntuli aka onyeisi ala? / Kedu ụbọchị ntuli aka onyeisi ala?
- InfoTrust says: **Dịka INEC si kwuo, a ga-eme ntuli aka onyeisi ala n'abalị 16 nke ọnwa Jenụwarị, afọ 2027.**
- In English: According to INEC, the presidential election is on 16 January 2027.
- Correct? (yes, no or not sure):
- Better wording:

**governor.ig** · code `cedef46d7d`

- Asked as: Kedu mgbe a ga-eme ntuli aka gọvanọ? / Kedu ụbọchị ntuli aka gọvanọ?
- InfoTrust says: **Dịka INEC si kwuo, a ga-eme ntuli aka gọvanọ n'abalị 6 nke ọnwa Febụwarị, afọ 2027, na steeti ndị so na ya.**
- In English: According to INEC, the governorship election is on 6 February 2027, in the states that are taking part.
- Correct? (yes, no or not sure):
- Better wording:

**hours.ig** · code `0f80324dd3`

- Asked as: Kedu elekere ịtụ vootu na-amalite na nke ọ na-akwụsị? / Kedu mgbe a na-emepe ebe ịtụ vootu?
- InfoTrust says: **Dịka INEC si kwuo, ịtụ vootu na-amalite n'elekere 8:30 nke ụtụtụ ma na-akwụsị n'elekere 2:30 nke ehihie. Ọ bụrụ na ị nọrịị n'ahịrị ka ọ na-erule elekere 2:30, ị ka nwere ike ịtụ vootu.**
- In English: According to INEC, voting starts at 8:30 in the morning and ends at 2:30 in the afternoon. If you are already in the queue by 2:30, you can still vote.
- Correct? (yes, no or not sure):
- Better wording:

**pvc.ig** · code `b692e6eaab`

- Asked as: Gịnị ka m ga-ewete iji tụọ vootu? / Enwere m ike ịtụ vootu na-enweghị PVC?
- InfoTrust says: **Ị ga-ewetarịrị kaadị ntuli aka gị na-adịgide adịgide, ya bụ PVC. INEC kwuru na ọ dịghị onye nwere ike ịtụ vootu na-enweghị ya.**
- In English: You must bring your Permanent Voter Card, the PVC. INEC says that nobody can vote without it.
- Correct? (yes, no or not sure):
- Better wording:

**fingerprint.ig** · code `d9e0764a0e`

- Asked as: Ọ bụrụ na igwe ahụ agụghị akara mkpịsị aka m? / Gịnị ga-eme ma ọ bụrụ na BVAS agụghị akara mkpịsị aka m?
- InfoTrust says: **Dịka INEC si kwuo, ọ bụrụ na igwe BVAS enweghị ike ịgụ akara mkpịsị aka gị, ọ ga-elele ihu gị kama.**
- In English: According to INEC, if the BVAS machine cannot read your fingerprint, it checks your face instead.
- Correct? (yes, no or not sure):
- Better wording:

**check-president.ig** · code `109906d14a`

- InfoTrust says: **Ọ bụ ihe a ka ị na-ajụ: “Kedu mgbe a ga-eme ntuli aka onyeisi ala?”**
- In English: Did you mean: “When is the presidential election?”
- Correct? (yes, no or not sure):
- Better wording:

**check-governor.ig** · code `d2ff0aa7a6`

- InfoTrust says: **Ọ bụ ihe a ka ị na-ajụ: “Kedu mgbe a ga-eme ntuli aka gọvanọ?”**
- In English: Did you mean: “When is the governorship election?”
- Correct? (yes, no or not sure):
- Better wording:

**check-hours.ig** · code `d7e422043a`

- InfoTrust says: **Ọ bụ ihe a ka ị na-ajụ: “Kedu elekere ịtụ vootu na-amalite na nke ọ na-akwụsị?”**
- In English: Did you mean: “What time does voting start and end?”
- Correct? (yes, no or not sure):
- Better wording:

**check-pvc.ig** · code `3ad7c5a8fb`

- InfoTrust says: **Ọ bụ ihe a ka ị na-ajụ: “Gịnị ka m ga-ewete iji tụọ vootu?”**
- In English: Did you mean: “What must I bring to vote?”
- Correct? (yes, no or not sure):
- Better wording:

**check-fingerprint.ig** · code `6f706a6efe`

- InfoTrust says: **Ọ bụ ihe a ka ị na-ajụ: “Ọ bụrụ na igwe ahụ agụghị akara mkpịsị aka m?”**
- In English: Did you mean: “What if the machine does not read my fingerprint?”
- Correct? (yes, no or not sure):
- Better wording:

**say-again.ig** · code `2ef428de58`

- InfoTrust says: **Ndo, anụghị m gị nke ọma. Biko jụọ m ọzọ.**
- In English: Sorry, I didn't hear you well. Please ask again.
- Correct? (yes, no or not sure):
- Better wording:

**offer-typing.ig** · code `4b4937a199`

- InfoTrust says: **Ndo, anụbeghị m gị nke ọma. Ị nwere ike ide ajụjụ gị kama.**
- In English: Sorry, I still can't hear you well. You can type your question instead.
- Correct? (yes, no or not sure):
- Better wording:

**switched.ig** · code `149af3fe28`

- InfoTrust says: **Ọ dị mma. Ana m ege ntị.**
- In English: Okay. I am listening.
- Correct? (yes, no or not sure):
- Better wording:

**thanks.ig** · code `9ecefb8013`

- InfoTrust says: **Ọ dị mma. Ị nwere ike ịjụ ajụjụ ọzọ mgbe ọ bụla.**
- In English: You are welcome. You can ask another question at any time.
- Correct? (yes, no or not sure):
- Better wording:

**which-language.ig** · code `da53bb721b`

- InfoTrust says: **Biko, kedu asụsụ ị chọrọ ka anyị sụọ?**
- In English: Please, which language would you like us to speak?
- Correct? (yes, no or not sure):
- Better wording:

**languages.ig** · code `5186da9209`

- InfoTrust says: **Ị nwere ike ịjụ m ajụjụ na Bekee, Pidgin, Hausa, Yoruba maọbụ Igbo. Kedu nke ị chọrọ?**
- In English: You can ask me in English, Pidgin, Hausa, Yoruba or Igbo. Which one would you like?
- Correct? (yes, no or not sure):
- Better wording:
