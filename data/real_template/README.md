# Real-data template

`manifest.example.yaml` shows the format for real (team and friends) memories. Real files
never go into git: copy the template to `data/raw/real/<family_id>/manifest.yaml`, add the
media, and track the folder with DVC. The collector rejects any item without `consent: true`.
Full collection steps: `docs/real_data_protocol.md`.
