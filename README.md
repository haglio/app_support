# app_support

The scaffolding every desktop app in this project family stands on.

Every desktop app in this family launches as a windowed Python process on
Windows, and each one had grown its own byte-identical copy of the same things:

- **`logging_utils`** — a rotating file logger, `sys`/`threading` exception hooks
  that survive an unhandled crash, and a faulthandler for the native ones.
- **`threading_utils`** — `start_daemon_thread`, and `wait_until` for
  synchronizing on the event itself rather than on a fixed nap. A test hands it no
  `timeout`: its own hang ceiling, which a worker counts in the time the computer could
  give it, is the budget, and `pump=` keeps a Qt event loop turning between looks.
- **`cli`** — `preparse_config_path`, the throwaway parser that reads `--config`
  before the real parser exists.
- **`subprocess_utils`** — `hidden_subprocess_kwargs`, so shelling out to ffprobe
  or PowerShell never flashes a console window over the video, and
  `run_process_tree`, which ends a child that runs out of time together with
  everything it started: `subprocess.run` ends the child alone, then waits with
  no limit for output that what the child started still holds open.

More that every repo in the family needs, and used to keep its own copy of:

- **`sanitize`** — the pre-publication content guard, plus the pytest plugin
  that enforces a clean tracked tree. See below.
- **`dead_code`** — the family's vulture gate in one shape, so eleven repos stop
  keeping six. See below.
- **`flake_gate`** — runs the tests a branch added or changed ten times and
  refuses the branch if one fails even once, so a flaky test is turned away
  before it lands instead of costing a session after.
  **`changed_tests`** names those tests: one whose own body changed, or that
  reaches a module-level name that did -- through an argument, a helper, or a
  mark. Where a name comes from is not one of those, so a module that moves
  costs nothing; and anything no walk can follow (an autouse fixture,
  `pytestmark`, a name bound inside an `if`) falls back to the whole file. From
  a checkout:
  `python -m app_support.flake_gate --base origin/main`. It repeats only what
  the repo's own suite would collect (its `testpaths` and `norecursedirs`);
  `--only DIR` asks for a tree the suite leaves out instead, and `--python`
  names the interpreter the tests run under. The repeats run on the machine as
  it is, which on a computer someone is working at is busy enough already;
  `--dedicated-machine`, for a CI runner nobody is using, keeps every core busy
  while they run, with one spinning worker per core competing with the tests at
  their own priority. The tests run at the priority the gate was started with,
  never lower. `--budget-minutes` caps how long the repeats may take: the gate
  paces itself by what the runs have cost, starts no run the cap has no room
  for, and names on stderr every test it could not get to. Set below the job's
  own ceiling, that turns a branch too big to repeat in full into a report
  rather than a cancelled job, which says nothing at all and turns a green
  branch away.
- **`import_sweep`** — imports every module of the packages a checkout's
  `[tool.setuptools.packages.find]` ships, in the interpreter it is given:
  `python -m app_support.import_sweep --python <interpreter> <checkout>`. A
  library's merge gate runs it over an app installed against the library's
  pull request, so a release that leaves the app unable to start is refused
  before it ships, for the cost of an install rather than the app's whole
  suite. It leaves `__main__` alone, names each module that raised, ended the
  interpreter or never finished importing, and refuses a checkout it finds
  nothing to import in.
- **`launch_smoke`** — reads everything a launcher's entry point imports off its
  AST so a test can replay it in a fresh interpreter. A windowed launch has no
  console, so an import that fails inside one leaves the icon doing nothing and
  the suite entirely green.
- **`launcher`** — every app's Windows launcher, the `.vbs` its shortcut runs,
  rendered from a spec in its own `pyproject.toml` under
  `[tool.haglio.launchers."<file>"]`. The venv's interpreter and never one off
  `PATH`, nothing on `PYTHONPATH`, `Option Explicit`, one log convention, and a
  dry run (`HAGLIO_LAUNCHER_DRY_RUN=1`) that reports what it would start, which
  is how a suite runs each launcher under the real script host.
  `python -m app_support.launcher --write` renders a checkout's launchers.
