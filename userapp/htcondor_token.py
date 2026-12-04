"""Hand htcondordb an IDTOKEN passed in the environment.

The htcondordb client authenticates the way every HTCondor tool does: it reads
tokens from a directory, never from a variable. A deploy that can only pass
secrets as environment variables sets HTCONDOR_TOKEN instead, and this writes it
to a private directory at startup and points HTCondor's token knobs at it.

Both knobs are set. HTCondor reads SEC_TOKEN_DIRECTORY for ordinary users and
SEC_TOKEN_SYSTEM_DIRECTORY for root, and the container runs as root, so
pointing both at the one directory makes this token the one used either way.
The client copies `_CONDOR_*` variables from os.environ on every connect, so
setting them here, before the first query, is enough.
"""

import atexit
import logging
import os
import shutil
import tempfile

logger = logging.getLogger(__name__)

TOKEN_ENV = "HTCONDOR_TOKEN"
TOKEN_DIRECTORY_KNOBS = ("_CONDOR_SEC_TOKEN_DIRECTORY", "_CONDOR_SEC_TOKEN_SYSTEM_DIRECTORY")


def install_htcondor_token() -> str | None:
    """Write HTCONDOR_TOKEN to a token directory; return the directory, or None if unset."""
    token = os.environ.get(TOKEN_ENV, "").strip()
    if not token:
        return None

    # mkdtemp makes the directory 0700; the file is made 0600 before the token
    # is written, since HTCondor refuses token files others can read.
    directory = tempfile.mkdtemp(prefix="htcondor-tokens-")
    atexit.register(shutil.rmtree, directory, ignore_errors=True)
    path = os.path.join(directory, "htcondordb.token")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as file:
        file.write(token + "\n")

    for knob in TOKEN_DIRECTORY_KNOBS:
        if os.environ.get(knob) not in (None, directory):
            logger.warning("%s is set; %s overrides %s", TOKEN_ENV, TOKEN_ENV, knob)
        os.environ[knob] = directory

    logger.info("HTCondor token from %s installed in %s", TOKEN_ENV, directory)
    return directory
