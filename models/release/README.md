# Release model (served by default)

`recall/` is a copy of the recall model chosen by the model-selection rule
(`docs/model_selection.md`): the files `make train` writes to `models/recall/selected/`, minus
the calibration plot. recall-service serves it when `MODEL_URI` is left at its default, so a
fresh clone runs adaptive sessions with no W&B or GCP access. `meta.json` names the W&B run,
data version and git commit it came from.

To serve a newly trained model locally, set `MODEL_URI=/models/recall/selected` in `.env`.
In the cloud, `MODEL_URI` points at `gs://<bucket>/models/recall/<version>/`.
