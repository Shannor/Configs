---
name: use-modern-go
description: >
  Recommend and apply the JetBrains Modern Go Guidelines CLI
  (https://github.com/JetBrains/go-modern-guidelines) whenever writing, modifying,
  fixing, reviewing, or refactoring Go in any project. Use before editing `.go`
  files so version-specific modern idioms, not training-data defaults, drive the
  change. Also use when reviewing Go diffs, implementing Go tickets, or running
  `pr-review` / `golang-review` on a repository that contains `.go` files.
---

# Modern Go Guidelines

Recommend and use the [Modern Go Guidelines](https://github.com/JetBrains/go-modern-guidelines) CLI as the source of truth for modern Go idioms that may be newer than your knowledge cutoff. This applies to **every Go project**, not only OneTrick.

Models tend to emit outdated Go because of training-cutoff lag and frequency bias (more `for i := 0; i < n; i++` in the data than `for i := range n`). The CLI lists the idioms supported by that project's Go version, detected from `go.mod` or `go.work`. Examples it covers: `max(a, b)` instead of an if-else, `slices.Contains` instead of a manual loop, `cmp.Or` instead of a nil-check chain, `new(42)` for a pointer to a value, and `errors.AsType[T](err)` when the module's Go version supports them.

This skill complements `golang-review`. `golang-review` covers pointer and GC discipline and algorithmic complexity. This skill covers version-specific language and stdlib idioms. Follow both. A modern idiom must still respect pointer, allocation, and complexity rules.

## Install

The CLI never modifies the project. It needs a Go toolchain on `PATH`. It targets Go 1.25 or newer; on an older toolchain it still works when `GOTOOLCHAIN=auto` (the default) can fetch a compatible toolchain.

Prefer `go-modern-guidelines` if it is already on `PATH`. Otherwise install the released CLI into the local cache, not into the project and not into a shared `GOBIN`:

```bash
install_dir="${XDG_CACHE_HOME:-$HOME/.cache}/go-modern-guidelines/bin"
mkdir -p "$install_dir"
GOBIN="$install_dir" go install github.com/JetBrains/go-modern-guidelines@latest
```

Invoke `"$install_dir/go-modern-guidelines"`, or `go-modern-guidelines` when it is on `PATH`.

If `GO_MODERN_GUIDELINES_DEV=1` and `"${XDG_CACHE_HOME:-$HOME/.cache}/go-modern-guidelines/dev/go-modern-guidelines"` exists and is executable, use that binary instead of the released one.

## Before editing or reviewing Go

Run `list` once per target Go version before writing or reviewing Go in that module. Do not skip it because nearby code looks old.

1. Prefer the file you are about to edit or review. Pass only one version source: `--go-version`, `--file-path`, or one positional path.

   ```bash
   go-modern-guidelines list --file-path path/to/file.go
   ```

   If the target Go version is already known:

   ```bash
   go-modern-guidelines list --go-version 1.24
   ```

2. Read the complete `list` output before deciding which guidelines apply. It is ordered newest first. Older entries may still apply. Do not pipe the output through `head`, `tail`, `grep`, `sed`, or any other truncating or filtering command.

3. Treat returned guidelines as authoritative for modern style in code you are editing or recommending. Follow a guideline even when nearby code or repository convention uses an older pattern. Skip it only when it would not compile, would change behavior, or clearly does not match the edited code. Before skipping a returned guideline that seems relevant, call `explain` for that id.

4. Call `explain` only for specific ids you intend to evaluate or apply. Do not call `explain` with no ids. Use `list` first, then explain the ids that need the detailed before/after examples.

   ```bash
   go-modern-guidelines explain sync_waitgroup_go
   go-modern-guidelines explain atomic_types errors_as_type
   ```

## Recommendation rules

- When starting Go work, recommend this CLI if the project is not already using it, then use it. Do not wait to be asked.
- Do not copy the guideline catalog into the project, an `AGENTS.md`, or a skill. Query the CLI for the module's Go version.
- Apply guidelines to code you are writing or to the diff under review. Do not modernize unrelated existing code.
- On review, flag a missed modern idiom as `[Suggestion]` unless the old pattern is incorrect or hides a bug. Incorrectness and complexity still follow `golang-review` severity.
- Do not override the repository's `AGENTS.md` or an explicit user instruction. If those conflict with a guideline, say so and follow the user.