- **`safety_mode`** — whether his computer's safety mode is on, which its record in
  `~/.haglio` says. Every launcher asks before anything else and starts nothing while it is.
- **`windows_settings`** — what each app relies on Windows to keep, listed in
  its own `pyproject.toml` beside its launchers: the shortcuts that start one
  of them (`[tool.haglio.shortcuts."<name>"]`, kept on the taskbar, in the Start
  menu, in the Startup folder or in the checkout) and the scheduled tasks that
  do (`[tool.haglio.scheduled-tasks."<name>"]`, in Task Scheduler's `Haglio`
  folder). `python -m app_support.windows_settings` names what on this machine
  differs from every checkout's list; `--write` makes it match: it adds what is
  missing, points whatever starts an old location at the current one, and
  removes what a list no longer has. Run it from any Python 3.14 with
  `PYTHONPATH` naming this checkout, whenever a checkout moves or a list
  changes. A pin is only ever corrected, since Windows lets no program pin,
  and what a person must unpin is named for one. `scheduled_tasks` is Task
  Scheduler underneath it, through Windows' own command-line tool.
- **`mac_settings`** — the same for a Mac: a scheduled task that also says
  `also-on-macos = true` runs there as a launch agent,
  `~/Library/LaunchAgents/haglio.<name>.plist`, running its launcher's command
  from the checkout every interval and at login, on the Python that wrote it.
  `python -m app_support.mac_settings` names what differs; `--write` writes,
  loads, reloads and removes agents to match. `macos` reads the Mac's process
  table and takes the updater's turn there.
- **`production_update`** — keeps every production checkout in the workspace at
  what has shipped: origin's default branch, or only the commit a file of the
  checkout's names (`[tool.haglio.production] commit-file`). The libraries go
  in at exactly the versions that commit pins, before its code, and nothing
  moves while one of his
  programs runs out of the checkout's venv, or out of the venv of a checkout
  that declares it starts programs from this one
  (`[tool.haglio.production] also-runs`). A checkout whose repo's tests run from
  its venv says so (`tests-run-from-its-venv = true`) and is installed with its
  `dev` extra, so what those runs need reaches the venv with the commit naming it.
  A checkout built into a Mac app says where the app is and which of its
  scripts installs it there (`mac-app = { path, installed-by }`); on a Mac that
  script runs after the code moves, never while a program runs from the app,
  and again on any pass until the app is built from the commit the checkout
  sits on (`.git/production-update.mac-app`). A checkout installed onto an
  iPhone names the script that does it (`iphone-app = { installed-by }`), run
  the same way after the Mac app (`.git/production-update.iphone-app`); either
  script may answer exit status 75 to be tried again on the next pass, which is
  no failure (the phone missing, locked, or holding a preview not yet shipped).
  Nor does a checkout move to a commit
  whose app will not open while the checkout's git-ignored overlay lacks a key
  that commit's example documents (`[tool.haglio.opens-only-with] every-key-of`,
  `in`, read at the commit); it moves on the first pass once the overlay has
  them all. The launchers of a checkout that
  declares `[tool.haglio.production]`, even empty, run it for that checkout just
  before they start its app, and hold `.git/production-update.turn` shared
  while the app starts, so a launch waits for an update rather than starting
  half way through one. This checkout's own launcher runs a pass over every
  checkout, from a scheduled task, every two minutes; a pass asks GitHub once
  (`gh api graphql`) what every checkout's main is and fetches only those whose
  main moved, and a checkout the answer leaves out once its last fetch is half
  an hour old. While an update waits
  for his programs it leaves `.git/production-update.waiting`, and an app that
  is never closed beats an `UpdateWatch` on its own timer: at a good moment of
  the app's choosing it starts the app again through its launcher, which
  takes the update. `start_again_after` is how an app starts again: it runs the
  launcher once this copy has ended, from the plain interpreter, so nothing
  runs out of the venv while the catch-up updates it.
