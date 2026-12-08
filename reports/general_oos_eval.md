# General-question test (ChatGPT-Style 1M Conversation Dataset)

**What the dataset is.** 12,996,120 rows (about 1M conversations), but only **121 distinct user questions** and **6 distinct bot replies** ("Sure, let me help you with that!" is 5.9M of them). It is a heavily repeated template set. It cannot teach reply wording, and its 55 topic labels are not our budget intents, so it is not used as intent training data.

**What it is good for.** 85 of the 121 questions are general, non-money questions (coding, science, sports, travel, music...). A budget bot must not answer them as money actions. They are used as `out_of_scope` examples (`data/general_oos.csv`) and as a test.

**What the test found (a real bug).** Before any change, 14 of the 85 questions got a money answer: "digital marketing tips?", "interview tips?", "tips for good health" and 9 more "... tips" questions returned the student's monthly spending advice (a rule treated the word "tips" as a request for budget advice), and "book summary" returned a spending summary.

| Setup (false triggers on held-out general questions) | Would run a money action | Would ask "did you mean...?" |
|---|---|---|
| Before (random half held out, 4 repeats) | 13.4% | 2.9% |
| Train on the other half of the sentences only | 12.8% | 0.6% |
| Before (held-out *unseen topics*, 4 repeats) | 14.4% | 3.5% |
| Train on the sentences of other topics only | 12.8% | 0.0% |
| + off-topic guard (rule) and training sentences | 0.6% (random) / 0.9% (unseen topics) | 0.6% / 0.0% |

Informal-gold accuracy stays 0.88 in every setup (no loss on money questions).

**Honest reading.**
- Training on these sentences alone helps little (13.4% to 12.8% would-run): the set is small and templated.
- Most of the gain comes from the **guard**, a rule that keeps clearly non-money topics (marketing, interview, health, books, coding...) out of the advice/summary routes unless a money word is present.
- The guard's topic words were taken from this dataset, so the last row is optimistic for topics outside this list. Treat the guard as fixing the known gap, not as proof of general coverage.
- Source and licence of the dataset still need to be confirmed before citing it.
