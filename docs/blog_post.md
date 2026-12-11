# Blog post draft

A draft for the Milestone 5 blog post (600–800 words, general audience). Suggested visuals
are in brackets; the files they point to are in this repository.

---

## Remembering together: building a memory companion that never puts words in your family's mouth

*Raadhay Patel and Zani Xu · Harvard AC215, Fall 2026*

[Visual 1: a family photo on a kitchen table next to a phone showing the Memories view,
`docs/screenshots/m4_memories_phone.png`.]

Most families have one person who knows the stories. Who is in the old beach photo, what
year the wedding was, why everyone laughs about the fish dinner. When that person's memory
starts to slip, or when they are gone, the stories go with them. And for someone whose own
recall is getting harder, looking at old photos with family is one of the gentlest kinds of
practice there is, but nobody keeps track of which memories come back easily and which need
a nudge.

We built **Reminisce**, a memory companion, to help with that. Relatives upload a photo and
a few sentences or a voice note about a shared memory. Reminisce turns them into a family
memory map: who was there, where, when and what happened. Then a companion can sit with the
person for a short recall session: a photo, an open question, and if needed, gentle hints.
Over time, the family sees which memories come back on their own.

Reminisce is not a medical device and makes no diagnosis. It is a tool for remembering
together.

### The rule we never break

AI models are good at describing photos and pulling names out of stories. They are also good
at confidently inventing things. For a memory tool, that is unacceptable: if the app tells
your grandmother that her sister was at a wedding she missed, it has done harm.

So Reminisce keeps two kinds of information strictly apart. **Verified facts** are only what
a family member wrote or said. **Unverified details** are the models' guesses, shown as
suggestions until a relative confirms them. When two relatives disagree, say one remembers
1992 and the other 1993, the app shows both and lets the family decide. Hints in a recall
session are built only from verified facts. And when you ask the app a question, it answers
only from your family's memories and shows which ones it used, or says it found nothing.

[Visual 2: the Review screen with a model's guess and the "Confirm" button,
`docs/screenshots/m4_review_desktop.png`.]

### Learning which memory to practise next

The heart of the app is a small prediction model: given everything we know about a memory
and how past sessions went, how likely is the person to recall it on their own today? The
session then picks the memory most worth practising, not too easy and not hopeless.

Training that model needs months of recall sessions from many people, including people with
cognitive decline. That data is private health information, and as students we could not,
and should not, collect it. So we did two things.

First, we started with **healthy adults** as a baseline. Ten volunteers each gave us five
photos and told their stories. About three weeks later, we showed them their photos again.
All fifty memories came back without hints. Our models had predicted far less, a useful and
humbling result: it tells us exactly what to calibrate against next.

Second, we built a **simulated world**. A generator plans 300 families in code, from
different backgrounds and decades, and three different AI writers (from OpenAI, Anthropic
and Google) write their stories, each relative with their own voice. A simulator then plays
out recall sessions for 332 people, from healthy to moderate decline, under three different
ways of forgetting. The model never sees the hidden rules; we only check it against the
outcomes. We compared six kinds of models with a selection rule written before the
experiments, and a small neural network won.

[Visual 3: the architecture diagram from `docs/design.md` §3, with the data path
highlighted: upload → processing → memory graph → session → recall model.]

### From a laptop to the cloud

Everything runs with one command on a laptop, with no API keys needed. In the cloud, the app
runs on Kubernetes on Google Cloud. When we pushed six copies of the backend, the cluster
added two machines on its own, then removed them when they were no longer needed. Every
change runs more than 650 automated tests before it can be deployed, and new data or model
code retrains the model automatically, but a new model only replaces the old one if it is
measurably better and still well calibrated.

[Visual 4: the Progress view's session report card, `docs/screenshots/m4_progress_desktop.png`.]

### What's next

Families can now sign in and keep their own memories private to the people they invite. The
next steps are to calibrate the model on real recall data from more people, and to work with
clinicians on what support would actually help families living with decline.

If there is one thing we learned, it is that the most important feature of an AI memory tool
is restraint: knowing the difference between what a family remembers and what a model
guesses, and never blurring the two.

*Try Reminisce: [link and QR code]. Code: github.com/raadhayp/ac215_Reminisce.*
