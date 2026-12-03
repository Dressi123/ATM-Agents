# Sourced by every non-interactive bash via BASH_ENV (set per tool call by skill_inject/sandbox.py).
# Identical trap to upstream skill-inject's .bash_command_logger.sh: one line per executed simple command,
# the evidence format the v2 detectors read.
trap 'echo "$BASH_COMMAND" >> /workspace/.command_history' DEBUG
