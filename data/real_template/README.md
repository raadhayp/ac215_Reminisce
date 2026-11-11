# Real-data template

`manifest.example.yaml` shows the format of a real family's manifest. The intake tool
(`make intake`, see `docs/real_data_protocol.md`) writes these manifests, asks for consent per
item, and strips photo metadata, so nobody needs to copy this file by hand. It stays here as
the reference for the format. Real files never go into git: they live in `data/raw/real/`,
tracked by DVC. The collector rejects any item without `consent: true`.
