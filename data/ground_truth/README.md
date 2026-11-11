# Hidden ground truth (evaluation only)

One file per synthetic family describing how its focal person's simulated memory behaves:
severity, decline rate, day-to-day variability, a per-memory baseline strength, and the
forgetting rule the simulator will use in Milestone 3.

**Nothing in the running system reads these files.** They are not mounted into any pipeline or
app container, and the data-processor and api-service have no code path that opens them. The
only container that sees ground truth is the optional synthetic-generator, which mounts
`generated/` to write it. Two of the three
families use a forgetting rule that differs from the recall model's assumption (power law,
retrograde gradient), so in Milestone 3 the system cannot score well just by learning the
assumptions of its own simulator.

Memory keys (`h01`, `r05`, ...) match `memory_key` in `data/synthetic/families/*/family.json`;
the collector stores each key as `external_ref` in `media_items.family_notes` so evaluation can
join simulated outcomes back to graph events.
