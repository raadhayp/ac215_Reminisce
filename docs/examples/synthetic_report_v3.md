# Synthetic dataset `v3`: PASSED

> **Mock run (template writer, placeholder media).** This is the v3 report from
> `MOCK_MODELS=true`. The plan, writer assignment, personas, hard cases, coverage and ground
> truth are final; the text is the template writer's. It is replaced by the real-writer report
> once the paid run is approved and validated.

Seed 20261201, config `0525f812e330`, reference year 2026, writer `template` (template-v1).

Models: writer `template (mock)`, image `placeholder (mock)`, tts `placeholder (mock)`, embedding `BAAI/bge-small-en-v1.5`.

| Families planned | Written | Dropped | Memories | Uploads | Voice notes | People |
|---|---|---|---|---|---|---|
| 300 | 300 | 0 | 2405 | 2495 | 840 | 1159 |

Retries: 2 families needed more than one attempt (303 attempts in total).

## Checks

| Check | Result | Problems |
|---|---|---|
| schema | PASS | 0 |
| consistency | PASS | 0 |
| narrative | PASS | 0 |
| life_period | PASS | 0 |
| near_duplicates | PASS | 0 |
| isolation | PASS | 0 |
| content | PASS | 0 |
| template_collapse | PASS | 0 |
| style_diversity | PASS | 0 |
| coverage | PASS | 0 |
| hard_cases | PASS | 0 |
| isolation_files | PASS | 0 |

## Distributions (target vs realized share)

Template collapse: 0.158 of distinct 5-word phrases appear in more than one family.

**writer**

| Value | Target | Realized |
|---|---|---|
| anthropic | 0.33 | 0.33 |
| gemini | 0.33 | 0.33 |
| openai | 0.33 | 0.33 |

**persona_date_style**

| Value | Target | Realized |
|---|---|---|
| approximate | 0.33 | 0.37 |
| precise | 0.33 | 0.31 |
| relative | 0.33 | 0.32 |

**persona_detail_focus**

| Value | Target | Realized |
|---|---|---|
| objects | 0.25 | 0.27 |
| people | 0.25 | 0.25 |
| places | 0.25 | 0.24 |
| sensory | 0.25 | 0.24 |

**persona_register**

| Value | Target | Realized |
|---|---|---|
| colloquial | 0.20 | 0.19 |
| formal | 0.20 | 0.20 |
| heritage_words | 0.20 | 0.20 |
| plain | 0.40 | 0.41 |

**persona_verbosity**

| Value | Target | Realized |
|---|---|---|
| expansive | 0.20 | 0.20 |
| moderate | 0.40 | 0.40 |
| terse | 0.40 | 0.40 |

**persona_warmth**

| Value | Target | Realized |
|---|---|---|
| effusive | 0.25 | 0.23 |
| reserved | 0.25 | 0.26 |
| warm | 0.50 | 0.51 |

**culture**

| Value | Target | Realized |
|---|---|---|
| african_american | 0.08 | 0.08 |
| anglo_american | 0.08 | 0.08 |
| chinese | 0.08 | 0.08 |
| filipino | 0.08 | 0.08 |
| indian | 0.08 | 0.08 |
| irish | 0.08 | 0.08 |
| italian | 0.08 | 0.08 |
| korean | 0.08 | 0.08 |
| lebanese | 0.08 | 0.08 |
| mexican | 0.08 | 0.08 |
| nigerian | 0.08 | 0.08 |
| vietnamese | 0.08 | 0.08 |

**home**

| Value | Target | Realized |
|---|---|---|
| abroad | 0.30 | 0.30 |
| us | 0.70 | 0.70 |

**birth_decade**

| Value | Target | Realized |
|---|---|---|
| 1930s | 0.07 | 0.07 |
| 1940s | 0.21 | 0.21 |
| 1950s | 0.21 | 0.21 |
| 1960s | 0.14 | 0.14 |
| 1970s | 0.07 | 0.07 |
| 1980s | 0.07 | 0.07 |
| 1990s | 0.07 | 0.07 |
| 2000s | 0.14 | 0.14 |

**structure**

