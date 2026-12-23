# Limitations

## Not verified

1. No answer from a real model has been checked: how well a provider follows the citation and
   no-answer rules, or resists instructions hidden in a file, is untested. Run
   `LLM_API_KEY=... python -m evaluation.provider_check <provider> <model>`.
2. Retrieval numbers come from a tiny invented set, with the cutoff tuned on the same set.
3. Not load tested, and not run behind a real reverse proxy or from a real browser.

## By design

1. **The site key is public.** A script can copy it and send any Origin. The origin list stops other
   websites' browsers, not programs. The per-address limit and daily cap are the real protection, and
   someone with many addresses can use up the day's cap and so stop the chat for everyone.
2. **"Only from your files" is enforced only partly.** A reply with no valid citation is thrown away,
   but a model could cite a passage and still add something of its own.
3. A correct answer is also thrown away if the model forgets to cite it.
4. The similarity cutoff is a coarse filter. In testing, the nonsense text `zzzz qqqq xxxx` scored 0.515,
   above the 0.50 default, so some irrelevant questions cost a model call and rely on the model to refuse.
5. Files are trusted content from the admin. Instructions in them are fenced off and the model is told
   not to follow them, which is not a guarantee.
6. The provider receives the visitor's questions and the matching passages.
7. Unanswered questions are stored as typed, so they can contain personal details. Delete them when read.
8. Limits are kept in memory: one worker only, reset on restart.
9. One website per installation. One admin key; changing it means editing `.env` and restarting.
10. No scanned-image PDFs (no OCR), HTML or CSV. The search model is English.
11. No streaming. Follow-ups see earlier questions, not earlier answers.
