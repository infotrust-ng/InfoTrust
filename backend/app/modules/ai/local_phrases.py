"""Fixed InfoTrust wording in Pidgin, Hausa, Yoruba and Igbo.

Only the sentences around an answer live here. The facts always come from checked
statements that the translation pipeline accepted.

NOT YET NATIVE-REVIEWED. Each language needs a native speaker to read this file before
it stops being listed in ``voice_experimental_languages``. Change wording here only.
``{by}`` is the publisher's name. "switched" confirms a language the person asked for,
"which_language" asks again when that was unclear, and "languages" lists them. Only
"languages" may name one: it is the only reply read with the microphone closed. "say_again"
asks for something to be repeated, in other words than people use to say "repeat that":
InfoTrust could otherwise hear its own voice give that command. "offer_typing" comes when that did
not help. "check" asks "did you mean" one of the five prepared questions, which takes the place of ``{question}``.
"yes" and "no" are the two buttons under it. They are never spoken.
"label.*" are the small fixed words on the card of a translated answer. They are shown, never spoken.
"""

from __future__ import annotations

PHRASES: dict[str, dict[str, str]] = {
    "pcm": {
        "greeting": "How you dey! I be InfoTrust. Wetin you wan know about the election?",
        "switched": "Okay. I dey hear you.",
        "which_language": "Abeg, which language you wan make we talk?",
        "languages": "You fit ask me for English, Pidgin, Hausa, Yoruba or Igbo. Which one you want?",
        "thanks": "You welcome. You fit ask another question anytime.",
        "according_to": "{by} talk say: ",
        "our_report": "The report wey we publish",
        "and": " and ",
        "outdated": "This one fit don old.",
        "superseded": "New source don replace that one.",
        "headline.answered": "See wetin our sources talk.",
        "headline.partially_answered": "Our sources only answer part of wetin you ask.",
        "headline.insufficient_evidence": "I no see that one for the sources wey we approve. That no mean say na lie.",
        "headline.conflicting_evidence": "Our sources no agree on this matter, so we never fit give clear answer.",
        "headline.under_review": "Our people still dey check this one. No take am as true or lie yet.",
        "headline.out_of_scope": "Na only election question I fit answer.",
        "headline.unavailable": "I no fit answer that one well now. Abeg try again small time.",
        "headline.needs_clarification": "I need small more information.",
        "caveat.mock_data": "This na test data, no be real answer.",
        "caveat.high_impact": "Abeg check the official source before you do anything with this.",
        "caveat.uncertain_answer": "Our sources fit no answer this one complete.",
        "caveat.outdated_evidence": "Some of this information fit don old.",
        "caveat.related_under_review": "We still dey check some reports wey concern this matter.",
        "caveat.machine_translation":
            "Na computer translate this answer, so e fit no correct finish. The English one dey here too.",
        "caveat.translation_unavailable": "We no fit translate this answer safely, so we show am for English.",
        "ask.name": "Which person or party you mean?",
        "ask.date": "Which date you mean?",
        "ask.location": "Which state or area you dey ask about?",
        "ask.scope": "Which election you mean?",
        "ask.reference": "Wetin exactly you dey talk about?",
        "say_again": "Abeg, I no hear you well. Ask me one more time.",
        "offer_typing": "Abeg, I still no hear you well. You fit type your question instead.",
        "check": "Na this one you dey ask: “{question}”",
        "yes": "Yes",
        "no": "No",
        "label.your_answer": "Your answer",
        "label.official_documents": "E come from official documents",
        "label.never_guess": "We no dey guess",
        "label.answer_for": "Answer for",
        "label.words_meaning": "Wetin these words mean",
        "label.where_from": "Where this one come from",
        "label.official_source": "Official source",
        "label.notice": "Take note",
        "label.listen": "Listen",
    },
    "ha": {
        "greeting": "Sannu! Ni ne InfoTrust. Me kake so ka sani game da zaɓe?",
        "switched": "To. Ina sauraro.",
        "which_language": "Yi haƙuri, da wane harshe kake so mu yi magana?",
        "languages": "Kana iya tambaya ta da Turanci, Pidgin, Hausa, Yarbanci ko Igbo. Wanne kake so?",
        "thanks": "Babu komai. Kana iya sake yin wata tambaya a kowane lokaci.",
        "according_to": "A cewar {by}: ",
        "our_report": "rahoton da muka wallafa",
        "and": " da ",
        "outdated": "Mai yiwuwa wannan bayanin ya tsufa.",
        "superseded": "An maye gurbin wannan majiyar da sabuwa.",
        "headline.answered": "Ga abin da majiyoyinmu suka ce.",
        "headline.partially_answered": "Majiyoyinmu sun amsa wani ɓangare na tambayar ne kawai.",
        "headline.insufficient_evidence":
            "Ban sami wannan a cikin majiyoyin da muka amince da su ba. Hakan ba ya nufin cewa ƙarya ne.",
        "headline.conflicting_evidence":
            "Majiyoyinmu sun saɓa wa juna a kan wannan, don haka ba za mu iya ba da tabbatacciyar amsa ba tukuna.",
        "headline.under_review":
            "Har yanzu muna bincika wannan. Kada a ɗauke shi a matsayin gaskiya ko ƙarya tukuna.",
        "headline.out_of_scope": "Tambayoyi game da zaɓe kawai zan iya amsawa.",
        "headline.unavailable": "Ba zan iya amsa wannan yadda ya kamata ba a yanzu. Don Allah a sake gwadawa anjima.",
        "headline.needs_clarification": "Ina buƙatar ƙarin bayani kaɗan.",
        "caveat.mock_data": "Wannan bayanan gwaji ne, ba amsa ta gaske ba ce.",
        "caveat.high_impact": "Don Allah a duba majiyar hukuma kafin a ɗauki wani mataki.",
        "caveat.uncertain_answer": "Mai yiwuwa majiyoyinmu ba su amsa wannan gaba ɗaya ba.",
        "caveat.outdated_evidence": "Mai yiwuwa wasu daga cikin bayanan nan sun tsufa.",
        "caveat.related_under_review": "Ana ci gaba da bincika wasu rahotanni masu alaƙa da wannan.",
        "caveat.machine_translation":
            "Na'ura ce ta fassara wannan amsa, don haka mai yiwuwa akwai kuskure. Ga ta Turanci ma.",
        "caveat.translation_unavailable":
            "Ba mu iya fassara wannan amsa yadda ya kamata ba, don haka an nuna ta da Turanci.",
        "ask.name": "Wane mutum ko wace jam'iyya kake nufi?",
        "ask.date": "Wace rana kake nufi?",
        "ask.location": "Wace jiha ko wane wuri kake tambaya a kai?",
        "ask.scope": "Wane zaɓe kake nufi?",
        "ask.reference": "Me kake nufi daidai?",
        "say_again": "Yi haƙuri, ban ji sosai ba. Don Allah a sake tambaya.",
        "offer_typing": "Yi haƙuri, har yanzu ban ji sosai ba. Kana iya rubuta tambayarka.",
        "check": "Shin kana nufin: “{question}”",
        "yes": "Eh",
        "no": "A'a",
        "label.your_answer": "Amsarku",
        "label.official_documents": "Daga takardun hukuma",
        "label.never_guess": "Ba ma yin hasashe",
        "label.answer_for": "Amsa ga",
        "label.words_meaning": "Ma'anar waɗannan kalmomi",
        "label.where_from": "Inda bayanin ya fito",
        "label.official_source": "Majiyar hukuma",
        "label.notice": "A lura",
        "label.listen": "Saurara",
    },
    "yo": {
        "greeting": "Ẹ káàbọ̀! Èmi ni InfoTrust. Kí ni ẹ fẹ́ mọ̀ nípa ìdìbò?",
        "switched": "Ó dára. Mò ń gbọ́.",
        "which_language": "Ẹ jọ̀ọ́, èdè wo ni ẹ fẹ́ ká sọ?",
        "languages": "Ẹ lè bi mí ní Gẹ̀ẹ́sì, Pidgin, Hausa, Yorùbá tàbí Igbo. Èwo ni ẹ fẹ́?",
        "thanks": "Kò tọ́pẹ́. Ẹ lè béèrè ìbéèrè míràn nígbàkígbà.",
        "according_to": "Gẹ́gẹ́ bí {by} ṣe sọ: ",
        "our_report": "ìròyìn tí a tẹ̀ jáde",
        "and": " àti ",
        "outdated": "Ó ṣeé ṣe kí ìròyìn yìí ti pẹ́.",
        "superseded": "Orísun tuntun ti rọ́pò èyí.",
        "headline.answered": "Ohun tí àwọn orísun wa sọ nìyí.",
        "headline.partially_answered": "Apá kan ìbéèrè yẹn nìkan ni àwọn orísun wa dáhùn.",
        "headline.insufficient_evidence":
            "Mi ò rí ìyẹn nínú àwọn orísun tí a fọwọ́ sí. Èyí kò túmọ̀ sí pé irọ́ ni.",
        "headline.conflicting_evidence":
            "Àwọn orísun wa kò fohùn ṣọ̀kan lórí èyí, nítorí náà a kò tíì lè fúnni ní ìdáhùn tó dájú.",
        "headline.under_review": "A ṣì ń yẹ èyí wò. Ẹ má ṣe gbà á gẹ́gẹ́ bí òtítọ́ tàbí irọ́ síbẹ̀.",
        "headline.out_of_scope": "Ìbéèrè nípa ìdìbò nìkan ni mo lè dáhùn.",
        "headline.unavailable": "Mi ò lè dáhùn ìyẹn dáadáa báyìí. Ẹ jọ̀wọ́, ẹ gbìyànjú lẹ́ẹ̀kan sí i láìpẹ́.",
        "headline.needs_clarification": "Mo nílò àlàyé díẹ̀ sí i.",
        "caveat.mock_data": "Dátà ìdánwò ni èyí, kì í ṣe ìdáhùn gidi.",
        "caveat.high_impact": "Ẹ jọ̀wọ́, ẹ yẹ orísun ìjọba wò kí ẹ tó gbé ìgbésẹ̀ kankan.",
        "caveat.uncertain_answer": "Ó ṣeé ṣe kí àwọn orísun wa má dáhùn èyí tán.",
        "caveat.outdated_evidence": "Ó ṣeé ṣe kí díẹ̀ nínú ìròyìn yìí ti pẹ́.",
        "caveat.related_under_review": "A ṣì ń yẹ àwọn ìròyìn kan tó jọ mọ́ èyí wò.",
        "caveat.machine_translation":
            "Ẹ̀rọ ló túmọ̀ ìdáhùn yìí, nítorí náà àṣìṣe lè wà níbẹ̀. Ti Gẹ̀ẹ́sì náà wà níbí.",
        "caveat.translation_unavailable":
            "A kò lè túmọ̀ ìdáhùn yìí dáadáa, nítorí náà a fi hàn ní èdè Gẹ̀ẹ́sì.",
        "ask.name": "Ta ni tàbí ẹgbẹ́ òṣèlú wo ni ẹ ní lọ́kàn?",
        "ask.date": "Ọjọ́ wo ni ẹ ní lọ́kàn?",
        "ask.location": "Ìpínlẹ̀ tàbí agbègbè wo ni ẹ ń béèrè nípa rẹ̀?",
        "ask.scope": "Ìdìbò wo ni ẹ ní lọ́kàn?",
        "ask.reference": "Kí gan-an ni ẹ ní lọ́kàn?",
        "say_again": "Ẹ jọ̀ọ́, mi ò gbọ́ yín dáadáa. Ẹ béèrè lẹ́ẹ̀kan sí i.",
        "offer_typing": "Ẹ jọ̀ọ́, mi ò tíì gbọ́ yín dáadáa. Ẹ lè tẹ ìbéèrè yín dípò rẹ̀.",
        "check": "Ṣé ohun tí ẹ ń béèrè ni: “{question}”",
        "yes": "Bẹ́ẹ̀ ni",
        "no": "Rárá",
        "label.your_answer": "Ìdáhùn yín",
        "label.official_documents": "Láti inú ìwé ìjọba",
        "label.never_guess": "A kì í méfò",
        "label.answer_for": "Ìdáhùn sí",
        "label.words_meaning": "Ìtumọ̀ àwọn ọ̀rọ̀ wọ̀nyí",
        "label.where_from": "Ibi tí èyí ti wá",
        "label.official_source": "Orísun ìjọba",
        "label.notice": "Àkíyèsí",
        "label.listen": "Ẹ gbọ́ ọ",
    },
    "ig": {
        "greeting": "Nnọọ! Abụ m InfoTrust. Gịnị ka ị chọrọ ịma gbasara ntuli aka?",
        "switched": "Ọ dị mma. Ana m ege ntị.",
        "which_language": "Biko, kedu asụsụ ị chọrọ ka anyị sụọ?",
        "languages": "Ị nwere ike ịjụ m ajụjụ na Bekee, Pidgin, Hausa, Yoruba maọbụ Igbo. Kedu nke ị chọrọ?",
        "thanks": "Ọ dị mma. Ị nwere ike ịjụ ajụjụ ọzọ mgbe ọ bụla.",
        "according_to": "Dịka {by} si kwuo: ",
        "our_report": "akụkọ anyị bipụtara",
        "and": " na ",
        "outdated": "Ozi a nwere ike ịbụ nke ochie.",
        "superseded": "E jirila nke ọhụrụ dochie ozi ahụ.",
        "headline.answered": "Lee ihe ebe anyị si enweta ozi kwuru.",
        "headline.partially_answered": "Ebe anyị si enweta ozi zara naanị akụkụ nke ajụjụ ahụ.",
        "headline.insufficient_evidence":
            "Ahụghị m nke ahụ n'ebe ndị anyị kwadoro. Nke a apụtaghị na ọ bụ asị.",
        "headline.conflicting_evidence":
            "Ebe anyị si enweta ozi ekwekọrịtaghị na nke a, ya mere anyị enwebeghị ike inye azịza doro anya.",
        "headline.under_review":
            "Anyị ka na-enyocha nke a. Biko ewerela ya dịka eziokwu maọbụ asị ugbu a.",
        "headline.out_of_scope": "Naanị ajụjụ gbasara ntuli aka ka m nwere ike ịza.",
        "headline.unavailable": "Enweghị m ike ịza nke ahụ nke ọma ugbu a. Biko nwaa ọzọ mgbe obere oge gachara.",
        "headline.needs_clarification": "Achọrọ m ntakịrị nkọwa ọzọ.",
        "caveat.mock_data": "Nke a bụ data nnwale, ọ bụghị ezigbo azịza.",
        "caveat.high_impact": "Biko lelee ozi gọọmentị tupu i mee ihe ọ bụla.",
        "caveat.uncertain_answer": "O nwere ike ịbụ na ozi anyị azachaghị nke a.",
        "caveat.outdated_evidence": "Ụfọdụ n'ime ozi a nwere ike ịbụ nke ochie.",
        "caveat.related_under_review": "A ka na-enyocha ụfọdụ akụkọ metụtara nke a.",
        "caveat.machine_translation":
            "Ọ bụ igwe sụgharịrị azịza a, ya mere njehie nwere ike ịdị na ya. Nke Bekee dịkwa ebe a.",
        "caveat.translation_unavailable":
            "Anyị enweghị ike ịsụgharị azịza a nke ọma, ya mere e gosiri ya n'asụsụ Bekee.",
        "ask.name": "Kedu onye maọbụ otu ndọrọndọrọ ọchịchị ị na-ekwu maka ya?",
        "ask.date": "Kedu ụbọchị ị na-ekwu maka ya?",
        "ask.location": "Kedu steeti maọbụ ebe ị na-ajụ maka ya?",
        "ask.scope": "Kedu ntuli aka ị na-ekwu maka ya?",
        "ask.reference": "Kedu ihe kpọmkwem ị na-ekwu maka ya?",
        "say_again": "Ndo, anụghị m gị nke ọma. Biko jụọ m ọzọ.",
        "offer_typing": "Ndo, anụbeghị m gị nke ọma. Ị nwere ike ide ajụjụ gị kama.",
        "check": "Ọ bụ ihe a ka ị na-ajụ: “{question}”",
        "yes": "Ee",
        "no": "Mba",
        "label.your_answer": "Azịza gị",
        "label.official_documents": "Site n'akwụkwọ gọọmentị",
        "label.never_guess": "Anyị anaghị akọ nkọ",
        "label.answer_for": "Azịza maka",
        "label.words_meaning": "Ihe okwu ndị a pụtara",
        "label.where_from": "Ebe ozi a si",
        "label.official_source": "Ozi gọọmentị",
        "label.notice": "Mara ọkwa",
        "label.listen": "Gee ntị",
    },
}


def phrase(language: str, key: str) -> str | None:
    return PHRASES.get(language, {}).get(key)


def card_labels(language: str) -> dict[str, str] | None:
    """The fixed words on an answer's card in this language; None for English."""
    return {key.removeprefix("label."): text for key, text in PHRASES.get(language, {}).items()
            if key.startswith("label.")} or None