- **`processes`** — what is running on the machine and whose it is (his, an
  agent's, or on a hidden desktop of its own), read through Win32 alone.
- **`process_identity`** — the copy of its interpreter an app starts each of its
  processes through, named and described for the task list; `name_this_process`
  is the call at the top of every `main()`. **`process_identity_check`** runs an
  app's own naming against a throwaway venv and reads back what it made, so no
  suite has to grep its entry point for the call.
- **`overlay`** — the content overlay every app keeps its private values in:
  which file answers, what a partial local overlay is short of, and the three
  answers a repo can give for a missing key (backfill, empty, refuse).
  **`config_reader`** — the JSON config loader's helpers, each refusal naming the
  dotted key and the file. **`siblings`** — where the other checkouts are, asked
  one way: the walk that finds a sibling from a clone and a worktree alike, the
  sys.path rule that never shadows the app's own packages, the overlay's
  project roots, and the check that a suite is testing the checkout it sits in
  rather than the primary a consumer's editable install points at. **`dependencies`** — the gate that every third-party import a
  package makes is a dependency its pyproject declares.
- **`file_channel`** — the files one process steers another through and the
  files it publishes back: a command queue appended to and claimed whole, a flag
  read as one character with a caller-named default, a wall-clock stamp and its
  age, a `key=value` record, and the whole-or-nothing publish under all of them.
  **`state_files`** spells the names of the files two repos meet at, once, with
  who writes each, who reads it and what it holds; its tests run each writer
  against its reader. **`json_store`** is the same idea for a JSON document
  several processes edit rather than publish: a lock file around the read, the
  change and the write, so the second writer cannot erase the first one's field.
  See below. **`frame_channel`** carries pixels rather than words: a window one
  process draws, written into a memory-mapped file whole and read by the process
  that shows it — the frames of a desktop window put on a screen in the headset.
  See below. **`ports`** does for the family's port numbers what `state_files`
  does for its file names: one list, each saying who listens and who sends, in
  place of a compiled-in default in five repos' configs.
- **`win32`** — what a windowed process says about itself to Windows: its
  taskbar identity, the same identity stamped onto a shortcut through COM or
  onto every taskbar pin under the app's name, a shortcut written whole (one
  already there is changed in place) and read back whole, the named mutex that
  answers whether it may run, a job object that ends a child together with
  every process it started (at once, or whenever this process ends) and counts
  the processor time they spent, and
  the error popup for a process with nowhere else to say it. Every call raises
  on refusal and none decides what that means; the caller keeps its try/except.
- **`peer_watch`** — two apps that must both be up all the time watching each
  other, so neither stays dead until the next sign-in, plus the stand-down marker
  that keeps a revival from arguing with a quit the user meant. The marker's path
  is spelled there once because its writer and its reader are different
  applications with no import between them.
- **`provenance`** — what made a file, in seven keys an app writes beside its
  own output: which app, at which commit, with which tree state, with which
  method at which version of it, and when. The checkout is read once per
  process, and a fact nobody knows is an explicit `None` rather than a missing
  key, so an artifact found years later can still say what would have to be
  re-run to remake it.

Standard library only, on purpose: this is installed into every app's venv, so a
dependency here becomes a dependency everywhere.

## What does not belong here

Nothing that knows about video, devices, or any application's domain. If a module
would have to name an app to explain itself, it belongs to that app.

The family has three shared repos, and the line between them is what a module
knows about:

| Repo | Holds |
| --- | --- |
| `app_support` | process/logging/CLI scaffolding — knows nothing |
| `funestra` | the libmpv wrapper, playlist format, Funestra file protocol |
| `shared_ui` | shared Qt widgets and design tokens |

## Install

Each consuming project names a tag of this repo in its own
`[project.dependencies]` (`"app-support @ git+https://github.com/haglio/app_support@v0.1.140"`),
and pip fetches it; every landing here is tagged and the version this package
reports is that tag, read by setuptools-scm. To try a change here inside a
consumer, install this checkout over its pin and reinstall the consumer after.

What follows is that editable install, which is still how this repo is put into
a venv from a local
path — this package is never published, so it must not appear in any project's
`[project.dependencies]`:

