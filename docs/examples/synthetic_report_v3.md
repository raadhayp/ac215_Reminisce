# Synthetic dataset `v3`: PASSED

Seed 20261201, config `0525f812e330`, reference year 2026, writer `llm` (writer-v1+persona-v1).

Models: writer `anthropic:claude-haiku-5-5, gemini:gemini-3.8-flash, openai:gpt-6-luna`, image `placeholder (mock)`, tts `placeholder (mock)`, embedding `BAAI/bge-small-en-v1.5`.

| Families planned | Written | Dropped | Memories | Uploads | Voice notes | People |
|---|---|---|---|---|---|---|
| 300 | 299 | 1 | 2399 | 2488 | 836 | 1154 |

Retries: 34 families needed more than one attempt (341 attempts in total).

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

## Dropped families

- gen-v3-259: writer returned the wrong uploads for m03

## Distributions (target vs realized share)

Template collapse: 0.013 of distinct 5-word phrases appear in more than one family.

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
| music | 0.08 | 0.09 |
| new_baby | 0.08 | 0.09 |
| school | 0.08 | 0.09 |
| sport | 0.08 | 0.08 |
| travel | 0.08 | 0.08 |
| wedding | 0.08 | 0.09 |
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
| same_event_pairs | 89 | 89 |
| conflicts | 44 | 45 |
| aliases | 89 | 90 |
| near_miss_pairs | 89 | 90 |
| sparse_items | 199 | 199 |

## Writers

| Writer | Planned | Written | Fell back | Dropped | Models | Paid (USD) |
|---|---|---|---|---|---|---|
| anthropic | 100 | 95 | 5 | 0 | claude-haiku-5-5 | 0.00 |
| gemini | 100 | 100 | 0 | 0 | gemini-3.8-flash | 0.74 |
| openai | 100 | 104 | 0 | 1 | gpt-6-luna | 0.00 |

## Style (non-sparse notes)

STTR is the type-token ratio over 100-word windows (higher = more varied vocabulary).

| Group | Value | Notes | Mean words | SD words | Length CV | STTR |
|---|---|---|---|---|---|---|
| all | all | 2289 | 52.2 | 25.8 | 0.494 | 0.77 |
| writer | anthropic | 722 | 51.3 | 26.9 | 0.526 | 0.765 |
| writer | gemini | 750 | 46.9 | 26.1 | 0.556 | 0.798 |
| writer | openai | 817 | 57.9 | 23.2 | 0.401 | 0.751 |
| date_style | approximate | 817 | 51.0 | 25.1 | 0.492 | 0.766 |
| date_style | precise | 737 | 50.5 | 25.2 | 0.498 | 0.77 |
| date_style | relative | 735 | 55.3 | 26.9 | 0.486 | 0.773 |
| detail_focus | objects | 630 | 51.1 | 24.5 | 0.479 | 0.774 |
| detail_focus | people | 563 | 50.5 | 27.2 | 0.538 | 0.77 |
| detail_focus | places | 584 | 52.6 | 25.8 | 0.49 | 0.767 |
| detail_focus | sensory | 512 | 55.1 | 25.6 | 0.464 | 0.766 |
| register | colloquial | 444 | 50.0 | 25.5 | 0.511 | 0.779 |
| register | formal | 478 | 54.1 | 25.2 | 0.465 | 0.762 |
| register | heritage_words | 444 | 51.7 | 25.0 | 0.483 | 0.773 |
| register | plain | 923 | 52.6 | 26.5 | 0.505 | 0.769 |
| verbosity | expansive | 474 | 88.9 | 13.1 | 0.147 | 0.78 |
| verbosity | moderate | 916 | 58.4 | 10.7 | 0.183 | 0.765 |
| verbosity | terse | 899 | 26.6 | 9.1 | 0.343 | 0.762 |
| warmth | effusive | 520 | 55.2 | 25.8 | 0.466 | 0.775 |
| warmth | reserved | 578 | 48.8 | 26.0 | 0.532 | 0.763 |
| warmth | warm | 1191 | 52.6 | 25.5 | 0.486 | 0.771 |

## Cost (USD)

Writing: $0.74 paid in the run that wrote this dataset (249632 input and 148110 output tokens), plus $0.53 of responses replayed from the cache (paid for in an earlier run). Media: estimated $0.00, actual $0.00.
