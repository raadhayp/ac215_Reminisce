# Synthetic dataset `v2`: PASSED

Seed 20261111, config `c7c604b6b91a`, reference year 2026, writer `llm` (writer-v1).

Models: writer `gpt-5-mini-2025-08-07`, image `gpt-image-2-2026-04-21`, tts `gpt-4o-mini-tts-2025-12-15`, embedding `BAAI/bge-small-en-v1.5`.

| Families planned | Written | Dropped | Memories | Uploads | Voice notes | People |
|---|---|---|---|---|---|---|
| 30 | 30 | 0 | 251 | 260 | 84 | 112 |

Retries: 2 families needed more than one attempt (32 attempts in total).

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
| coverage | PASS | 0 |
| hard_cases | PASS | 0 |
| isolation_files | PASS | 0 |

## Distributions (target vs realized share)

Template collapse: 0.003 of distinct 5-word phrases appear in more than one family.

**culture**

| Value | Target | Realized |
|---|---|---|
| african_american | 0.08 | 0.10 |
| anglo_american | 0.08 | 0.10 |
| chinese | 0.08 | 0.10 |
| filipino | 0.08 | 0.10 |
| indian | 0.08 | 0.10 |
| irish | 0.08 | 0.10 |
| italian | 0.08 | 0.07 |
| korean | 0.08 | 0.07 |
| lebanese | 0.08 | 0.07 |
| mexican | 0.08 | 0.07 |
| nigerian | 0.08 | 0.07 |
| vietnamese | 0.08 | 0.07 |

**home**

| Value | Target | Realized |
|---|---|---|
| abroad | 0.30 | 0.30 |
| us | 0.70 | 0.70 |

**birth_decade**

| Value | Target | Realized |
|---|---|---|
| 1930s | 0.07 | 0.07 |
| 1940s | 0.21 | 0.23 |
| 1950s | 0.21 | 0.23 |
| 1960s | 0.14 | 0.13 |
| 1970s | 0.07 | 0.07 |
| 1980s | 0.07 | 0.07 |
| 1990s | 0.07 | 0.07 |
| 2000s | 0.14 | 0.13 |

**structure**

| Value | Target | Realized |
|---|---|---|
| friends_only | 0.17 | 0.17 |
| multigenerational | 0.25 | 0.27 |
| nuclear | 0.25 | 0.23 |
| single_uploader | 0.17 | 0.17 |
| small | 0.17 | 0.17 |

**life_period**

| Value | Target | Realized |
|---|---|---|
| childhood | 0.30 | 0.38 |
| midlife | 0.25 | 0.20 |
| recent | 0.15 | 0.07 |
| young_adult | 0.30 | 0.35 |

**theme**

| Value | Target | Realized |
|---|---|---|
| food | 0.08 | 0.08 |
| holidays | 0.08 | 0.09 |
| home | 0.08 | 0.09 |
| loss | 0.08 | 0.09 |
| migration | 0.08 | 0.06 |
| music | 0.08 | 0.08 |
| new_baby | 0.08 | 0.08 |
| school | 0.08 | 0.09 |
| sport | 0.08 | 0.08 |
| travel | 0.08 | 0.09 |
| wedding | 0.08 | 0.09 |
| work | 0.08 | 0.09 |

**profiles**

| Value | Target | Realized |
|---|---|---|
| healthy_baseline | 0.45 | 0.47 |
| mild_decline | 0.30 | 0.30 |
| moderate_decline | 0.25 | 0.23 |

**forgetting_rules**

| Value | Target | Realized |
|---|---|---|
| exponential | 0.40 | 0.40 |
| power_law | 0.30 | 0.30 |
| retrograde_gradient | 0.30 | 0.30 |

## Hard cases (labeled in labels.json)

| Case | Configured | Realized |
|---|---|---|
| same_event_pairs | 9 | 9 |
| conflicts | 4 | 4 |
| aliases | 9 | 9 |
| near_miss_pairs | 9 | 9 |
| sparse_items | 21 | 21 |

## Cost (USD)

Writing: $0.00 paid in the run that wrote this dataset (0 input and 0 output tokens), plus $0.14 of responses replayed from the cache (paid for in an earlier run). Media: estimated $14.20, actual $14.15.
