# Remembering together: a memory companion that never puts words in your family's mouth

*Raadhay Patel and Zani Xu · Harvard AC215, Fall 2026*

Grace Okafor became an American citizen at a courthouse in Houston. She wore her green and gold wrapper and waved a small flag, and afterwards the family ate jollof rice at home. Her son Emeka says it was 1992. Her daughter Ada says 1993.

Grace belongs to one of three invented sample families in our app, but the problem is real. In most families one person holds the stories, and when their memory slips, the stories go too. Looking at old photos together is a gentle way to practise remembering, yet nobody tracks which memories come back easily and which need a nudge.

![A phone screen showing the Russo family's Memories view: a 1956 photo of young Rosa at the Federal Hill feast, tagged with the people in it and labels for verified details, unverified details and family disagreements](screenshots/m4_memories_phone.png)

*Figure 1. The Memories view on a phone: every detail is labelled by where it came from.*

## What Reminisce does

Relatives upload a photo with a few sentences or a voice note. Reminisce turns these into a family memory map: who was there, where, when and what happened. A companion then sits with the person for a short session: a photo, an open question and, only if needed, gentle hints. Over time the family sees which memories come back on their own. Reminisce is not a medical device and makes no diagnosis.

## The rule we never break

AI models describe photos well. They also confidently invent things. If an app tells your grandmother her sister was at a wedding she missed, it has done harm.

So Reminisce keeps two kinds of information apart. **Verified facts** are only what a family member wrote or said. **AI guesses** stay labelled as unverified until a relative confirms them. When Emeka and Ada disagree, the app shows both years and lets the family decide. Hints in a session use verified facts only. Questions are answered only from the family's memories, citing which ones, or the app says it has no memory about that yet.

![The Review screen for the Russo family: cards marked "Unverified, AI guess", each with Confirm, Not right and Not sure buttons, and a "Who is this?" card asking about the name Nonno Vito](screenshots/m4_review_desktop.png)

*Figure 2. A model's guess becomes a fact only when a relative presses Confirm.*

## Why we built on made-up families

At the heart of the app is a prediction model, a program that learns patterns from examples: how likely is this person to recall this memory without help today? Sessions use it to choose what to practise next.

Training it properly needs months of sessions from people living with dementia. That is private health information, and as students with no clinical partner we could not, and should not, collect it. We took two routes instead.

First, **simulated families**. Code plans each family's people and events, and AI writers from OpenAI, Anthropic and Google tell the stories in each relative's voice: 299 families in all. A simulator then plays out recall sessions for 332 simulated people, from healthy to moderate decline, who forget in three different ways. The model never sees those hidden rules; it is only scored on outcomes, so it cannot simply learn our assumptions.

Second, **real, healthy volunteers**. Healthy memory is the yardstick any future change is measured against, and people can share it with consent. Ten adults each gave five photos with a written description and a recording. Eighteen to twenty-one days later they saw the photos again.

## How we measured memory

A memory counts as recalled when the person states at least two of where, who, when and what happened, with nothing contradicting their own earlier description. We also counted how many of their original details came back.

All 50 memories came back without any hint. Our model predicted about half. About two thirds of the original details returned, and every memory gained at least one new detail, which the app stores as unverified, never as fact. Two AI models scored the recordings, checking each other; no person has reviewed them yet.

![Bar chart: real volunteers recalled 100% of memories with no hints; the model predicted 51% on average; the simulator predicted 44%](blog/followup_recall.png)

*Figure 3. Healthy volunteers did far better than our model and simulator expected.*

That gap is humbling, and it shows exactly what to calibrate next.

## From a laptop to the cloud

The app runs on a laptop with one command and no paid AI accounts. Online, it runs on Google Cloud with Kubernetes, which adds computers as demand grows: asked for six copies of the backend, it went from one machine to three, then back to one. Every change must pass over 600 automated tests, and a retrained model replaces the old one only if it predicts better and its percentages still match reality.

![Architecture diagram: family uploads flow through processing into the memory map, which feeds recall sessions and the recall model, all running on Google Cloud](figures/architecture.svg)

*Figure 4. How a photo and a voice note become a memory, a session and a prediction.*

## Impact and honest limits

Families can keep their memories private to the people they invite. After one volunteer's voice notes landed on the wrong photos, we added a check that now catches 94 of 100 simulated mix-ups.

The limits are real. Choosing memories with the model beat a simple rotation by only a hair, and we missed most targets we set in advance. Automatic deployment and retraining are tested on our laptops but have not yet run on GitHub. Our real data comes from ten healthy adults, not people with dementia.

Our biggest lesson: the most important feature of an AI memory tool is restraint, knowing the difference between what a family remembers and what a model guesses.

**Try it and read the code:** [github.com/raadhayp/ac215_Reminisce](https://github.com/raadhayp/ac215_Reminisce). If you care for someone with memory loss, tell us what would help.