```bash
".venv/Scripts/python.exe" -m pip install -e ../app_support --config-settings editable_mode=compat
```

**`editable_mode=compat` is required, not cosmetic.** This repo's directory is
named `app_support`, the same as the package inside it, and the directory holding
all these repos is itself on `sys.path` in some venvs (via `shared_ui.pth`).
Setuptools' *default* editable install resolves the top-level name through a
meta-path finder that `PathFinder` never reaches, so the repo root wins as an
implicit namespace package: submodules still import, but `__init__.py` never
runs. `compat` mode puts the repo root on `sys.path` instead, where a real
package beats a namespace portion. `tests/test_install.py` fails loudly if this
is ever reinstalled the other way.

## The content guard

`app_support.sanitize` refuses to let a blocklisted term reach a public commit.
Two ways in, and a repo can take either:

```bash
# 1. the git hooks, which catch a term while the fix is still free
python -m app_support.githooks

# 2. the suite, which catches it afterwards -- one line in pyproject.toml
#    [tool.pytest.ini_options]
#    addopts = "-p app_support.sanitize.pytest_plugin"
```

**The hooks fail loudly.** While the guard was a file in each repo it ran off any
interpreter, so "cannot run" meant "no python at all". Now it is an installed
package and "cannot run" means "not installed in the interpreter this hook
found" — a checkout that has silently stopped being guarded. So there is no
`exit 0` in either hook: if the import fails, the commit fails.

**Each needs this package reachable from a different interpreter, and that is
the whole of what adopting them costs.** The hooks use the first `.venv` they
find or else a bare `python` off `PATH`; the plugin uses whatever runs the
suite, and a `-p` it cannot import is a hard pytest failure with no
tests run, not a soft one. So the check worth making before a repo takes any of
them is `<that interpreter> -c "import app_support.sanitize"` — a repo with no
venv, or one whose CI never installs this package, needs that settled first.

**Nothing this package reads is committed.** Every computer reads one
blocklist, at `app_data/sanitize/blocklist.txt` in the library its Haglio
settings (`~/.haglio/settings.json`) name as `library_root` -- outside every
repository, because a committed copy of it would be the catalogue the guard
exists to keep out, and in the library pCloud keeps the same on every computer,
so a word added on one is refused on all of them. A suite that points the apps
at made-up settings through `HAGLIO_SETTINGS` still reads the computer's own
file. One term per line; blank lines and `#` comments are skipped.

A computer with no Haglio settings enforces nothing and commits normally --
that is what a public clone and a fresh CI checkout both look like. A computer
whose settings name a library but whose list cannot be read, or holds no words,
refuses every commit and fails the suite's check until it can be read.

## The numbers a repo keeps per file

Every repo that names the gates plugin keeps this file; a repo without one fails until
the command below writes it.