| Value | Target | Realized |
|---|---|---|
| friends_only | 0.17 | 0.17 |
| multigenerational | 0.25 | 0.25 |
| nuclear | 0.25 | 0.25 |
| single_uploader | 0.17 | 0.17 |
| small | 0.17 | 0.17 |

**life_period**

| Value | Target | Realized |
|---|---|---|
| childhood | 0.30 | 0.39 |
| midlife | 0.25 | 0.18 |
| recent | 0.15 | 0.07 |
| young_adult | 0.30 | 0.36 |

**theme**

| Value | Target | Realized |
|---|---|---|
| food | 0.08 | 0.08 |
| holidays | 0.08 | 0.08 |
| home | 0.08 | 0.08 |
| loss | 0.08 | 0.08 |
| migration | 0.08 | 0.08 |
| music | 0.08 | 0.08 |
| new_baby | 0.08 | 0.09 |
| school | 0.08 | 0.09 |
| sport | 0.08 | 0.08 |
| travel | 0.08 | 0.08 |
| wedding | 0.08 | 0.08 |
| work | 0.08 | 0.08 |

**profiles**

| Value | Target | Realized |
|---|---|---|
| healthy_baseline | 0.45 | 0.45 |
| mild_decline | 0.30 | 0.30 |
| moderate_decline | 0.25 | 0.25 |

**forgetting_rules**

| Value | Target | Realized |
|---|---|---|
| exponential | 0.40 | 0.40 |
| power_law | 0.30 | 0.30 |
| retrograde_gradient | 0.30 | 0.30 |

## Hard cases (labeled in labels.json)

| Case | Configured | Realized |
|---|---|---|
| same_event_pairs | 90 | 90 |
| conflicts | 45 | 45 |
| aliases | 90 | 90 |
| near_miss_pairs | 90 | 90 |
| sparse_items | 200 | 200 |

## Writers

| Writer | Planned | Written | Fell back | Dropped | Models | Paid (USD) |
|---|---|---|---|---|---|---|
| template | 0 | 300 | 0 | 0 | - | 0.00 |

## Style (non-sparse notes)

STTR is the type-token ratio over 100-word windows (higher = more varied vocabulary).

| Group | Value | Notes | Mean words | SD words | Length CV | STTR |
|---|---|---|---|---|---|---|
| all | all | 2295 | 45.3 | 14.4 | 0.318 | 0.714 |
| writer | template | 2295 | 45.3 | 14.4 | 0.318 | 0.714 |
| date_style | approximate | 823 | 44.2 | 14.1 | 0.32 | 0.715 |
| date_style | precise | 737 | 44.9 | 13.9 | 0.31 | 0.719 |
| date_style | relative | 735 | 46.8 | 15.0 | 0.319 | 0.721 |
| detail_focus | objects | 635 | 44.5 | 13.8 | 0.31 | 0.716 |
| detail_focus | people | 563 | 45.0 | 14.6 | 0.325 | 0.717 |
| detail_focus | places | 585 | 46.4 | 15.2 | 0.328 | 0.72 |
| detail_focus | sensory | 512 | 45.3 | 13.7 | 0.303 | 0.72 |
| register | colloquial | 444 | 43.8 | 13.5 | 0.309 | 0.72 |
| register | formal | 478 | 45.6 | 15.2 | 0.333 | 0.715 |
| register | heritage_words | 445 | 44.6 | 14.4 | 0.324 | 0.716 |
| register | plain | 928 | 46.1 | 14.2 | 0.309 | 0.718 |
| verbosity | expansive | 474 | 66.2 | 9.4 | 0.142 | 0.727 |
| verbosity | moderate | 916 | 45.3 | 8.1 | 0.178 | 0.72 |
| verbosity | terse | 905 | 34.3 | 7.8 | 0.228 | 0.706 |
| warmth | effusive | 522 | 46.3 | 14.8 | 0.321 | 0.718 |
| warmth | reserved | 579 | 45.8 | 15.0 | 0.327 | 0.715 |
| warmth | warm | 1194 | 44.6 | 13.8 | 0.31 | 0.717 |

## Cost (USD)

Writing: $0.00 paid in the run that wrote this dataset (0 input and 0 output tokens), plus $0.00 of responses replayed from the cache (paid for in an earlier run). Media: estimated $0.00, actual $0.00.
