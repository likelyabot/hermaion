"""Enable ``python -m hermaion`` execution."""

import os
import sys

from hermaion.cli import app

_prog = os.path.basename(getattr(sys, "argv", [""])[0] or "")
if _prog.startswith("mnemosyne"):
    import warnings

    warnings.warn(
        "The 'mnemosyne' command is deprecated. Use 'hermaion' instead.\n"
        "This alias will be removed in v0.3.0.",
        FutureWarning,
        stacklevel=1,
    )

app(prog_name="hermaion")