`tools/quality_baseline.json` holds, per file, a repo's prose lines and trailing
comments (a comment or docstring that names a program outside the family is neither),
private reaches (a read of another object's private name, through any handle), private
imports (charged to the module that defines the name, through any re-export), mutable
containers another module imports, and in tests the patches of a library's insides and
the waits on the wall clock (`app_support.wall_clock_waits`: a sleep, a read of the
time of day, a number of seconds handed as a wait, any of pytest-qt's waits). A
number over its entry fails, and a file the section does not name enters at zero, so a
total can no longer hide one file growing while another shrinks. A number under its
entry fails too, until `python -m app_support.gates.baseline` lowers it; run from the
checkout, that command also carries a renamed file's entry, enters a section the file
does not have, leaves out a section nothing reads, and refuses to raise anything. An
entry above what main held where the branch left it fails as well, so no number can be
raised by hand. A rename git cannot follow, of a file changed too far, is stated in
`tools/quality_baseline_renames.json`, old path to new; that moves a number and cannot
raise one, since a file still holding its count stands against an entry of zero.

## The family's gates

Every repository of the family holds its own tree to the same checks: a clock on
each test and each workflow job, no dead code, dependencies declared the way the
merge gate installs them, the family's lint, launchers that are what their specs
render, the family's coverage config where it measures coverage, and, for a
package every app installs, a version an app can pin. It asks for all of them by
naming one plugin:

```toml
[tool.pytest.ini_options]
addopts = "-p app_support.sanitize.pytest_plugin -p app_support.gates.pytest_plugin --timeout=60 --timeout-method=thread"
```

The gates read what to scan off the tree -- every package beside the root, the
modules at the root, `tools/` and `tests/` -- and what is the repository's own to
say from its pyproject, each entry with its reason beside it:

```toml
[tool.haglio.dead-code]
each-package-alone = true
apps-are-callers = true
unread-dataclass-fields = ["RunRecord.finished_at"]
unread-arguments = ["the_package/hooks.py: frames"]

[tool.haglio.dependencies]
unbounded = ["tzdata"]

[tool.haglio.coverage]
not-unit-tested = [{ path = "the_package/shell.py", because = "needs a screen" }]
```

An allowance nothing is reported for any more fails its gate, so the lists only
shrink. A new family gate is one more module in `app_support/gates`, and reaches
every repository with its next pin of this package. `app_support.clocks.pytest_plugin`
still ships the clocks alone, for a repository that has not asked for the rest.

## The dead-code gate

`app_support.dead_code` runs vulture over the directories it is handed and fails
the suite on the report; `app_support.gates` hands it each repository's own tree:

```python
assert_no_dead_code(ROOT / "the_package", whitelist=ROOT / "vulture_whitelist.py")
```

Add `vulture` to the repo's `[dev]` extra — it is the *scanning* repo's dev
dependency, never this package's, which installs into every app's venv.

**Name the production directories; never scan `.` under an `--exclude` list.**
vulture matches those patterns against absolute paths, and an agent's checkout
lives at `<repo>/.claude/worktrees/<name>` — so `--exclude .claude` matches the
root of the tree being scanned and excludes every file in it. Three repos here
carried that no-op and say so in the docstrings of the gates they fixed.

**Keep the whitelist outside the trees it applies to.** vulture reads it by
unioning the names it uses with the names the scanned tree uses, so a whitelist
kept *inside* a scanned directory is read as part of that tree — every name in
it counts as used, the gate reports nothing whatever the tree holds, and the
liveness check calls every entry stale. The scan refuses that arrangement rather
than running it.

**The whitelist may not outlive what it suppresses.** `assert_whitelist_is_live`
re-runs the scan without the whitelist and fails on any name in it that no
longer appears. The file records the exceptions a repo decided on, so an entry
whose subject was deleted is not merely untidy — it is a standing exemption for
whatever name matches it next. One repo here reached 31 dead entries out of 45,
23 of them naming symbols the family no longer contains.

**Silence is not a pass unless something was read.** vulture reports nothing for
a clean tree, and also for a directory holding no Python, for input it could not
parse, and for not being installed at all. The scan tells them apart — it checks
that each target has Python under it before starting, and treats every exit code
but "clean" and "here is the report" as a scan that did not happen. A gate that
conflates them goes green the day its target is renamed and stays green.

**A library reads its callers.** Every caller of a library lives somewhere
else -- its own tests, the apps that import it -- so the scan takes them as
`callers`: read alongside the targets, so a name they use counts as used, and
left out of the report, since what is dead inside them is their own gate's.
`checkouts_that_import` finds the apps beside the checkout rather than naming
them, and `tracked_python` reads only what a checkout tracks, never its venv or
its worktrees; a library asks the gates for this with `apps-are-callers = true`:

```python
apps = checkouts_that_import("the_package", near=Path(__file__))
callers = [ROOT / "tests", *(path for app in apps for path in tracked_python(app))]
assert_no_dead_code(ROOT / "the_package", whitelist=WHITELIST, callers=callers)
```

**The rest of what a dead-code gate asks.** Two repos had grown checks the
scan cannot make, and they are published beside it so every repo asks the same
questions: `assert_every_package_is_scanned` (a package added beside the named
ones gets no gate otherwise); `assert_nothing_is_imported_or_assigned_and_left_unread`
and `assert_no_function_takes_an_argument_it_never_reads`, which run ruff's F401/
F811/F841 and ARG rules per file with the repo's own config set aside, since
vulture resolves names across the whole tree and misses an import that is dead
here and alive next door; and `app_support.unread`, the AST scans for what is
written and never read -- a module constant, a constructor parameter stored on
`self`, a dataclass field, an `argparse` option, a helper left in a test file.
Each is a floor: a name that collides with a live one elsewhere is not reported.

## The lint gate

`app_support.lint` holds the family's ruff config -- line length 100, double
quotes, the audit's select with `E501`, `BLE001` and `S110` ignored -- and the
check that runs it. A repo commits the `ruff.toml` that `render_config` writes,
and `app_support.gates` asks both halves of it, over the packages, the tools and
the tests:

```python
assert_config_is_the_familys(ROOT / "ruff.toml")
assert_lint_is_clean(ROOT, ROOT / "the_package", ROOT / "tools", ROOT / "tests")
```

Add `ruff==0.16.6` -- `lint.RUFF_VERSION`, the one version the gate accepts --
to the repo's `[dev]` extra; another version finds other things and is refused
rather than trusted.

**One config, eleven copies that cannot differ.** The first test renders the
family's config around the repo's own ratchet -- each rule the config still
finds there, listed at the end of `ignore` beside the places it has today -- and
refuses a file that differs anywhere else; change the family's numbers here.
The family's config also lets a `vulture_whitelist.py` name what it names
(`B018`, `F821`).

**A ratchet only comes down.** The second test counts each ratcheted rule's
places and fails when a count rises, naming every place of that rule, and when
one falls, until the lower number is written beside the rule; a rule with no
places left comes off the list, after which ruff reports it like any other.
A `# noqa` for a ratcheted rule, or for a rule another gate runs with a select
of its own (`ARG`, `N`, `S`), is dormant rather than unused: the config lists
those as `external`, and RUF100 leaves the marker for the gate that reads it.

**Silence is not a pass unless something was read.** The second test names the
trees ruff scans -- the root's own files are always in, `.` never is, since a
gate checks out sibling repos beside or inside this one -- refuses a tree it
scanned nothing under, and treats a missing ruff, another version, or a refused
configuration as a scan that did not happen.

## The shared-document lock

`app_support.json_store` is for the one JSON document several *applications*
edit — the metadata sidecar tree. `file_channel.publish_whole` already makes a
write whole, which is enough where one process owns a file and the others only
read it. It is not enough here: three writers each read the document, change one
field and write it back, so the one that writes second hands back a document it
read before the first one's edit, and the first one's field is gone. Nothing
reports it — both writes succeed.

```python
from app_support.json_store import locked_update, read_json


def strike_the_act(sidecar):
    struck = ""

    def edit(payload):
        nonlocal struck
        video = payload.get("video")
        if not isinstance(video, dict):
            return None          # nothing to change; the file is not rewritten
        struck = str(video.pop("action", "") or "")
        return payload if struck else None

    locked_update(sidecar, edit)
    return struck
```

`locked_update` holds a `<document>.lock` beside the file for the read, the
change and the write. The change returns the document to write, or `None` to
write nothing at all. It raises `TimeoutError` rather than skipping the write
when the lock stays held, and it raises rather than starting from an empty
document when the file is there but cannot be read as a JSON object — this
document is somebody else's record too, and reading it as empty would replace
theirs with ours.

A lock older than `STALE_S` is taken over: its holder died mid-update, since a
live one's lock is milliseconds old when the next writer arrives.

**Who this is for.** evolver's `util/sidecar.py`, fun_time's
`media_metadata.reject_action`, and evolver's `tasks/clip_match` recorder — the
three writers of that tree. Each is atomic today and none of them locks.

## Tests

```bash
".venv/Scripts/python.exe" -m pytest tests/
```

There is no venv in this repo — run the suite with any consumer's, all of which
have this package installed.
