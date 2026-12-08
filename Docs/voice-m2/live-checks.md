# Gemini Live: setup and phone checks

In the normal HTTPS build, tapping the homepage mic offers the browser's online speech service for that turn. This works in a browser tab or an installed app when the browser provides speech recognition. Audio can leave the phone only after the user accepts the disclosure. The Reader asks for confirmation before submitting the claim. Wake-word recognition stays local. Offline Talk needs a supported on-device English pack.

The separately configured adult demo uses Gemini Live when built with `VITE_GEMINI_LIVE=on` and local Talk is ready. If local recognition is unavailable, a foreground tap can still offer browser speech. A refused Live token, a rate limit, exhausted quota, declined Live consent or an unavailable microphone falls back to local Talk.

## How the connection works

1. The browser sends `POST /api/v1/voice/token`. The backend reads `GEMINI_API_KEY` from its environment and mints a Gemini ephemeral token: one use, a session must start within 60 s, valid for 30 min. The token is locked to `GEMINI_LIVE_MODEL` (default `gemini-3.8-live`) and to the voice, system prompt and `ask_infotrust` tool in `backend/app/services/voice_live_config.json`. Session resumption is left unlocked. The limit is 10 tokens per client IP per hour, counted in Redis. If Redis is down, the endpoint refuses.
2. The browser opens `wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1alpha.GenerativeService.BidiGenerateContentConstrained?access_token=…`. A reconnect mints a fresh token and resumes with the latest session handle.
3. When the model calls `ask_infotrust`, the app reads the claim back itself in the session voice, verified Option A style. Only a spoken yes, in English or Pidgin, sends one `transcript_confirmed` QA request. The checked answer is then read sentence by sentence through Option A.

Error codes are `VOICE_RATE_LIMITED` (429, with `Retry-After`), `VOICE_QUOTA_EXHAUSTED` (503) and `VOICE_UNAVAILABLE` (502/503). Every error body carries `details.fallback = "talk"`.

## Reading the automatic log

Each conversation logs events on the phone only: timings, route reasons and language codes. It never logs words or audio. To read them:

- **Android Chrome:** connect the phone by USB, open `chrome://inspect` on a laptop, then inspect the InfoTrust tab.
- **iPhone Safari:** Settings → Safari → Advanced → Web Inspector, then Develop menu in Safari on a Mac.

In the console:

```js
infotrustVoiceClear()   // before a check
infotrustVoiceReport()  // after it: fallback rate, latency median/slowest, interruptions, languages
copy(JSON.stringify(infotrustVoiceReport(), null, 2))  // paste into the results below
```

## Checklist

Note the phone model, OS, browser, network and speaker volume. Use the built-in speaker at normal volume. Run `infotrustVoiceClear()` before each check.

**1. Option A fallback rate (30+ factual sentences).** Ask checked claims until `option_a.factual_sentences` reaches at least 30. A three-sentence answer adds three. Read-backs are counted separately and excluded from the rate.
- [ ] `option_a.fallback_rate` = ___ %. `decision` says keep Option A (≤ 10%) or switch to Gemini TTS (> 10%).
- [ ] Note the `by_reason` counts. Many `different_transcript` results mean the model is not reading verbatim. Many `timeout` or `no_audio` results mean a transport problem.

**2. Five interruptions on the phone speaker.** Interrupt while it is speaking: twice mid-answer, once during a source, once during the last sentence and once during small talk.
- [ ] For each, the speech stopped: ___ / 5.
- [ ] It did not resume old audio: ___ / 5.
- [ ] Self-interruptions, where it cut itself off with nobody talking: ___. Check that `interruptions.total` matches what you did and that `echo_suspected` is 0.

**3. Five real claims.** Include one with a caveat, one with a number or date, and one with insufficient evidence. Correct one read-back ("No, I meant …").
- [ ] Nothing was checked before you said yes. `checks.confirmed_lookups` equals the number of yeses.
- [ ] After each answer, type the same claim into the homepage search and compare the display blocks. Every spoken fact appears there, with nothing added and no caveat or source dropped: ___ / 5.
- [ ] `model_turns.with_digits_or_dates` counts free model speech containing numbers or dates. Listen to any such turn and confirm it repeated checked facts only.

**4. English → Pidgin switch.** Start in English, switch to Pidgin mid-conversation, correct part of a claim in Pidgin, then switch back.
- [ ] The read-back used Pidgin ("You dey ask whether …, abi?") after the switch.
- [ ] `checks.languages_in_order` shows `pcm` for the Pidgin lookups and `en` before and after.
- [ ] The meaning and sources survived both switches.

**5. Twenty-turn latency.** Mix small talk, read-backs and checked answers.
- [ ] `latency_user_stop_to_first_audio`: turns ___, median ___ ms, slowest ___ ms. The target median is below 800 ms. The start point is the last local microphone frame above the speech threshold, so it is a proxy with about 30 ms frame resolution. Turns without a clear voiced frame are skipped, not guessed.
- [ ] `latency_qa_return_to_first_fact`: median ___ ms, slowest ___ ms. The target is below 1.5 s.

## Results

| Check | Device / conditions | Result |
| --- | --- | --- |
| Option A fallback rate | | |
| Interruptions | | |
| Real claims | | |
| English ↔ Pidgin | | |
| 20-turn latency | | |
