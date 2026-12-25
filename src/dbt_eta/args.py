"""Reading a dbt command line: which command, and what it selects."""

COMMANDS = {"build", "run", "test", "seed", "snapshot"}
OTHER = {"clean", "clone", "compile", "debug", "deps", "docs", "init", "list", "ls", "parse",
         "retry", "run-operation", "show", "source"}

# Flags `dbt ls` needs too, so that it picks the same nodes the command will.
MANY = {"-s", "--select", "-m", "--models", "--model", "--exclude", "--resource-type",
        "--resource-types", "--exclude-resource-type", "--exclude-resource-types"}
ONE = {"--selector", "--state", "--defer-state", "--indirect-selection", "--vars", "-t", "--target",
       "--profile", "--profiles-dir", "--project-dir"}
NONE = {"--defer", "--no-defer", "--favor-state", "--no-favor-state"}
# Other flags with a value, so the value is never mistaken for the command.
ONE_OTHER = {"--threads", "--target-path", "--log-format", "--log-format-file", "--log-level", "--log-level-file",
             "--log-path", "--printer-width", "--event-time-start", "--event-time-end", "--sample",
             "--warn-error-options", "--record-timing-info", "-r", "--log-file-max-bytes"}


def command(argv):
    i = 0
    while i < len(argv):
        if argv[i] in ONE or argv[i] in ONE_OTHER:
            i += 2
            continue
        if argv[i] in COMMANDS | OTHER:
            return argv[i]
        i += 1
    return None


def value(argv, *names):
    found = None
    for i, a in enumerate(argv):
        for n in names:
            if a == n and i + 1 < len(argv):
                found = argv[i + 1]
            elif n.startswith("--") and a.startswith(n + "="):
                found = a[len(n) + 1:]
    return found


def has(argv, *names):
    return any(a.split("=", 1)[0] in names for a in argv)


def for_ls(argv):
    out, i = [], 0
    while i < len(argv):
        a = argv[i]
        name = a.split("=", 1)[0]
        if "=" in a and name in MANY | ONE:
            out.append(a)
        elif a in NONE:
            out.append(a)
        elif a in ONE:
            out += argv[i:i + 2]
            i += 1
        elif a in MANY:
            out.append(a)
            while i + 1 < len(argv) and not argv[i + 1].startswith("-") and argv[i + 1] not in COMMANDS:
                i += 1
                out.append(argv[i])
        elif a in ONE_OTHER:
            i += 1
        i += 1
    return out
