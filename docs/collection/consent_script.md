# Consent script

Read this aloud to Person A (the person whose memories they are) before the first photo, and
ask the two questions at the end. The intake tool asks for each answer again and saves nothing
without a typed "yes".

## Script

"This is a course project for AC215 at Harvard. It is not a medical study, and nothing you
share will be used to judge anyone's memory or health.

We would like to use your photos, the notes we write about them, and any voice notes you
record. They will be stored in a private Google Cloud bucket that only Raadhay and Zani can
read, used only for this course project, and never put on GitHub. Photos are saved without
their location and camera details.

Please share only photos where the people shown would be fine with it. You can skip any photo
or question. You can withdraw at any time by messaging either of us, and we will delete
everything you gave us."

## Question 1: use of the memory (asked for every photo)

"Do you agree to us storing and using this photo, the notes about it, and your voice note if
you recorded one, as I just described?"

Record `consent: true` only after a clear yes. Anything else is a no. The intake tool stores
nothing for that photo.

## Question 2: external models (asked once per person)

"Separately: may we send your photos, notes and voice notes to OpenAI so their models can
transcribe the voice notes and describe the photos? If you say no, we process them only from
the notes, with no outside service."

Set `allow_external_models: true` only after a clear yes. The default is no.
