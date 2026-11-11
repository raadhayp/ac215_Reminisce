# Taking part in Reminisce: a guide for participants

Reminisce is a Harvard AC215 course project by Raadhay Patel and Zani Xu. It turns family
photos and short stories into a searchable "memory graph". We are asking healthy adults to
share a few everyday memories so we can test it on real data. This is a course project, not a
medical study, and nothing you share is used to assess anyone's health.

## What we ask for

- 3 to 6 photos that mean something to you: a trip, a holiday, a first job, a meal.
- For each photo, the story behind it, told to a friend (see "The session" below).
- Optional: a short voice note (30 to 90 seconds) where you talk about one photo.

Only share photos where everyone shown would be comfortable with it. Skip anything private.

## The session (about 30 minutes)

You (Person A) and a friend or classmate (Person B) sit together.

1. You pick a photo and tell Person B about it: who was there, where, roughly when, what
   happened, why you remember it.
2. Person B writes 3 to 5 sentences in their own words, plus the date, place and people, as a
   relative would in the app.
3. If you like, you record a short voice note about the photo. Hesitations are fine. Do not
   re-record to sound smoother.
4. Repeat for each photo.

A team member then adds each item with our intake tool. It asks for your consent for every
photo before anything is saved.

## How your data is stored

- Photos and voice notes go to a private Google Cloud Storage bucket that only the two team
  members can read. They are never put on GitHub.
- Before storage, photos are re-saved without their hidden metadata (camera, time and GPS
  location) and renamed, so file names reveal nothing.
- Status reports we share in class show counts only, never names.
- By default your photos and notes are processed only by code we run ourselves. They are sent
  to OpenAI (for transcription and photo descriptions) only if you agree to that separately.

## Withdrawing

You can withdraw at any time, for any reason, before or after the session. Message either of
us. We delete your items from the manifest and the bucket and rebuild the memory graph without
them, and we confirm by message when it is done.

## Contact

Raadhay Patel and Zani Xu, AC215, Harvard. Reach us on Ed or by email.
