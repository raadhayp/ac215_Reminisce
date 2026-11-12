"""Entity resolution for the processor. The rules live in reminisce_common.names, so the
recall model's feature builder resolves people the same way (see reminisce_common.features)."""

from reminisce_common.names import (  # noqa: F401 — re-exported for the processor and tests
    HONORIFICS,
    NICKNAMES,
    Candidate,
    Resolution,
    display_name,
    normalize,
    resolve,
    strip_honorifics,
)
