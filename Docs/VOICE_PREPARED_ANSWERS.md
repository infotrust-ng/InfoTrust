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
