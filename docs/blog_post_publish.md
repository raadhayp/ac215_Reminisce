<!-- Copy for Medium/Substack, identical to docs/blog_post.md except for absolute image and link URLs. The repository is private, so these image URLs do not load for readers: upload the five images by hand, and drop or replace the link to the full diagram. -->

# A memory app that never puts words in your family's mouth

**Reminisce turns family photos and stories into gentle memory practice, and lets only the family decide what is true.**

*Raadhay Patel and Zani Xu · Harvard AC215, Fall 2026*

Emeka Okafor says his mother, Grace, became an American citizen in 1992. His sister Ada says 1993. Both remember the Houston courthouse, the green and gold wrapper, the small flag and the jollof rice afterwards.

The Okafors are an invented sample family in our app, but the problem is real. In most families one person holds the stories, and when their memory slips, the stories go with it. Looking at old photos together is gentle memory practice, yet nobody tracks which memories come back easily and which need a nudge.

![A phone screen showing the Russo family's Memories view: a 1956 photo of young Rosa at the Federal Hill feast, tagged with the people in it and labels for verified details, unverified details and family disagreements](https://raw.githubusercontent.com/raadhayp/ac215_Reminisce/main/docs/screenshots/m4_memories_phone.png)

*Figure 1. The Memories view on a phone: every detail is labelled by where it came from.*

## What Reminisce does

Relatives upload a photo with a few sentences or a voice note. Reminisce turns these into a family memory map: who was there, where, when and what happened. A companion then sits with the person for a short session: a photo, an open question and, only if needed, gentle hints. Over time the family sees which memories come back on their own. Reminisce is not a medical device and makes no diagnosis.

![Six steps in two rows: 1 Family uploads a photo and a story; 2 AI drafts guesses about who, where and when, marked unverified; 3 Family confirms; 4 Memory library, private to the family; 5 Practice sessions, where a recall model picks what to practise next; 6 Progress for caregivers. Runs on Google Cloud.](https://raw.githubusercontent.com/raadhayp/ac215_Reminisce/main/docs/blog/system_simple.png)

*Figure 2. How it works: the AI suggests, the family decides.*

## The rule we never break

AI models describe photos well. They also confidently invent things. If an app tells your grandmother her sister was at a wedding she missed, it has done harm.

So Reminisce keeps two kinds of information apart. **Verified facts** are only what a family member wrote or said. **AI guesses**, such as a place or a name the model picked up, are labelled "unverified" on screen and in answers until a relative confirms them. When Emeka and Ada disagree, the app shows both years and lets the family decide. Hints use verified facts only, and questions are answered only from the family's own memories, citing which ones.

![The Review screen for the Russo family: cards marked "Unverified, AI guess", each with Confirm, Not right and Not sure buttons, and a "Who is this?" card asking about the name Nonno Vito](https://raw.githubusercontent.com/raadhayp/ac215_Reminisce/main/docs/screenshots/m4_review_desktop.png)

*Figure 3. A model's guess becomes a fact only when a relative presses Confirm.*

## Why we built on made-up families

At the heart of the app is a prediction model: it learns from examples how likely someone is to recall a memory today without help, and sessions use it to choose what to practise next.

Training it properly needs months of sessions from people living with dementia. That is private health information, and as students with no clinical partner we could not, and should not, collect it. We took two routes instead.

First, **simulated families**. Code plans each family's people and events, and AI writers from OpenAI, Anthropic and Google tell the stories: 299 families in all. A simulator then plays out practice sessions for 332 simulated people, from healthy to moderate decline, who forget in three different ways. The model never sees those hidden rules, so it cannot simply learn our assumptions.

Second, **real, healthy volunteers**. Healthy memory is the yardstick for any future change, and people can share it with consent. Ten adults each gave five photos with a written description and a recording. Eighteen to twenty-one days later they saw the photos again.

## How we measured memory

A memory counts as recalled when the person states at least two of where, who, when and what happened, with nothing contradicting their own earlier description.

All 50 memories came back without any hint. Our model predicted about half. About two thirds of the original details returned, and every memory gained new details, which the app stores as unverified. Two AI models scored the recordings, checking each other; no person has reviewed them yet.

![Bar chart: real volunteers recalled 100% of memories with no hints; the model predicted 51% on average; the simulator predicted 44%](https://raw.githubusercontent.com/raadhayp/ac215_Reminisce/main/docs/blog/followup_recall.png)

*Figure 4. Healthy volunteers did far better than our model and simulator expected.*

That gap is humbling, and shows what to calibrate next.

## From a laptop to the cloud

The app runs on a laptop with one command and no paid AI accounts. We also deployed it to Google Cloud with Kubernetes, which adds computers as demand grows: asked for six copies of the backend, it went from one machine to three, then back to one. You can [try it live](https://34-117-222-47.sslip.io): every change we approve is tested and put online automatically. Over 600 automated tests check the code, and a retrained model replaces the old one only if it predicts better and its percentages still match reality. The [full architecture diagram](https://raw.githubusercontent.com/raadhayp/ac215_Reminisce/main/docs/figures/architecture.png) shows every piece.

## Impact and honest limits

Families can keep their memories private to the people they invite. After one volunteer's voice notes landed on the wrong photos, we added a check that now catches 94 of 100 simulated mix-ups.

The limits are real. Choosing memories with the model beat a simple rotation by only a hair, and we missed most targets we set in advance. Automatic retraining has not yet run on GitHub; we ran those steps by hand. Our real data comes from ten healthy adults, not people with dementia.

Our biggest lesson: the most important feature of an AI memory tool is restraint, knowing the difference between what a family remembers and what a model guesses.

**Try it and read the code:** [github.com/raadhayp/ac215_Reminisce](https://github.com/raadhayp/ac215_Reminisce). If you care for someone with memory loss, tell us what would help.
