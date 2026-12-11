# Progress Log

## 2026-12-11 — Fall back to LDAP for Exegol DC clock probes

- Extended `inspect_exegol_dc_time` to prefer NTP on UDP 123 but fall back to
  anonymous RootDSE `currentTime` over TCP 389 when a pivot does not carry NTP.
  Successful probes now return the integer `clock_offset_seconds` value that
  can be passed directly to the next supervised command.
- Added regression coverage for non-zero NTP offset sign handling and the LDAP
  fallback path, and updated the Exegol execution contract to describe the
  shared deadline and fallback transport.

## 2026-12-11 — Preserve PE32+ image bases in hosted plugin children

- Fixed the PowerShell-hosted manual PE mapper used by memory-hosted Go
  sessions to read the full 64-bit preferred image base before applying DIR64
  relocations. The previous mapper truncated PE32+ image bases to 32 bits,
  which could break unmarked 64-bit plugins such as `socks.dll` and `tun.dll`
  before their relay loop became usable.
- Added a regression assertion to the generated PowerShell host script and
  a native Windows legacy-plugin lifecycle test that forces a >32-bit preferred
  base, then corrected the Go agent documentation: memory-hosted sessions use
  the PowerShell child host for both one-shot plugins and long-lived channel
  plugins, while Windows-loader plugins retain protected temporary staging.
- Validation: host `go test -buildvcs=false ./...` passed with localhost
  listener access, Windows amd64 test compilation passed, and focused YAML /
  Markdown checks passed. The new native PowerShell-child lifecycle case still
  needs the Windows loader workflow or a lab replay.

## 2026-12-09 — Poll autonomous embedding progress between short slices

- The autonomous embeddings DLL now uses one-minute active scan and processing
  slices instead of keeping a child silent until the outer nine-minute work
  budget. Current control planes opt into cumulative v3
  progress reporting through the extended-plugin gate, so a newer DLL keeps
  the older response shape when paired with an older control plane. Repeated
  slow reads or embeddings still become isolated per-document errors instead
  of looping.
- Automatic run records now retain the latest validated `progress` object
  alongside their existing batch, result, error, and copy counts, reject
  regressing native snapshots, and derive conservative counts for older plugin
  output. WebUI polls the run record after submission; CLI and MCP callers
  continue to use `embedding_runs` for the same status.

## 2026-12-09 — Start one-shot plugin deadlines after preparation

- One-shot PE plugin execution now has a separate two-minute preparation phase
  for authenticated DLL download, PE marker inspection, and private staging.
  The ten-minute child execution deadline begins only after that phase
  succeeds, so large plugin transfers and staging writes do not consume the
  runtime budget that resumable plugins reserve for their own work and cleanup.
- Preparation timeouts now report `plugin preparation timed out after 2m0s`
  instead of collapsing into a child timeout or a raw context error. Persistent
  pivot plugins keep their existing caller-owned cancellation contract.

## 2026-12-09 — Preserve plugin fallback diagnostics

- The CreateProcessWithLogonW one-shot plugin fallback now keeps a bounded copy
  of child stdout/stderr on non-timeout failures instead of collapsing every
  failure into `process exited with code N`. Timeout normalization remains
  `plugin timed out after 10m0s`, so operator surfaces can distinguish a real
  plugin/PowerShell failure from the parent work deadline without leaking an
  unbounded child transcript.

## 2026-12-09 — Bound stalled embedding document reads

- The autonomous embeddings DLL now bounds document snapshot open/stat/read
  work behind the same resumable continuation model as directory enumeration.
  A stalled SMB file returns a progress-only continuation before the parent
  ten-minute timeout, retries once across the persisted v3 checkpoint, then
  becomes an isolated per-document error so later files continue automatically.
- Updated the operator workflow documentation to describe progress-only
  continuation for both directory scans and document reads. Normal WebUI, CLI,
  and MCP runs still replay continuation tokens automatically.

## 2026-12-08 — Return embedding continuations before plugin deadlines

- The autonomous embeddings DLL now keeps a nine-minute internal work budget
  inside the Go agent's ten-minute one-shot plugin deadline. It checks
  cancellation between embedding chunks, returns completed rows with a
  continuation token when a batch runs long, and turns a single document that
  consumes the whole budget into an isolated row error instead of losing the
  entire plugin result.
- Slow directory enumeration now has its own resumable v3 checkpoint. New runs
  persist the walk stack and deduplication state in the target temp directory,
  can return an empty progress-only continuation batch before the first file is
  found, and turn one filesystem operation that stalls across two scan slices
  into a per-path error instead of letting the agent kill the plugin at ten
  minutes.
- Normalized one-shot plugin deadline errors across the normal child and
  CreateProcessWithLogonW fallback paths, so make-token sessions no longer
  leak the raw `context deadline exceeded` string.
- Added owner-local automatic embedding runs in the shared Python API. WebUI,
  CLI, and MCP now start one run ID; the server/workspace storage owner watches
  matching output events and queues continuation batches itself until the DLL
  stops returning `has_more`. `embedding_runs` exposes status and batch event
  IDs without duplicating vectors into another aggregate payload.
- Reopening an embedding store now marks unfinished automatic runs
  `interrupted` instead of leaving stale `queued`/`running` rows that block all
  later work. The owner does not replay an uncertain last batch after restart;
  operators inspect retained events before starting replacement work.
- Validation: plugin `go test ./...` passed with a writable temporary Go cache;
  agent `go test -run '^TestPluginRunErrorNormalizesContextFailures$' ./...`
  passed; Windows amd64 agent test compilation passed; focused embeddings API,
  projection, workspace-store, shell/UI, and parity regressions passed. The
  full host agent and HTTP-backed workspace test suites still need an
  environment that permits localhost `httptest`/`ThreadingHTTPServer`
  listeners.

## 2026-12-07 — Pin loader-host profile lifetime for onward WMI

- Process Monitor evidence from an independent WinRM-hosted in-memory agent
  showed its PowerShell process repeatedly querying
  `HKU\<sid>_Classes` with `HIVE UNLOADED` while ProfSvc reopened the live
  hive for new callers. That explains why the first post-reboot agent stayed
  poisoned while a later agent worked: the first process kept a stale
  per-user classes handle after the shell-owned profile lifetime ended.
- Added `L.PinCurrentUserProfile` to the in-memory C# loader. Both WinRM and
  WMI receiver scripts call it immediately after `Add-Type`, before mapping
  and starting the Go agent thread. It loads the process token's profile with
  `LoadUserProfileW` and retains the returned profile handle for the
  PowerShell host lifetime, so independent receivers own the profile state
  that later COM/WMI work needs.
- Kept the pin best-effort and retained the Go WMI worker's existing
  `LoadUserProfileW` recovery path for old receivers, alternate identities,
  and diagnostic coverage.
- Validation: `go test ./...` passed in `agent-go`; the generated PowerShell
  parser/runtime fixtures passed with `pwsh`; `GOOS=windows GOARCH=amd64 go
  test -c` passed. Native Windows lab replay remains required to confirm the
  ProfSvc race is gone on the original reproducer.

## Plugin child identity and logon fallback

- Attempt process creation with the captured primary token before falling back,
  without predicting the outcome from a privilege check. Stored credentials are
  used only when their authentication session matches the captured token.
- Pass memory-hosted PowerShell fallback scripts through the child environment
  to avoid the CreateProcessWithLogonW command-line length limit. Native Windows
  validation remains necessary.

## 2026-12-01 — Apply Cloudflare settings on profile start

- Refresh Cloudflare connector settings after saving; the next profile start
  replaces the running connector without restarting the central service.
- Preserve environment precedence and validate Quick-to-Named switching over
  the workspace and central APIs with a fake connector.
- Moved profile controls inside Central configuration and show them only after
  central administrator access succeeds; server-side authorization remains required.

## 2026-12-01 — Clarify central and workspace configuration

- Named the workspace settings section and restricted its central counterpart
  to central-only settings. Both owners retain their independent values.

## 2026-12-01 — Central configuration from a workspace

- Added a central settings editor and profile controls in workspace WebUI, using
  a separately configured write-only central administrator credential.
- Required workspace authentication and restricted administrator forwarding to
  central settings and profile operations. Direct central access remains available.

## 2026-12-01 — Start beacon transport manually by default

- Disabled profile autostart by default; the central WebUI can start and stop
  the selected profile. Explicit saved or environment autostart settings still apply.
- Validated settings and profile lifecycle tests and WebUI contracts, including
  the existing explicit named-tunnel autostart test.

## 2026-11-26 — Keep shell results with their submitted commands

- Valid WebUI slash commands and Ctrl+Enter executions now reserve command
  blocks at submission. Delayed API responses, errors, and matching agent
  events render in the original block, ahead of later invalid commands.
- Internal agent markers with payloads match their command blocks. Invalid
  syntax retains a plain echo and error; session-switch guards remain in place.
- Rejected queued requests close their command blocks, so a later retry of the
  same command cannot place its result under the rejected attempt.
- Added a delayed-response ordering regression and marker matching coverage.
  See [Web shell completion](web-shell-completion.md).

## 2026-11-25 — Preserve workspace pivot data across transport failures

- Failed workspace-to-central task submissions now restore TCP and UDP data on
  ordinary workspace bridges. Retained controls remain deduplicated by
  connection and operation, while equal-valued payloads are restored as
  distinct ordered tasks.
- The TUN plugin now uploads response batches on one ordered background worker
  while the relay loop continues polling for new tasks. A bounded 32-batch
  queue applies backpressure during prolonged outages, and cancellation stops
  an in-flight HTTP upload when the relay exits.
- Regression coverage verifies regular-bridge requeue behavior, repeated
  payload preservation, UDP accounting, and polling during a blocked response
  upload.

## 2026-11-23 — Second review of plugin child identity

- Two source reviews identified and fixed a contained launcher edge case:
  preconfigured command tokens are now replaced even when the calling thread
  has no token. Process attributes are copied to preserve other callers' state.
- Split launch from waiting so captured and duplicated token handles close
  immediately after launch/restoration, including for persistent plugins.
- Strengthened Windows tests for stale command tokens, attribute preservation,
  prepared primary-token authentication LUID, and exact parent authentication
  LUID restoration before any missing-privilege skip.
- Host Go tests, Windows amd64 normal/debug test compilation, and Windows vet
  with the existing unsafe-pointer analyzer excluded passed. Native Windows execution remains
  required; these cross-compilation checks do not establish runtime success.

## 2026-11-23 — Preserve runtime thread identity in plugin children

- Both isolated PE plugin launch paths now capture the actual calling OS thread
  token at launch, duplicate it into an owned primary token, and assign it to
  the child. With no thread token they retain the process identity. Global
  `make_token` state is not used as a substitute for the actual thread token.
- Capture and Start share one pinned thread; the exact captured caller token is
  restored after successful or failed Start before waiting without the extra
  thread lock. Restoration failure marks identity state unsafe, retires that
  thread, and kills/reaps a started child without plugin lifecycle logging.
- Capture, duplication, and privilege failures return errors with no fallback
  to a different identity. Token-bearing launch uses CreateProcessAsUser and
  therefore still needs the applicable Windows process-creation privileges.
- Added Windows failure-path and native authentication-LUID child tests, wired
  into the Windows identity workflow. Host `go test ./...`, Windows amd64 test
  compilation (normal/debug), `go vet -unsafeptr=false` for Windows, and
  `git diff --check` passed. Full Windows vet still reports existing unsafe
  pointer warnings in the PE mapper, WMI, and WSMan code. Native Windows
  execution remains required; the current development host is macOS. The native
  inheritance test explicitly skips runners lacking creation privileges.
  Also restored a missing net/http import in the existing memory-hosted tests
  so the Windows test package compiles. See go-agent.md for helper contracts.

## 2026-11-23 — Shell command timestamps

- Command echoes and restored command headers now show submission date/time;
  live operator events show recorded time and results show receipt time.
- Offset-aware times render in UTC. Legacy timestamps without an offset retain
  their wall time labeled server time; missing times remain omitted.
- No agent execution-start timestamp is inferred. See
  `shell-transcript-recovery.md` for timing semantics and the rendering helper.
- Validation: shell label/timestamp, completion (53), recovery, and session
  routing (9) tests passed, along with operator parity and JavaScript syntax.
- Verification follow-up: reject malformed/non-ISO timestamps and impossible
  calendar dates; show receipt time for unmatched results even without command
  text, including artifacts and cloud uploads. The full `check-web-contracts`
  suite and `check-parity` passed with localhost listener access; added midnight
  rollover, leap-day, missing-history-time, and live-event regressions.

## 2026-11-23 — One-shot plugin child support for memory-hosted sessions

- Diagnosis: one-shot plugin commands on Go sessions (`__SCREENSHOT__`,
  `__PE_LOAD__`, `__PLUGIN_COMMAND__`) run the PE plugin chain — the parent
  fetches the plugin DLL over the authenticated beacon channel and executes
  the `Run` export in a child process launched from `os.Args[0]`. A
  memory-hosted session failed closed: inside a loader host that path names
  `powershell.exe`.
- Layering correction from review: plugin implementations belong in the
  plugin repository (`Minimal-RMM-plugins/screenshot` — the cgo DLL with
  the shared `int Run(const char*, char*, int)` ABI); the agent must contain
  only generic loading machinery. All screenshot-specific dispatcher files
  added along the way were removed — the `__SCREENSHOT__` dispatch in
  `main.go` is just a command-to-plugin mapping again, and the hosting-mode
  selection lives in the generic `loadPluginPE`.
- Design pivots worth recording: staging the agent binary as a plugin-host
  executable under `%TEMP%` (rejected — writing any agent image to disk
  defeats the loader chain's no-trace goal); mapping the plugin inside the
  agent process (rejected — the sacrificial child process is required so a
  bad plugin implementation can never crash the agent or its host);
  LoadLibrary in the PowerShell child (rejected — LoadLibrary requires a
  file, forcing the plugin DLL onto disk when a zero-disk alternative
  exists).
- Shipped implementation: one-shot plugin invocations always execute in a
  sacrificial child with nothing written to disk. `loadPluginPE` picks the
  child executable by hosting mode: an on-disk session keeps the historical
  copy-of-self child (unchanged `loadPluginPEContext` streaming); a
  memory-hosted session hosts the identical `--plugin-child` contract in a
  bounded **Windows PowerShell child** (System32 `powershell.exe`, the
  binary the PowerShell cleanup worker already uses — shared resolver
  renamed to `windowsPowerShellExecutable`). The DLL bytes travel the
  standard length-prefixed stdin frame (`framePluginForChild`, shared with
  the copy-of-self child), and the child maps them in memory with an
  Add-Type compiled C# mapper mirroring the agent's manual mapper (PE32+
  amd64 validation, sections, DIR64 relocations, imports,
  DLL_PROCESS_ATTACH, export-table walk rejecting forwarders, the shared
  `Run` delegate ABI) — the loading model the loader chain established for
  streaming agent bytes into PowerShell. The child launches through the
  same `runPluginCommand` identity path as every other plugin child, and
  zero server or wire changes exist — every command looks identical from
  the control plane. Because the selection is generic, `__PE_LOAD__` and
  `__PLUGIN_COMMAND__` work from memory-hosted sessions too.
- Scope guard: long-lived channel plugins (socks/tun) keep starting through
  `loadPluginPEContext` (the pluginController path), the copy-of-self
  child, and their `RMM_IN_MEMORY` guard — the PowerShell host serves
  one-shot invocations only. Plugins opting into the Windows loader
  (`RMMRequiresWindowsLoader`) fail with an explicit error from this
  hosting mode (they genuinely require an on-disk library load).
  `__SPAWNAS_STAGED__` remains the documented escape hatch. Add-Type CodeDom
  compiler scratch under `%TEMP%` is the documented loader-chain exception.
- Validation on the host: Go tests pin the generic loader decision (on-disk
  keeps the copy-of-self loader; memory-hosted passes the hosting guard and
  reaches the PowerShell host loader), the host script contract (no
  filesystem touch, no path-based loading, quote doubling for the export
  literal, the mapper and frame markers), and the shared stdin frame
  round-trip. All rejected code paths were fully removed. Go tests, Windows
  amd64 cross-builds, and the full `make check` pass.
- Native Windows validation of the memory-hosted plugin path (the
  PowerShell child mapping `Minimal-RMM-plugins/screenshot` and returning
  the PNG from a loader-hosted session) remains open per the platform
  policy. Docs updated: `go-agent.md` (generic one-shot plugin child
  section + capability lists), `winrm-transfer.md`, `lateral-loader.md` §7,
  `README.md` (wire row), and the `queue_screenshot` tool docstrings.

## 2026-11-23 — Preserve download receipts and correct artifact ages

- Repeated filenames now receive separate stored artifacts and URLs. Workspace
  names derive from source stream identity so interrupted receipt replay remains
  idempotent. Names remain retrievable through the artifact API's length limit.
- Receipt timestamps now carry an explicit UTC offset. Legacy naive workspace
  timestamps fall back to absolute file mtime; inventory sorting uses normalized
  times. `_artifact_received_at` owns this compatibility normalization.
- Added repeated single/chunked receipt, replay, long filename, timestamp, and
  browser time zone regression coverage.
- Validation: all 80 workspace tests, WebUI contracts, and operator parity
  passed; `git diff --check` is clean.
- Activation requires updated central/workspace services and a WebUI reload;
  no additional agent rebuild is needed for these storage/time corrections.

## 2026-11-23 — Live download progress and shell artifact saving

- Added Go download progress results and central-to-workspace forwarding.
  Workspace caches advisory updates separately from transcript events and serves
  them to WebUI polling without advancing transcript IDs. Completed/failed
  transfers clear updates; invalid advisory JSON cannot stall synchronization.
- Fixed immediate browser object URL revocation in the shell artifact save
  helper; added pending feedback and a duplicate-click guard.
- Added Go, workspace broker/API, and JavaScript regression tests. Wired the
  download UI and workspace restart tests into `make check-web-contracts`.
- Validation: 77 workspace tests, the full Go suite, WebUI contracts, and
  operator parity passed. Native Windows/browser download validation remains
  outstanding; JavaScript tests exercise the rendered link's actual handler
  with a simulated browser save API.
- Deployment requires updated central/workspace services, reloaded WebUI assets,
  and a rebuilt/redeployed Go agent for Go progress generation. Existing
  PowerShell progress uses the same workspace forwarding path.

## 2026-11-23 — Staged spawnas for memory-hosted sources

- Compatibility review: the legacy `__SPAWNAS__` command launches
  `os.Executable()` under CreateProcessWithLogonW, so from a memory-hosted
  source it would relaunch `powershell.exe` without any agent capability —
  it failed closed with the `RMM_IN_MEMORY` guard by design.
- Implemented the in-memory-capable variant (`agent-go/spawnas_staged.go`,
  `__SPAWNAS_STAGED__` wire command): the source agent fetches the masked,
  digest-verified, workspace-owned agent build from the listener's
  single-use staging endpoint, writes it to the session-scoped path
  `%TEMP%\minimal-rmm-agent-<session>.exe` with `O_EXCL` (never overwriting
  an existing image), and starts that image under the explicit credentials
  through the unchanged `spawnWithLogonDetached` machinery — no fallback,
  no make_token substitution, the same
  `spawned session=<id> pid=<pid> identity=<label>` reply. The guard now
  follows the dependency, not the hosting mode: the staged command works
  identically from an on-disk agent and from inside a loader host, and the
  spawned child is a full on-disk session with the complete command set
  that outlives its source.
- Wire compatibility follows the loader-chain rule: the new fields travel
  under a new wire name, so older agents reject the request instead of
  ignoring the staging fields and relaunching their own image; the legacy
  `__SPAWNAS__` command remains implemented for old control planes and
  keeps refusing from an in-memory session (fail-closed pairing). Rebuild
  agents when upgrading the control plane.
- Control plane: `spawnas` now stages the workspace-owned build exactly like
  the lateral chain — debug-mode- and workspace-matched artifact selection
  (`agent_payload_unavailable` / `debug_payload_unavailable` without one),
  masked staging with digest, beacon-delivery allowance inside the agent's
  worker budget, `stage_status` in the result, and 503 mapping on the REST
  route. No operator-facing parameter changed (identity via `cred_id` or
  direct credentials on every surface, REST → CLI → MCP unchanged).
- Validation on the host: Go tests pin the staged payload contract (stage
  reference and digest required, debug rejected, identity split, timeout
  clamp), the session-scoped `O_EXCL` image path, and that the command never
  returns the memory-hosted refusal (the hosting-mode guard is gone from the
  staged path; the legacy command keeps it). Python tests pin the staged wire
  command, artifact staging with digest, worker budget, build inheritance,
  payload-unavailable failures, and audit retention of identity/password.
  `make check-agent-deployment check-cli check-parity` pass.
- Native Windows validation (CreateProcessWithLogonW actually launching the
  staged image under a second account, from both hosting modes) remains
  open per the platform policy; no combination may be claimed supported
  until that runs. Docs updated: `go-agent.md` (staged spawnas section and
  in-memory capability list), `winrm-transfer.md`, `lateral-loader.md` §7
  table, `README.md` (wire, REST, CLI rows), `web-shell-completion.md`,
  tool docstrings, and the `lateral-movement` AI skill.

## 2026-11-23 — Restore multi-chunk workspace downloads

- Fixed `WorkspaceStore.apply_stream_event` rejecting the central server's
  zero-ID intermediate `file_upload_chunk` events. Accept only nonfinal upload
  chunks with a nonnegative integer offset; retain positive-ID validation for
  history and final uploads, and cursor/epoch receipts for replay protection.
- Added regression coverage from the real central chunk publisher through the
  broker and workspace synchronization: a file larger than 2 MiB, restart and
  replay, exact assembled bytes, no intermediate transcript rows, and continued
  synchronization after download. Added malformed zero-ID rejection cases.
- Deployment requires updating and restarting the workspace service. Agents and
  the central server need no rebuild for this receiver compatibility fix.
- Validation: all 76 workspace tests and `make check-parity` passed. The new
  transfer test fails against the previous receiver with `Invalid workspace
  event envelope`. Live Windows agent transfer validation remains outstanding.

## 2026-11-23 — ERROR_KEY_DELETED diagnostic report and doc precision

- Corrected the WMI docs' precision flaws: Win32 1018 tombstones persist until
  the last handle to the key closes (`RegDeleteKey`), so a failure outlasting
  the bounded retry schedule proves persistence, never a different cause; the
  HRESULT carries no hive-scope information, so the profile-unload framing in
  `wmi-com-lifecycle.md` is now presented as one hypothesis among several
  (per-user classes hive, machine classes key, stale predefined handle,
  COM-internal pinning). Aligned the `wmi_retry.go`/`wmi_windows.go` comments
  and the probe label with the same wording.

## 2026-11-23 — WMI local activation: bounded retry for transient ERROR_KEY_DELETED

- Field deployments from in-memory agents (WinRM-hosted loader chain) observed
  `CoCreateInstance(CLSID_WbemLocator)` returning `0x800703FA` before any
  connection: `HRESULT_FROM_WIN32(ERROR_KEY_DELETED)`, a delete-pending
  registry key hit during local class resolution. The failure is local and
  transient — not COM initialization, not authentication, and not attributable
  to the destination host.
- Added a bounded, local-only retry: `cocreateRetryDelay`
  (`agent-go/wmi_retry.go`, host-tested retry policy) retries exactly
  `0x800703FA` on a 250 ms / 1 s / 3 s schedule; `cocreateWbemLocator`
  (`agent-go/wmi_windows.go`) applies it around the raw activation used by
  `wmiCreateProcessChain`. Retries happen only before any network traffic;
  exhausted retries keep the raw HRESULT in the error.
- The read-only probe stays raw: catching `0x800703FA` annotates the stage so
  the operator knows the production chain retried it.
- Documented the failure class, the retry design, and the evidence still
  needed to confirm the profile-lifetime mechanism (registry-level traces) in
  `docs/wmi-com-lifecycle.md`. The retry is a mitigation, not a root-cause
  proof.

## 2026-11-23 — TUN scan-load recovery

- Deduplicate retained workspace controls at the central pivot broker.
- Cancel timed-out CONNECTs and close late successes during a bounded delivery window.
- Isolate TCP writes in bounded per-flow FIFOs, drain accepted bytes on close,
  and read TCP sockets concurrently. Stop workers and sockets on shutdown.
- Track live CONNECT ownership without an expiring abandonment cache, process
  acknowledgments before controls, and suppress controls with queued ACKs.
- Split response POSTs, retry only unsent suffixes, and release completed
  helper handshakes from the forwarder limit.
- Added queue, timeout-race, blocked-writer, and concurrent-reader regressions.
- Deployment requires updated central/workspace Python services and a rebuilt,
  installed `tun.dll` and `rmm-tun` helper, then restarting the TUN relay. Native
  Windows/TUN scan validation remains an operator-side check.

## 2026-11-23 — Restore short HTTP connections in the Go agent

- Added Go persistence parity with PowerShell: short connections by default,
  including the client-facing connection to Cloudflare. Persistent connections
  are an explicit opt-in through `RMM_PERSISTENT_HTTP` or build configuration
  `persistent_http`. Existing agents require rebuilding and redeployment.
- The Go generator saves a persistence checkbox. CLI `agent go-build
  --persistent-http` and MCP/AI `build_go_agent` expose the same option.
  Staged and stageless builds embed the choice, launchers override stale
  inherited environment settings, and spawned agents retain the effective mode.
- `enabledHTTPPersistence` parses the same true values as PowerShell. Connection
  regression tests count actual HTTP and HTTPS TCP connections through a
  reverse proxy while the origin closes every response, and verify that a
  spawned agent's effective false overrides an inherited true setting;
  build tests verify linker defaults and launcher environment, and UI tests
  verify preferences and submission. Pivot plugin connection lifetimes remain
  independent of beacon HTTP persistence.

## 2026-11-23 — PsExec cleanup isolation and durable control-plane ownership

- Commit review corrected remote `sc.exe` targets to use the required double
  backslash prefix and made ADMIN$ existence-probe errors fail cleanup instead
  of reporting successful absence. Executable PowerShell regressions cover
  absent/present files, access denial, SMB failure, and remote SCM arguments.

- Lifted the PsExec restriction for memory-hosted sources. The hosting-mode
  guard now models the real dependency: `psexec` stages the embedded
  dedicated lateral service (an in-image constant available in any hosting
  mode), and its cleanup retry no longer re-executes the agent executable —
  so only the legacy `wmiexec`/`winrm` wire methods, which copy or stream the
  source binary, keep refusing from an in-memory session. The guard is a
  capability check, not a hosting-mode check; missing capabilities (embedded
  service bytes, the PowerShell worker) fail with explicit errors.
- Replaced the self-relaunching cleanup child (`--lateral-cleanup-child`) with
  a dedicated cleanup worker (`agent-go/lateral_cleanup.go`): a tightly
  scoped PowerShell script run by System32 `powershell.exe` as a bounded
  child (two-minute kill boundary, make_token identity via
  `applyCommandToken`). A separate process was a deliberate decision: native
  SCM/SMB calls cannot be canceled when a Go context expires, so a goroutine
  would lose the termination boundary while unblocking the executable
  dependency. The worker embeds the record's three names through
  single-quoted literals as a UTF-16LE `-EncodedCommand`, and treats absent
  artifacts as success, so duplicate retries are idempotent. It works
  identically from an on-disk agent and from inside a loader host.
- Separated deployment from cleanup outcomes. A psexec deployment returns
  its ack plus an explicit cleanup line; a deployment whose immediate
  cleanup stays incomplete reports `lateral cleanup pending:` without
  requiring the source to relaunch itself.
- Persisted cleanup ownership in the control plane. The server records every
  psexec deployment durably (`lateral_deployments.json` in the log
  directory): owner workspace, source session, target host, exact
  acknowledged artifact names, deployment status, cleanup state, and attempt
  count; unfinished cleanups are never pruned. The `__LATERAL_CLEANUP__`
  command carries the deployment id and an `ownership_tag` (HMAC-SHA256 keyed
  by the shared beacon secret over the deployment id and exact artifact
  names), so a restarted source agent recovers the operation its process
  memory lost; unowned, unsigned requests fail closed, and no tag can
  authorize another deployment's artifacts. Old servers and old agents stay
  compatible: the new fields are ignored downgrade, and missing tags retain
  today's same-process fail-closed behavior.
- New operator surface for recovery, exposed REST → CLI → MCP
  (`make check-parity` updated): `GET /api/v1/lateral/deployments`
  (CLI `lateral-deployments`, MCP `list_lateral_deployments`) and
  `POST /api/v1/lateral/deployments/{id}/cleanup` (CLI
  `lateral-cleanup <id> [--session <ref>]`, MCP `retry_lateral_cleanup`);
  the retry accepts an alternate executor session of the same workspace when
  the recorded source is gone, and the workspace relay reserves a full
  worker budget for it.
- Store safety for the durable records (review fix): a missing
  `lateral_deployments.json` is a normal first run, but an unreadable,
  undecodable, corrupt, or malformed-nested-records file is never replaced
  by a fresh save — a damaged file rotates to an unused `.corrupt-*`
  sibling for inspection, an unreadable file is left untouched, and each
  case is reported with an operator-visible error (review follow-up on
  invalid UTF-8 and nested schema validated here, closing both tickets).
  Records with malformed nested sections (for example a string where the
  `cleanup` map belongs) are skipped during hydration, so a damaged sibling
  cannot break the valid recoverable cleanups around it; the valid records
  are rewritten to the live store immediately so a restart does not
  re-rotate the same damage. When preservation on disk is impossible,
  persistence is disabled for the server run (records stay in memory only,
  one warning per run) instead of silently discarding stored history.
- Consistent retention (review fix): the finished-record cap now prunes the
  in-memory store as well as the serialized file, so operator listings,
  memory use, and the history a restart loads cannot drift apart.
  Recoverable (pending) records are never pruned.
- Reconciled response and record status (review fix): the lateral cleanup
  response now carries `record_status` alongside its call-attempt `status`
  — the durable record state (`untracked`/`pending`/`ok`/`failed`) that the
  deployments listing also shows. A skipped call with acknowledged artifact
  names persists the record as `pending` (skip reason as detail) so the
  operation stays recoverable; without acknowledged names it stays
  `untracked`. Both review-flagged follow-ups are resolved here, so no
  follow-up ticket remains.
- New validation on the host covers the store-safety and status fixes: Python tests
  for the rotated/preserved corrupt store, the undecodable-bytes store
  (exact bytes preserved in the rotation backup, fresh store continues),
  malformed nested records (string-where-a-map-belongs and wrong field
  types skipped while valid siblings stay retryable and the backup keeps
  the original content), the disabled-persistence mode
  (single warning per run, untouched file), consistent in-memory/disk
  retention (finished records pruned oldest-first while pending records
  survive the cap), skipped-call
  pending records, and response/record agreement across immediate,
  dispatched, transport-failed, and untracked outcomes.
- Validation on the host: Go unit tests cover the tag contract and
  fail-closed authorization (in-process ownership, signed recovery after a
  simulated restart, cross-deployment isolation), worker script escaping and
  encoding, in-memory psexec guard changes, and the removed child dispatch —
  `go test ./...` and the Windows amd64 test cross-compile pass. Python
  tests cover durable records, restart recovery, idempotent duplicate
  retries, blocked-then-recovered cleanups, alternate executors, untracked
  deployments, workspace scoping, the signed wire command, REST routing, and
  CLI/MCP dispatch. `make check-agent-deployment check-cli check-parity`
  pass.
- Native Windows validation of the from-memory psexec combination, the
  PowerShell worker against a live target, agent-restart recovery on real
  beacons, and cleanup-vs-other-deployment isolation on a real SMB target
  remain open; per the repository's platform policy, none may be claimed
  supported until that matrix runs. Docs updated: `go-agent.md`
  (deployment/cleanup separation and worker design), `lateral-loader.md`
  (§4/§7 follow-on marked implemented pending native validation),
  `staged-deployment.md`, `winrm-transfer.md` (in-memory capability list),
  `README.md` (wire command, REST, CLI), `mcp-parity.md`, and the
  `lateral-movement` / `agent-deployment` AI skills.

## 2026-11-23 — Identity report readability

- Split dense `/whoami` process, token statistics, logon, group, privilege,
  and ticket output into labeled lines with visible token section headings.
  Preserve all fields and privilege-state distinctions across operator surfaces.
- Updated Windows report assertions. Portable `TestWhoami` tests, Windows amd64
  test cross-compilation, operator parity, and diff whitespace checks pass.
  Native Windows runtime and visual shell validation remain unverified.
- Rebuild and redeploy Go agents for the new format; stored reports are unchanged.

## 2026-11-23 — Follow-up audit of secret-suppression instructions

- Removed remaining credential-suppression instructions from bundled AI skills,
  the playbook template, and runtime step/checkpoint guidance. This includes
  report redaction and local-search metadata-only instructions. Added explicit
  operator-facing credential visibility guidance in `operator-boundaries`.
- Removed the credential resolver comment forbidding operator disclosure. API
  response schemas and authentication behavior are unchanged.
- Reviewed the prior password-history and TUN recall fixes; added coverage for
  empty passwords, spaces, quotes, backslashes, Unicode, and line breaks.
- Validation: 89 credential-flow tests and 53 completion tests pass, as do
  shell labels, `make check-ai check-parity test`, and diff checks. The AI suite
  passed with localhost binding enabled after the sandbox blocked an HTTP test;
  one existing supervisor integration test was skipped.

## 2026-11-23 — Credential history and pivot command recall

- Retain credential-command passwords in operator events so reopening an agent
  preserves the command details, including workspace-resolved credentials.
  Updated the documentation and regressions that required omission.
- Exclude pivot audit output from shell command recall while preserving audit
  evidence and commands explicitly submitted by operators.
- Existing password-free events cannot be reconstructed retroactively.
- Removed password-suppression instructions from MCP and AI tool descriptions.
- Validation: 88 Python regressions, 53 shell completion tests, shell label
  tests, `make check-parity test`, JavaScript syntax, and diff checks pass.

## 2026-11-23 — MCP command shell guidance

- Aligned `exec_command` shell-prefix guidance in the MCP docstring and web AI
  schema, including CMD defaults and the `pwsh:` fallback. Removed Linux target
  guidance to match the supported Windows-only agent contract.
- Extended operator parity checks to require shell guidance on both surfaces
  and detect description drift without importing or starting the MCP server.
- Validation: `make check-parity test` and `git diff --check` pass. This change
  updates advertised guidance only; Windows command execution was not retested.

## 2026-11-23 — WMI COM architecture documentation audit

- Added [WMI COM lifetime](wmi-com-lifecycle.md): worker ownership, temporary
  impersonation, lazy startup, idle resource/network behavior, global
  serialization, cached startup failure, and process-exit reclamation.
- Recorded the unbounded queue-submission gap, non-canceling reply timeout,
  architectural alternatives, and the limits of probe and target-event
  evidence. Removed unsupported cache-cause and deployment-reliability claims.
- Linked the note from the Go agent guide, README, documentation index,
  and lateral-movement guidance. Runtime code is unchanged by this audit.

## 2026-11-23 — One-click Go agent download

- Renamed the Go generator action to **Download agent**; compilation now leads
  directly to an authenticated ZIP download. Kept the link for retries without
  recompiling and retained connection-change guards.
- Added regression coverage for automatic download, compile/download failures,
  retry, duplicate clicks, and reconnect during download.
- Review fixes: serialize manual retries with builds/downloads, defer blob URL
  cleanup, and preserve launcher guidance after retries. Added network and
  interrupted-response failure coverage.
- Validation: all 21 Go generator tests, WebUI contracts, operator parity,
  JavaScript syntax, and diff whitespace checks pass. Browser save-dialog behavior
  remains a manual check; automated UI tests use a simulated DOM.

## 2026-11-23 — Worker review fixes: cleanup errors, reply timeout, regression coverage

- Review of the backport (cleanup handling and tests updated; queue-wait gap remains):
  1. The chain's deferred cleanup raised the identity-boundary fault but
     discarded its error, so reversion or verification failure could still
     return nil. `wmiCreateProcessChain` now returns a named error and the
     deferred cleanup joins its failure into it — a cleanup failure always
     fails the operation, never reports success.
  2. The adapted CI test only covered loopback process-identity calls. Two
     regressions added: `TestWMICreateProcessWorkerAmbientCycle` cycles two
     distinct network-only logons (loopback connects under fixture
     credentials fail authentication by design, keeping the test
     account-independent) and a final process-identity operation that must
     succeed — proving every earlier operation applied and reverted its
     identity on the held apartment; and
     `TestWMICreateProcessCleanupFailureInvalidatesResult` pins through the
     `wmiCleanupTokenPresent` seam that a failed cleanup verification turns
     the result into an error naming the enforcement failure and raises the
     boundary flag (reset for the rest of the CI run). The remote
     wrong-account end-to-end regression remains the lab acceptance test —
     CI has no domain, second host, or second admin account.
  3. A reply timeout was added using the caller's remaining deployment
     budget, but the unbuffered request-channel send still occurs before
     the timeout select. Queue submission and worker startup remain
     unbounded by that timer; a running Windows call is not canceled.
     The earlier claim that every caller's wait was bounded was incorrect.
- Validations: host suites (default + rmmdebug), all four Windows build
  variants, the probe binary, `gofmt`, and `go vet` (pre-existing family
  only) pass; parity and web contracts unchanged and green. The three new
  tests run under the existing `WMICreateProcess` CI pattern.

## 2026-11-23 — Backport: WMI worker follows the successful probe lifecycle

- Read-only lab probes succeeded with a continuous COM lifetime, including
  cycled impersonation and the A → B → A diagnostic. Target events showed
  both accounts, but did not independently establish A2's remote identity.
  These observations support the lifecycle choice; they do not establish
  the internal Windows mechanism or end-to-end deployment acceptance.
- Design: a dedicated WMI COM worker (`wmiComWorker`,
  `agent-go/wmi_windows.go`) — a process-lived goroutine pinned to one OS
  thread that owns the MTA initialization (single `CoInitializeEx`, never
  balanced by `CoUninitialize`) and the process-wide COM security. Every
  production `Win32_Process.Create` — legacy wmiexec and the chain's
  loader receiver start — funnels through that apartment
  (`wmiCreateProcess` marshals to `wmiCreateProcessChain` on the worker),
  so the per-attempt initialization/teardown cycle associated with the
  observed second-connect failure no longer occurs. The exact mechanism
  inside Windows remains unproven. The lateral worker passes its captured identity handle
  through the payload (`ambientToken`, an unexported, never-serialized
  uintptr field) instead of relying on its own thread for the connect;
  explicit-identity deployments keep their in-band credentials unchanged.
- Enforced ambient discipline on the worker, mirroring the probe contract:
  verified clean entry before every operation, the ambient token applied
  only for the connect when no explicit credentials ride the payload, and
  a verified clean revert after it — failures raise the identity-boundary
  fault rather than continuing; worker startup verifies its thread entry
  too (every identity-holding flow in the agent locks its thread, so a
  foreign token there is a leak by definition). WMI operations serialize
  process-wide, which is broader than the existing per-host claim and
  keeps the same-thread held property across operations.
- Semantics kept: an active make_token stays the ambient (cloaked) WMI
  identity; the forced identity (`-i` / `-u -p`) remains the explicit
  route and takes precedence. The former one-shot limitation statements
  were updated everywhere (`docs/go-agent.md` bullet + worker bullet,
  README lateral row, `ai-skills/lateral-movement.md`) from "only the
  first same-process connection is reliable" to the hard worker contract.
- Tests and checks: Windows CI `TestWMICreateProcess` now funnels two
  consecutive local operations through the worker (the loopback ambient
  path), pinning the funnelling; host suites (default + rmmdebug), all
  four Windows build variants, the probe binary, `gofmt`, and `go vet`
  (pre-existing family findings only) pass; operator parity unchanged and
  green. Outstanding acceptance: replay the original failing sequence in
  the lab — two back-to-back `wmiexec` deployments under one make_token —
  and confirm the second deploys without `0x80070005`.

## 2026-11-22 — Probe caller-identity verification and regressions

- Reviewed the pending preserve/restore fix for the incoming make_token
  thread token. `wmiProbeWithCallerIdentity` now owns a pinned entry/exit
  scope, verifies the clean entry, and compares the restored caller's logon
  ID, SID, and impersonation level with the entry snapshot.
  `wmiProbeExecuteBody` handles diagnostic dispatch inside that scope.
- Token inspection errors are explicit errors, not an absent thread token.
  Lifecycle entry and cleanup checks reject failed token observations.
- Added Windows-only regressions for callers with and without impersonation,
  successful and early-error diagnostic exits, preservation of recorded
  evidence, and failed token inspection. The tests use local network-only
  fixture logons without contacting a target or domain controller.
- Native Windows execution of these regressions and a rebuilt-agent switch
  probe remain required; cross-compilation alone does not validate runtime
  token restoration.

## 2026-11-23 — Probe entry/exit ownership contract; review clarifications

- Review finding: the probe's RevertToSelf removes the caller's incoming
  thread impersonation. Since the diagnostic can run on the command
  goroutine's OS thread — the thread the active make_token impersonates —
  the probe would leave the stored make_token state (activeToken,
  tokenActive) disagreeing with the effective thread identity, and the
  per-step entry check correctly refused un-owned state (the field A → B
  → A attempt aborted before any connect with all three connect stages
  not_run, exactly because the incoming make_token impersonation was
  present at entry).
- Fix: `wmiProbeExecute` now follows the repo's established preserve/
  restore contract — `suspendServerIdentity` captures the caller's
  incoming thread token, reverts it for the run, and the deferred restore
  re-applies it on every exit path — so the probe owns its thread state:
  verified clean entry (the abort-on-leftover-token check stays, now
  deterministic instead of tripping on the caller's state), enforced
  cleanup inside, and the caller's make_token identity returned at exit.
  A suspend or restore failure raises the identity-boundary fault like
  the server-request path, and a restore failure keeps the report next to
  the exit-contract notice (`main.go` appends the recorded evidence
  above the failure text instead of discarding it).
- Review clarifications recorded with the fix: identical SIDs between
  accounts A and B are normal for network-only logons of the same
  account — the AuthenticationId (logon session) distinguishes the steps,
  and target events establish the actual outbound accounts (noted in the
  dual verdict text); and a report rendered twice by a client surface —
  identical PID, OS thread, timestamps, and token identifiers — is the
  same execution displayed twice, not two runs. The A → B → A experiment
  remains untested until the entry/exit contract lands in a rebuilt agent
  and the run reaches its connect stages.
- Validations: host suites (default and rmmdebug), all four Windows build
  variants, the probe test binary, and `go vet` on the probe files pass;
  `docs/go-agent.md` states the entry/exit contract, the same-SID note,
  and the duplicated-render note.

## 2026-11-23 — Review fixes before Windows validation: balanced COM teardown and enforced identity cleanup

- Review finding (diff inspection, state unchanged): the lifecycle runner
  called `CoUninitialize` twice on success — once explicitly on the
  success path and once through a blanket defer — leaving the pooled OS
  thread's apartment refcount unbalanced; and identity cleanup was
  observed rather than enforced — a failed `RevertToSelf` or a residual
  thread token was only logged, execution continued, and a final cleanup
  failure did not invalidate the verdict. Both defects would have made
  the Windows validation runs untrustworthy.
- Balanced teardown: the deferred `CoUninitialize` now fires only when
  the explicit success teardown did not (`comClosed` guard), so every
  exit path tears the apartment down exactly once. The held/cycled
  runners already used a single deferred closure teardown and were
  untouched by this class.
- Enforced identity cleanup: a failed revert between steps, a thread
  token surviving a revert, or a leftover token seen before a step
  aborts the run with the remaining steps marked not_run; a final
  cleanup failure (revert failure or a residual thread token) sets the
  new `CleanupFailed` result flag, and every verdict — default, held,
  cycled, switch, dual — returns "verdict invalid: the run failed its
  identity-cleanup enforcement" before reading any HRESULT. The same
  failure raises the agent's identity-boundary fault through the
  established `identityBoundaryFailure` path, mirroring the lateral
  worker, because a pooled OS thread must never return to the Go
  scheduler still carrying the probe's impersonation. Enforcement
  applied to all runners: the lifecycle runner's per-step checks and
  final cleanup, the cycled runner's mid-run revert verification, and
  the held and isolated runners' final cleanup.
- Regression: `TestWmiProbeVerdictsInvalidatedByCleanupFailure` pins
  that every verdict leads with the invalid text when `CleanupFailed`
  is set and keeps its normal reading otherwise. Host suites,
  rmmdebug, all Windows build variants, and the probe binary pass;
  `docs/go-agent.md` cleanup wording now states enforcement instead of
  the previous stronger-than-code guarantee.

## 2026-11-23 — Two-account switch validation on every operator surface (`/wmi-probe`)

- Operator request: run the A → B → A two-account validation through
  `__WMI_PROBE__` itself, not only the standalone binary. The blocker was
  credential transport: a typed password in a raw `exec` command lands
  verbatim in the exec audit, which the logging boundary forbids. The
  solution follows the forced-identity template end to end.
- Agent: `__WMI_PROBE__ <host> [held|cycled|switch]` accepts an optional
  JSON body (`{"domain","user","password"}` — account B, switch mode
  only) below the command line, transported like `__MAKE_TOKEN__`'s body:
  beacon command only, never logs, errors, or report text
  (`parseWmiProbeCommand` splits combined `DOMAIN\user` values and
  rejects misplaced or userless bodies without echoing the password).
  `wmiProbeExecute` materializes account B as a fresh network-only logon
  (`captureLateralExplicitIdentity`), wipes it after the run, and runs
  the dual through the existing lifecycle runner (`wmiProbeDual`); the
  source-B token summary prints alongside account A's.
- Server: `wmi_probe` method and `POST /api/v1/sessions/{id}/wmi-probe`
  route. The route resolves `b_cred_id` from the workspace credential
  store (or takes the direct `b_*` fields; mutually exclusive, switch
  mode only) exactly like the lateral forced identity —
  `session.workspace_id` scoping, `cred_not_found` and
  `credential_store_unavailable` mappings — and audits
  `__WMI_PROBE__ <host> <mode> b_identity=DOMAIN\user` only. The
  workspace service proxies the route automatically; its timeout table
  gained the `wmi-probe` path.
- Surfaces: CLI `wmi-probe` subcommand (`--mode`, `-i`/`--b-user`/
  `--b-password`), interactive `/wmi_probe` with the same flags, MCP
  `wmi_probe` tool (`tool_wmi_probe` + catalog entry), WebUI
  `/wmi_probe` dispatch with credential-ID completion after `-i`
  (switch-mode gated), parity registration
  (`scripts/check_operator_parity.py`: tool, client method, shell meta),
  and docs: README REST + protocol rows, `docs/go-agent.md`,
  `docs/mcp-parity.md`, `docs/web-shell-completion.md`.
- Tests: `tests/test_wmi_probe.py` (wire command and audit redaction —
  the password is in the command body and absent from the recorded
  label; DOMAIN\user split; rejection matrix including
  `invalid_identity_method` for non-switch modes; credential-store
  resolution, `cred_not_found`, status-code table, invalid options)
  registered in `make check-agent-deployment`;
  `test_cli_slash_commands.py` gains the `/wmi_probe` dispatch matrix
  (valid flag combinations and the full rejection set);
  `TestParseWmiProbeCommand` and `TestParseWmiProbeCommandSwitchBody`
  pin the agent parser; the WebUI completion test count updates for the
  new command. Parity, CLI, web-contract, host Go suites, and all
  Windows build variants pass.

## 2026-11-22 — Controlled implementation phase: lifecycle runner, two-account validation, cleanup verification

- Operator direction: move from diagnosis to a controlled implementation —
  keep a continuous COM lifetime for ambient WMI operations with explicit
  impersonation and reversion per operation; validate two distinct
  make_token accounts under that lifetime; exercise failure cleanup; only
  then apply the lifecycle change to the production WMI path and replay
  the original failing deployment sequence. The tests support the
  direction without establishing the internal cause, the
  explicit-credential path stays available while validating, and another
  repetition of the single-identity probe adds little.
- Foundation: the switch, held, and cycled diagnostics now run through a
  generic lifecycle runner (`wmiProbeLifecycleRun`,
  `agent-go/wmi_probe_windows.go`): one locked OS thread and one
  `CoInitializeEx`/`CoInitializeSecurity` held across every step, explicit
  impersonation and reversion scoped to each operation, a token snapshot
  after every revert that must show no thread token, a final
  `token-after-cleanup` verification recorded on every exit path — failure
  paths included — and `not_run` markers for any step whose identity
  handling failed. This runner is the pattern the production change will
  follow once the validations below pass; the production path (wmiCreateProcess
  lifecycle) is deliberately untouched and stays per-operation until then.
- Two-account validation: `wmiProbeDual` runs A → B → A over two distinct
  network-only identities through the same runner. It is exposed by the
  standalone probe binary only (`RMM_WMI_PROBE_MODE=switch` plus
  `RMM_WMI_PROBE_B_DOMAIN`/`_B_USER`/`_B_PASSWORD`): carrying
  second-account credentials through the generic exec route would place
  them in the exec audit text, which the logging boundary forbids. The
  pre-registered reading: either B HRESULT is expected on its own (the
  accounts carry different target permissions); the validation is the
  per-step account presentation, settled only by the target's
  authentication events; the critical failure is a step presenting the
  other account's name. Without the `_B_*` variables the B step uses the
  process identity, matching the agent mode.
- Failure-cleanup protocol folded into the stages: each revert is
  verified by a snapshot, the final cleanup records `RevertToSelf` plus a
  token snapshot that must show no thread token, proxies release per
  connect sequence by construction, and the unreachable-host /
  denied-connection / failed-query / account-change-after-failure cases
  all surface through the same `not_run` and verification stages.
- Docs and regressions: `docs/go-agent.md` lifecycle bullet extended with
  the runner contract, the dual variant, and the explicit statement that
  the production lifecycle stays per-operation until the validations pass;
  the README row notes the standalone dual variables. Host suites,
  rmmdebug, all Windows build variants, and the probe binary pass; parser
  regressions unchanged (`held`, `cycled`, `switch`; unknown modes
  rejected).

## 2026-11-22 — Switch mode: the A → B → A account-switch diagnostic under one COM lifetime

- Operator analysis: the held and cycled modes cannot establish correct
  account switching — they reuse one identity — and chaining separate
  probe commands does not work either, because each run ends its own COM
  lifetime. The missing experiment is a read-only A → B → A sequence
  inside one continuous COM initialization, with the readings bound before
  the run: A1 (the make_token identity, ARCHER\Administrator in the lab)
  must connect and query; B (the process identity, ARCHER\cfranchet142 —
  no thread token, verified) is expected to be denied, matching the
  baseline; A2 must reconnect as Administrator. The critical failure is B
  succeeding while the target still sees the Administrator identity —
  unintended identity reuse. Conversely, B authenticating as the process
  account and being denied, followed by A2 succeeding, supports correct
  identity switching for that sequence.
- New `switch` mode (`__WMI_PROBE__ <host> switch`; `wmiProbeSwitch`,
  `wmiProbeSwitchVerdict`): one locked OS thread and one
  `CoInitializeEx`/`CoInitializeSecurity` held across three fully
  instrumented read-only connect sequences (`@1`/`@2`/`@3`, with the same
  token-snapshot/blanket/HRESULT evidence); the B step reverts and records
  a token snapshot that must show no thread token (a present token during
  B makes the verdict declare the run unreliable instead of reading the
  comparison), each step's WMI proxies are released before the identity
  changes, and A2 reimpersonates from a fresh duplicate. The verdict
  keeps the discipline: B-succeeding names both readings (unintended
  reuse versus under-assumed process rights) with the target events as
  arbiter; the B-denied-then-A2-success path is phrased as support for
  this sequence, never a general claim; an A2 denial names the
  identity-return step as implicated. Switch requires an active make_token;
  the standalone binary exposes it through `RMM_WMI_PROBE_MODE=switch`.
- Docs: `docs/go-agent.md` lifecycle-mode bullet extended with the
  three-step contract; the README lateral-mode row lists `switch`. Parser
  and regressions: `TestParseWmiProbeCommand` accepts `switch` and still
  rejects unknown modes; host suites, rmmdebug, all Windows build variants,
  and the probe binary pass.

## 2026-11-22 — Display stored passwords when editing credentials

- Edit explicitly fetches stored passwords and displays the selected credential's
  password as visible text. The ordinary list stays redacted; Add remains masked.
- Unchanged and blank edit passwords preserve the stored value, while changed
  passwords replace it and Set empty password clears it. Identity-only edits
  omit the password field from PATCH.
- Closing/resetting clears displayed and original-password values. Late password
  lookups cannot populate a closed, reopened, or reconnected dialog.
- Eleven credential UI tests cover CRUD, recovery, password display/preservation,
  failed lookups, and stale responses. See [credential display](credential-display.md).

## 2026-11-21 — Consistent session kill state

- Successful workspace kills immediately archive local session state and retain
  durable killed-ID records so stale synchronization cannot restore live rows.
- The WebUI disables repeated Kill requests, removes accepted kills immediately,
  rejects stale reads, and keeps live and archived session lists disjoint.
- Central session broadcasts preserve publication order across kills. Added
  workspace, browser-state, and broadcast race regressions. See
  [Session kill lifecycle](session-kill.md) for behavior and limitations.
- Follow-up verification closed stale pivot listener restoration races, made
  kill broadcasts asynchronous, and preserved accepted-kill feedback when list
  refreshes fail. Added cleanup-failure and delayed-listener-start coverage.

## 2026-11-21 — WebUI command history navigation

- Recalled slash commands no longer open the completion menu and capture the
  next history arrow. Editing the input enables suggestions again.
- Added regression coverage for consecutive slash entries, history boundaries,
  draft restoration, hint refreshes, and suggestion navigation after editing.

## 2026-11-21 — Credential dialog refresh failure recovery

- Confirmed adds, edits, and deletions retain their success message when the
  following list refresh fails, preventing a completed add from appearing to
  need a retry.
- A refresh clears old rows and disables mutations until a fresh list loads;
  callbacks from earlier list versions remain inactive after recovery.
- Failed and uncertain mutation requests also disable further writes until a
  successful refresh while preserving the form. Eight credential dialog tests
  cover recovery, rejected requests, existing CRUD behavior, connection changes,
  and duplicate-request prevention.

## 2026-11-21 — Cycled field confirmation; account-switch observation; checklist precision fixed

- Cycled-mode field results: the stage trace verified the thread token was
  actually removed between the connects (no thread token at the
  `token-reverted` stage) and reapplied from a fresh token object, and
  both read-only WMI queries succeeded without explicit credentials.
  The mode matrix now reads: default lifecycle — first connect succeeds,
  second is denied and presents an account other than the make_token
  identity; held lifecycle — both succeed; cycled lifecycle — both
  succeed. Working diagnosis recorded as such: a COM/RPC lifetime
  problem across independently initialized attempts, rather than an
  inherent inability to reuse make_token through cloaking. The exact
  internal mechanism remains unproven.
- Consequence for guidance: a COM lifetime spanning multiple read-only
  operations with per-operation impersonation is the supported working
  hypothesis — but before treating it as generally correct, account
  switching must be validated, not just reuse under one logon session.
  The default probe mode therefore now remembers the previous run's
  ambient identity summary in process memory (identifier fields and
  HRESULTs only, never credentials, `wmiProbeSeen`) and, when two
  consecutive runs carry different identities, prints an identity-switch
  observation naming both identities and their first-connect results:
  successful reuse of an authenticated connection never establishes that
  switching between accounts behaves correctly, so the target events
  arbitrate which account the second run actually presented. This is the
  read-only validator for the deployment-relevant flow — make_token A →
  probe → rev2self / make_token B → probe — in the same poisoned process.
  Pinned by `TestWMIProbeIdentitySwitchObservationStoresAndCompares`.
- Checklist precision fixed after evidence review: Security events can
  carry subsecond timestamps (the earlier XML exports showed them; the
  CSV formatting discarded that precision), so the collection command now
  selects the round-trip timestamp form, and `RecordId` is described
  accurately: it establishes event order within the log, it does not
  directly identify which probe call generated an event — call-to-event
  assignment stays inferred from timestamps and source addresses.

## 2026-11-21 — WebUI credential store manager

- Added a top-right Credentials dialog for adding, editing, deleting one, and
  deleting all credentials in the authenticated workspace. Delete actions require
  confirmation; the list never fetches passwords.
- Identity updates preserve credential IDs; omitted passwords remain unchanged
  and an explicit empty password clears the secret.
- Added authenticated PATCH routing, CLI client/command and MCP/AI parity,
  documentation, and credential route/UI regression coverage. See
  [credential display](credential-display.md#credential-store-dialog).

## 2026-11-21 — Detailed read-only identity report

- Added `/whoami [--tickets]` for Go Windows agents alongside the existing
  compact `/uid`. The report distinguishes process and actual thread tokens,
  privilege presence and activation, and associated logon-session metadata.
- REST, CLI, WebUI, and MCP expose the same optional ticket-metadata query.
  Ticket bytes and credential extraction are outside this command.
- See [collector details](whoami.md) and [operator surfaces](whoami-surfaces.md).
- Host regression checks and Windows cross-compilation are local validation;
  native Windows execution is covered by the Windows identity CI workflow and
  still requires a Windows run to verify runtime API behavior.
- Validation: identity Python/API tests, executable WebUI whoami tests, operator
  parity, host Go suites, and Windows test cross-compilation pass. The complete
  `make check` passed on the review rerun; subsequent CLI/API fixes also passed
  targeted regression suites.
- Review fixed a potential Windows panic from one-byte `TokenHasRestrictions`
  results, added bounded token-buffer retries and native buffer validation, and
  retained native query errors. CLI report failures now exit nonzero in text and
  JSON modes. API validation rejects non-object bodies and boolean timeouts.

## 2026-11-21 — Lifecycle field results; cycled mode separates COM lifetime from impersonation cycling

- Field results for the lifecycle comparison (`__WMI_PROBE__`): the held
  lifecycle — one continuous COM initialization with the impersonation
  held — carried both read-only connects successfully, while the default
  lifecycle still reproduced the denial, and the correlated target
  Security events show the default lifecycle's second attempt presenting
  an account other than the make_token identity (wrong-account
  authentication followed by the denial). Combined, the evidence is now
  substantially stronger: the held lifecycle works while the default
  lifecycle both presents the wrong account and is denied.
- Evidence caveats recorded with the results: the exported Security CSV has
  second-resolution timestamps and initially no event record IDs, so exact
  event-to-call assignment remains inferred (the probe checklist now
  includes `RecordId` for unambiguous pinning). And the earlier wording
  that held mode "isolates COM teardown" was too strong: held changes two
  variables at once versus the default mode — the COM lifecycle and the
  impersonation continuity — so the failure cannot yet be attributed
  specifically to `CoUninitialize`.
- New `cycled` mode (`__WMI_PROBE__ <host> cycled`; `wmiProbeCycled`,
  `wmiProbeCycledVerdict`): both connections inside one continuous COM
  initialization, with the impersonation reverted and reapplied from a
  fresh duplicate between the connects — the default mode's identity
  handling with the held mode's COM lifetime. Decision rules in the
  verdict: both connects succeeding makes the per-attempt COM
  initialization/teardown lifecycle the stronger suspect (impersonation
  cycling alone does not reproduce the denial); a denied second connect
  makes the impersonation cycling — or its interaction with COM/RPC
  state — the stronger suspect. Suspects, never proven causes: each
  verdict names fresh-process reruns and the target-event checklist for
  corroboration. Cycled requires an active make_token and refuses without
  one. Held-mode wording in docs and verdicts was corrected to the
  two-variables framing, and the held success verdict now points to
  `cycled` as the separating experiment. The standalone binary exposes
  both modes through `RMM_WMI_PROBE_MODE`.
- Regressions: `TestParseWmiProbeCommand` covers both mode words and
  rejects unknown ones; host suites, rmmdebug, and all Windows build
  variants pass.

## 2026-11-20 — Credential ID completion

- CLI and WebUI complete workspace credential IDs after `-i` for identity
  commands, lateral deployment, and credential deletion.
- Command registries attach a shared redacted provider; suggestions display
  identity labels and insert only IDs. Lists are cached in memory for five seconds.
- WebUI cache entries and pending responses are scoped to the authentication
  and connection generations so a previous workspace cannot supply suggestions.
- See [completion](web-shell-completion.md#credential-id-completion) and
  [CLI extension points](credential-completion-cli.md).

## 2026-11-20 — Credential display and ID copying

- CLI `creds list`, interactive `/creds`, and WebUI `/creds` now display passwords.
- WebUI credential rows provide a Copy ID button with success/failure feedback.
- API password inclusion is explicit (`include_passwords=1`); default API and
  MCP listings remain redacted. See [credential display](credential-display.md).
- Validation: credential route tests, CLI tests, operator parity, WebUI contracts,
  syntax checks, and lint pass. The redirect test passes with localhost binding
  enabled; sandboxed execution rejects its temporary listener.

## 2026-11-20 — One-shot WMI connect under ambient make_token: analyzed, ambient semantics kept

- Diagnostic validation: COM initialization counters use atomic access;
  proxy impersonation labels distinguish RPC levels from token levels;
  a failed apartment initialization never calls `CoUninitialize`.
  Windows-only report regressions cover level labels, unexecuted queries,
  and verdicts that must not assume both token snapshots stayed unchanged.
  Host checks and Windows cross-builds validate compilation, not live COM
  behavior; the richer probe still needs a new Windows lab run.
- Live deployment failure: after `make_token` (ARCHER\Administrator), the
  first agent-side `wmiexec` of a process succeeds and every later one fails
  at `ConnectServer` with `0x80070005` — two back-to-back moves reproduce it,
  so elapsed time is not the trigger. PsExec from the same worker and the
  same duplicated token keeps working indefinitely, and the CI loopback test
  creates two WMI processes in one run without a token, isolating the
  failure to an active make_token plus DCOM plus a second remote WMI
  connection in the same process.
- Root cause: `wbemlocator` is an in-proc COM server, so the first
  `ConnectServer` loads the WMI client into the agent process and leaves
  per-process authentication state behind; a cloaked
  `LOGON_NEW_CREDENTIALS` (netonly) thread identity cannot re-establish
  that authentication for the second connection, and the connect falls back
  to the process identity, which the target denies with access denied.
  Dynamic cloaking (process `CoInitializeSecurity` plus per-proxy blankets)
  is already fully applied and exposes no API to reset that state; a child
  process per move is excluded by the missing
  `SeAssignPrimaryTokenPrivilege` (see the 2026-11-20 privilege entry).
  The documented WMI pattern for repeated connections under alternate
  credentials is to pass them explicitly — the mechanism the forced-identity
  entry below added for operator-supplied identities.
- Design decision (operator): keep the recorded conclusion — a make_token
  stays the ambient (cloaked) WMI identity, and only a forced identity
  (`-i` / `-u -p`, the `identity` payload field of the entry below) hands
  the WMI chain explicit credentials. An implicit routing of the stored
  make_token credentials into wmiexec was implemented during the
  investigation and reverted for changing the deployment's network
  semantics (explicit credentials force NTLM for every host form).
  Known consequence, documented (`docs/go-agent.md`, `README.md` lateral
  row, `ai-skills/lateral-movement.md`): repeated `wmiexec` under one
  make_token hits the one-shot failure; operators pass the forced identity
  for repeated WMI deployments, which creates a fresh netonly logon per
  move and authenticates explicitly at `ConnectServer`.
- Tests: `TestLateralThreadMakeTokenStaysAmbientForWmiexec` (Windows
  identity CI) pins the decision from both sides — wmiexec receives no
  credential snapshot under make_token and stays ambient without one,
  winrm keeps its make_token snapshot, psexec stays ambient.
- Field confirmation (2026-11-20): `__WMI_PROBE__ 10.254.100.32` run live
  on the deployed agent under the operator's make_token recorded the
  evidence repro: probe 1 (ambient) connected with `0x00000000`; probe 2
  (ambient, same duplicated netonly token) carried the identical
  authentication LUID and impersonation level and was still denied at
  `ConnectServer` with `0x80070005`; probe 3 through the explicit
  credentials connected in the same already-poisoned process
  (`0x00000000`). Under the evidence discipline these observations
  exclude a changed identity between attempts and show the
  explicit-credential path works in that process; they do not by
  themselves establish which side rejected the second connect. The
  attribution (client state vs target authorization) remains open until
  the target-side Security events around the probe timestamps are
  correlated: 4624/4625 account and authentication package per attempt —
  a different account on attempt two would show the client presented
  another identity, the same account with 4625 a server-side rejection,
  and a missing event does not prove the attempt never left the client.
- Lab reproducer, now built into the normal agent: `__WMI_PROBE__ <host>`
  (`agent-go/wmi_probe.go`, `wmi_probe_windows.go`, dispatched like the other
  `__` commands, sent through the generic exec route — no new
  REST/CLI/MCP surface). It performs the safe reproducer: two read-only WMI
  probes (ConnectServer plus a `Win32_ComputerSystem` class fetch — no
  ExecMethod, nothing written on the target) under the active make_token
  identity on the ambient cloaked path, then a third through the explicit
  credentials. Hardened after evidence review: every stage (impersonation,
  token capture, `CoInitializeEx`, `CoInitializeSecurity`, locator,
  `ConnectServer`, blanket before/after, query, cleanup) records UTC
  timestamp, PID, OS thread ID, raw HRESULT, and duration, and stages that
  never executed report `not_run` — the earlier report printed the failed
  probe's unexecuted query as a misleading `GetObject=0x00000000`. The
  thread token is snapshotted immediately before and after each
  `ConnectServer` with `TokenId`, AuthenticationId, `ModifiedId` (the
  change detector), type, impersonation level, and user SID
  (TOKEN_STATISTICS plus ConvertSidToStringSidW), compared against the
  captured source token and across attempts; the original
  `CoInitializeSecurity` HRESULT and requested flags are preserved
  separately from the classification (`wmiSecurityInitReport`), so an
  accepted `RPC_E_TOO_LATE` is never reported as applied; successful
  proxies are observed through `CoQueryProxyBlanket` before and after the
  blanket (never reading credential material back). The verdict no longer
  attributes the denial to WMI client state: a reproduced denial reads
  "second ambient connection denied; cause undetermined", the unchanged
  identity is listed as evidence with its limits, and the report ends with
  the target-side correlation checklist (Security 4624/4625: account,
  authentication package, logon type, source address, Status and SubStatus,
  with the probes' UTC timestamps as window anchors — missing events prove
  neither). The standalone
  `TestWMISecondConnectProbe`
  (`agent-go/wmi_second_connect_windows_test.go`, env-gated, never in CI)
  reuses the same machinery for hosts where running the live agent is not
  practical: build with
  `GOOS=windows GOARCH=amd64 CGO_ENABLED=0 go test -c -o wmi-second-connect-probe.exe .`
  and run with `RMM_WMI_PROBE_TARGET`, `RMM_WMI_PROBE_DOMAIN`,
  `RMM_WMI_PROBE_USER`, `RMM_WMI_PROBE_PASSWORD` plus
  `-test.v -test.run TestWMISecondConnectProbe`; clear the password
  variable afterwards. Neither surface ever logs credentials. Host parser
  regression: `TestParseWmiProbeCommand`. Docs: README protocol row,
  `docs/go-agent.md` bullet.
- COM-lifetime comparison added as the probe's optional held mode:
  `__WMI_PROBE__ <host> held` (`parseWmiProbeCommand`, `wmiProbeHeld`,
  `wmiProbeHeldVerdict`) runs both read-only connections inside one
  continuous COM initialization — one locked OS thread with the
  impersonation held, one `CoInitializeEx` and `CoInitializeSecurity`,
  two fully instrumented connect sequences (stages suffixed `@1`/`@2`,
  same token/blanket/HRESULT evidence), and a single teardown at the end —
  versus the default mode's initialization/teardown around each
  connection. This isolates the per-attempt teardown as the variable: a
  succeeded held second connect is reported as "consistent with the
  teardown being involved" with a fresh-process isolated run and target
  events named for corroboration; a denied one shows the trigger is not
  the teardown alone. Held mode is ambient-only — no explicit credentials
  anywhere, matching the deployment combination under review. The
  standalone binary exposes it via `RMM_WMI_PROBE_MODE=held`. Regressed
  by `TestParseWmiProbeCommand` mode cases; verdict and checklist wording
  kept under the same evidence discipline.
  Held cleanup balances initialization exactly once and reverts impersonation
  on early initialization failures as well as completed runs.

## 2026-11-20 — Forced lateral identities: explicit credentials at ConnectServer

- Operator request: let the operator force a lateral deployment's network
  identity (`-i <cred_id>` or `-u/-p`) instead of relying only on an active
  make_token, after the live troubleshooting showed a memory-hosted hop
  cannot use the make_token thread token for WMI: the PowerShell host owns
  the once-per-process `CoInitializeSecurity`, so `ConnectServer`
  authenticates with the host process security and fails in a
  WMI-spawned network logon session (double-hop).
- Agent: `__LATERAL__` accepts an optional `identity` JSON object
  (`{"domain","user","password"}`) for wmiexec and winrm; psexec keeps
  ambient SCM/SMB staging and rejects it. `captureLateralWorkerIdentity`
  gives the payload identity precedence over make_token: the worker logs it
  on as `LOGON_NEW_CREDENTIALS` (no privilege required) and impersonates it
  for SMB staging and loader pipe writes, `wmiCreateProcess` passes
  `strUser`/`strPassword` BSTRs to `ConnectServer` with an `ntlmdomain:`
  authority and a `SEC_WINNT_AUTH_IDENTITY_W` structure to
  `CoSetProxyBlanket` (explicit credentials force NTLM, so the DCOM
  handshake no longer depends on thread cloaking — WMI loader deployments
  now work from in-memory sources), and the winrm chain hands the
  credentials to `WSManCreateSession` like the make_token snapshot it
  replaces. Precedent: PowerSploit/Empire's `Invoke-WMIExec` and impacket's
  `wmiexec.py` authenticate remote WMI exactly this way.
- Surfaces: REST `identity_cred_id` (workspace credential store, resolved
  like make_token) or `identity_domain`/`identity_user`/`identity_password`,
  CLI `-i` or `--user`/`--password` plus the interactive
  `/lateral <method> <host> [-i | -u [-p]]`, WebUI parse with the same
  flags, MCP `lateral_move` `identity_*` parameters. `DOMAIN\user` splits
  like make_token; audit records keep the `DOMAIN\user` label only, never
  the password.
- Tests: agent payload parsing (combined identity split, psexec rejection,
  no password in validation errors, loader wire compatibility), Windows
  worker identity seams (explicit identity applied, later ambient
  deployment stays clean, explicit overrides make_token), server flow
  (payload wire JSON, audit label and redaction, `invalid_identity`,
  `invalid_identity_method`), REST routing (fields passthrough and
  credential-store resolution), CLI dispatch and interactive flags (valid
  forwarding, all invalid combinations rejected), WebUI parse suite, MCP
  parity check. Full host suites (default and rmmdebug tags), 895-test
  Python run (only the pre-existing pydantic import error reproducing on
  HEAD), stage1, cross-vet, Windows builds in both architectures and build
  modes pass. Live Windows validation of a forced WMI identity from a
  memory-hosted hop remains the deployment gate.

## 2026-11-20 — Operator commands degrade instead of failing on a missing creation privilege

- Operator request: never lose command execution when a `make_token` identity
  is active but the agent account cannot assign that token to a child. Go's
  `SysProcAttr.Token` launch path uses `CreateProcessAsUser`, which fails with
  a privilege error when the caller lacks the required privilege and blocks
  the command outright.
- Live evidence from the deployed agent (ARCHER\Administrator): an elevated
  administrator holds `SeImpersonatePrivilege` but never
  `SeAssignPrimaryTokenPrivilege`, and `whoami /priv` right after
  `make_token` answered with error 1314 (ERROR_PRIVILEGE_NOT_HELD) — Go's
  path is `CreateProcessAsUser`, not `CreateProcessWithTokenW`, so the
  SeImpersonate alternative from the operator's original tree was dropped
  from the gate after this test.
- New launch decision in `runCommand`, with no command classification: no
  active `make_token` → plain `CreateProcess` (process identity). Active
  token plus an enabled `SeAssignPrimaryTokenPrivilege` on the process token
  (`processCommandTokenPrivilegeHeld`, a variable seam for tests, reusing
  the read-only `spawnTokenPrivileges` snapshot) → `SysProcAttr.Token =
  activeToken`, keeping the local identity by construction while children
  inherit the network identity. Active token without the privilege → plain
  `CreateProcess` plus a degraded-identity notice in the command output
  telling the operator to use `runas` with explicit credentials for network
  commands. Note the interactive-administrator profile (SeImpersonate only)
  always lands in the degraded branch; service accounts (LocalSystem) hold
  `SeAssignPrimaryToken` and keep identity inheritance.
- `applyCommandToken` now reports whether it applied the identity; the
  lateral-cleanup child caller treats a missing application as a remote
  access failure instead of a blocked launch. The notice only appears while
  a token is active; plain commands without `make_token` are unchanged.
- Tests: `TestRunCommandIdentityDegradesWithoutCreationPrivilege`
  (Windows-only, added to the Windows agent identity CI job) pins the
  privilege seam, verifies the command still runs with the notice under a
  missing privilege, the token assignment follows the held/missing decision,
  and `rev2self` removes the notice. Full host suites (default and rmmdebug
  tags), stage1, cross-vet (pre-existing `unsafe.Pointer` findings only), and
  Windows builds/tests compile pass. Docs updated: `docs/go-agent.md`
  (applyCommandToken behavior and privilege paragraph).

## 2026-11-19 — WinRM loader deployments are independent by default

- Operator request: make the independent lifetime the default for WinRM
  loader deployments. The tethered held-shell behavior becomes the
  opt-in (`--tethered` on the CLI subcommand and both shell commands,
  `independent: false` on REST/MCP/AI), and the option is now winrm-scoped:
  psexec and wmiexec silently ignore it server-side and clients omit it,
  so generic callers keep working without passing `independent: false`.
- No agent-side change: the server still dispatches the existing
  `winrm_loader` / `winrm_loader_independent` wire names, so both lifetimes
  remain explicit on the wire and older loader-aware agents reject nothing
  new. The default flip is purely server, client, CLI, MCP, AI, and WebUI;
  audit labels record `--tethered` only on the opt-in.
- Tests updated for the flip: default winrm flows now expect
  `winrm_loader_independent` (HTTPS variants included), a dedicated
  tethered opt-out test pins `winrm_loader` and the `--tethered` audit, the
  non-winrm scoping is asserted to dispatch `wmiexec_loader` instead of
  failing, REST passthrough always forwards `independent`, CLI dispatch
  covers default/no-op `--independent`/`--tethered`/non-winrm rejection, and
  the WebUI suite asserts the default body, the tethered body, and the
  scoped-away bodies. Docs updated: winrm-transfer (default and prerequisite
  phrasing), go-agent modules and method table, README REST/protocol/CLI
  rows, mcp-parity, the plan §6, and both lateral skills.

## 2026-11-19 — Independent WinRM loader deployments close the client shell

- Operator request: stop the WinRM shell on the client without killing the
  deployed agent. Closing a held shell is intrinsic to the shell's job
  object — the receiver tree dies with it — so independence reuses the WMI
  chain's escape: a process created by the WMI provider is outside the
  shell's job.
- WinRM loader deployments now accept a winrm-only `independent` lifetime
  (`--independent` CLI/shell flag, REST/MCP/AI boolean, wire names
  `winrm_loader_independent` and its HTTPS variants so older agents reject
  the request). The shell receiver verifies both streamed halves, launches
  the secondary receiver through a LOCAL `Win32_Process.Create`
  (Invoke-CimMethod), relays the payload over the session-named local pipe,
  and prints `RMM_LOADER_READY` only after the secondary receiver confirms
  its own loader readiness over the pipe; the source then tears the whole
  WinRM session down instead of holding it. The secondary receiver is the
  unchanged WMI loader contract, so the deployed session has WMI-loader
  lifetime: independent of the source, ended by target reboot or explicit
  kill. The secondary bootstrap travels as a length-prefixed stdin section
  (the WinRS command line cannot carry both receivers' scripts), and
  secondary failure lines relay to the source stdout via the existing
  `RMM_LOADER_ERROR` prefix, keeping stage-labeled diagnostics.
- Prerequisite beyond tethered winrm: the WinRM session identity must be
  able to create processes through local WMI on the target (local admin
  covers it). Tethered remains the default; AMD64-only mapping and the
  memory-hosted capability guard apply unchanged.
- Tests: independent-stream framing (prefix + script + classic halves with
  pinned sizes), shell-receiver composition (local WMI create, pipe client
  relay, gated marker), Windows PowerShell parse validation, WinRS command
  budget, wire-method parsing including https/insecure variants and
  fail-closed combinations, server flow tests (wire names, audit label,
  `invalid_independent` for non-winrm/non-boolean on server, client, and
  tool surfaces), CLI dispatch flag tests, WebUI parse tests (forwarding,
  winrm-only rejection, duplicates), and a Windows-only end-to-end that runs
  the real transition and asserts the relayed mapping failure. Full agent
  suites, cross-vet, Windows builds in both architectures and build modes,
  882-test Python run (only the eight pre-existing Exegol supervisor
  failures reproduced identically on HEAD), WebUI contracts, parity, and
  lint pass. Native Windows validation of the transition and a live
  tethered→kill / independent→survive comparison remain outstanding.

## 2026-11-19 — First live loader-chain success; accept host COM security when pivoting from memory

- Field validation news: after the fragmented pipe writes landed, the
  operator's `wmiexec_loader` deployment to 10.254.100.32 **succeeded
  end-to-end** — WMI created the receiver, the chunked pipe stream
  delivered the server-staged artifact, the C# loader mapped it, and the
  target registered (the first live confirmation of the whole chain). The
  session on 10.254.100.32 is memory-hosted, deployed by the chain itself.
- Pivoting onward from that session (`wmiexec` toward a third host) failed
  at COM setup with `0x80010119` (RPC_E_TOO_LATE): the PowerShell host's
  CLR configured process COM security before the agent's code could, and
  `CoInitializeSecurity` succeeds at most once per process.
- Fix: `wmiSecurityResult` (`agent-go/lateral.go`) classifies the
  HRESULT. A memory-hosted agent accepts TOO_LATE — the flagship
  loader-chain scenario depends on it, and the per-proxy
  `CoSetProxyBlanket` calls still apply dynamic cloaking and packet
  privacy to the actual WMI calls; the documented caveat is that the
  initial remote connect authenticates with the host process security,
  not a make_token thread token. An on-disk agent keeps failing closed on
  any foreign initialization, now with an error that names the
  already-initialized state instead of the generic cloaking label.
- Tests: host-runnable decision matrix (success, memory-hosted TOO_LATE
  acceptance, on-disk fail-closed with `0x80010119` in the message,
  unrelated HR failures keep the previous label); suites, cross-vet, and
  Windows builds in both architectures and build modes pass. The live
  onward pivot from the memory-hosted session remains outstanding
  deployment validation.

## 2026-11-19 — Fragment remote pipe writes after live retry confirmed the native client

- The operator rebuilt and redeployed the source agent and retried; the
  failure text confirmed the fixed binary (`native pipe write …`) and
  isolated the failure further: the synchronous native dial connected, and
  the first payload write still returned ERROR_INVALID_PARAMETER (87).
- Root cause this round: `io.Copy`'s default buffer emitted the payload's
  first 32 KiB as one WriteFile. Local pipes accept oversized writes
  (npfs splits them, which is why the local end-to-end fixture passes), but
  remote pipes carry the write through the SMB redirector, which validates
  single writes against the pipe's buffer and rejects oversized ones with
  error 87 — the same class of failure every wire protocol over SMB pipes
  avoids by writing small fragments.
- Fix: the stream copy now writes fragments of at most 4 KiB
  (`wmiLoaderPipeChunkSize`) through a bounded chunked writer, and the
  receiver creates its pipe with explicit 64 KiB byte-mode buffers instead
  of the three-argument constructor's ambiguous defaults.
- Regressions: a recording-writer test proves every write stays within the
  chunk budget and that the fragments reassemble into the exact framed
  loader and artifact; script composition asserts the explicit buffers; the
  PowerShell parser fixture and all suites still pass. The live remote
  retest remains the deployment gate.

## 2026-11-19 — Fix the WMI pipe dial after a live deployment failure

- An operator's real `wmiexec_loader` deployment reached the target: WMI
  created the receiver, the PowerShell bootstrap ran, the session pipe was
  created, and the source connected — then the first payload write failed
  with `ERROR_INVALID_PARAMETER` (87) on `\\<host>\pipe\rmm-loader-<id>`.
- Root cause: the dial used `os.OpenFile`, which opens Windows handles with
  `FILE_FLAG_OVERLAPPED` while Go's non-pollable file I/O writes with a null
  OVERLAPPED — a combination named pipes reject with error 87 on runtimes
  predating the 2025 poller fix (golang/go#15388 family). The declared agent
  baseline is Go 1.21. A retry returned the identical message, which does
  not distinguish a stale source binary from the fixed one — the fix
  therefore also changes the failure text so a rebuilt agent is
  self-evident.
- Fix: the loader channel owns one deterministic synchronous handle, with
  dialing and every read/write through explicit kernel32 calls
  (`CreateFileW`, `ReadFile`, `WriteFile`, `CloseHandle`) following the
  repo's lazyDLL convention — no `os.OpenFile`/`os.NewFile` in the path, so
  no Go-runtime I/O behavior can reintroduce the overlapped mismatch:
  GENERIC_READ|GENERIC_WRITE, exclusive instance, OPEN_EXISTING, no
  FILE_FLAG_OVERLAPPED, null OVERLAPPED on each blocking call. Pipe writes
  loop over short counts; broken-pipe and no-data map to `io.EOF`; retries
  stay ERROR_FILE_NOT_FOUND / ERROR_PIPE_BUSY. Errors from the new client
  read `native pipe write/read <path>: ...`, proving the fixed binary is
  live. A timed-out write goroutine can block until the receiver's own
  connection budget ends and the kernel breaks the pipe; the receiver exit
  bounds that, documented in the conn type.
- Added Windows-only regressions: the dial and I/O parameter/proc matrix
  (all four procs resolve; overlapped flag absent; no pipe-instance
  creation; documented retry and closure errnos), a missing-pipe deadline
  test, and an end-to-end local receiver run that dials the actual
  generated script with the native client, streams a framed non-PE payload,
  and asserts the `RMM_LOADER_ERROR` reply naming the mapping failure plus
  receiver exit. Host suites, cross-vet, and both Windows architectures and
  build modes compile; rebuilding and redeploying the source agent is
  required before the live retest, which remains deployment validation.

## 2026-11-19 — Implement the lateral loader chain (csharp, single-loader release)

- Implemented the [lateral loader plan](lateral-loader.md) up to native
  validation: `wmiexec` and `winrm` now deploy the server-staged,
  workspace-owned agent artifact in memory through the target's Windows
  PowerShell instead of the source agent's own binary, so both transports work
  from a memory-hosted source.
- **Server as artifact source:** `lateral_move` stages the workspace artifact
  for every method (the psexec flow generalized), records its SHA-256, and
  dispatches new wire methods — `wmiexec_loader`, `winrm_loader`,
  `winrm_https_loader`, `winrm_https_insecure_loader` — so older agents reject
  the request instead of silently deploying their own binary. The loader
  deployments' worker budget now reserves the beacon delivery allowance like
  psexec. Results carry `loader`; missing artifacts fail without fallback.
- **Agent loader chain:** the source fetches the masked artifact from the
  staging endpoint over its existing HTTP channel (`lateral_stage.go`,
  digest-verified against the command), then streams the same framed
  loader+artifact halves. WinRM reuses the existing transfer unchanged
  (`prepareWinRMTransferFromBytes`); WMI starts the receiver through
  `Win32_Process.Create` and delivers over a session-specific named pipe
  (`wmi_loader.go`, `wmi_loader_windows.go`) with a bounded connection wait,
  deadline-bounded copy, and the `RMM_LOADER_READY` marker (plus an
  `RMM_LOADER_ERROR` reply path) on the pipe. The legacy ADMIN$ copy and
  os.Executable() streaming remain for old servers only.
- **Capability checks:** the blanket memory-hosted lateral refusal is replaced
  with `lateralUsesSelfBinary` — loader deployments pass from an in-memory
  source; psexec and the legacy methods keep the refusal. The
  `__LATERAL_CLEANUP__` retry grew an explicit memory-hosted guard: ownership
  already fails closed for in-memory sources (psexec refusal stands), and the
  child re-executes this binary. Full inline-cleanup redesign stays deferred
  until cleanup ownership can exist off disk.
- **Operator surfaces:** `loader` (default `csharp`, `powershell` reserved and
  rejected with `loader_reserved`) is exposed consistently on REST, the API
  client, the CLI subcommand (`-l/--loader`), the `/lateral` shell command,
  MCP, the AI tool schema, and the WebUI parser/completions/help. The parity
  gate now requires the string `loader` across client, MCP, and AI schema.
- **Validated here:** host Go suites (framing from bytes, staged fetch with an
  independent keystream implementation, pipe contract over net.Pipe, load
  deadline bounds, wire-method parsing, reserved-loader rejection,
  memory-hosted capability tests cross-compiled for Windows), Windows
  amd64/arm64 builds and test binaries in both build modes, the full Go target
  with the C compile checks, 882 Python tests with only the eight pre-existing
  Exegol supervisor failures reproduced identically on HEAD in a clean
  worktree, and all WebUI shell suites. Native Windows runtime — the receiver
  script, named-pipe delivery, PE mapping, and real registration — remains
  outstanding lab work before any supported-combination claim. The
  `powershell` loader is reserved and rejected everywhere.

## 2026-11-19 — Lateral loader architecture and review plan

- Documented the plan to make lateral `wmiexec` and `winrm` independent of the
  source agent's hosting mode, with a PowerShell/C# loader choice and no
  deployment artifacts on the target's disk. No implementation was done; the
  remote payload-loading chain remains future work.
- Review findings grounding the plan (`docs/lateral-loader.md`): both methods
  deploy `os.Executable()` (ADMIN$ copy for WMI, stdin stream for WinRM), the
  blanket `RMM_IN_MEMORY` refusal covers all lateral methods, no operator
  surface exposes a loader or payload-source parameter, and the
  `__LATERAL_CLEANUP__` retry re-executes the source binary — currently safe
  only because an in-memory source can never own lateral artifacts.
- The plan keeps PsExec behavior unchanged (its deploy path has no
  copy-of-self dependence; the cleanup child and the blanket guard are the
  blockers for any future lift), keeps registration as the only deployment
  confirmation, and gates every supported combination on native Windows
  validation. Added a tech-plan section (`docs/tech-plan.md` §13) and the
  docs index entry.
- Decided follow-up: single-loader release with `csharp`; the `powershell`
  loader contract stays documented and its value reserved on every operator
  surface, rejected with an explicit reserved-value error until a later
  increment implements it.

## 2026-11-18 — Correlate Exegol execution status with model rounds

- Propagate the invoking model round into supervisor launch, polling, and
  recovery checkpoints through task-local context, restored on every exit.
- Display recorded rounds in the operation timeline summary and preserve them
  in copied diagnostics. Standalone calls and older events keep absent rounds
  rather than inventing a model iteration.
- Validation: AI regressions, persisted activity and UI tests, parity, syntax,
  and lint pass. Regression coverage checks concurrent rounds, restoration
  after errors/cancellation, recovery in a later round, and standalone calls.

## 2026-11-18 — Prevent idle readers from stalling SOCKS/TUN responses

- A partial `ldeep users` capture exposed long LDAP response pauses; a local
  socket-pair reproduction showed that the reader held `client_lock` during
  its blocking receive while the response writer waited for the same lock.
- Remove receive-side use of that lock while preserving serialized response
  writes, client attachment, and cleanup. The shared workspace SOCKS/TUN relay
  changes no task protocol, beacon behavior, or agent-side plugin contract.
- Add full-duplex, ordering, close, and failure regressions and a real loopback
  SOCKS5 round-trip test. Both independent response-delivery regressions were
  demonstrated failing before the implementation change.
- Add `make check-pivot` to the standard check target so relay and shutdown
  regressions run in the normal repository gate. The full `make check` passes,
  including all 47 pivot/lifecycle tests; three Linux runs each pass 21 tests
  and 50 loopback round trips. Code, security, and test reviews found no blockers.
- All six new concurrency regressions also pass 100 consecutive iterations
  (600 cases), without failures or hung threads. A final full check passes in
  the working checkout with the separate diagnostic UI changes preserved.

## 2026-11-18 — Show Exegol execution details in diagnostics

- Preserve the validated execution ID in the operation-details timeline and
  copied diagnostic JSON; the previous WebUI projection silently dropped it.
- Record safe supervisor actions, signed exit codes, output byte counts, and
  allowlisted error codes, with execution-specific status labels. Raw commands
  and output remain available only through explicitly loaded evidence.
- Coalesce continuing execution polls even as output grows, preserving the
  original tool start and evidence references for long-running commands.

## 2026-11-18 — Verify durable Exegol execution on Linux and real MCP HTTP

- A fresh audit found and repaired three issues: execution-store SQLite
  connections now close after every transaction, repeated status heartbeats
  coalesce so long-running jobs retain their original tool/evidence record,
  and supervisor output drains finish short writes instead of dropping bytes.
- Added regressions for connection closure/rollback, more than 500 heartbeats
  followed by cancellation and late-result retention, short output writes,
  and writes that make no progress.
- The unchanged supervisor suite passes all 20 tests in a disposable Debian
  Linux container, including process-group cleanup. The host AI suite passes
  200 tests with one Linux-only skip; parity, syntax, lint, and both AI UI
  checks pass.
- Added opt-in `make check-exegol-execution-integration`: production RMM stdio
  plus MCP HTTP sessions execute the actual supervisor through Docker exec,
  covering lost launch acknowledgment and reconnect without replay, running
  command cancellation, deadlines, output framing, and cleanup. The fixture
  uses no lab targets; it does not replace validation of a deployed Exegol
  endpoint.

## 2026-11-18 — Durable Exegol playbook commands

- Wrap AI container commands in a detached Exegol-side supervisor, using short
  MCP requests for launch, status, output paging, and explicit cancellation.
- Persist owner-scoped execution handles before dispatch and reuse unresolved
  matching commands instead of launching duplicates after a lost response.
- Keep prerequisite/lifecycle MCP probes unchanged. Document the execution
  deadline, private stores, recovery tools, and restart/cancellation limits in
  `docs/exegol-executions.md`.
- Validation: `make check-ai check-parity test` passes (197 Python tests,
  including one Linux-only skip on macOS, and both AI UI checks); `make lint`
  and `git diff --check` pass. Code, security, and test reviews cover response
  framing, launch-lock contention, lost status responses, and request bounds.
  Native Linux/Exegol process-group validation remains a deployment check.

## 2026-11-18 — Purge workspace credentials

- `/creds purge` and standalone `creds purge` remove all credentials in the
  authenticated workspace and report the deleted count. Other workspaces remain intact.
- `DELETE /api/v1/creds` invokes `creds_purge`, which loads and clears the store
  under its existing lock with atomic replacement. Corrupt stores remain unchanged.
- `RmmApiClient.creds_purge`, `cmd_creds_purge`, `tool_creds_purge`, and MCP
  `creds_purge` expose the same operation; completion and help include the command.
- Follow-up verification exercises the registered MCP tool through the real API
  client and documents every invocation and failure contract in `mcp-parity.md`.
  All 61 focused Python tests and 41 WebUI shell tests pass.

## 2026-11-18 — Clear the WebUI shell prompt on submission

- `runCommand` clears the submitted input before awaiting meta-command dispatch,
  including `lateral psexec`. Completion no longer clears a new draft typed
  while the meta-command request is pending. Submitted commands remain in history.
- Node regression coverage checks immediate clearing and draft preservation for
  successful and failed lateral requests.

## 2026-11-18 — Repair lateral deployment lifecycle bugs

- **PsExec preserves workspace ownership.** `lateral_move(psexec)` no longer
  stages the newest matching artifact of any owner: every raw agent build now
  records `{build_id}.json` workspace metadata (`build_go_agent`), and
  `latest_go_agent_binary(debug, workspace_id)` selects only artifacts bound to
  the source session's workspace (unbound or foreign-owned builds are skipped).
  The stage1 launch command now carries `--workspace-id` end to end — wire
  payload to the service command line (`lateralServiceArguments`), the C
  (`stage1.c`) and Go (`agent-go/stage1`) launchers, and the detached target
  process — so a PsExec deployment registers under the same explicit binding as
  WMI and WinRM and never depends on the staged artifact's embedded owner.
- **Failure paths no longer leave untracked artifacts.** PsExec removes the
  staged launcher binary from ADMIN$ when SCM creation or startup fails, and a
  service created by `scmStartServiceRetained` that fails to start is marked
  for deletion on the retained handle before the error close. WMI removes its
  copied executable when `Win32_Process.Create` fails. These failures occur
  before the acknowledged cleanup ownership record exists, so the immediate
  rollback is the only artifact lifecycle guarantee on those paths.
- **Timeouts no longer stack deployments.** The Go deadline still bounds
  waiting only — blocking SMB/SCM/COM calls cannot be canceled — but the agent
  now keeps a per-host in-flight claim released by the pinned worker's own
  completion (`lateralCommand`/`runLateralThreadWithCleanup`), so an immediate
  retry to the same host fails with `errLateralHostBusy` instead of creating a
  second deployment while the first still progresses. WinRM applies one
  transfer-wide deadline (`winrmTransfer.deadline`, `winrmWaitBudget`) to
  session setup, every input packet, and the loader readiness wait, instead of
  a fresh 30-second budget per operation.
- **WinRM acknowledgment follows loader readiness.** The receiver prints
  `RMM_LOADER_READY` to stdout after `Add-Type`, digest checks, and PE
  mapping, before blocking on the agent thread; the sender starts its receive
  before streaming and acknowledges only after the marker
  (`wsmanResult.waitLoaderReady`). A receiver that throws, exits, or ends its
  stream first fails the deployment and tears the session down. Registration
  remains the operational confirmation; the AMD64-only loader still gates
  arm64 WinRM deployment support, pending native validation.
- Tests: Python suites for lateral move, debug deployment, workspace
  binding, and build artifacts cover the workspace-filtered selection and its
  fallbacks; Go host tests cover the claim lifecycle, service arguments, and
  the WinRM wait budget/marker composition; Windows-only fixtures cover the
  receiver-ready hold path (`receiver_not_ready` fails closed) and the worker
  releasing its host claim after a caller deadline. Host Go tests
  (normal/debug), Windows amd64/arm64 cross-builds, the MinGW stage1/service
  compile checks, and the lateral/deployment Python suites pass.
- Native Windows loader and deployment validation remains outstanding lab
  work, as previously recorded.

## 2026-11-08 — WinRM documentation review

- Correct the blanket no-disk-write claim: the agent executable is not staged
  on disk, but `Add-Type` can create compiler scratch files in `%TEMP%`.
- Mark in-memory runtime behavior as intended and unvalidated; host tests and
  cross-builds do not establish successful native Windows operation.
- This review covers documentation accuracy only; the injection and lateral
  execution implementation has not been repaired or approved for merge.

## 2026-11-08 — Load the WinRM lateral agent in memory

- Replace the WinRM receiver's disk staging (`System32` partial file,
  promotion, and `--lateral-detach` service registration) with an in-memory
  load: the receiver streams a framed payload over the authenticated WSMan
  stdin channel — the UTF-8 C# loader source, then the agent executable,
  each with exact length and SHA-256 — and compiles the loader with
  `Add-Type`.
- The loader follows the classic injection pattern requested by the
  operator: one `VirtualAlloc(PAGE_EXECUTE_READWRITE)` image, a copy of the
  received bytes mapped as a full PE32+ amd64 image (sections, base
  relocations, imports, and TLS slot patched into the fresh thread's TEB —
  a Go binary is a PE, not raw shellcode), then a detached `CreateThread`
  on the entry point. The agent executable is not staged on disk; `Add-Type`
  can create compiler scratch files in `%TEMP%`.
- Keep the loader on the stdin channel instead of the `-EncodedCommand`
  parameter so the receiver command stays at ~2.6 KB, below the WinRS
  8191-character limit (the embedded-loader variant measured 15.7 KB).
- Lifetime: the WinRM shell job kills the receiver tree when the shell
  closes, so the source now holds the successful deployment's native
  handles open (`winrmHeldShell` registry) and closes them only at agent
  shutdown (`stopHeldWinRMShells`). The deployed session lives as long as
  its source agent and dies with a target reboot; no WMI, SCM, or named
  pipes are involved.
- In-memory sessions run inside `powershell.exe`, so the agent refuses
  `spawn`, `spawnas`, `lateral`, PE plugins, and persistence install with a
  clear error (guarded by the `RMM_IN_MEMORY` marker set by the receiver)
  instead of relaunching the host binary.
- Delete the now-dead `--lateral-detach` entry point
  (`runLateralDetach`, `lateralDetachArguments`, `scmStartService`,
  partial-file cleanup) and its debug-log branch.
- Validation: host Go tests pass including portable PowerShell receiver
  runtime failures (loader truncation/corruption, agent truncation,
  digest mismatch, oversized input) and `Add-Type` compilation of the
  loader; Windows amd64/arm64 normal and debug builds compile; the full
  Python lateral/CLI/MCP suites pass (wire format unchanged, so no server
  or parity changes were needed). Native PE mapping on a real Windows
  target remains outstanding lab validation.

## 2026-11-08 — Unblock AI chat after stop/reset submission conflicts

- Treat HTTP 409 on job submission as a definitive rejection, clear the
  unresolved request, and unlock chat instead of polling for a nonexistent job.
- Explain that the previous worker may still be stopping. Preserve the server
  concurrency guard and unknown-outcome recovery for transport failures.
- Add browser regression coverage for Stop, Reset, conflict, polling, and a
  successful new submission once the worker exits.
- Follow-up: invalidate old polls at reset and submission, disable submission
  during reset, and match unresolved requests before considering other jobs.
  Ignore submission replies from an earlier chat generation.
  Delayed-poll and unrelated-active-job regression checks pass, along with
  all 18 backend job tests.
- Validation: AI job UI recovery, operation details, JavaScript syntax, and
  operator parity pass. The full browser contract gate and Markdown lint pass;
  the redirect test requires localhost binding outside the sandbox.

## 2026-11-08 — Second BloodHound recovery and concurrency review

- Correct the settings boundary: only the four managed CE credential fields
  refresh live. Other settings retain startup values until restart. Fix live
  credential provenance/restart flags and document the pending password setting.
  The previously reported settings failure exposed this bug; it was not merely
  an obsolete assertion. Update the separate Go manifest fixture to include
  the existing `scm_handles.go` source.
- Prevent ensure/reset races and stale health replies overwriting reset state.
  Durably mark destructive dispatch uncertainty across restarts; block startup,
  bootstrap, and new CE operations until an explicit destructive retry. Keep
  health-triggered auth scheduling nonblocking when the auth lock is held.
- Expire relayed ensure replies after thirty seconds and avoid per-poll journals;
  test 400 polls without filling the relay queue. Surface final UI reset errors.
- Bind uploads to validated bounded bytes and reject changed files. Return
  detached worker snapshots; clear stale uncertainty flags after definitive
  ingestion reconciliation; safely reject malformed upload-start envelopes.
- Validation: final full Python suite passes all 812 tests. `make check` passes
  including syntax, Go command tests, deployment tests, operator parity, browser
  contracts, and Markdown/YAML lint. No live CE deployment was available.

## 2026-11-08 — Audit BloodHound management failure and recovery paths

- Persist a pending password before CE mutation; recover accepted changes with
  lost replies, failed token creation, and failed password changes. Preserve
  bounded errors and reject malformed endpoint/expiration data. Validate saved
  tokens on explicit `auth`; repair rejected tokens without rotating on network
  errors. Refuse managed credential environment overrides that mask saved repairs.
- Exclude concurrent reset/bootstrap mutations. Report reset storage errors and
  graph failures truthfully, invalidate credentials once the database resets,
  start PostgreSQL before reset SQL, and clear obsolete startup intent before
  optional graph cleanup. Health cannot publish ready during reset.
- Validate artifacts before creating remote upload jobs. Reject malformed CE
  responses, graph records, ingestion counters, and artifact metadata safely.
- Fix browser asynchronous reset polling and workspace-switch races. Include
  the auth module in the syntax gate. Proxy/library/broker review found no
  additional confirmed defects.
- Validation: 98 BloodHound tests and 36 lifecycle tests pass. Syntax, operator
  parity, browser contracts, and Markdown/YAML lint pass. The full Python run
  executed 795 tests with two existing failures: Go source-manifest expectation
  omits `scm_handles.go`; settings test expects saved values to remain absent
  from `effective`, contrary to existing immediate-refresh behavior. `make check`
  stops at that Go manifest test. Those code/tests were unchanged by this audit.
- No RMM/CE container is running locally. Live Exegol startup, CE login,
  collection/import/query, and destructive reset remain deployment checks.

## 2026-11-08 — Preserve BloodHound passwords when token bootstrap fails

- Reuse the saved admin password before consulting the initial launch banner.
- Persist password changes immediately after CE accepts them, before login
  refresh and API token creation can fail. Retry from a saved password even
  when the launch log is unavailable; fall back on rejected saved credentials.
- Add regression coverage for token failure/retry, stale credentials after a
  database reset, and network failures without credential fallback.
- The reported manual login used `password`; CE requires `secret`, so its
  401 alone does not establish that the stored admin password is stale.
- Validation: all 84 BloodHound Python tests pass. Live CE deployment and
  recovery of any previously lost password remain unverified.

## 2026-11-08 — Avoid stage2 filename collisions on repeated PsExec deployments

- The launcher previously wrote a fixed payload filename in the target temp
  directory. A second deployment could attempt to replace a running agent's
  executable and fail with the generic stage1 failure code.
- Give C and Go stage1 payloads session-specific filenames and create them
  exclusively. Keep the C debug prefix. Leave existing agent files untouched.
- Add regression tests proving distinct sessions install independently, a
  repeated session cannot overwrite its payload, and legacy files survive.
- Validation: `make go-test` passes, including normal/debug host tests, Windows
  amd64/arm64 builds, and C launcher/service cross-builds. Native Windows
  reproduction and repeat-deployment success remain unverified.

## 2026-11-08 — Reuse PsExec SCM handles through cleanup

- A source-agent trace showed three consecutive SCM opens taking about 21
  seconds each after startup; status queries and deletion took milliseconds.
- Retain the manager and service handles from creation through completion and
  deletion. Remove the duplicate stop check from immediate cleanup, and close
  retained handles before removing the binary. Preserve standalone cleanup
  retries, timeout behavior, worker identity, and other service start callers.
- Update the native service fixture to poll/delete with retained handles and
  check closure before binary removal. Native Windows execution and measured
  latency improvement require a rebuilt source agent and a lab retest.
- Validation: `make go-test` and Markdown lint pass. Windows amd64/arm64 test
  binaries cross-compile in normal/debug modes. Windows vet reports identical
  pre-existing unsafe-pointer warnings on HEAD and the modified tree.
- Review fix: propagate native close errors instead of silently forgetting
  failed handles or reporting successful cleanup. Preserve failed handles for
  another close attempt. Add portable tests for deletion/close ordering,
  idempotent closure, combined errors, and retrying only failed handles.

## 2026-11-08 — Remove redundant psexec stage1 status POST

- Remove the C launcher's `reportStatus` helper and HTTP call. The dedicated
  lateral service already returns the worker result through SCM/RPC.
- Preserve launcher exit codes and console output.
- Review: no server wait depends on the status POST. Clarify that current C
  launchers leave `stage_status` null; legacy launchers and the standalone Go
  fallback can still populate it.
- Validation: 59 deployment tests and the Go SCM completion outcome test pass;
  C launcher and service host cross-compile. Native Windows runtime untested.

## 2026-11-08 — Clarify native WSMan certificate-bypass limits

- An operator-reported run reached TLS error 12175 with an expired server certificate
  despite the requested skip-CA/name/revocation options. WSMan exposes no
  documented option to disable certificate date validation.
- Correct the misleading `cert=skipped` label to
  `cert=skip-ca-cn-revocation`, and clarify CLI/tool help and documentation.
- Add native-fixture coverage that TLS errors remain failures under partial
  bypass. This does not resolve certificate expiry; that requires listener
  certificate renewal/rebinding or a different TLS transport implementation.
- Review correction: explain the partial bypass in interactive CLI and web
  help as well. The regression fixture injects a native error; it does not
  exercise a TLS handshake or validate expiry behavior on Windows.

## 2026-11-08 — Add requested per-session WinRM certificate bypass

- Add `-k` / `--insecure` alongside `-s` in CLI/WebUI. Expose strict boolean
  `insecure` in REST/API/MCP and reject bypass without WinRM HTTPS.
- Carry a distinct `winrm_https_insecure` wire method so older agents reject
  unsupported requests. Reject a contradictory explicit false bypass field.
- `winrmCreateProcessWithTLSAPI` sets native skip-CA, skip-name, and
  skip-revocation options for this session only. Stop before shell creation
  if any setting fails. Normal HTTPS continues to validate certificates.
- Retain the HTTPS process-identity implicit Negotiate correction. Include
  authentication and certificate mode in operator errors without credentials.
- Add parser, forwarding, strict MCP, CLI/WebUI, SDK constants, and native
  option/failure tests. Machine trust stores and TrustedHosts are untouched.
- Verification: code/security/test/frontend reviews found no further concrete
  production blockers. Correct stale certificate-validation comments to reflect
  the explicit bypass. Native Windows TLS/authentication remains unverified.

## 2026-11-07 — Select implicit Negotiate explicitly for HTTPS

- Live HTTPS/IP testing returned 0x803381bb (CannotUseIPAddress). The process
  identity path selected Default authentication through a NULL credentials
  pointer while enabling an option intended for Negotiate.
- Match PowerShell's NegotiateWithImplicitCredential configuration for HTTPS:
  explicitly select Negotiate with null account fields and set option 32 before
  shell creation. Keep the process identity, TLS validation, and trust policy.
- HTTP process defaults still use NULL and no HTTPS-only implicit option.
  Explicit make_token credentials keep their existing host-based mechanism.
- Update fixtures to distinguish Default from implicit Negotiate and check the
  latter's mechanism/account fields plus option ordering for HTTPS/IP/DNS.
  Update local DLL configuration coverage; live success still needs a retest.
- Include configured transport/authentication mode in operator shell errors
  without recording credentials or adding target-agent lifecycle logging.
- Extend HTTPS failure coverage across native API stages for implicit and
  explicit identities, asserting no retry, callback leaks, or password retention
  or disclosure. Fresh review found no further concrete production defects.
- Validation: full repository checks, uncached Go tests/builds, host vet,
  lint, formatting, and whitespace checks passed. Windows amd64/arm64 test
  binaries cross-compiled in normal/debug modes. Review confirmed the source
  pattern; native Windows execution and successful authentication remain unverified.

## 2026-11-07 — Add WinRM HTTPS selection

- Add `-s` / `--https` to CLI/WebUI lateral WinRM commands. Accept either
  side of the target argument; reject unsupported methods and invalid flags.
  Standalone lateral source selection retains `--session`; its former `-s`
  session alias now selects HTTPS as requested.
- Forward strict boolean `https` through REST, API client, MCP/AI tools,
  server command payload, and Go agent to `winrmCreateProcessWithTransportAPI`.
  Default remains HTTP/5985; HTTPS uses port 5986, including IPv6 URL handling.
- Use the internal `winrm_https` method for secure dispatch so older agents
  reject the request instead of ignoring the new flag and silently using HTTP.
- Preserve authentication choice and all native certificate checks. Require
  a configured HTTPS listener and a trusted certificate covering the target;
  do not disable validation, modify TrustedHosts, or downgrade on failure.
- Add parser, route, queue, API/MCP, shell, native URL/authentication, and
  no-downgrade coverage, and extend the parity guard for the new parameter.
- Use `StrictBool` at the registered MCP boundary and test it through the SDK
  so strings, integers, and null cannot be coerced into the transport flag.
- Align direct agent parsing by rejecting explicit JSON null for HTTPS,
  including case-insensitive field names. Normalize the Python client's method
  validation consistently with the server for whitespace and uppercase names.
- Validation: full `make check`, uncached `make go-test`, host vet, formatting,
  and whitespace checks passed. Windows amd64/arm64 normal/debug test binaries
  cross-compiled. Code/security/test/frontend reviews found no remaining
  blockers. Native Windows HTTPS/TLS execution still requires a lab retest.

## 2026-11-07 — Use the documented default-process WinRM path

- Without make_token, pass NULL authentication credentials to WSManCreateSession
  instead of a non-null structure with empty account fields. The clean worker
  uses the process identity, with Windows choosing the authentication mechanism.
- Preserve explicit selected credentials when make_token is active. Enable
  implicit Negotiate for all default sessions; do not change host-trust policy.
- Add default-process worker and DNS/IP native-argument regressions and update
  the local DLL session check. A live retest is still needed for error 1312.
- The referenced run-on-host script changes beacon sleep and runs broad default
  commands. It was inspected, not executed. A read-only operator session-list
  check found no configured API token, preventing live source inspection here.
- Validation: full repository checks and uncached Go tests/builds passed,
  Windows amd64/arm64 normal/debug test binaries cross-compiled, and host vet,
  formatting, and whitespace checks passed. Native Windows execution and the
  reported authentication failure remain unverified.

## 2026-11-07 — Supply selected WinRM credentials explicitly

- When make_token is active, snapshot its credentials and owned token handle
  under the same identity lock with `captureLateralIdentity`. Use the token for
  SMB and explicit credentials for WSMan, retaining the pinned-worker model.
- `winrmCredentials` and the payload's private identity field remain local;
  JSON cannot serialize them. Clear snapshot references at worker completion.
- `winrmCreateProcessWithIdentityAPI` roots native credential buffers through
  session teardown and clears the UTF-16 password afterward. Only the default
  credential path enables implicit Negotiate. Host-trust policy is unchanged.
- Add explicit credential fixture cases for IP/DNS, empty/Unicode passwords,
  native failures, buffer clearing, and invalid-input rejection. Verify token
  and credential snapshots survive revocation without entering wire payloads.
- This addresses the unsupported reliance on implicit netonly credentials;
  live error 1312 still requires a Windows retest to confirm resolution.
- Validation: full repository checks, uncached Go tests/builds, host vet,
  SDK assertions, and whitespace checks passed. All four Windows test
  binaries cross-compiled. Independent review found no concrete blocker;
  native callback/credential tests and live authentication remain unverified.

## 2026-11-07 — Preserve WinRM authentication fault details

- Investigate live error 1312 after the worker-thread change. The failure now
  occurs at WSMan shell creation, rather than local child-process creation.
  Root cause still requires source identity and client-policy evidence.
- Copy bounded native fault details into operator results using `wsmanError`;
  retain numeric errors when no detail exists. Add Go/SDK layout assertions
  and a callback-lifetime test. Do not change credentials or host-trust policy
  based only on the generic error code.

## 2026-11-07 — Close worker identity and completion races

- Capture an owned duplicate of the active token under the identity lock
  before starting a lateral worker. Replacement or revocation cannot change
  the identity chosen for that operation, and the worker closes its own handle.
- Report final completion only after clearing impersonation and closing the
  captured handle. Failed cleanup suppresses success, returns the identity
  boundary error, and keeps the thread pinned until exit for runtime disposal.
- Reject canceled dispatches before capture and recheck cancellation before
  invoking the move. Progress acknowledgments remain explicitly nonfinal.
- Add native token snapshot and injected cleanup-order/failure regressions.
- Validation: full `make check`, uncached `make go-test`, host vet, SDK layout
  compilation with warnings as errors, formatting, and whitespace checks passed.
  Windows amd64/arm64 normal/debug test binaries cross-compiled. Independent
  review found no remaining production blockers. Native Windows test execution
  and remote protocol/account verification remain unavailable on this host.

## 2026-11-07 — Use impersonated worker threads for WinRM and WMI

- Route every lateral execution method through the existing pinned worker
  pattern rather than creating a token-assigned local child for WMI/WinRM.
  This removes the local process-creation path that produced error 1314.
- Generalize `lateralThreadGoroutine` and introduce `runLateralThread` for
  local identity regression coverage without remote execution.
- Initialize COM security once with dynamic cloaking and apply cloaking to
  WMI proxies. Establish the same policy before WinRM initializes WSMan;
  fail closed if process-wide COM security cannot be configured.
- Preserve callback token suspension/restoration and worker cleanup. Add
  native Windows identity and deadline tests to the CI selection.
- Deadlines bound the caller's wait, not native operations; timed-out workers
  may still complete. Cleanup-retry children and unrelated subprocesses remain.
- Validation: Go normal/debug tests and Windows builds passed; Windows test
  binaries cross-compiled for amd64/arm64 in both modes. Repository tests,
  parity, UI contracts, lint, host vet, and whitespace checks passed. Native
  Windows identity tests and remote WinRM/WMI execution remain unverified.

## 2026-11-07 — Complete WinRM authentication review fixes

- Resolve `WSManSetSessionOption` and enable implicit Negotiate credentials
  for the current IP-target session before shell creation. Stop and clean up
  on option failure; keep existing host-trust policy intact.
- Assert Go credential size and offsets independently, paired with SDK
  assertions for credentials and the DWORD option's union offset and enums.
  Cover option ordering, value, failure cleanup, and local native acceptance.
- Correct CLI, README, agent comments, and AI guidance: explicit WMI/WSMan
  execution selection does not constrain SMB staging or psexec negotiation.
  DNS targets can still use NTLM during those stages.
- Validation: `make go-test`, host `go vet`, operator parity, formatting,
  and diff whitespace checks passed. Windows amd64 normal and arm64 debug
  test binaries cross-compiled; the SDK fixture compiled with MinGW using
  warnings as errors. Native Windows tests and remote authentication have
  not run on this macOS host.

## 2026-11-07 — Repair lateral authentication review findings

- Allocate the WMI authority with `SysAllocString` and free it after COM
  cleanup. Use `kerberos:HOST/<host>` so connection and proxy authentication
  refer to the same server identity.
- Add `TestWMIAuthentication` for native BSTR length/content, principal
  consistency, IP defaults, and embedded-NUL rejection; include it in the
  Windows normal/debug CI selection.
- Check WSMan authentication against explicit expected SDK flag values,
  rather than calling the implementation helper for the expected result.
  Describe local session creation as configuration, not authentication proof.
- Build WSMan URLs with `net.JoinHostPort` so IPv6 literals are bracketed;
  assert exact URLs independently of the production formatter.
- Validation: `make go-test` and host `go vet` passed. Windows amd64/arm64
  test binaries cross-compiled. Native Windows execution and remote domain
  authentication were not available on this macOS host and remain unverified.

## 2026-11-07 — Select NTLM or Kerberos authentication for lateral movement

- Choose WMI/WSMan execution authentication from the target's written form:
  IP literals select NTLM/Negotiate, DNS names select Kerberos. SMB staging
  and psexec retain Windows negotiation and possible NTLM fallback.
  `lateralHostIsIP`
  (`agent-go/lateral.go`) makes the selection and is covered by host-side
  tests.
- `wmiexec` passes the `kerberos:HOST/<host>` BSTR authority to `ConnectServer` and
  pins `RPC_C_AUTHN_GSS_KERBEROS` with the target's `HOST/<host>`
  machine-account SPN as the server principal in `CoSetProxyBlanket` for
  DNS names; IP targets keep the previous NTLM
  (`RPC_C_AUTHN_WINNT`) blanket and null authority.
- `winrm` passes a `WSMAN_AUTHENTICATION_CREDENTIALS` structure to
  `WSManCreateSession`: `WSMAN_FLAG_AUTH_KERBEROS` for DNS names and
  `WSMAN_FLAG_AUTH_NEGOTIATE` for IP targets (the native WSMan client has
  no NTLM flag; IP targets normally negotiate NTLM). The null
  user account preserves the implicit thread identity so `make_token`
  credentials still apply. `psexec` keeps the SMB redirector's automatic
  Kerberos/NTLM choice.
- Extend the WSMan fixture to validate the credentials structure and
  mechanism per host form, add a real-DLL session configuration check, and
  assert the `WSMAN_AUTHENTICATION_CREDENTIALS` layout and mechanism flags
  in `testdata/wsman_layout.c` (compiles with MinGW). Move the local WMI
  Windows CI test to the loopback IP: WMI rejects an authority on local
  connections, and the DNS-name form now selects the Kerberos authority.
- Validation: `make go-test` passes (normal/debug suites, both Windows
  architecture builds, TUN tests, C compile checks) and the wsman SDK
  layout fixture compiles with MinGW. Native Windows CI must rerun the WMI
  loopback test; remote Kerberos/NTLM behavior still requires an
  authorized domain lab. The operator surface is unchanged, so parity is
  unaffected.

## 2026-11-07 — Render lateral results once in the WebUI

- Let session events render lateral agent results, removing the duplicate
  HTTP-response output. Preserve waiting messages and registration warnings.
- Cover all three methods, success/failure, and events arriving before or
  after the HTTP response in the shell regression suite.
- Validation: 36 shell tests, operator parity, WebUI contracts, JavaScript
  syntax, and diff whitespace checks pass. The redirect contract test needed
  an approved rerun to open its loopback listener. Browser visual QA was not run.

## 2026-11-07 — Store debug traces by session in Windows Temp

- Write debug traces to the Windows installation's `Temp/<session-id>.log`
  instead of per-process files in account profiles. Append across restarts and
  helpers; each diagnostic record retains its PID. Existing file permissions
  still apply when different accounts share a session.
- Validate session IDs before using them as filenames. Preserve generated IDs
  for registration and use the target session during WinRM detach startup.
- Validate normal/debug Go suites, Windows amd64/arm64 cross-builds, Windows
  debug test compilation, and C compile checks. Native Windows runtime
  validation of the new log location remains pending.

## 2026-11-07 — Correct native WMI COM dispatch

- Correct IWbemClassObject vtable slots for GetMethod (19), SpawnInstance
  (15), Put (5), and Get (4), matching the Windows SDK WbemCli.h declaration.
  The previous GetMethod dispatch called GetObjectText and could return
  `0x80041008` before process creation.
- Rebuild and replace the source Go agent to apply this correction. Native
  Windows CI run `42381057961` passed all four WMI test executions (Go 1.21
  and 1.27, normal/debug), including local process creation and provider-error
  propagation. Remote authentication and staging still require lab validation.
- Pin the WMI call chain to one OS thread for COM apartment lifetime.
  Add `TestWMICreateProcess` to Windows CI for real local process creation
  and provider-error propagation on Go 1.21/1.27, normal and debug builds.
- Validation: isolated `make go-test` passes, including normal/debug suites,
  both Windows architecture builds, TUN tests, and C compile checks. The
  Windows test binary cross-compiles, and repository Markdown/YAML lint passes.

## 2026-11-07 — Correct native WinRM bindings and callback lifecycle

- Supply the optional credentials and proxy slots in `WSManCreateSession`
  before the session output pointer. The previous four-argument call used the
  wrong native signature and could fail with `0x803380ba` before shell creation.
- Correct all shell/command/close signatures and the seven-argument callback;
  use real SDK argument structures, receive-result layout, and the
  `WSManReceiveShellOutput` export. Void APIs report errors through callbacks.
- Copy native callback values, handle multiple receive callbacks and nonzero
  command exits, and retain contexts/inputs until synchronous shutdown drains
  callbacks. Supply close callbacks and close the receive operation before
  the command, shell, session, and API, including error and timeout paths.
- Add Windows binding, callback, layout, error, and timeout regression tests,
  real local DLL/session checks, and Windows SDK C layout assertions. Run the
  Windows fixtures through CI in normal and debug modes.
- Preserve default thread credentials. Rebuild and replace the source agent
  to apply the correction. Native Windows CI run `42382698565` passed the
  SDK layout assertions and all WinRM fixtures in normal/debug modes.
  Remote authentication, staging, and detach still require lab validation.
- Validation: `make check` and `make go-test` pass. Normal/debug Windows test
  binaries cross-compile for amd64 and arm64; independent C SDK layout
  assertions pass with MinGW. Final code/security/test review found no
  blocking implementation issue. The Microsoft SDK fixture uses MSVC's C++
  parser for typed enums; it also compiles as C and C++ with MinGW.

## 2026-11-07 — Remove per-command debug controls

- Remove legacy debug flags, deployment API/tool parameters, companion lookup,
  and runtime debug selectors. The main build option is the sole control;
  normal/debug descendants reuse their source image and compiled mode.
- Preserve the WebUI's debug build checkbox and matching CLI/API build option.
  PsExec chooses the correct payload from source build metadata and does not
  fall back to a different mode. Older entries below record superseded designs.
- Verification: full `make check`, normal/debug Go suites, both Windows
  architecture builds, C compilation, and parity pass. WebUI tests cover the
  visible checkbox, checked/unchecked requests, and saved preferences. Actual
  server builds produced normal and debug Windows amd64 ZIPs; binary inspection
  confirmed diagnostics only in the debug artifact and no runtime switch in
  either launcher. Native Windows execution of this revision remains pending.

## 2026-11-07 — Inherit debug from the main agent build (superseded controls)

- Make the generated debug executable the main agent rather than requiring
  manual companion placement. Its descendants inherit diagnostics through
  spawn, spawnas, WMI, WinRM, and server-staged PsExec payload selection.
- Keep normal builds free of diagnostic implementation. Command debug flags
  still opt a normal source into a diagnostic branch; false/omitted flags do
  not disable a compiled debug source. Existing normal agents need replacement.
- Report and persist the compiled build mode as session metadata so the server
  selects the correct PsExec variant automatically. Never fall back to a normal
  payload when a debug build is required.
- Validation: full `make check` (including 150 deployment/build/registration
  tests), normal/debug Go suites, both Windows architecture builds, C compile
  checks, vet, parity, and lint pass. Real subprocess tests verify build-mode
  startup and renamed-image reuse. Code/security/frontend review found no
  blockers; native Windows execution of the new inheritance behavior is pending.

## 2026-11-07 — Show invalid WebUI shell commands before errors

- Echo rejected slash input before its error so the transcript retains the
  command that failed. Preserve successful command/transfer blocks and avoid
  duplicate echoes after HTTP failures. Invalid input remains local.
- Cover ordering, repeat submissions, malformed quoting, escaped text, and
  delayed success/error replies after a session switch. Update embedding-shell
  failure expectations to a plain echo without a pending execution block.
- Validation: 40 focused shell/embedding tests, broader WebUI contracts,
  operator parity, JavaScript syntax, and Markdown lint pass. Frontend quality
  review found no blocking issues; browser-rendered visual QA was not performed.

## 2026-11-07 — Fix the native service-deletion panic

- Native Windows CI reproduced a process-ending panic when lazy-loading the
  nonexistent `DeleteServiceW` entry point. Bind `DeleteService`, which takes
  only a service handle and has no ANSI/Unicode variants. Fix both immediate
  deletion and mark-for-deletion calls.
- Add native resolution checks for all SCM procedures and run them alongside
  the service handshake/cleanup fixture. The debug diagnostic jobs passed on
  Go 1.21 and Go 1.27; they were separate from the failing cleanup fixture.
- This is a reproduced cleanup-path crash matching the reported source-agent
  exit and retained remote service; the earlier pointer fix did not address it.
- The corrected binding passes native service cleanup. The subsequent identity
  assertions also pass, but Go's temporary executable removal exposed a fixture
  leak: the pipe-holder descendant remained alive. Track and reap both fixture
  descendant modes before returning from the test; production code is unchanged.
- Native Windows run `42376981376` is green: SCM export resolution, dedicated
  service handshake and cleanup, identity/process fixtures, and normal/debug
  diagnostics on Go 1.21 and Go 1.27 all pass. The user's remote environment
  still requires rebuilding the source agent with the corrected binding.

## 2026-11-07 — Separate Go debug agents (superseded design)

- Extend the same explicit debug selection to `spawn` and all three `lateral`
  methods across CLI, WebUI, REST, MCP, and AI. Local spawn and WMI/WinRM use
  the sibling debug executable; psexec stages only the separate server debug
  payload and writes a distinct target filename. Missing debug artifacts fail
  without normal-payload fallback. Source cleanup traces require a debug source.
- Pass the lateral target's requested debug state explicitly, including through
  WinRM detach-to-service, so inherited environment settings cannot enable or
  disable tracing contrary to the request. Cover both on/off startup selectors.
- Initially add per-command debug selection to CLI and WebUI shells and expose
  the boolean through REST, MCP, and AI tools. Select a separately built debug
  companion beside the source executable; missing companions fail explicitly.
- Gate diagnostics behind the `rmmdebug` build tag. Normal executables exclude
  the logger, runtime crash writer, and checkpoint strings. Debug build tools
  produce separately named full-agent ZIPs; normal lateral payload selection
  cannot select these debug artifacts.
- Record per-PID timestamped lifecycle, identity-boundary, and SCM cleanup
  checkpoints, including quiet cleanup helpers. Go 1.23+ captures runtime
  panic/fatal output; diagnostic events exclude arbitrary error text. Raw
  runtime output can contain sensitive values and is documented accordingly.
- Document build, companion placement, trace location, and runtime limits in
  `agent-debug.md`. Normal spawns do not inherit diagnostic opt-in.
- Cover API/tool flag validation, CLI/WebUI propagation and generation, build
  isolation, companion selection, secret-free event formatting, panic capture
  after deferred cleanup, and ordinary-exit records. Native Windows execution
  of the diagnostic variant remains pending.
- Validation: full `make check` and expanded `make go-test` pass, including both
  Go variants, Windows amd64/arm64 builds, and C compile checks. All 111 focused
  Python tests and 44 WebUI generator/shell tests pass; parity and lint pass.
  Inspection of actual Windows amd64 binaries confirms normal output omits
  the debug filename marker, SCM trace marker, and runtime crash writer while
  the separate debug output contains them.
- Pre-commit test review added native Windows diagnostic CI for Go 1.21 and
  Go 1.27, covering both build variants, profile paths, startup selectors, and
  crash capture. Supported Go runtimes must install the crash sink in the
  subprocess regression; unavailable capture can no longer bypass that check.
- Code and security reviews found no blockers. Test review's missing native
  diagnostic CI coverage is addressed; those Windows jobs remain pending until
  the pushed workflow runs. Local host vet and both architectures' normal/debug
  Windows test compilation pass.

## 2026-11-07 — Session card width

- Remove the reserved action-button column so live and archived session
  details use the full card width. Place actions in a separate bottom row,
  visible without hovering, and allow long metadata to wrap inside the card.
- CSS-only correction; stage1 and session behavior are unchanged.
- Validation: WebUI contracts and tests, changed-document lint, and diff
  whitespace checks passed. The redirect test required local loopback access.
  Headless Chrome fixtures at 200, 248, and 360 px showed no horizontal
  overflow or action overlap in live/archive cards, including long accounts.
  The connected application was not exercised.

## 2026-11-07 — Go process names and full WebUI accounts

- Register the running Go executable basename and expose `agent_process_name`
  alongside the PID in live/archive cards and console headers. Validate and
  refresh process metadata; retain it in workspace archives and restart records.
- Preserve full machine/domain account prefixes and wrap long sidebar accounts.
- Stage1 remains a separate launcher; existing agents need rebuilding to report
  process names. Native Windows and live browser validation remain pending.
- Validation: 17 registration tests, 17 workspace tests, six identity UI tests,
  full Go tests/vet, Windows amd64 cross-build, Python/JavaScript syntax,
  changed-document lint, operator parity, and WebUI contracts passed. The
  sandbox-blocked redirect regression passed with local loopback access.
- Code, security, test, and frontend reviews found no blocking issues.
- Pre-commit verification: full `make check`, workspace tests, Go tests/vet,
  and Windows amd64 cross-build passed with local test-listener access.

## 2026-11-07 — Go agent PID in session details

- Report the running Go agent PID during registration and expose `agent_pid`
  in session metadata. Repeated registrations refresh or clear the stored PID.
- Show known PIDs in live/archive session cards and console headers; refresh
  the live header on session updates. Older agents remain compatible.
- Add Go registration, HTTP/server validation, and WebUI rendering regressions.
- Existing Go deployments require a rebuilt agent to report their PID.
- Validation: 15 workspace/registration tests, five session identity UI tests,
  JavaScript syntax, WebUI contracts, operator parity, Go tests/vet, and Windows
  amd64 cross-build passed. Native Windows and live browser validation pending.

## 2026-11-07 — Explicit credential ID options

- Require `-i <cred_id>` for CLI and WebUI `make_token`, `spawnas`, `runas`,
  and `creds del` (standalone CLI uses `make-token`). Reject implicit IDs,
  missing/empty IDs, and conflicting standalone direct credentials before
  credential requests. API and MCP `cred_id` fields retain their contracts.
- Direct interactive credentials accept domainless usernames; quoted empty
  passwords and literal backslashes remain supported. Update help and docs.
- Validation: 38 CLI tests, 20 credential/API tests, 39 shell/routing tests,
  operator parity, JavaScript syntax, and changed-document lint passed.
  Full `make check` passed with local test-server access, including the
  previously sandbox-blocked redirect regression and repository lint.
- Code, frontend, security, and test reviews found no blocking issues.
  Live browser and native Windows execution were not performed.

## 2026-11-07 — Remove duplicate spawnas shell output

- Render the launch result through session events only; the HTTP response
  still supplies the registration status. Previously both paths printed the
  same session ID, PID, and identity after a single launch.
- This is a WebUI display change; agent execution is unchanged.
- Add a regression test covering one displayed result and registration status
  for both successful and unconfirmed registration.
- Validation: JavaScript syntax, all 28 shell completion tests, the full WebUI
  contract suite, operator parity, Markdown lint, and diff whitespace checks
  pass. Live browser validation is pending.

## 2026-11-07 — Consistent random Go deployment identities

- Use random 32-character hex session IDs for server-selected `spawn`,
  `spawnas`, and `lateral` deployments and the Go legacy fallback.
- Preserve registration correlation and existing session IDs; stage1 continues
  forwarding the ID chosen by the server.
- Update regression coverage for ID format, uniqueness, and collision handling.
- Validation: full Go tests, Windows amd64/arm64 cross-builds, MinGW launcher
  and service builds, Go vet, 126 deployment tests, Python syntax checks,
  operator parity, WebUI contracts, and Markdown/YAML lint pass. Native
  Windows runtime validation remains pending.

## 2026-11-07 — Normalize single-quoted arguments in Go CMD dispatch

- Restore the CMD single-quote convenience missing from the Go agent while
  preserving literal apostrophes and existing double-quoted text. PowerShell
  dispatch is unchanged.
- Add host-runnable normalization and dispatch tests plus native Windows
  regressions for single-quoted arguments and script paths.
- Add `make check-agent-commands` to `make check`; `make go-test` also includes
  the host unit tests through its existing package test command.
- Validation: focused unit tests, `make go-test`, Windows test cross-compilation,
  and changed-document Markdown lint pass. Native Windows execution of these
  additional single-quote cases remains pending.

## 2026-11-07 — Preserve quotes in Go Windows CMD commands

- Windows `newCommand` supplies an explicit `/d /s /c` command tail for
  ordinary CMD invocations, preserving embedded quotes instead of applying
  Go's incompatible backslash escaping. Stage1 is unrelated to this path.
- Added harmless Windows runtime regressions for quoted arguments, script
  paths containing spaces, and shell operators.
- Windows CI now selects the new CMD runtime regressions explicitly.
- Validation: `make go-test` passed (host tests, Windows amd64/arm64 builds,
  and MinGW C launcher/service builds); Windows amd64 tests cross-compiled.
  Native Windows runtime validation remains pending CI execution.

For current runtime behavior, use the [documentation wiki](README.md) and its
[architecture overview](architecture.md). This file remains the chronological
implementation log.

> Living document — update at the end of every work session.  
> Claude reads this via `/catchup` (`/.claude/commands/catchup.md`).

Current AI behavior is documented in [Playbook execution](web-ai-skills.md).
Older entries about automatic skill selection, preparation gates, optional
Exegol, or a direct AI fallback are historical and superseded by the explicit
playbook runtime. They are retained as implementation history, not setup advice.

## Current Status

### 2026-11-07 — Compact session identity labels

- Show account and hostname separately in live/archive lists and console headers.
  Shorten matching local hostname prefixes to .\ while preserving domain and
  service account authorities. Keep full identities in escaped tooltips and data.
- Add truncation for long account/host rows and wrap console details. Add
  regressions for local, domain, service, legacy, missing, and hostile values.
- Validation: identity and live/archive rendering tests, WebUI contracts,
  operator parity, JavaScript syntax, lint, and whitespace checks pass. Code
  review found no blockers; visual browser validation remains pending.

### 2026-11-07 — Report process identity in WebUI session labels

- Register Go agents with processUserIdentity rather than inherited USERNAME or
  USER environment values. The WebUI label now uses the same process account as
  /uid, so spawnas children do not retain the parent's displayed username.
- Add registration-contract coverage and a native Windows regression with
  deliberately incorrect inherited username/domain values. Include it in CI.
- Document the account-versus-hostname label and the rebuild/redeploy requirement
  for agents that already report stale environment metadata.
- Validation: make go-test, host race tests and vet, Windows amd64/arm64 test
  cross-compilation, lint, and whitespace checks pass. Native Windows execution
  of the new inherited environment regression remains pending.

### 2026-11-07 — Keep agent builds out of the source checkout

- Build from a disposable per-request source snapshot under the artifact
  directory. `_build_go_agent_from_source` writes generated service embeds only
  into that snapshot, preserving tracked placeholders and source files.
- Remove the shared embed lock; concurrent architectures have independent
  compilation inputs. Clean up scratch sources on success, failure, and timeout.
- Update build isolation regressions to verify the compiled embed, unchanged
  sources, cleanup, and parallel compilation. Document the one-time cleanup
  needed when upgrading a checkout already dirtied by the previous builder.
- Reject build storage inside the source tree before creating files, avoiding
  recursive snapshots. Full repository checks and deployment regressions pass.
  A real Windows amd64 build produced a valid executable with every source file
  unchanged and no scratch sources left behind.
- Verification found and fixed inherited read-only directory permissions on the
  snapshot. Only the scratch build root becomes writable; the source mode and
  tracked placeholder stay unchanged. The new regression failed before the fix.
- Document exact one-time restore/pull/restart steps, stopping old builds during
  upgrade, and the scratch-directory residue possible after forced termination.
- Verification: full repository checks pass. Real staged and stageless Windows
  amd64 builds both produce executable artifacts, leave all source bytes
  unchanged, and remove their scratch trees. The read-only regression passes
  after the permissions fix.

### 2026-11-07 — Bound waits to the requested process

- Generate staged PowerShell wrappers with Start-Process -PassThru followed by
  the returned process's WaitForExit. Wait for stage1 rather than the long-lived
  agent it launches, and read the launcher exit code only after it exits.
- Poll the requested runas process on every output-drain iteration. After its
  exit, drain only the queued-byte snapshot; continuous descendant output
  cannot extend the wait or turn a completed command into a deadline failure.
- Add generated-artifact and native descendant-output regressions. Native
  Windows runtime execution remains pending on this macOS host.
- Extract the shared lifecycle into runas_output.go so the always-readable pipe
  regression runs on the host. It passed 100 race-enabled repetitions. Full
  repository checks, host race tests and vet, and Windows amd64/arm64 test
  cross-compilation pass. Include the new regression in native Windows CI.

### 2026-11-07 — One process creation API per command

- Standard spawn invokes CreateProcessA once, regardless of an active make_token.
  Preserve diagnostics and report unpropagated thread credentials through the
  existing identity_degraded field. Do not enable privileges or try other APIs.
- `spawnWithLogonDetached` starts spawnas through CreateProcessWithLogonW;
  runas calls `runWithPipesLogonW` directly. Remove the process creation cascades,
  interactive token acquisition, token duplication, and privilege adjustment.
  Return errors without launching under a different identity.
- Add host tests for single-attempt dispatch and sanitized errors. Extend native
  Windows fixtures to require CreateProcessA with an active token and verify
  spawnas/runas logon failures never fall back. Update Windows CI selection.
- Review fixes: `collectRunasOutput` preserves the 120-second runas deadline,
  propagates nonzero child exits, and avoids waiting for descendants to close
  inherited pipes. Correct SECURITY_ATTRIBUTES sizing on 64-bit Windows and
  validate UTF-16 credential inputs with a NULL domain for domainless UPNs.
  Add native output, exit, timeout, pipe-lifetime, and credential encoding tests.
- Validation: full host Go race tests, host go vet, Windows amd64/arm64 test
  cross-compilation, and diff whitespace checks pass. Windows-target go vet
  reports unsafe.Pointer warnings in unchanged PE loader, WMI, and WSMan files.
  Native Windows runtime fixtures were compiled but not executed on this host.
- Final review validation: repository Python/API/UI suites and operator parity
  pass, as do Markdown/YAML lint, make go-test, host race tests, and host vet.
  Fixed the CI selector's YAML line length before committing. No runtime logs
  or generated agent executables are included in the commits.

### 2026-11-07 — PsExec lifecycle review fixes

- Preserve the typed UTF-16 hostname pointer until `OpenSCManagerW.Call` in
  both service creation and deletion. Converting it to a stored `uintptr`
  beforehand lost Go's native-call pointer lifetime guarantees. This fixes a
  cleanup crash candidate; the reported source-agent exit is not yet reproduced.
- Pointer fix validation: host Go tests and vet pass; Windows amd64/arm64 test
  binaries cross-compile. Native Windows cleanup/crash validation remains pending.
- Publish and retain exact service/binary cleanup authority as soon as SCM
  acknowledges the start. `awaitLateralResult` preserves that acknowledgment
  when the command deadline expires and prefers an already completed result.
- `lateralMoveWithProgress` publishes progress before waiting. `launcherFailure`
  distinguishes a stopped, failed worker from a running or unreachable service:
  stopped failures permit cleanup and report deployment failure to the operator.
- Retain deployment names in failed-worker results and retry owned cleanup even
  without registration. Reserve beacon delivery and response time within the
  server timeout. Remove the duplicate post-wait ownership write so successful
  cleanup cannot be undone by a stale timeout acknowledgment.
- Bound C console diagnostics without concatenating an ANSI temp path into a
  fixed buffer, and size the launcher command line for a 128-character session.
- Add regressions for deadline results and typed worker failures. Native Windows
  runtime validation remains required.
- Validation: full host Go tests, `go vet ./...`, Windows amd64/arm64 test
  cross-compilation, and `git diff --check` pass. Host tests required permission
  to open localhost listeners outside the restricted sandbox.
- Final validation also covers the Python failed-worker cleanup and reserved
  timeout-budget regressions, full repository checks, and both C compile checks.
- Serialize the shared service embed through Go compilation so concurrent
  amd64/arm64 builds cannot embed another target's service. Cover both
  architectures in the concurrent build regression.

### 2026-11-07 — Dedicated PsExec service host and caller cleanup

- Keep the normal C/Go stage1 launchers free of SCM handling. Add a separate
  compact C service host that runs linked stage1 code on a native worker thread.
  Build and embed it independently as lateral-service.bin, including stageless
  agent builds; no Go standalone fallback or stale service image is substituted.
- The caller passes its listener URL and staging/session IDs, waits for successful
  service completion, deletes the temporary service and host binary, and reports
  the result. Sharing errors receive a bounded retry. Keep exact-artifact cleanup
  authority only when immediate cleanup is pending; retain the server retry path.
- Add service completion/ownership/build-isolation regressions and native Windows
  CI checks for SCM imports, service handshake, and caller-side artifact deletion.
- Review pass: aligned stale comments with the caller-owned cleanup flow (embed,
  psexec move, cleanup retry, service host), converted the service-host build
  timeout into a clean build error like the stage1 build, and normalized the
  Makefile recipe and placeholder test naming. `make go-test` (host tests,
  amd64/arm64 Windows cross-builds, stage1 and lateral-service C compile checks),
  `make check-agent-deployment`, `make check-parity`, and `make lint` pass.
  Native Windows runtime execution remains pending; the windows-agent-identity
  CI workflow builds the service host with MSVC and runs the SCM handshake and
  import-boundary checks.

### 2026-11-06 — Preserve spawn fallback diagnostics

- Return every attempted method's success or numeric Windows error and message,
  even when a later fallback succeeds. Add process identity, active token type,
  credential availability, creation flags, and read-only privilege snapshots.
- Send diagnostics only in the normal command result, not the agent log. Do not
  include passwords, alternate credential values, token handles, or raw errors.
  The API validates and projects known fields; WebUI escapes failure details.
- Regression checks cover wrapped Windows errors, successful fallback, malformed
  diagnostic payloads, and HTML escaping. `make go-test check` passes; native
  Windows tests compile for amd64 and arm64 but have not been executed here.
- The original run's discarded errors cannot be recovered. A fresh spawn with a
  rebuilt agent is needed to identify the failures on the affected host.

### 2026-11-06 — Remove deployment response probes

- Confirm spawn, spawnas, and lateral deployment through the expected session's
  registration under the source workspace. Remove automatic echo probes; no
  replacement internal ping or agent capability is needed.
- Keep `verified` as a compatibility alias for registration; omit response-probe
  fields and remove their CLI/WebUI display. Accept legacy verify_timeout options
  without sending or waiting for probe commands.
- Regressions assert that spawn queues only its launch request and lateral
  queues only launch and existing artifact cleanup, with no target probe.

### 2026-11-06 — Fix identity review findings

- Explicit rev2self now checks the OS result, closes and clears the operator
  token, and cannot be undone by later restoration helpers. Token replacement
  reuses the original thread lock. Worker impersonation is cleared on exit.
- Callback capture/revert/restore failures are terminal: block later network
  requests, operator commands, and spawn attempts; exit the main loop. Keep
  threads with uncertain impersonation pinned until their goroutine exits.
- Test the production spawn selector, permanent Windows revocation, logon-session
  restoration, and a local proxy Negotiate challenge. Add Windows identity CI.
  Native Windows runtime and successful integrated-proxy validation remain
  pending; netonly process credentials remain a separate documented boundary.
- Host Go tests, Windows cross-builds, project regression checks, and lint pass.
  Windows identity test binaries compile for amd64 and arm64. The new native
  suite also launches a short-lived detached fixture; it never starts a beacon.

### 2026-11-06 — Guard all Go server requests against thread impersonation

- Replace the result-only global-state guard with actual calling-thread token
  capture and checked RevertToSelf at the shared request boundary. Pin the
  goroutine to its OS thread until response-body close and token restoration.
- Block requests when capture/revert fails, return restoration failures, and
  preserve explicit rev2self without reactivating a retained token.
- Add success/failure isolation tests and a native Windows thread-token smoke
  test. Document inherited process-token and native plugin boundaries; neither
  is removed by reverting the calling thread.
- Validation: `make go-test` passes; the Windows test binaries compile for
  amd64 and arm64. The native thread-token smoke test and real proxy handshake
  have not been executed on Windows.

### 2026-11-06 — Ordered detached spawn fallback

- Try CreateProcessAsUser, CreateProcessWithTokenW, CreateProcessWithLogonW
  (netonly), then CreateProcessA. Stop after the first successful launch.
- Retain successful make_token credentials in memory for the logon fallback and
  clear references on explicit rev2self. Never include them in child arguments,
  environment, logs, or method diagnostics.
- Report the successful method and identity downgrade through the API and WebUI.
  Registration verification remains separate from network identity fidelity.
- Add ordering, early-stop, failure, API metadata, and warning regressions.
  `make go-test check` passes, including both Windows cross-builds. Native
  Windows execution remains outstanding.

### 2026-11-06 — Apply active network token to detached spawn

- Apply the active make_token token after detached process configuration when
  spawning a second Go agent. Restore parent thread impersonation after process
  creation on success or failure. Keep netonly semantics and report creation
  failures. The newer ordered-fallback behavior is documented above.
- Document the distinction from spawnas, inherited-token display limitations,
  and the need to rebuild deployed agents. Native Windows validation remains
  outstanding.
- Validation: `make go-test` passes host Go tests, Windows amd64/arm64
  cross-builds, TUN tests, and the C stage1 compile check.

### 2026-11-06 — Complete credential command audit

- Parse interactive CLI credential arguments once, preserving spaces, literal
  backslashes, and empty passwords; reject extra arguments and malformed quoting.
  Add CLI subcommand completion.
- Preserve corrupt credential files, validate stored records, report unavailable
  storage with HTTP 503, and write new credential files with mode 0600.
- Add regressions for workspace isolation, exact password preservation, deletion,
  file permissions, corrupt-store preservation, and CLI parsing. Password storage
  remains plaintext; shell history behavior is unchanged.

### 2026-11-06 — Fix credential creation routing and list response handling

- Match POST `/api/v1/creds` against its single path component, fixing the 404
  returned for credential creation. Keep workspace authentication required.
- Read the store's `creds` array and `label` fields in WebUI and CLI lists.
- Add real path parsing and store round-trip regressions for add/list/delete,
  plus authentication and WebUI list rendering checks. Include route tests in
  `make check-agent-deployment`.

### 2026-11-06 — Repair lateral method completion

- Show the supported lateral methods in the dropdown, filter by prefix, and
  reset selection when entering the submenu. Insert one space after selection
  and show the host argument hint. Exclude host input from history completion.
- Add keyboard, click, submenu, and host preservation regressions; all 26 shell
  completion tests pass, along with JavaScript syntax validation.

### 2026-11-06 — Accept stored or direct identity credentials

- Support credential IDs and direct identity/password arguments for WebUI and
  interactive CLI make_token, spawnas, and runas. Direct runas identities require
  a domain separator to distinguish passwords from command arguments.
- Resolve make_token credential IDs within the authenticated workspace in the
  API; expose the optional ID in the API client, MCP tool, and web AI schema.
- Update help and completion hints; cover both WebUI forms and workspace-scoped
  API credential resolution, including missing entries and missing workspace auth.
- Validation: syntax checks, AI tests, WebUI contracts, CLI tests, identity API
  tests, and operator parity pass. No native Windows execution was performed.

### 2026-11-06 — Repair credential commands and completion

- Bind parsed arguments used by credential and identity command handlers;
  split domain-qualified credential identities for the API and reject extra
  arguments for credential operations.
- Complete credential subcommands in the menu and show required argument hints.
  Exclude credential arguments from history-based completion. Add regressions for
  list/add/delete requests, quoted and empty passwords, validation, and completion.

### 2026-11-06 — Readable WebUI spawn results

- Replace the `/spawn` JSON dump with an escaped text summary of the session,
  parent, PID, host, registration, and response checks. Preserve the full API
  response in a collapsed native details element.
- Distinguish unchecked registration from failed registration. Add rendering
  regressions to `make check-web-contracts`. Rendering and session-routing
  tests, JavaScript syntax validation, and operator parity pass. Browser visual
  validation remains outstanding.

### 2026-11-06 — Fix staged (stage1) manual deployment flow

The staged ZIP delivery (`build_go_agent` default) only worked when the
launcher ran elevated within 10 minutes of the build — both constraints were
undocumented, so a manual `run-stage1.ps1` on a target silently never
launched the Go agent. Fixed end to end:

- **Staging TTL**: staged builds now register their staging entry with a
  dedicated 24-hour TTL (`STAGING_BUILD_TTL_SECONDS`), matching what the
  ZIP README and `docs/staged-deployment.md` always promised. The psexec
  lateral flow keeps the short 600-second TTL. `create_staging` takes a
  `ttl_seconds` parameter.
- **No elevation required**: the C stage1 and the Go stage1 fallback write
  the decoded agent to the account's temp directory
  (`%TEMP%\minimal-rmm-agent.exe`) instead of
  `%SystemRoot%\System32`, so a manual launcher run works from a
  non-administrator PowerShell. The psexec path (SYSTEM) is unaffected.
- **HTTP status check in the C stage1**: a 404 from an unknown, consumed,
  or expired staging entry is now reported as
  `stage1 failed: stage2 download failed: HTTP 404 …` instead of being
  decoded as the payload and failing the MZ check with a misleading error.
- **Operator visibility**: new `GET /api/v1/agent/go/stage/{staging_id}`
  endpoint backed by `RMMServer.staging_info()` surfaces the launcher
  status line, fetch state, and expiry for staged builds (previously only
  the lateral-move flow could read it). Exposed consistently as CLI
  `agent go-stage <staging_id>` and MCP/web-AI tool `stage_status`;
  `scripts/check_operator_parity.py` updated (66 tools).
- **Test hygiene**: build tests (`test_deployment_artifacts`,
  `test_agent_workspace_binding`) ran against the real `agent-go` tree and
  overwrote the repository's embedded `stage1.bin` placeholder with stub
  bytes — any agent built afterwards would embed a garbage launcher for
  psexec. They now build against an isolated minimal agent-go skeleton.
- Status lines from the C stage1 now carry the `stage1 ok:` /
  `stage1 failed:` prefixes, matching the Go stage1 and server tests.
- Docs updated: `docs/staged-deployment.md` (status endpoint, temp path,
  in-memory caveat), `docs/go-agent.md`, `docs/mcp-parity.md`, `README.md`
  API table. Validation: full Python suite (709 tests; one pre-existing
  unrelated `test_rmm_settings` redaction failure also present on HEAD),
  host Go tests, `make check-parity`, C stage1 compile-checked by
  `make check` when MinGW is available.

### 2026-11-06 — Shell feedback, failed-command recall, and Go session labels

- Render identity results only through session events to avoid duplicate API
  response output for uid, make_token, and rev2self. Save submitted shell input
  before validation and requests so failed attempts can be recalled and edited.
- Keep server-reserved deployment IDs and registration correlation while using
  the Go prefix for newly spawned and laterally deployed Go agents.
- Add browser regressions for duplicate identity output and failure history,
  and server regressions for Go ID format, uniqueness, and collision rejection.
- Explain local Windows worker creation and privilege-error semantics in
  `docs/go-agent.md`; no token or remote-execution changes are included.

### 2026-11-06 — Restrict cleanup ownership and report failures

- Require an exact in-memory record of acknowledged deployment artifacts before
  the source agent accepts cleanup. Match the request's host, session, basename,
  and shared deployment suffix; reject arbitrary names and fail closed after
  source restarts or lost acknowledgments.
- Preserve service lookup errors except service-not-found, and return partial
  deletion failures instead of reporting success. Source and server reject
  empty, failed, or unexpected cleanup responses. Keep ownership on failure
  for retries; release it after success.
- Add Go ownership/error regression tests and server response regressions.
  Host Go tests and 32 lateral server tests pass. Native Windows lifecycle
  validation remains outstanding.
- Pre-commit validation: full `make check`, `make go-test` (Windows amd64/arm64
  cross-builds and TUN tests), and host `go test -buildvcs=false ./...` pass.
  Update deployment verification fixtures to initialize staging without local
  build dependencies, and account for both compiler outputs per staged build
  in artifact isolation assertions.

### 2026-11-06 — Public status request body limits

- Reject missing, malformed, zero, negative, and oversized status body lengths
  before reading the public request stream. In particular, negative lengths
  must never reach an unbounded `read(-1)` call.
- `tests/test_public_status_body_limits.py` covers rejection without reading
  the stream or recording a status. Its test class and test method exercise
  the existing HTTP handler; no deployment actions are performed.

### 2026-11-06 — Two-stage psexec launcher, listener staging, native WMI/WinRM

- Replaced the naïve psexec module with a RemCom-faithful two-stage flow: the
  agent embeds a compact **stage1 launcher** (`agent-go/stage1/`, `go:embed
  stage1.bin`, built by `build_go_agent` before the agent compile) and extracts
  it at runtime — the way RemCom extracts its service from itself. stage1 is a
  proper Windows service that carries no beacon secret: its only capability is
  the staging identifier on its command line.
- Added **staging management on the listener**: `lateral_move(psexec)` stages
  the newest Windows agent build in a single-use, TTL-bounded (600 s) entry;
  `GET /tools/stage/<id>` serves the payload masked with a SHA-256 counter
  keystream keyed by the id, so no executable file is ever downloaded from the
  server; `POST /tools/stage/<id>` records stage1's one status line, surfaced
  as `stage_status`. Routes are capability-authenticated on the beacon listener
  without a beacon token. Missing builds answer
  `agent_payload_unavailable` (503).
- stage1 decodes the payload in memory, verifies the `MZ` header, installs the
  agent as a plain visible process with `--lateral-session`, reports, and
  stops. After the target registers, the server sends
  **`__LATERAL_CLEANUP__`** with the deployment names from the handshake
  (`service=… binary=…`); the first agent removes the stage1 service and the
  launcher binary from `ADMIN$` under the active `make_token` identity,
  reporting each outcome honestly.
- Replaced `wmic.exe`/PowerShell in **wmiexec** with a native COM/DCOM chain
  (`wmi_windows.go`): WbemLocator → remote `ConnectServer` →
  `CoSetProxyBlanket` (packet privacy) → `Win32_Process.Create` via
  `GetObject`/`GetMethod`/`SpawnInstance`/`Put`/`ExecMethod` with provider
  `ReturnValue` validation. Removed the dead PowerShell helpers.
- Replaced `winrs.exe`/`wmic.exe` in **winrm** with the native `WsmSvc.dll`
  WSMan client (`wsman_windows.go`): `WSManInitialize` → `CreateSession` →
  `CreateShell` → `RunShellCommand` → receive until the command Done state →
  close. The remote command runs the agent with the new `--lateral-detach`
  mode, which re-registers itself as a local SCM service and exits so the
  agent escapes the WinRM shell job object.
- Docs updated: `docs/go-agent.md` (stage1/staging/cleanup architecture,
  native module table), README (REST, staging routes, beacon tokens).
- Validation: `go test ./...` + Windows/Linux cross-builds pass; stage1 mask
  round-trip and argument tests pass; 35 server tests (staging store,
  single-use fetch, status lifecycle, cleanup ordering, handshake regexes,
  `agent_payload_unavailable`) pass; `make test`, `check-parity`,
  `check-cli`, `check-web-contracts`, and Markdown lint pass. Per the
  supported-platform policy, none of this is native Windows runtime
  validation: the COM/DCOM chain, WSMan calls, SCM flow, and stage1 service
  lifecycle remain to be exercised on real hosts.

### 2026-11-06 — Remove the redundant SMB command-wrapper method

- Remove `smbexec` from the Go agent, API validation, CLI/MCP/AI contracts,
  WebUI help/completion, and current operator documentation. Earlier progress
  entries describing that method are historical and superseded by this removal.
- Delete the command-wrapper service branch and its special SCM timeout handling.
  Keep the native SCM service lifecycle required by `psexec`; failed service
  starts remain errors. Registration is still required for deployment success.
- Add rejection regressions so removed methods cannot reach command dispatch.

### 2026-11-06 — Unique lateral deployment resource names

- Add a shared 128-bit cryptographic random suffix to the service name and
  staged executable basename for every deployment. Preserve identifiable
  prefixes and abort before staging if random generation fails.
- Carry the generated service name to the target through validated startup
  arguments and use it for both service registration calls. Preserve workspace
  inheritance and compatibility with existing startup arguments.
- Add tests for associated names, uniqueness, entropy failure, startup round
  trips, invalid service names, and duplicate flags. Windows amd64/arm64 builds
  and Windows test compilation pass; native Windows execution remains untested.

### 2026-11-06 — PsExec/RemCom implementation audit

- Correct the RemCom terminology: the Go `psexec` method is native SMB/SCM
  deployment of the agent itself as a demand-start service, not a RemCom port.
  Document source locations, HTTP beacon behavior, LocalSystem target identity,
  delayed service deletion, retained executable, and native-test coverage limits.
- Remaining review findings: fixed service/binary name collisions, hardcoded
  remote Windows directory, ignored DeleteService errors, and dispatcher errors
  collapsed into the interactive-start fallback. No runtime fixes in this audit.

### 2026-11-06 — Windows enrollment and authoritative deployment verification

- Declare managed agents Windows-only in repository instructions and public docs;
  restrict build API, CLI, MCP/AI, and WebUI targets to Windows amd64/arm64.
- Embed workspace ownership in configured Go/PowerShell artifacts and registration.
  Authenticated workspace scope wins; unknown IDs and ownership changes are rejected.
  Spawn and lateral deployment carry the source owner and a server-selected ID.
- Require the expected new registration for deployment success. Lost launch
  acknowledgments remain inconclusive until registration is checked. Unique probes
  with exact output matching establish command responsiveness; unrelated output
  cannot set `verified: true`. Skipped checks report acceptance only.
- Classify SMB command-wrapper handshake timeouts as inconclusive. Validate CIM
  provider ReturnValue and process ID independently of the shell exit status.
- Make Go tests safe on Windows without live lateral or credential operations;
  add queue/registration/result integration tests with simulated beacons.
- Bind all PowerShell WebUI output modes and isolate pending output by connection.
  Native Windows service/SCM/WMI/WinRM runtime validation remains outstanding.
- Validation: `make check` passes, including 88 deployment/enrollment Python
  regressions, 29 CLI tests, and the WebUI suites. Full host Go tests, Windows
  amd64/arm64 builds, Windows test compilation, and PowerShell syntax pass.
  Full Python discovery: 691/692 pass; the settings restart/reset test fails
  identically using unchanged HEAD files in a temporary baseline directory.
  Independent code/security and frontend/test review findings were resolved.

### 2026-11-06 — Operator review corrections

- Preserve visible plaintext password commands and CLI/WebUI history per operator
  preference. Align interactive quoting, literal backslashes, and empty passwords
  across CLI and WebUI; malformed quotes never reach the agent.
- Add session-ID completion for CLI `/spawn` and method completion for `/lateral`
  in both CLI completers and the WebUI.
- Size workspace proxy waits from requested execution and verification budgets.
  Forward fractional lateral execution timeouts to the agent worker.
- Preserve `rev2self` agent failure results across REST, MCP, CLI, and WebUI.
- Fix Windows service status calls to use the registered status handle and
  synchronize stop callback access. Windows runtime validation remains required.
- Add regression tests for parsing/history, completion, real workspace HTTP
  dispatch budgets, timeout forwarding, and failure propagation.
- Validation: `make check` passed using the configured Python interpreter;
  all Go agent tests passed with a temporary build cache. Windows amd64 and
  Linux amd64 cross-builds and Windows test compilation passed. The 39 focused
  identity, lateral, spawn, and workspace-timeout Python tests passed. Local
  HTTP socket tests required execution outside the default sandbox.

### 2026-11-06 — Add `__LATERAL__` and `__UID__`; make_token credentials as parameters

- Implemented `/lateral` for the Go agent: `__LATERAL__` stages the agent's
  own binary on `\\host\ADMIN$\System32` and starts it through psexec
  (RemCom/PsExec SCM technique — the agent is now service-aware via
  `StartServiceCtrlDispatcher`), smbexec (`cmd.exe /Q /c` service wrapper),
  wmiexec (`wmic process call create` with PowerShell CIM fallback), or
  winrm (`winrs` wrapping a remote `wmic process call create` so the agent
  escapes the WinRM job object). The move runs in a bounded
  `--lateral-child` process inheriting the active `make_token` identity, so
  the command loop is never blocked and alternate credentials govern SMB,
  SCM, WMI, and WinRM authentication. The target copy registers under a
  fresh `<parent>-lateral-<unix-nano>` session ID passed as
  `--lateral-session`; it needs an agent binary built with embedded
  connection settings.
- Implemented `/uid`: `__UID__` reports `agent user:` (process token
  account) and `network identity:` (active make_token identity or none) so
  operators can verify make_token and rev2self.
- `make_token` credentials are now passed as explicit parameters on every
  surface (CLI `make-token <identity> <password>` and
  `/make_token <identity> <password>`, WebUI `/make_token <identity>
  <password>`, MCP `make_token(password=…)`); the masked `getpass` prompt,
  `--password-file`, and the WebUI inline password form were removed per
  operator decision. The server still records only the identity label in
  operator events.
- Operator parity for both commands: `POST /api/v1/sessions/{id}/lateral`
  and `…/uid`, CLI subcommands + interactive commands, WebUI shell
  commands, MCP `lateral_move` and `session_uid` tools, parity registry
  (60 tools, 11 shell verbs).
- Docs updated: README (REST/beacon/CLI/MCP tables), `docs/go-agent.md`
  (lateral execution model, module table, requirements; uid contract),
  `docs/mcp-parity.md`, `docs/web-shell-completion.md`, and the dispatch AI
  skill.
- Validation: `go test ./...` plus Windows/Linux cross-builds pass; new
  `tests/test_lateral_move.py` (flow, routing, handshake regex) and
  `agent-go/lateral_test.go` (payload validation, session ID tags, uid
  contract, Windows-only enforcement) pass; CLI dispatch tests for
  `/make_token` (parameters), `/lateral`, and `/uid` pass; WebUI fixture
  tests for the three commands pass (completion count 13); `make test`,
  `check-parity`, and Markdown lint pass. Live Windows behavior of every
  lateral module, the service dispatcher, and `CreateProcessAsUser`
  privileges remain unverified on real hosts.

### 2026-11-06 — Add `__MAKE_TOKEN__` / `__REV2SELF__` network identity commands

- Implemented `runas /netonly` style identity switching for the Go agent:
  `__MAKE_TOKEN__` calls `LogonUserW` with `LOGON32_LOGON_NEW_CREDENTIALS`
  (the logon type behind `runas /netonly`), stores the cloned token, and
  applies it to subsequent operator command children via Go's
  `SysProcAttr.Token` (`CreateProcessAsUser`). `__REV2SELF__` closes the
  token; both are idempotent/replacing. No injection into host processes.
- Credentials travel as a JSON body on the beacon command (like `__EXFIL__`);
  the agent never logs them and the server records only the `DOMAIN\user`
  label in operator events. Documented that this logon type does not
  validate credentials, so success does not prove the password is correct.
- Operator parity: `POST /api/v1/sessions/{id}/make_token` and `…/rev2self`,
  CLI `make-token` / `rev2self` subcommands plus interactive `/make_token`
  and `/rev2self`, WebUI `/make_token` and `/rev2self` shell commands, MCP
  `make_token` / `rev2self` tools, parity registry. Credentials are passed
  as explicit parameters on every surface (see the lateral/uid entry above:
  the interactive prompts were removed per operator decision).
- Docs updated: README (REST/beacon/CLI/MCP tables), `docs/go-agent.md`
  (identity contract, result prefixes, privilege caveat),
  `docs/mcp-parity.md`, `docs/web-shell-completion.md`, and the dispatch AI
  skill.
- Validation: `go test ./...` plus Windows/Linux cross-builds pass; new
  `tests/test_make_token.py` (flow, routing, secret redaction) and
  `agent-go/make_token_test.go` pass; CLI interactive dispatch tests
  (getpass mocked) and WebUI fixture tests (masked form, history exclusion,
  completion count 11) pass; `make test`, `check-parity`, and Markdown lint
  pass. Live Windows behavior of the token and `CreateProcessAsUser`
  privileges remain unverified on a real host.

### 2026-11-06 — Add `__SPAWN__` detached second-agent command

- Rejected the injection design: the Go agent is never hidden inside another
  process such as `notepad.exe`. `__SPAWN__` starts a separate, visible agent
  process that is easier to audit and debug.
- Agent side (`agent-go/spawn.go`): `__SPAWN__` re-executes the agent's own
  binary with `exec.Command` (not `newCommand`, so the child is not bound to
  the parent context), detached standard streams (null device), a fresh
  beacon-token-safe `RMM_SESSION_ID` that overrides any inherited identity,
  pinned connection settings, its own log file, and Windows
  `CREATE_NEW_PROCESS_GROUP | DETACHED_PROCESS` / Unix `Setsid` detachment.
  The command returns `spawned session=<id> pid=<pid>` immediately; a
  background goroutine reaps the child.
- Server side: `RMMServer.spawn_session` sends `__SPAWN__`, waits for the new
  session to register, then runs `echo rmm-spawn-verify` on both sessions and
  reports `registered`, `parent_responsive`, `spawned_responsive`, and
  `verified`. PowerShell sessions are rejected with
  `agent_type_unsupported`. New endpoint
  `POST /api/v1/sessions/{id}/spawn`.
- Operator parity: CLI `spawn` subcommand + interactive `/spawn`, WebUI
  `/spawn` shell command, MCP `spawn_session` tool, shared AI tool schema,
  and `scripts/check_operator_parity.py` registry updated.
- Docs updated: README (REST/CLI/MCP tables, beacon command table),
  `docs/go-agent.md` (spawn contract), `docs/mcp-parity.md`,
  `docs/web-shell-completion.md`, and the deployment/dispatch AI skills now
  point to `spawn_session` as the established in-band launch mechanism.
- Validation: `go test ./...` plus Windows/Linux cross-builds pass; new
  `tests/test_spawn_session.py` (flow + routing) and spawn CLI dispatch tests
  pass; `make test`, `check-parity`, `check-cli`, `check-web-contracts`
  (completion count updated to 9), and Markdown lint all pass. Live Windows
  coexistence of the detached child remains unverified on a real host.

### 2026-11-06 — Review foreground agent deployment

- Confirmed synchronous command execution in both agents and foreground
  generated launchers. Starting a second agent through this path can block
  polling indefinitely; this does not prove termination of the first process.
- Identified inherited `RMM_SESSION_ID` reuse when generated launchers omit
  an empty configured identity. Runtime behavior remains unchanged.
- Added deployment and dispatch reference constraints for independent process
  lifetime, standard streams, fresh identity, and verification of both sessions.
  Production AI requires the reference in its explicit playbook.
- No target processes were started. Live Windows reproduction and a runtime
  fix remain outstanding.
- Validation: 24 existing deployment/artifact/Go configuration tests passed;
  Markdown lint passed for the four changed documents. These checks do not
  exercise process coexistence or foreground blocking on Windows.

### 2026-11-06 — Preserve pending MCP connection status

- Fixed the WebUI connection monitor discarding valid HTTP 202 runtime
  snapshots and reporting that the workspace did not respond. HTTP 503
  snapshots now retain the runtime's MCP status and diagnostic error.
- Added UI regressions for checking, starting, failed, and missing snapshots.
  Live endpoint connectivity remains unverified.

### 2026-11-06 — Inspect AI operations from the WebUI

- Added an Operation details dialog for AI jobs with a persisted activity
  timeline, progress, timing, and bounded exception diagnostics, including
  nested exception groups.
- Tool arguments and returned output are available through explicit, paged
  evidence reads scoped to the authenticated job owner. Metadata exports
  exclude raw operational evidence. Historical jobs display only retained data.
- A received tool response does not establish remote command success. Missing
  responses remain uncertain; inspecting details never retries an operation.
- See [Background AI jobs](ai-background-jobs.md) for retention, evidence
  access, and the distinction between job status and execution outcome.
- Validation: full `make check` passed, including Python regressions, UI
  workflow tests, operator parity, syntax, and Markdown/YAML lint. Dialog,
  reconnect, and authentication-reset UI regressions passed after final edits.
  Live browser visual QA and deployed Exegol execution were not performed.

Follow-up review reproduced two activity-inspection defects: tool responses
arriving after Stop could lose their evidence references, and live polling
could replace pending evidence-load controls. The fixes retain late observations
without restarting stopped work and preserve evidence loading/error state across
refreshes, with deterministic regression coverage.

### 2026-11-05 — Update retained skill references and metadata

- Updated default metadata for deployment, BloodHound, pivot, lateral movement,
  NetExec, and Windows reconnaissance/profile references. Added NetExec share
  enumeration guidance and an rclone transfer reference.
- Aligned the legacy catalog regression with NetExec's changed default flag.
  These are reference/catalog changes: production AI still loads only the
  explicitly supplied playbook, regardless of these default flags.
- Markdown validation covers all changed skill files. No target action or
  transfer was executed as part of this update.

### 2026-11-05 — Review MCP embedding projections and copy evidence

- Reviewed shared serialization, event/command/result paths, plugin copy-failure
  output, source-data preservation, and raw export compatibility. No live target
  or provider request was used.
- Fixed a regression-gate gap: `make check-ai` now includes embeddings API and
  projection tests, so `make check` exercises them. Added all-error and
  all-provider follow-up request regressions.
- Documented that counts describe result rows and reported copy paths, not
  independent acceptance checks. Unknown/invalid schemas and historical raw
  context remain outside the projection; stored/wire sizes are unchanged.
- Hardened the projection fallback for invalid Unicode and excessive JSON
  nesting so malformed output does not abort tool serialization.
- Final review: no remaining blocking finding. Full `make check` passed on an
  isolated snapshot excluding untracked logs/custom skill: 148 AI/embeddings
  tests, 15 CLI tests, WebUI checks, parity, syntax, Markdown and YAML lint.
  Live Windows copying and live-provider execution remain untested. No commit
  or deployed-service change was made during this review.

### 2026-11-05 — Keep embedding vectors out of AI/MCP context

- Confirmed saved-profile local-copy fields pass through MCP to the plugin's
  raw Run export. Copy paths refer to the agent filesystem, not the workspace.
- Shared tool serialization projects validated embeddings output to labels,
  scores, paths, copy destinations, errors, dimensions, and counts. Vectors are
  omitted for copy and no-copy runs, including event and saved-result reads.
- Original session output and saved collections remain intact for REST/CLI/UI
  export. Added projection, batch-size, and MCP copy-profile integration tests.
  No live plugin execution or file copy was performed.

### 2026-11-05 — Explain plugin installation and synchronization limits

- Release size errors now include the raw size and active workspace asset
  limit. Install-time synchronization preserves numeric upstream status and
  exact JSON request bytes while excluding upstream response bodies.
- HTTP 413 diagnostics explain the central request limit and base64 overhead;
  the WebUI displays these details and keeps failed items selected for retry.
  Verified local bytes remain available for checksum-verified reuse.
- `PluginRuntimeSyncError` carries safe diagnostics; opt-in `diagnose` on the
  workspace publisher preserves boolean behavior for background reconciliation.
  Documented per-owner settings, restart/retry, and proxy-limit distinctions.
- No deployed limit, installed binary, or target state was changed.
- Validation: full `make check` passed on the intended commit snapshot,
  excluding untracked runtime logs and the custom lab skill. The 44 focused
  release/synchronization/embeddings Python regressions and 21 release UI
  regressions passed. No live download, synchronization, or classification ran.

### 2026-11-05 — Check embeddings prerequisites before dispatch

- Diagnosed the reported missing autonomous DLL and subsequent incompatible
  command-envelope fallback. The strict embeddings decoder expects raw request
  JSON; `command=Run` is not equivalent to `export=Run`.
- Workspace embeddings execution checks the scoped central plugin catalog and
  fails before queueing when the required autonomous artifact is unavailable.
  MCP descriptions explain the ABI, avoid unsupported fallback, distinguish
  queued from completed, and call out saved-profile copy options.
- Added missing/legacy-only plugin and unavailable/malformed catalog regressions
  and preserved raw-input dispatch coverage. Provider reasoning-budget exhaustion
  remains a separate configured limit; no live setting or installed DLL changed.

### 2026-11-05 — Restore screenshot download overlay after image load

- Restored Download to the screenshot's bottom-right corner while keeping its
  label on one line and preserving the bounded preview dimensions.
- Reveal the overlay only after a successful image load. Capture image load
  events on the shell container for live results and restored history; failed
  images leave the button hidden.

### 2026-11-05 — Validate playbook changes for commit

- Updated security regressions to require Exegol even when a legacy request
  asks to disable it. Provider endpoint overrides remain stripped.
- Installed declared project requirements in the configured virtual environment.
  Full `make check` passed on an isolated snapshot of the intended tracked
  changes plus the new playbook template/tests: syntax, 124 AI tests with no
  skips, 15 CLI tests, parity, WebUI regressions, Markdown lint, and YAML lint.
- Kept untracked runtime logs and the custom Northwind skill out of the
  validation snapshot and commit. No live provider or target action was run.

### 2026-11-05 — Stabilize inline screenshot layout

- Reserve responsive preview space for shell screenshots while images load.
  Place Download below the image in normal flow and prevent its label wrapping
  vertically. Preserve screenshot proportions within the bounded thumbnail.
- Existing WebUI contract checks pass. Live visual inspection was unavailable
  because browser access and local computer-use permissions were unavailable.

### 2026-11-05 — Reconcile AI documentation with the playbook runtime

- Updated the README, architecture, background jobs, chat memory, workspace
  reference, service-setting descriptions, and documentation index. Removed
  current-use instructions for skill activation and optional Exegol fallback.
- Reframed legacy skill assets and adaptations as retained reference content.
  Documented the template, API payload, context budgeting, error handling,
  validation boundaries, and absence of incremental phase loading or restart.
- Preserved historical progress entries and marked superseded AI behavior.

### 2026-11-05 — Audit uncommitted AI/playbook changes

- Reviewed AI loop, explicit playbook injection, mandatory Exegol resolution,
  workspace forwarding, hidden legacy skill controls, and template download.
  Left concurrent deployment/rclone work and existing skill files untouched.
- Fixed Markdown template placeholders interpreted as HTML and corrected stale
  fallback documentation. Updated the empty-response regression to exercise
  the production playbook path; added cancellation and real-schema/template
  context-budget regressions across providers.
- AI checks: 124 tests run, one MCP SDK test skipped. Workspace/broker checks:
  29 tests passed. WebUI checks, parity, changed-document Markdown lint, YAML
  lint, and diff whitespace checks passed. Full `make check` remains blocked by
  missing `prompt_toolkit`; full Markdown lint also reports errors in the
  unrelated untracked `ai-skills/northwind-financial-exfil.md` file.
- No commit, live provider request, or target operation was performed. Actual
  Exegol schema size and live MCP connectivity remain deployment checks.

### 2026-11-05 — Consolidate deployment ownership and configuration

- Made `rmm_deployment.py` the supported startup path. Native single mode
  supervises central and workspace; distributed mode generates central-only
  Compose from saved settings. Existing Exegol runs its own workspace process.
  Separate-host overlay deployment remains future work.
- Pinned mutable data to `central/` and `workspaces/<id>/` beneath an explicit
  deployment root. Saved settings are authoritative; inherited service variables
  require an explicit native compatibility flag. Added credential-free `paths`
  diagnostics and owner-relative executable path resolution.
- Kept rclone inventory-based: copying `assets/rclone/profiles.json` does not
  register it. Documented WebUI/API registration and added an offline wrapper
  import for fresh destinations. Disabled/empty assets never revive legacy
  profiles or examples; malformed enabled configuration blocks transfer jobs.
- Replaced competing startup/environment recipes with one deployment guide and
  a complete settings inventory. Removed the old generic workspace sidecar.
- Deployment smoke and rclone storage regressions pass. No live Docker rollout,
  target operation, or credential migration was performed.
- Generated Compose passed `docker compose config --quiet`. Independent code
  and documentation reviews found no remaining blocking defect. Final staged
  snapshot validation passed `make check`, 20 deployment tests, 65 workspace
  tests, and 12 rclone tests (the workspace/rclone sets overlap).
- Validation excludes concurrent AI/playbook edits and unrelated untracked demo
  Markdown. Those working-tree changes remain uncommitted; their previously
  reported broader-suite failures are outside this deployment change.

### 2026-11-05 — Downloadable AI playbook template

- Added a Markdown template download to the Playbook panel using the existing
  static WebUI routes. It defines scope, ordered phases, evidence, checkpoints,
  and completion reporting without loading legacy skills or starting a task.
- Documented that phase headings do not enable incremental loading: the full
  playbook still needs to fit in context. Existing skill files are unchanged.

### 2026-11-05 — Hide remaining legacy skill controls

- Removed AI skill selection from managed uploads and filtered legacy skill
  rows out of the asset list. Removed obsolete refresh hooks and skill-loading
  labels from AI job status. The AI interface exposes one playbook editor.
- Preserved skill files and backend asset APIs. Verified asset rendering and
  AI job UI behavior with the executable UI regressions.

### 2026-11-05 — Make Exegol mandatory for AI execution

- Removed the per-run Exegol toggle. Central and workspace AI routes always
  check Exegol readiness and resolve owner-controlled connection settings.
- AI execution always requests Exegol MCP, ignoring legacy disable flags.
  Missing MCP or unavailable Exegol fails explicitly without direct fallback.
- Updated AI, route, workspace, and WebUI regressions. Skill files remain
  untouched and are not automatically loaded.

### 2026-11-05 — Simplify v2 chat to explicit playbook execution

- Replaced production step selection and skill-policy snapshots with one inline
  Markdown playbook, pinned alongside the operator prompt and tool results.
  No default/core skill injection or ai-skills directory reads occur in chat.
  Existing skill files remain unchanged; legacy IDs no longer activate them.
- Both direct and MCP transports expose operational schemas without preparation
  tools. Workspace and central routes validate zero or one explicit document.
- Replaced WebUI skill checkboxes with a playbook editor and explicit Exegol
  connection toggle. Kept authentication, scope, cancellation, evidence,
  context limits, and bounded empty/truncated-response recovery.
- Added direct/MCP injection, API validation, workspace forwarding, and WebUI
  submission regressions. No live target operation was run.

### 2026-11-05 — Reject empty AI completion after prerequisite checks

- Identified that a provider reply containing neither visible text nor tool
  calls was accepted as success, allowing a timing-only completed response.
- Retry empty generations at most twice within the task round ceiling,
  retaining evidence and preparation rules. Exhaustion reports
  `empty_provider_response` and unfinished work explicitly. Nonempty reports
  remain model judgments; this is not a semantic task-completion validator.
- Added mocked all-provider regressions for continuation from relay checks
  through startup, exhaustion, last-round behavior, and blocker reports.
  No live relay or target command was started.

### 2026-11-05 — Hide agent workspace tabs without a selection

- Hide the Shell, Files & Screenshots, and Pivots tab bar and initial shell
  panel in HTML. Reapply selection-driven visibility before showing the app,
  covering first login and reconnect without a selected agent. Existing live
  and archived selection and close-view behavior use the same visibility logic.
- Follow-up verification fixed stale archived selection after disconnect,
  invalidated pending transcript loads, and prevented hidden panels refreshing
  without a selection. A reconnect regression covers both selection types and
  verifies the previous archive and header do not reappear under a new login.

### 2026-11-05 — Recover truncated provider output on v2

- Investigated the reported four-round failure after recon preparation. The
  error denotes a provider output-limit stop, independently of task rounds
  and local input-context admission. The live provider usage was unavailable.
- Provider loops now discard the whole truncated generation before dispatch,
  including complete-looking calls in an incomplete batch, and retry at most
  twice within the existing round ceiling. Active preparation and prior
  returned results remain intact; no partial text or tool arguments are reused.
- Retained operator control of the per-response output allowance. Exhaustion
  reports numeric output/reasoning counters and the configured limit in the UI,
  with guidance to adjust the central worker's output reserve when appropriate.
- Added all-provider regressions for retained preparation/evidence, discarded
  batches, successful recovery, bounded exhaustion, last-round handling, and
  safe diagnostics. Updated protocol documentation. No target command,
  credential search, or PCAP capture was run during this fix.
- Follow-up review added cancellation, nondefault output reserve, and
  nonconsecutive truncation tests proving the recovery budget is global across
  the task. Moved the output-limit field before context measurement so size
  diagnostics include the complete request. Seven recovery tests cover all
  three providers; UI checks cover the allowlisted counters. Independent review
  found no blocking defect. Recovery deliberately retains the configured output
  cap and does not guarantee success for an undersized allowance.

### 2026-11-05 — Fix context rejection immediately after realistic preparation

- Reproduced the reported failure with real shipped recon/pivot bodies and
  RMM schemas. Pinning both skills while resending all operational schemas
  exhausted the default conservative byte-based admission budget immediately
  after `prepare_step`; this was not a provider-reported context overflow.
- Selection now exposes internal preparation tools and a compact operational
  catalog. Execution exposes only prepared operation schemas plus internal
  tools. The complete registry remains server-side for guards and prerequisite
  checks; consuming preparation restores preparation-only schema exposure.
- Added content-free size measurements to results and context-failure details
  in the WebUI. The configured budget and complete skill bodies are unchanged.
- Added real-body regression coverage for all three provider protocols, large
  unrelated schemas, both phase transitions, and error diagnostic rendering.
  No target commands or network scans run in these tests.
- Validation: `make check` passes (75 AI tests with one MCP-dependent skip,
  26 skill/provider tests, six route tests, 15 CLI tests, UI recovery, syntax,
  parity, WebUI contracts, and lint). All 57 workspace tests pass. Independent
  schema/barrier review found no blocker. No live remote scan was performed.

### 2026-11-05 — Documentation consistency and failure handoff review

- Reconciled README, deployment, provider, background-job, settings, and skill
  adaptation docs with metadata-conditional Exegol requirements and RMM-only
  direct execution. Corrected stale WebUI copy and removed the unconditional
  browser Exegol-enable flag. Documented central-worker context settings.
- Skill instructions and declarative guards now use the same parsed-file
  snapshot instead of two independent reads during submission.
- Provider/tool failures preserve scoped evidence references and the latest
  step state in structured results without raw exception messages, retaining
  HTTP classification. Returned-call references carry into later chat turns.
- Step summaries and active IDs remain in subsequent progress events, rather
  than disappearing as soon as the next model/tool phase starts.
- Added snapshot consistency, provider-failure evidence recovery, persistent
  step-progress, and workspace submission regression tests.
- Final validation: `make check` passes (74 AI tests with one MCP-dependent
  skip, 26 skill/provider tests, six route tests, 15 CLI tests, UI recovery,
  syntax, parity, WebUI contracts, and lint). All 57 workspace tests pass.
  Checked 127 local Markdown links with no missing targets. Independent
  failure-path and documentation review found no remaining concrete blocker.
- `bloodhound-queries/catalog.json` is unchanged. Live model/remote deployment
  acceptance remains unverified; the unrelated baseline settings-test failure
  documented below is unchanged.

### 2026-11-05 — Adversarial follow-up review of general skill runtime

- Found and fixed an explicit invocation gap: `/skill-id` now resolves enabled
  dependencies and pins instructions before the first provider request, even
  when the model returns a tool-free answer. Disabled invocations fail early.
- Closed conditional action-guard bypasses from handler normalization: validate
  action enums before dispatch and compare no-enum guarded actions conservatively.
- Removed full archived blobs from final job responses and persistent-run memory;
  return only artifact manifests. Persist new results in bounded character pages
  to preserve Unicode and embedded NULs without full reads. Existing archives
  remain readable through a backward-compatible schema upgrade.
- Added regression cases for all four findings and legacy archive compatibility.
  The BloodHound query catalog is unchanged.
- Final validation: `make check` passes (72 AI tests, one MCP-SDK-dependent skip;
  25 RMM AI tests; six provider-route tests; 15 CLI tests; syntax, parity,
  WebUI contracts, UI recovery, and lint). All 56 workspace tests pass.
  Live provider/remote Exegol acceptance remains unverified. The unrelated
  baseline settings assertion documented below remains outside this fix.

### 2026-11-05 — General per-step skill activation and bounded context

- Replaced the earlier Exegol/BloodHound eager-loading exceptions with a generic
  `prepare_step` barrier before every operational batch. The model selects
  skills for the immediate action and publishes a brief operational rationale.
- Skill metadata declares dependencies, required tools, priority, and tool or
  backend guards. Disabled dependencies never auto-enable; cycles and missing
  tools block preparation. Rules are forwarded from the workspace owner.
- Core boundaries remain pinned. Active instructions and a structured checkpoint
  survive history eviction; provider requests have a configurable conservative
  input budget and matching output reserve. Complete old message groups and
  large results move to scoped, durable, uniquely identified evidence archives.
- Historical checkpoints persist across chat reloads. Artifact retrieval is
  scoped to authenticated credentials, endpoint and selected session. RMM-only
  chats skip external runtime readiness when no enabled metadata requests it.
- The BloodHound query catalog remains unchanged. Deployment facts stay in
  skill bodies; no workflow-specific skill IDs remain in the generic loader.
- Validation: `make check` passes with the IDE interpreter and temporary CLI
  dependencies in `/private/tmp/rmm-skill-test-deps`; the IDE environment was
  not modified. Its AI target ran 66 tests (one MCP-SDK-dependent skip),
  25 RMM AI tests, six provider-route tests, and UI recovery checks. All
  56 workspace tests pass. Code/security review found no blocking issues.
- Separate settings tests exposed an existing assertion expecting settings
  changes to remain unavailable until restart; reproduced against HEAD's
  unmodified `rmm_settings.py`. That unrelated behavior was not changed.
- Live provider and remote deployment acceptance remain unverified. No local
  RMM service is running; remote host/service details are required to deploy.
  Evidence retention is documented and currently operator-managed.

### 2026-11-04 — Classify AI provider HTTP failures (401/403/429/5xx) in the async job path

- Follow-up to the MCP-mislabeling fix above: the WebUI's actual chat path
  (`asynchronous=True`, `rmm_ai_jobs.AIJobManager._run`) catches every
  exception from the provider call — Claude, OpenAI, or Mistral, same shared
  code — and deliberately replaces it with a generic "AI execution failed..."
  message, since the raw exception may carry credentials or the request body.
  Only an HTTP status code survived, buried in `diagnostics.exception_chain`.
- Added `_classify_failure()` in `rmm_ai_jobs.py`: walks the same
  cause/context chain as `_failure_diagnostics` and maps a known HTTP status
  to one of three bounded, credential-free labels —
  `ai_provider_authentication_failed` (401/403),
  `ai_provider_rate_limited_or_quota_exceeded` (429), or
  `ai_provider_unavailable` (5xx) — each with a fixed message. Unclassified
  failures (no HTTP status in the chain) keep the original generic message.
  `diagnostics.exception_chain` itself is unchanged.
- Tests: `test_provider_http_status_is_classified_without_raw_provider_text`
  (401/403/429/503) and `test_unclassified_failure_keeps_generic_message` in
  `tests/test_ai_jobs.py`; existing `test_failure_does_not_expose_exception_credentials`
  and `test_wrapped_provider_failure_retains_safe_diagnostics` still pass
  unchanged.
- `make check` passes. Not verified against a live provider 429/401 response;
  only unit-tested with a constructed `HTTPError`.

### 2026-11-04 — AI provider errors after MCP connects were relabeled as an MCP install problem

- Reported: hitting an AI provider quota limit (Mistral) in the WebUI chat
  surfaced as `MCP server failed: <provider error>. Install MCP support: pip
  install -r requirements-mcp.txt (Python 3.10+).` — confusing, since MCP was
  installed and connected fine; the real failure was downstream, in the
  provider chat call.
- Root cause: `_run_ai_chat_mcp` in `rmm_ai.py` wrapped **every** exception
  from `run_with_mcp_session(...)` with the same "MCP server failed... install
  MCP support" `RuntimeError`, regardless of whether the MCP session had
  already connected. A provider error raised from inside `chat()` (e.g. a 429
  quota/rate-limit message from `_json_request`, which already carries the
  provider's real error text) was indistinguishable from an actual failure to
  start/reach the MCP server.
- Fix: the `except Exception` handler now re-raises as-is when the local
  `connected` flag is already `True` (set at the top of `chat()`, before any
  provider call) — only a failure before that point still gets the MCP
  install/connection hint. Added
  `test_provider_error_after_connection_is_not_relabeled` and
  `test_connection_failure_before_chat_keeps_mcp_install_hint` in
  `tests/test_rmm_ai.py`.
- The unrelated `BloodHound: authentication_failed` WebUI label raised in the
  same conversation turned out to be expected, by-design behavior from the
  earlier `1b13953` commit (a 401 on the credential-free `/api/version` probe
  is kept as the literal displayed value even though it counts as CE having
  started); no change was needed there.
- `make check` and the full `test_rmm_ai*`/`test_rmm_ai_skills` suite pass.
  Not verified against a live Mistral 429 response; only unit-tested with a
  mocked `RuntimeError`.

### 2026-11-04 — Adapt bloodhound_mcp's reference resources into an ai-skill; defer direct integration

- Evaluated `mwnickerson/bloodhound_mcp` (linked, not published, by SpecterOps'
  "Open-source Tools" page) as a way to expose BloodHound pathfinding and
  collection to the AI assistant. Deferred direct integration: it is not
  Exegol-integrated (would need its own per-workspace process lifecycle), its
  `cypher_query.run` tool bypasses the validated query catalog, and its
  global-per-process credential model would need per-workspace process
  spawning to match `rmm_bloodhound_broker.py`'s workspace isolation. See the
  new backlog item in `docs/tech-plan.md`.
- Adapted its ten MCP resources (schema/Cypher reference, AD/Azure/ADCS/
  OpenGraph guides) into a new `ai-skills/bloodhound-attack-methodology.md`
  skill, reworded and reorganized under this project's existing
  interpretation-table conventions; cross-referenced from
  `bloodhound-analysis.md`. The upstream `cypher/offensive-queries` resource
  (ready-to-run Cypher) was deliberately not adapted — see
  [docs/bloodhound-mcp-adaptation.md](bloodhound-mcp-adaptation.md) for the
  full adaptation map and what was excluded. Upstream GPLv3 license preserved
  at `third_party/bloodhound-mcp/LICENSE`, pinned to revision
  `cdb17097e761c8a8622cb93bc3ba49a9e150bb6e`.
- Documentation-only change: no new executable action, catalog entry, or MCP
  tool. `make check` run before committing; live BloodHound CE validation of
  the adapted prose was not performed.

### 2026-11-04 — Operator `reset_ce` action for taking over a CE RMM did not initialize

- Request: an explicit, guarded operator way to reset BloodHound CE instead
  of running `bloodhound-ce-reset` by hand in the container — the companion
  to the automatic credential bootstrap for an existing instance whose
  initial admin password was never captured.
- `ExegolRuntime.reset_ce(clear_graph)` in `rmm_exegol_runtime.py`: stops CE
  first (a live connection would block the Exegol wrapper's drop), then
  runs `bloodhound-ce-reset` through the same identity-verified MCP exec
  channel as the launch, bounded by exit markers — a lost or failed reply
  fails closed with `ce_reset_command_failed` and keeps the durable intent.
  The neo4j graph survives by default; `clear_graph` wipes it after
  `neo4j stop`, guarded by an existence check. The workspace local proxy
  timeout for `/api/v1/bloodhound` rose from 30s to 120s for the reset.
- `bloodhound_api` action `reset_ce` (options: `clear_graph` boolean only)
  invalidates the three stored CE secret settings on success and re-arms the
  automatic bootstrap, so `ensure` relaunches the fresh database and the new
  initial admin password is captured without any manual configuration.
  Exposed across REST/CLI/MCP/WebUI (a "Reset BloodHound CE…" button with
  confirmation prompts in the workspace connection panel), all four action
  lists updated for `make check-parity`.
- Live follow-up: the first real `reset_ce` against the operator's Exegol
  showed the reset succeeded functionally (DROP/CREATE/ALTER psql tags, then
  postgres and neo4j stopped) but the Exegol wrapper's trailing
  `bloodhound-ce-stop` returns a nonzero exit after probing psql on the
  already-stopped postgres, so the exit-code marker mislabeled a successful
  reset. `RESET_COMMAND` now replicates the wrapper's proven psql sequence
  and judges success on a `RMM_CE_RESET_DONE` marker reachable only through
  the full `&&` chain, with best-effort service stops afterward; the psql
  success tags themselves return in the bounded exec reply.
- Tests: six runtime cases in `tests/test_exegol_runtime.py` (state/intent
  clearing, explicit graph-wipe choice, definite failure with kept intent,
  missing wipe marker, in-progress guard, identity verification) and two
  surface cases in `tests/test_bloodhound_surfaces.py` (option validation +
  credential clearing, bounded `auth` responses). `make test`,
  `check-parity`, `check-web-contracts`, and `lint-md` pass; the only
  failing module tests remain the two pre-existing timing-sensitive
  `test_exegol_runtime` cases. Updated
  [bloodhound-workflow.md](bloodhound-workflow.md) (operator CE reset section).

### 2026-11-04 — Automatic BloodHound CE credential bootstrap

- Request: with a dedicated Exegol workspace, manage the CE API
  authentication internally instead of manual token configuration.
- Verified the exact contracts against the operator's CE build
  (SpecterOps/BloodHound v7.6.2, read from the container's own source): a
  fresh database prints `# Initial Password Set To:    <password>    #` to the
  CE log (charset `[A-Za-z0-9_]`, 32 chars), `POST /api/v2/login` takes
  `{login_method:"secret", username, secret}` and returns a bearer
  `session_token`, and `POST /api/v2/tokens` (bearer session) mints a signed
  token as `{id, key}` shown exactly once. No register-admin endpoint exists
  in this generation.
- New module `rmm_bloodhound_ce_auth.py`: bounded-tail log parsing, login,
  token minting, and a `bootstrap_credentials` orchestration — every failure
  is a secret-free code (`ce_initial_password_unavailable`, `ce_login_rejected`,
  `ce_token_creation_failed`, …). `rmm_bloodhound.py` stores the token id/key
  and the admin password as owner-local secret settings and schedules one
  background bootstrap per process when a ready CE is observed without stored
  credentials; the explicit `auth` action (REST/CLI/MCP, parity-checked)
  retries on demand and reports `already_configured` or the bounded code.
- `rmm_settings.SettingsStore.update()` now applies the saved values to the
  saving process immediately (startup environment overrides still win), so a
  bootstrapped credential works in the same session; the new secret field
  `RMM_BLOODHOUND_ADMIN_PASSWORD` joins the BloodHound group.
- Live follow-up #2: with CE finally running (the host OOM-killed it twice on
  a 3.8 GiB/swap-less box until the operator added swap and the inherited
  graph was wiped), the first real bootstrap reached the login but failed at
  token creation. Root cause in CE v7.6.2 source: the default admin is
  created with an already expired secret (`ExpireNow`), and `ValidateSession`
  restricts such sessions to `AuthManageSelf` only — `AuthCreateToken` is
  stripped, so `POST /api/v2/tokens` is refused. The bootstrap now changes
  the admin password first (`PUT /api/v2/bloodhound-users/{id}/secret`,
  generated policy-compliant password, `needs_password_reset: false`),
  re-logs in with it, and only then mints the token; the stored admin
  password is the final generated one.
- Verified live end to end on the operator's real deployment (dedicated
  Exegol on a remote host, BloodHound CE v7.6.2): after the host was resized
  (the OOM killer had taken CE twice on a swap-less 3.8 GiB box) and the
  Exegol MCP restarted, one `ensure` brought CE up, the automatic bootstrap
  changed the expired initial password, minted and stored the token, and the
  signed workflow API answered `bloodhound_ready: true` with the CE server
  version. Remaining preflight blockers are collection-setup items
  (`ce_collector_missing`, `kerberos_cache_not_configured`), not failures.
- Tests: `tests/test_bloodhound_ce_auth.py` (6 tests: banner tail parsing,
  login/token contract shapes and failure codes, end-to-end bootstrap,
  origin fail-closed) and a live-refresh regression in
  `tests/test_settings_security.py`. `make test`, `make check-parity`,
  and `make lint-md` pass. Updated
  [bloodhound-workflow.md](bloodhound-workflow.md) with the bootstrap section
  (now nine tests including the expired-secret password change and the
  policy-compliant generator).

### 2026-11-04 — Live BloodHound launch diagnosis: a 401 on the readiness probe proves CE started

- Reported live: "Open BloodHound" never worked on the operator's real
  deployment (remote Exegol container, workspace service inside it, Termius
  tunnel). Diagnosis through the workspace API and the container showed the
  launch command executed, postgres + neo4j came up, and the CE API logged
  `Server started successfully` — but the operator's BloodHound CE answers
  401 to the credential-free `GET /api/version` probe, and `probe_ce()`
  classified 401/403 as `authentication_failed`, which no call site
  (`status()`, `_check_and_start()` pre-flight, post-launch poll) treated as
  started. The launch therefore always exhausted `READY_TIMEOUT` and fell
  back to `uncertain` while CE was running fine. An earlier silent failure
  (intent `dispatched` at 08:34 with no wrapper log) was an older service
  process running the pre-logging `LAUNCH_COMMAND`; restarting the service
  loaded the logged command, whose `/var/log/rmm-bloodhound-ce.log` made the
  real behavior visible.
- Fixed by classifying, not by sending credentials: new
  `ce_started(availability)` treats both `ready` and `authentication_failed`
  as "the CE API daemon is up and answering" at all three call sites, so the
  lifecycle reaches `ready` and never restarts CE for an auth demand.
  `bloodhound_status` keeps the raw probe result (`authentication_failed`).
- The 08:34-style stuck `uncertain` also needed the documented operator
  `reset` action (cleared live via the workspace API) before a retry could
  dispatch at all.
- Tests: `test_authenticated_ce_api_counts_as_started_without_launch` and
  `test_launch_poll_treats_authenticated_ce_as_started` added;
  `test_unavailable_or_authenticated_endpoint_is_never_restarted` renamed and
  reduced to the still-failing probe results. The module keeps the same two
  pre-existing timing-sensitive failures as the baseline (verified by
  stashing the change). Updated [bloodhound-workflow.md](bloodhound-workflow.md)
  (401/403 semantics) — "configuration blocker for the signed workflow API,
  not a lifecycle blocker".
- Live follow-up: with the lifecycle fixed, the next live `ui` call reached
  `rmm_bloodhound_proxy.open_ui()` but failed with
  `bloodhound_ui_upstream_unavailable` — the proxy's own upstream check
  required a literal 200 on the same credential-free `/api/version` request.
  `open_ui()` now reuses `probe_ce` + `ce_started`, so a 401/403 answer proves
  the upstream is up and a launch ticket is minted; only an unreachable or
  unhealthy upstream refuses. `test_readiness_and_reuse_without_api_credentials`
  covers the 401-proxied case and the reuse of the started proxy instance.

### 2026-11-04 — Exegol container moves to the Workspace badge

- Reported: the Exegol container name appeared in the MCP control label
  (`MCP · Verified · <container>`). Moved it to the adjacent Workspace badge:
  `showRuntime`/`resetMcpStatus` in `web/bloodhound.js` now publish the
  container through the new `window.setRmmExegolContainer` in `web/config.js`,
  and `renderDeploymentMode` appends it to the `Workspace: <id>` badge only
  (other display modes are unchanged). The MCP control keeps its
  Verified/Checking/Check-needed summary, and the expanded panel still shows
  the container detail. Covered in `tests/test_bloodhound_ui.cjs` and
  `tests/test_plugin_releases_ui.cjs`; updated
  [Web UI configuration](web-ui-configuration.md). No operator-surface
  change, so no `check-parity` entry.

### 2026-11-04 — Workspace WebUI connection logging

- Reported (follow-up to the central-server WebUI connection logging): an
  operator connecting to their workspace WebUI still produced no server-side
  log. The workspace service serves its own WebUI through
  `WorkspaceRequestHandler._static()`, whose `log_message()` is a no-op like
  the central server's, and nothing called `WorkspaceService.log()` on the
  static path. `_static()` now logs `WebUI connection: <client-ip>` once per
  `index.html` page load — not per static asset — mirroring `_serve_web()`.
  Updated [WebUI connection logging](webui-connection-logging.md) and added a
  test in `tests/test_workspace_login.py`. No operator-surface change, so no
  `check-parity` entry.

### 2026-11-04 — WebUI connection logging, and `check_exegol_mcp.py` reads workspace settings

- Reported: nothing in the server log showed WebUI connections. Found that
  `RMMHandler.log_message()` is a no-op by design (suppresses the stdlib
  per-request access log for every route, beacon included), and neither
  `_serve_web()` nor `_handle_websocket_upgrade()` called `server.log(...)`
  the way `/register`, plugin downloads, or SOCKS events already do. Added
  one `server.log()` call per WebUI page load (on `index.html`, not every
  static asset) in `_serve_web()`, and connect/disconnect logging for the
  operator event WebSocket in `_handle_websocket_upgrade()`, both using
  `self.client_address[0]`. No new operator surface, so no `check-parity`
  entry. New doc: [WebUI connection logging](webui-connection-logging.md).
- Reported: `make check-exegol-mcp` ignored config saved from the workspace
  Config dialog. Cause: `scripts/check_exegol_mcp.py` never called
  `rmm_settings.bootstrap(...)`, so `rmm_settings.getenv()` fell through to
  raw `os.environ` only, missing `RMM_EXEGOL_MCP_URL`/`_TOKEN`/
  `RMM_EXEGOL_CONTAINER` saved to the workspace's `settings.json`. Fixed by
  calling `bootstrap("workspace", ...)` — the same call `workspace_service.py`
  makes at startup — before resolving those keys, and added `--config`/
  `--data-dir` flags matching `workspace_service.py`'s. A real environment
  variable still overrides the saved value. Updated
  [Exegol MCP verification](exegol-mcp-verification.md).

### 2026-11-04 — `make check-exegol-mcp` now forwards `--config`/`--data-dir`

- Reported (follow-up to the entry above): `make check-exegol-mcp` still
  ignored the saved config. Cause: the script already resolves
  `--config`/`--data-dir`, but the Makefile target took no arguments, so
  `make check-exegol-mcp` always ran the script with neither flag and fell
  back to the default settings location (`RMM_WORKSPACE_DATA` or
  `~/.minimal-rmm`) — not the file an explicitly-started
  `workspace_service.py --config PATH`/`--data-dir PATH` actually reads from.
  Fixed by forwarding a new `ARGS` make variable to the script, e.g.
  `make check-exegol-mcp ARGS="--config PATH"`. Updated `make help` and
  [Exegol MCP verification](exegol-mcp-verification.md).

### 2026-11-04 — Standalone Exegol MCP verification script (not an operator command)

- Request: CLI slash commands `/mcp_list_containers` and
  `/mcp_list_installed_tools` to validate Exegol MCP on a new deployment —
  explicitly not tied to BloodHound.
- Declined the slash-command shape: it would need REST/CLI/MCP parity for
  something with no operator/agent-session use case
  ([mcp-parity.md](mcp-parity.md)), duplicate the connection/validation
  logic already in `rmm_exegol_runtime.py` outside `ExegolRuntime`'s
  single-flight/identity guarantees, and print raw MCP tool output to an
  operator terminal — the exact thing the rest of this codebase is careful
  never to do.
- Added `scripts/check_exegol_mcp.py` instead: a standalone diagnostic in
  the same family as `scripts/check_operator_parity.py`, run directly by
  whoever holds the Exegol MCP credentials. It validates
  `RMM_EXEGOL_MCP_URL` without requiring `RMM_BLOODHOUND_URL`, lists
  advertised tool names and flags whether `list_exegol_containers`/
  `execute_command_in_container` are present, lists running containers
  through the same `discovery_candidates` parser the runtime uses, and runs
  the exact one-line identity `printf` probe `_check_and_start` runs before
  ever touching `bloodhound-ce` — never starting, stopping, or otherwise
  changing anything. With more than one running container and no
  `--container`, it reports them and stops rather than guessing.
- Added `make check-exegol-mcp` (not part of `make check`: it needs a real
  endpoint to mean anything) and `tests/test_check_exegol_mcp.py` (6 tests:
  single-container success, mismatched identity, ambiguous containers,
  `--no-probe`, classified connection failure, rejected container name).
  New doc: [Exegol MCP verification](exegol-mcp-verification.md), linked
  from `docs/README.md` and `docs/bloodhound-workflow.md`.
- `make check` passes with the new script added to `PY_MODULES`'s syntax
  check; the new test module passes standalone.

### 2026-11-04 — Close the remaining BloodHound/Exegol logging gaps before a live MCP verification

- Follow-up to the server-side lifecycle logging added earlier today: the
  first pass covered the CE startup state machine and successful UI access,
  but left three gaps that would specifically block diagnosing a first real
  Exegol MCP verification.
- `rmm_bloodhound_proxy.open_ui`'s failure paths now log to `runtime.log`:
  `bloodhound_ui_restart_required`, `bloodhound_ui_upstream_unavailable`
  (with the HTTP status or exception), and the catch-all
  `bloodhound_ui_proxy_configuration_or_bind_failed` — for the last one the
  real underlying reason (`bloodhound_ui_proxy_loop`,
  `invalid_bloodhound_ui_port`, a bind error, …) is logged even though the
  API response keeps returning the single generic code, so the operator
  contract is unchanged.
- `rmm_exegol_runtime._check_and_start` now logs `mcp: connected to Exegol
  MCP` as soon as the MCP session opens, a checkpoint distinct from the
  container identification that may fail afterward.
- `discover_container` now takes an optional `root` and logs how many
  running containers were found and how many matched the identity probe
  (names only, already restricted to a safe pattern), so
  `exegol_workspace_not_found`/`exegol_workspace_identity_ambiguous` are
  diagnosable from the log alone instead of only by a bucketed error code.
- All three changes are additive and keep existing call signatures backward
  compatible (`root`/`exc` are new optional trailing parameters). Verified
  manually: a 2-candidate/0-match discovery and a misconfigured
  `RMM_BLOODHOUND_UI_PORT` both produce the expected diagnostic line.
- `make check` and the targeted BloodHound/Exegol test modules pass (same
  two pre-existing timing-sensitive `test_exegol_runtime` failures as
  before, confirmed unrelated).

### 2026-11-04 — Server-side BloodHound lifecycle logging; show identified Exegol container in the WebUI

- Gap: `rmm_exegol_runtime.py`, `rmm_bloodhound_proxy.py`, and `rmm_bloodhound.py`
  had zero server-side logging. A launch failure, an `uncertain` startup, or a
  browser opening the BloodHound UI left no trace anywhere on the RMM server —
  only `/var/log/rmm-bloodhound-ce.log`, written by the wrapper inside the
  Exegol container, which RMM never reads.
- Added `rmm_exegol_runtime.append_log(root, message)`: a best-effort,
  secret-free line appended to `<root>/runtime.log` (`0700`/`0600`). Wired it
  through the single `ExegolRuntime._update` chokepoint via the new
  `_log_transition` helper, which logs once per meaningful change (`state`,
  `container`, or `error` — not per health poll): startup dispatched,
  Exegol container identity confirmed, launch command dispatched,
  `bloodhound_launch_failed` with its exit code, reaching `ready`, falling
  back to `uncertain`, and read-only health reconciling `uncertain` back to
  `ready`. `ExegolRuntime.reset()` (bypasses `_update`) logs the operator
  clear explicitly.
- `rmm_bloodhound_proxy.open_ui` now takes `root` (threaded from
  `rmm_bloodhound.bloodhound_api`'s `ui` action) and passes it to
  `BrowserProxy`, which logs listener startup, ticket issuance, session
  exchange, and session expiry into the same `runtime.log` — never the
  ticket, session token, or launch URL.
- WebUI: `web/bloodhound.js` `showRuntime` now appends the identified Exegol
  container name to the always-visible `mcp-status-label` summary button
  (previously only shown inside the collapsed detail panel), so the operator
  sees which container owns the workspace without expanding it.
- Updated `tests/test_bloodhound_surfaces.py` (`open_ui` is now called with
  `root`). Added a full doc section:
  [server-side lifecycle logging](bloodhound-workflow.md#server-side-lifecycle-logging).
- `make test`, `make check-parity`, `make check-web-contracts`, and the full
  Python test suite pass (one pre-existing `prompt_toolkit`-missing import
  error and two pre-existing timing-sensitive `test_exegol_runtime` failures,
  both unrelated — confirmed present before this change via `git stash`).

### 2026-11-04 — Diagnose permanent `bloodhound_startup_uncertain`; report confirmed dead launches

- Reported symptom: the detached-launch and reset fixes above still left
  every attempt ending in `bloodhound_startup_uncertain`.
- Investigation went down to the real execution path: cloned Exegol-MCP
  (pinned `e9fe4e4`) and the Exegol/Exegol-Images sources. `execute_command_in_container`
  runs commands through `ExegolContainer.exec_raw`: an attached `docker exec`
  of `zsh -c 'autoload -Uz compinit; compinit; source ~/.zshrc; eval "$CMD"'`,
  returning synchronously with exit code and output. Reproduced the exact
  dispatch in a real Ubuntu container: the detached `LAUNCH_COMMAND` mechanics
  are sound — the exec returns within seconds and the `setsid`-detached
  process survives the exec session with output redirected. The Exegol
  `bloodhound-ce` wrapper is a bash script that starts postgresql, starts
  neo4j (its own wait loop allows 60s), then runs the CE API binary in the
  foreground.
- Root cause of the persistent symptom: `rmm_exegol_runtime.py` discarded the
  launch reply entirely (`except Exception: pass`, result never read) and the
  old command redirected all wrapper output to `/dev/null`. Any instant,
  deterministic launch failure inside the container (missing binary, wrapper
  exit on service errors) was therefore invisible: the runtime waited out
  the poll window, reported `uncertain`, persisted the `dispatched` intent,
  and locked every later check into the same `uncertain` state — exactly
  "uncertain every time". A second contributing defect: the 90-second
  readiness window is shorter than a legitimate cold start (the wrapper
  alone budgets 60s for neo4j).
- `LAUNCH_COMMAND` now keeps the wrapper's output in a root-only log inside
  the container (`/var/log/rmm-bloodhound-ce.log`, created 0600) and reports
  bounded markers through the exec reply: `RMM_CE_LAUNCH_RUNNING` after a
  two-second liveness check, or `RMM_CE_LAUNCH_EXITED:<code>` with the
  wrapper's exit status when it died immediately.
- `_check_and_start` reads the reply and classifies: a non-zero EXITED marker
  is a proven dead launch, so the durable intent is cleared and a definite
  `bloodhound_launch_failed` error (with the bounded `launch_exit_code`
  field) is reported; the next `ensure`/`ui` retries directly without a
  manual `reset`. A lost reply, an unrecognized reply shape, or a zero exit
  keeps the existing never-replay `uncertain` semantics. The runtime never
  ingests the log file's content (it may contain CE first-run credentials);
  the operator inspects it inside the container.
- Raised `READY_TIMEOUT` 90→240 and `MCP_TIMEOUT` 120→300 for real cold
  starts; the WebUI open-flow wait budget 120→270 seconds with a friendly
  message for `bloodhound_launch_failed` pointing at the container log.
  Updated the MCP/AI tool description; no new actions, so
  `make check-parity` is unchanged (55 tools).
- Validation: reproduced the healthy (`RMM_CE_LAUNCH_RUNNING`, surviving
  detached listener, 0600 log) and instant-failure (`RMM_CE_LAUNCH_EXITED:7`,
  `:127` for a missing command) marker paths in a real container through the
  exact Exegol zsh wrapper before coding. `tests/test_exegol_runtime.py`
  (24 tests) covers the definite-failure/retry-without-reset path, the
  zero/markerless replies staying `uncertain`, and the new timeout bound
  relationship; `tests/test_bloodhound_ui.cjs` covers the new budget and the
  launch-failure message. Related suites (71 tests), `make check-parity`,
  and the browser contract checks pass. Live Exegol re-verification by the
  operator is still required: retry a BloodHound start after deploying this
  change — an instant failure will now name itself.

### 2026-11-04 — Improve Config and Embeddings dialog usability

- Found and fixed a real visual bug: unlike every other dialog in the app
  (`.ui-config-dialog`, `.session-tools-dialog`, `.beacon-config-dialog`,
  `.server-unreachable-dialog`), `.embedding-dialog` had no `background`,
  `color`, `border`, or `::backdrop` rule. It rendered with the browser's
  default white dialog chrome regardless of the selected theme, clashing hard
  with dark mode. Gave it the same `var(--surface)`/`var(--text)`/
  `var(--border)`/`var(--shadow-modal)` treatment as the other modal dialogs.
- Both dialogs are also long; a flat wall of fields made them hard to scan and
  the only close control could require scrolling to reach.
- Config: the header (`.ui-config-header`) is now sticky, and a new quick-jump
  nav (`#ui-config-nav`, `renderConfigNav` in `web/config.js`) lists every
  top-level section so an operator can open and jump to one directly instead
  of scrolling past four collapsed, unrelated sections. Each pill tracks its
  section's open state via `aria-pressed`, including when the section is
  toggled directly from its own `<summary>`.
- Embeddings: added a sticky header (`.embedding-dialog-header`) with the
  close button, replacing the close button previously only available at the
  bottom of a very long form. Numbered the five workflow steps (profile,
  labels, local copies, run, save results) in their fieldset legends/heading
  for a scannable sequence instead of one undifferentiated page.
- No element `id`s changed; `scripts/check_web_contracts.py`,
  `tests/test_shell_completion.cjs`, and `tests/test_embeddings_shell.cjs`
  still pass. Documented in `docs/web-ui-configuration.md` and
  `docs/document-embeddings.md`.

### 2026-11-04 — Add an operator-authorized reset for stuck BloodHound `uncertain` startups

- Reported symptom: after the detached-launch fix below, **Open BloodHound**
  still immediately failed with "Cannot open BloodHound: bloodhound_startup_uncertain"
  on every click, with the tab opening and then closing right away.
- Root cause: this is the deliberate, tested "never replayed" guarantee
  (`test_lost_reply_uncertain_never_replayed_after_restart` in
  `tests/test_exegol_runtime.py`) working exactly as designed — a dispatch
  attempt before today's detached-launch fix left a durable
  `uncertain`/`dispatched` intent (`ce-startup.json`) on disk, and `ensure()`
  and `_check_and_start()` both refuse to redispatch while that intent stands,
  to guarantee a lost MCP reply can never cause two `bloodhound-ce` processes
  to be launched. There was previously no operator-facing way to clear that
  state short of editing files on the server, so the button stayed permanently
  stuck even after the launch bug itself was fixed.
- Added an explicit `reset` BloodHound action
  (`ExegolRuntime.reset()` in `rmm_exegol_runtime.py`): refuses unless the
  runtime is currently `uncertain` (not mid-startup, not already `ready`),
  then clears the persisted dispatch intent and in-memory snapshot so the next
  `ensure`/`ui` call makes a clean attempt. It never touches `bloodhound-ce`
  itself or its data — only the server's own bookkeeping.
- Exposed consistently per operator-surface parity: REST `/bloodhound`
  action `reset`, CLI `bloodhound reset`, shared `tool_bloodhound`/MCP
  `bloodhound(action="reset")`, workspace broker `ACTIONS`, and WebUI
  `BLOODHOUND_ACTIONS`. Added a **Retry BloodHound startup** button beside
  **Open BloodHound** that appears only while the runtime is `uncertain`;
  clicking it calls `reset` and immediately re-attempts the open flow, and the
  **Open BloodHound** error message for `uncertain` now explains the stuck
  state and points at that button instead of surfacing the raw error code.
- Documented in [BloodHound CE service startup](bloodhound-workflow.md#bloodhound-ce-service-startup)
  and [MCP parity](mcp-parity.md).
- Validation: `tests/test_exegol_runtime.py` and `tests/test_bloodhound_surfaces.py`
  cover `reset()`'s success path, its three refusal cases, and the action's
  presence across CLI/AI/MCP schemas. `tests/test_bloodhound_ui.cjs` covers the
  WebUI retry button's visibility and the reset-then-reopen flow.
  `make check-parity` and `PYTHON=.venv/bin/python3 make check` pass (493+ tests;
  `make check` alone picks up the system Python 3.9, which lacks `prompt_toolkit`
  for `test_cli_slash_commands` and is unrelated to this change — use the
  `.venv` interpreter). No live Exegol/CE verification was performed in this
  session.

### 2026-11-04 — Dispatch bloodhound-ce detached so startup can actually finish

- Reported symptom: BloodHound CE start from the WebUI/Exegol MCP always
  ended in `bloodhound_startup_uncertain` (`rmm_exegol_runtime.py`'s 90-second
  `READY_TIMEOUT` poll never saw CE's `/api/version` answer), even though
  `command -v bloodhound-ce` found the launcher and running it by hand in an
  interactive shell worked and listened on `127.0.0.1:1030` fine.
- Root cause: `_check_and_start()` dispatched the bare `bloodhound-ce` command
  through the Exegol MCP `execute_command_in_container` tool. `bloodhound-ce`
  runs in the foreground and never exits on its own, so the exec call blocked
  for the life of the server; the existing 30-second `wait_for`/`except
  Exception: pass` around that call (added on the assumption that only the
  *reply* could be lost, not the process) then either timed out or had the
  process killed with the exec session, leaving nothing running in the
  container — confirmed live: `ps aux` showed no bloodhound-ce process at all
  after a dispatched run that reported uncertain.
- Fixed by dispatching a new `LAUNCH_COMMAND` constant instead of the bare
  command: `setsid nohup bloodhound-ce >/dev/null 2>&1 </dev/null & disown`,
  fully detaching the process from the exec session so it survives the exec
  tool call returning. Updated the six `tests/test_exegol_runtime.py`
  assertions that pinned the literal `'bloodhound-ce'` command string to use
  the new constant instead. Documented the reasoning in
  [BloodHound CE service startup](bloodhound-workflow.md#bloodhound-ce-service-startup).
- Validation: `tests/test_exegol_runtime.py` (19 tests; one pre-existing,
  unrelated flake — `test_read_only_health_reconciles_uncertainty` fails only
  under the system Python 3.9 outside `.venv`, and reproduces identically on
  unmodified `v2`). Full suite under `.venv` (493 tests) and `make check`
  (parity, web contracts, lint) pass. No live Exegol/CE re-verification of the
  detached dispatch was performed in this session; the operator should retry
  a BloodHound start and confirm it now reaches `ready`.

### 2026-11-04 — Support mcp>=2.0's FastMCP→MCPServer rename

- `requirements-mcp.txt` pins `mcp>=1.6.0` unbounded, so an operator can end up
  with mcp 2.x, which renamed `mcp.server.fastmcp.FastMCP` to
  `mcp.server.mcpserver.MCPServer` and removed the old module. `mcp_rmm_server.py`
  still imported the old name, so every MCP tool call failed to even import
  under mcp 2.x (`ModuleNotFoundError: No module named 'mcp.server.fastmcp'`).
- Fixed with a narrow try/except: import `FastMCP` as before, and only fall
  back to `MCPServer` (aliased as `FastMCP`) when the failing import is
  specifically `mcp.server.fastmcp` — a missing `mcp` package entirely still
  raises its original error. The `.tool()` decorator and `.run()` call used
  throughout the file are unchanged between the two classes, so no other
  edits were needed.
- `mcp.server.mcpserver.Tool` also dropped the `inputSchema` alias for plain
  attribute access (pydantic 2 strict mode); fixed the two tests that read it
  directly off a registered tool (`tests/test_ai_concurrency.py`,
  `tests/test_bloodhound_surfaces.py`) to fall back to `input_schema`.
- Validation: `mcp_rmm_server.py` now imports cleanly and registers all 55
  tools under the installed mcp 2.3.0. `make check-parity` still reports 55
  MCP tools / 6 web shell meta commands (no operator-surface change). Full
  suite (493 tests) now has only the 5 pre-existing process-timing failures
  (`test_deployment_smoke`, `test_rmm_settings`, `test_server_shutdown` x2,
  `test_workspace_shutdown`) that reproduce identically on `v2` with none of
  this branch's changes — confirmed unrelated.

### 2026-11-04 — Finish Exegol MCP client SDK-version compatibility

- Fixed `tests/test_helper_shutdown.py::test_http_initialization_failure_releases_all_contexts`,
  left failing by the prior session: it still faked `httpx.AsyncClient` directly,
  but `McpHttpSession.__aenter__` now builds its client via
  `mcp.shared._httpx_utils.create_mcp_http_client`. The test now fakes that
  function instead, restoring the `enter:http`/`exit:http` event assertions.
- Verified the dual-field schema/result handling in `rmm_mcp_client.py` and
  `rmm_exegol_runtime.py` against an actually-installed MCP SDK (not just the
  skipped fallback path): confirmed the real SDK in this environment exposes
  `Tool.input_schema` (not `inputSchema`) and `CallToolResult.structured_content`
  (not `structuredContent`), so the added fallbacks are exercised for real, not
  just unit-tested against hand-built stand-ins.
- Validation: full suite (`.venv/bin/python3 -m unittest discover -s tests`,
  493 tests) run before and after this fix. Remaining failures
  (`test_deployment_smoke`, `test_rmm_settings`, `test_server_shutdown`,
  `test_workspace_shutdown`, and the `mcp_rmm_server` `FastMCP` import errors
  in `test_ai_concurrency`/`test_bloodhound_surfaces`) reproduce identically on
  `v2` with none of this session's changes applied — confirmed pre-existing
  and out of scope (the latter traces to an incompatible `mcp` SDK build
  present only in the local dev `.venv`, unrelated to the `mcp>=1.6.0` pin in
  `requirements-mcp.txt`). `make check-parity` passed (no operator-surface
  change). Live Exegol container verification still not performed.

### 2026-11-04 — Preserve MCP tool schemas and nested runtime codes

- Read both SDK `input_schema` and legacy `inputSchema` fields when converting
  tools; preserve execution arguments instead of substituting an empty schema.
- Preserve explicit `RuntimeErrorCode` diagnostics inside MCP exception groups.
- Add regression coverage for both schema representations and wrapped errors.
- Validation: 19 runtime tests and the schema regression passed; two SDK result
  tests skipped because the local SDK is absent. `git diff --check` passed.
  Live Exegol verification remains pending.

### 2026-11-04 — Explicit HTTP MCP client dependency

- Declare `httpx` directly in `requirements-mcp.txt`; the Exegol connection
  imports it and must not rely on another package installing it transitively.
- `requirements.txt` includes these requirements, so native setup and the
  Docker image both receive the dependency. Existing environments need to
  reinstall requirements and restart their workspace process.
- Validation: `git diff --check` passed. The local SDK import smoke check
  reproduced missing `httpx`; runtime verification requires installing the
  updated requirements. The Exegol container was not accessed.

### 2026-11-04 — Slash commands and live completion

- Follow-up review fixed event-reloaded history: only raw `queued`/`exec`
  operator events are replayable, using structured command fields when present.
  Incomplete exfiltration, pivot, and configuration audit labels are excluded.
  Added two regression tests; corrected the remaining `/download` parity example.
- Require `/` for internal standalone CLI and WebUI shell commands. Show the
  command menu on `/`, filter while typing, select with arrows, insert with Tab,
  and dismiss with Escape. Unknown slash commands stay local.
- Preserve raw shell dispatch and one-shot CLI, REST, and MCP syntax. Retain
  slash prefixes in new history entries; exclude non-replayable panel labels.
- Update help, command guides, parity checks, and `make check` coverage.
- Validation: 15 CLI tests, including real prompt-toolkit keyboard input;
  16 focused Node tests; full `make check` including parity and Markdown/YAML
  lint passed. Code, security, test, and frontend reviews found no remaining
  blockers. No live browser layout or connected-agent acceptance test was run.
- The configured venv lacked the existing `prompt_toolkit` requirement. Tests
  used an isolated `/tmp/rmm-slash-test-deps` installation through `PYTHONPATH`;
  the project venv was unchanged. Localhost redirect tests required execution
  outside the restricted sandbox. No deployment or commit was performed.

### 2026-11-03 — Second review across RMM, Profiles, and Plugins

- Reject credential-forwarding redirects across operator/workspace clients,
  Go/PowerShell agents, and SOCKS/TUN plugins.
- Fix corrupt asset inventory handling, URL credential redaction, HTTP input
  validation, workspace event pagination, and literal session resolution.
- Validate profile input before transport changes and isolate cloudflared's child
  environment from central/workspace secrets.
- Preserve zero jitter and guard browser build/upload actions across login changes.
- Register PowerShell sessions before command dequeue to avoid discarding work
  when registration fails; command delivery still has no acknowledgment/replay.
- Fix destructive rclone directory synchronization, release filename validation,
  and TUN socket cleanup in the Plugins repository.
- Validation: 485 RMM Python tests, 12 Profiles tests, 23 Plugins Python tests,
  host Go/race suites, Windows/Linux agent cross-builds, PowerShell redirect and
  SOCKS shutdown regressions, Node suites, `make check`, Compose/shell/whitespace
  checks. Checked 303 relative file links across 94 Markdown files.
- See the [cross-repository review](cross-repository-review.md) for findings and
  deployment limitations. Source changes are uncommitted; plugin artifacts and
  remote lab services are unchanged.

### 2026-11-03 — Review architecture, ownership, and operator surfaces

- Fix workspace authorization gaps, deployment identity overrides, event cursor
  handling, session-prefix isolation, and overlapping canceled AI jobs.
- Repair CLI dispatch and JSON output, structured MCP results, stale browser
  responses, and delayed BloodHound launches after logout.
- Reconcile plugin publications periodically with serialized mutations, canonical
  aliases, and corrupt-inventory protection; wait for workers before closing SQLite.
- Preserve hot rollback journals during migration and reject duplicate workspace IDs.
- Update deployment, storage, plugin, history, and embedding documentation.
- Validation: 468 Python tests passed, along with `make check`, additional Node
  suites, Compose validation, shell syntax, whitespace, and 286 relative file links.
- See the [architecture review](architecture-review.md) for findings and remaining
  live-lab, shared-secret, durability, and compatibility limitations. No remote
  deployment was changed and no live Exegol or BloodHound operation was performed.

### 2026-11-03 — Verify same-name plugin delivery and revocation

- Test actual plugin serving for Alice and Bob with different bytes under the
  same filename, including a change of session ownership.
- Fix deletion reporting success when central revocation failed: retain a disabled
  workspace record and return 502 until a retry confirms removal from the cache.
- Document the shared beacon-secret trust boundary and cache revocation delay.
- All 446 Python tests, `make check`, Compose configuration, and whitespace
  checks passed. No live lab execution was performed.

### 2026-11-03 — Make central plugin storage a delivery cache only

- Remove global plugin fallback and central installation/source management.
  Resolve agent downloads and pivot readiness exclusively through session ownership.
- Use `RMM_PLUGIN_CACHE_DIR` (default `central/plugin-cache`) for authenticated
  workspace publications. Old `RMM_PLUGINS_DIR` settings remain readable but ignored.
- Remove the Compose plugin-store mount and central GitHub credential override;
  retain central profile storage. Preserve old files and document workspace migration.
- Add owner isolation, missing-owner, global-fallback rejection, central CRUD
  rejection, and scoped publish/disable regression coverage.
- Validation: all 444 Python tests passed with isolated MCP dependencies;
  `make check`, Compose configuration validation, shell syntax, and whitespace
  checks passed. No live Exegol deployment or artifact migration was performed.

### 2026-11-03 — Verify simplified BloodHound UI and connectivity

- Confirm removal of form markup, event handlers, and obsolete current documentation;
  preserve Open BloodHound, runtime status, and advanced operator commands.
- Ignore canceled requests and responses from a previous connection when updating
  connectivity indicators. Add regressions for cancellation, logout races, failure,
  and recovery, without changing the workspace's HTTP polling transport.

### 2026-11-03 — Remove the raw BloodHound operations form

- Remove the main-page action selector, run ID, JSON editor, and raw response
  form with its unused JavaScript. Keep Open BloodHound and connection status.
- Preserve CLI, MCP, REST, and intercepted WebUI shell actions. Update current
  workflow and parity documentation to reflect the simpler main page.

### 2026-11-03 — Correct the connection dot, not the title

- Restore the original title text color. The adjacent status dot now reflects
  successful HTTP responses in workspace mode, clears after failed requests or
  disconnect, and retains WebSocket status for central administration.
- `setWsStatus` keeps WebSocket transport state separate from the polling
  indicator, so workspace polling remains enabled when the dot is green.

### 2026-11-03 — Verify container-to-host MCP assumptions

- Document that bridge-mode workspace processes require a reachable host MCP
  address and listener; publishing RMM ports does not provide outbound MCP access.
- Classify nested connection, authentication, HTTP, dependency, and timeout
  failures without exposing exception text. Preserve uncertainty after dispatch.
- All 440 Python tests and `make check` passed, including UI status and login
  routing regressions. The remote Ubuntu/Exegol MCP network path remains unverified.

### 2026-11-03 — Compact workspace connection status

- Move Exegol/BloodHound readiness into a collapsible MCP control beside the
  workspace badge, with last-check semantics and explicit on-demand RMM MCP status.
- Clear verified indicators after disconnects or failed checks; retain diagnostic
  codes in the details panel. Restore green login and header titles.
- Add UI regressions for verified, failed, unavailable, and disconnected states.

### 2026-11-03 — Canonical WebUI entry URL

- Redirect `/ui` to `/ui/` on the workspace and central listeners so relative
  CSS and JavaScript URLs resolve correctly. Previously `/ui` displayed unstyled
  HTML and requested assets outside their public static route.
- Extend workspace login HTTP coverage to bare and query-bearing `/ui` URLs.

### 2026-11-03 — Repeat failure-path and deployment verification

- Isolate central and workspace child environments while preserving valid scoped overrides.
- Persist relay journal directory entries before dispatch and after result publication.
- Keep upload staging until the stream receipt commits; reject missing prefixes and
  roll back failed event transactions. Regression tests cover interrupted finalization.
- Move CLI connection diagnostics to stderr so JSON stdout remains parseable.
- Add a real-process single-preset smoke test for authenticated workspace access,
  rejection of the central administrator token, CLI output, and shutdown.
- All 438 Python tests passed with isolated MCP dependencies and no skips.
  `make check` passed, including parity for 55 MCP tools and six WebUI shell
  commands, browser contracts, and Markdown/YAML lint. AI job recovery and all
  20 plugin UI tests passed; whitespace checks were clean.
  Documentation link audit checked 279 relative links with none broken.
  Live Exegol/CE and production migration remain untested.

### 2026-11-03 — Audit unified workspace routing and event continuity

- Fix CLI/external MCP default URL to workspace port 8787 and route central
  WebAI workspace-owned JSON tools through authenticated owner-local dispatch.
  Add a real localhost HTTP relay test, scope checks, bounded results, timeout
  recovery, and durable mutation replay protection.
- Add central event epochs and durable envelope receipts. Workspace transcript
  IDs remain monotonic across migrated history and central restarts; central
  exec response IDs no longer advance the CLI's workspace cursor.
- Derive generated workspace central URLs from imported listener settings;
  reject malformed deployment metadata and mismatched workspace identity.
- Correct current startup/storage/operator documentation; 274 relative file
  links across 78 Markdown files checked without broken links.
- Validation: all 432 Python tests passed with no skips using isolated MCP
  dependencies. `make check`, AI job UI recovery, 20 plugin UI tests, and
  whitespace checks passed. Live Exegol/CE and production migration remain untested.

### 2026-11-03 — Unify single and multiple workspace deployments

- Central runtime now requires workspace ownership; legacy server storage and
  embedded CLI startup fail with migration guidance. Central starts no CE runtime.
- Add `rmm_deployment.py` preparation and process supervision for single/multi
  presets, generated scoped credentials, and optional saved central settings import.
- Assign new sessions immediately when exactly one workspace is registered;
  preserve prior ownership and multi-workspace claiming behavior.
- Add copy-only legacy migration with source archive, readable history/artifact
  imports, compatible settings merge, and explicit archive-only state limitations.
- Central UI presents administration and skips AI/BloodHound polling; operators
  use the workspace UI, CLI, and MCP endpoint. See the deployment and migration guides.
- Validation: all 417 Python tests passed with isolated MCP dependencies;
  `make check` passed including operator parity, UI contracts, and Markdown/YAML lint.
  No live Exegol deployment or operator data migration was performed.

Container discovery validation: all 402 Python tests passed with isolated MCP
dependencies; `make check` and whitespace checks passed. No live Exegol/CE
execution was performed for this change.

### 2026-11-03 — Discover the owning Exegol container automatically

- Make `RMM_EXEGOL_CONTAINER` optional: use the installed MCP container-list
  tool and require exactly one running candidate to pass workspace identity
  verification before starting or reusing CE. Explicit overrides remain verified.
- Bound discovery output and identity probes; expose the selected container
  and distinct discovery failures without starting stopped containers.
- Update deployment guidance and mark discovery complete in the backlog.
  Separate-host execution over Tailscale/WireGuard remains planned; shared
  filesystem/network-namespace requirements are unchanged.

### 2026-11-03 — Plan separate Exegol deployment

- Add same-host container separation and remote Exegol over Tailscale/WireGuard
  to the technical backlog, including workspace identity, optional container
  discovery, reachable endpoints, browser proxy access, and reconnect tests.
- No runtime or deployment behavior changed; current namespace restrictions
  still apply.

### 2026-11-03 — AI concurrency technical and surface audit

- Rechecked scheduler ordering, failure handling, caller-scoped resolution,
  direct execution, and registered MCP handlers. No new implementation defect
  was found; endpoint communication files remain unchanged.
- Clarified numeric limit clamping, conversation-local host ordering, and
  WebUI/CLI/MCP submission, inspection, cancellation, and configuration boundaries.
- All 398 Python tests passed without skips using cached MCP dependencies;
  all 65 JavaScript checks passed. `make check` passed, including operator parity
  (55 MCP tools), WebUI contracts, and Markdown/YAML lint.
- Live endpoint latency and Vectra detection remain untested.

### 2026-11-03 — Bounded AI orchestration concurrency

- Run approved independent tools concurrently within a model round, with a
  default bound of four and environment-only serial rollback.
- Resolve session references through the caller's API scope; preserve order for
  commands sharing a session or hostname. Unknown tools and mutations remain
  barriers. Preserve provider call IDs and transcript order.
- Offload blocking direct calls and approved MCP handlers; preserve endpoint
  polling, jitter, command delivery, and result submission behavior.
- Document scheduling and cooperative cancellation in `ai-background-jobs.md`.
- All 398 Python tests pass with no skips, including fourteen concurrency tests
  and registered MCP dispatch with cached MCP dependencies. `make check` and
  `git diff --check` pass; code and manual security reviews found no remaining
  blockers. Live endpoint/provider performance and Vectra detection remain untested.

### 2026-11-03 — Repeat technical verification

- Correct read-only relay result retention to start thirty seconds at completion,
  not submission; add a slow-reply regression test for health and library actions.
- All 384 Python tests passed with no skips using cached MCP 1.30.0 dependencies
  in an isolated temporary directory. Registered MCP invocation now passes;
  the downstream API is mocked and live Exegol remains untested.
- Rechecked operator parity, browser contracts/tests, documentation lint and
  links, catalog counts/provenance, AI job UI recovery, and whitespace.

### 2026-11-03 — Technical, operator parity, and documentation audit

- Fix BloodHound fallthrough in both interactive shells; add a session-independent
  WebUI operations form and action-set parity checks for all fifteen actions.
- Invalidate Exegol readiness on owner configuration changes, reject malformed
  API options, and prevent partial-file ingestion failures from becoming ready.
- Harden library metadata errors and GUID lookup; add a real localhost HTTP
  discovery test, browser dispatch tests, and a registered MCP invocation test.
- Correct owner configuration, skill loading, workflow, and reference-library
  documentation. See the [audit findings and parity matrix](bloodhound-technical-audit.md).
- Full Python suite: 383 tests, 382 passed, one skipped because the development
  interpreter lacks the MCP SDK. Live Exegol/CE validation remains pending.
- `make check` passed (parity, WebUI contracts, browser/shell tests, lint), as
  did AI job UI recovery tests and `git diff --check`.

### 2026-11-03 — Import the complete official BloodHound query library

- Preserve all 236 queries from the pinned SpecterOps snapshot, including
  original Cypher/metadata, raw source, revision, paths, and checksums.
- Add paginated metadata search and single-entry retrieval across REST,
  CLI, MCP, and AI, without injecting the library into the model prompt.
- Keep originals reference-only and map reviewed adaptations to the separate
  sixteen-template execution allowlist; expose conservative compatibility notes.
- Provide a deterministic local importer and tests; no live queries or
  automatic upstream updates are performed.
- Validation: all 374 regression tests passed, followed by all four catalog
  tests after adding a source-mapping regression check. `make check`, AI job UI
  checks, and `git diff --check` passed. Live Exegol/CE validation remains pending.

### 2026-11-03 — Name web skills explicitly

- Rename all sixteen web skill files and IDs from `offensive-*` to `web-*`;
  update internal skill references while preserving upstream attribution URLs.
- Migrate saved selections and disable flags across server/workspace/browser;
  keep NetExec and privilege-escalation IDs unchanged and optional bodies lazy.

### 2026-11-03 — Expand the DCOnly BloodHound investigation catalog

- Expand four templates to sixteen bounded graph queries using pinned
  SpecterOps query-library and Python collector sources with MIT attribution.
- Cover privileged membership, account flags, delegation, direct object/GPO
  control, replication-right candidates, and foreign group membership.
- Enforce requested-method coverage before network execution and preserve
  query provenance, catalog hash, interpretation, and completeness warnings.
- Expose non-executable deferred ideas for local privileges, sessions/local
  administrators, and ADCS. PR #1999 was closed unmerged; its proposed local
  privilege edges are not assumed available in the deployed CE schema.
- Update analysis guidance; see [query catalog](bloodhound-query-catalog.md).
  Live CE query-engine compatibility remains a deployment validation step.
- Validation: 362 Python tests, `make check`, and whitespace checks passed;
  query tests use fixtures and do not contact the Ludus directory or live CE.

### 2026-11-03 — Separate AD collection and adapt Claude-Red investigation skills

- Split Python BloodHound CE/DCOnly collection from evidence-driven graph
  analysis. Preserve legacy skill selections and explicit disablement.
- Adapt NetExec, Windows/Linux privilege escalation, and all 16 upstream web
  skills as individual on-demand entries with pinned provenance and MIT notice.
- Keep two core skill bodies in the initial prompt; optional bodies remain
  lazy. Add discovery and selection-migration regression coverage.
- Add ldeep as a second-method backlog item with explicit coverage and output
  compatibility work. It is not implemented or used as a fallback.
- See [Claude-Red adaptations](claude-red-adaptations.md). No live lab actions
  or technique validation were performed while editing these skills.
- Validation: 359 Python tests, AI/BloodHound UI logic tests, `make check`,
  and whitespace checks passed. Stale combined-skill overlays are excluded.

### 2026-11-03 — Require Exegol and manage CE startup deterministically

- Require the configured Exegol operator workspace for AI and mutating
  BloodHound operations; preserve configuration and agent-management access
  when prerequisites fail. The separate central server remains independent.
- Start the CE lifecycle in the workspace/standalone service through MCP,
  with container/namespace verification, single-flight startup, and durable
  uncertain-dispatch handling. No model or loaded skill controls startup.
- Add shared `health` and `ensure` actions and WebUI readiness. Reconnects
  inspect health; opening CE can recover a confirmed stopped service.
- Keep DCOnly collection and the dedicated-origin browser proxy. Exegol MCP,
  CE local login, and Ludus behavior still require live deployment validation.
- Resolve central AI MCP settings through a private owner-runtime relay;
  ignore browser overrides and keep credentials out of the disk journal.
- Validation: 355 Python tests, both browser logic suites, `make check`, and
  whitespace checks passed. No live deployment was performed.

### 2026-11-03 — Open BloodHound through the workspace or standalone proxy

- Add an owner-local, separate-origin browser proxy and an Open BloodHound
  WebUI button. REST/CLI/MCP expose the same `ui` launch action.
- Exchange short-lived one-use links for browser admission while retaining
  CE's own login. Keep adapter credentials out of browser requests.
- Document remote workspace port/hostname configuration, local-login scope,
  session lifetime, and the distinction from the central workflow relay.
- Added proxy transport/security, UI launch, and operator-surface tests.
  Live Exegol CE and Ludus browser validation is still pending.

### 2026-11-03 — Route BloodHound CE startup through Exegol MCP

- AD workflow now checks/reuses CE in the selected workspace container and
  starts the existing service through Exegol MCP only when needed.
- Separate service startup from adapter collection/import/query operations;
  require authenticated readiness and retain DCOnly enforcement.
- No automatic install, database reset, credential reset, or live startup.

### 2026-11-03 — Add persisted BloodHound CE collection and graph workflow

- Add owner-local REST, CLI, MCP, and Web AI actions for readiness, run creation,
  asynchronous collection/import, ingestion polling, verification, and queries.
- Relay central AI calls to their authenticated workspace with cached replies
  and durable local intent so request redelivery does not repeat operations.
- Use an existing matching Kerberos cache and CE collector; validate CE v6
  artifacts, hashes, expected identities, and complete ingestion before queries.
- Save bounded query evidence and directed candidate paths. Preserve ambiguous
  operations without automatic replay; keep detection explicitly unverified.
- Add a four-query catalog and rewrite the AD skill around the actual adapter.
  See [workflow](bloodhound-workflow.md) for setup, limits, and live validation.
- Tests cover a signed loopback CE API and failure/recovery cases. No live
  Ludus collection, BloodHound deployment, or detector validation performed.

### 2026-11-03 — Load optional AI skills on demand

- Inject only operator boundaries and completion reporting initially; expose
  optional metadata and a read-only `load_skill` tool for both tool transports.
- Keep per-run snapshots, exact-ID lookup, duplicate-load suppression, and
  truthful loaded-ID progress. Saved exclusions remain respected.
- Without an explicit selection, server and workspace offer all enabled skills.
  Add tests for body isolation, lookup rejection, per-run state, and collisions.

### 2026-11-03 — Align lab skills with demo execution and evidence

- Document the targeted Claude-Red comparison without importing its catalog.
  PCAP recording is a project outcome in the Ludus range, not an AI skill.
- Bound prerequisite discovery to the task, clarify route authorization,
  preserve protocol requirements across collector fallbacks, and retain
  completion evidence before retrying long operations.
- Document deployment trials and runtime limitations in
  [lab skill review](lab-skill-review.md). No live lab validation performed.

### 2026-11-03 — Show AI execution context and enforce Exegol prerequisites

- AI chat shows the resolved tool path, MCP and Exegol status, and loaded skill
  IDs from persisted job progress, including after reconnecting.
- Exegol requests fail explicitly when MCP is disabled or unavailable.
- Resolve skills once per run and distinguish loaded instructions from proven
  execution. Runtime details exclude URLs, credentials, and skill bodies.

### 2026-11-03 — Recover model request timeouts without replaying tools

- Retry model transport timeouts twice with bounded backoff, preserving the
  current conversation and completed tool results for all three providers.
- Check interruption before retrying and retain exception diagnostics on
  exhaustion. HTTP errors and malformed responses still fail without retry.
- Add regression coverage for recovery, exhaustion, and interruption; see
  [background jobs](ai-background-jobs.md) for runtime limits.

### 2026-11-02 — Retune AI skill guardrails to destructive-actions-only consent

- Skills no longer gate movement and progression: target selection, subnet
  probing, reuse of found secrets, lateral technique switching, SOCKS/TUN
  pivot start, directory queries (ADWS/LDAP/legacy fallbacks), BloodHound
  collector switches, agent deployment, and HF classification with copy
  staging and rclone transfer now proceed autonomously within the lab.
- `operator-boundaries` remains the destructive-action gate: settings,
  password/credential changes, and pre-existing file deletion/overwrite/move
  still require explicit consent; agent-created files may be cleaned up freely.
  The no-installation rule on execution hosts is unchanged.
- Added file deletion to the consent list (previously implicit), a
  destructive-only scope paragraph so the AI does not over-ask, and the
  persistence (`install_persistence`) gate is retained.
- Technical verifications (upload delivery, relay readiness, registration
  proof, secret redaction) are unaffected.

### 2026-10-30 — Verify cross-session shell routing and operator parity

- Commands retain their captured full session ID across asynchronous UI work;
  late responses cannot write into another selected shell or clear its input.
- Events and successful exec responses carry session identity. Rejected scoped
  exec lookups fail closed instead of falling back to global session lookup.
- MCP, shared AI tools, CLI, and WebUI support forward transcript pagination;
  CLI `events --history` reads archived transcripts. Added two-session provider,
  browser response-order, and operator surface regressions.
- Documentation distinguishes originating AI chat/job from each tool's target
  session and explains the limits of session-bound job cancellation.

### 2026-10-30 — Recover shell transcripts and interrupt killed-session AI jobs

- Live and archived shells retrieve retained events in forward pages beyond the
  500-event live buffer; reconnect notifications trigger ordered recovery.
- Session deletion interrupts associated AI jobs and releases pending execution
  waits. Concurrent executions are rejected; unrelated echoed results and
  operator audit events cannot complete a command wait.
- Per-session event publication is serialized so workspace cursors cannot skip
  a delayed lower event ID. `_record_event` owns the session event lock;
  `_record_event_ordered` persists and publishes while that lock is held.
- Regression coverage includes transcript pagination, stale UI responses, job
  interruption, waiter release, and concurrent event publication. Remote exit
  remains cooperative at the next server contact. See
  [transcript recovery](shell-transcript-recovery.md) and
  [background jobs](ai-background-jobs.md).

### 2026-10-30 — Confirm artifact delivery before deployment

- Deployment and lateral-movement instructions now require a matching agent
  upload success result before dependent copy, extraction, or execution.
- Record an event cursor before queuing, exclude stale results, and verify the
  staged digest when overlapping transfers make attribution ambiguous.
  Unresolved delivery stops dependent actions without automatic re-upload.

### 2026-10-30 — Autonomous agent deployment for the AI (server-configured artifacts)

- Added `POST /api/v1/agent/deploy/script`: renders `client_rmm.ps1` with the
  active beacon URL and the server's own `RMM_BEACON_SECRET`, stores it under
  `RMM_logs/agent-deploy/` (served by `/artifacts/agent-deploy/`), and returns
  path/size/SHA-256 — never the secret.
- Extended `POST /api/v1/agent/go/build` with `use_server_config`: missing
  connection values are filled from the active transport and server secret; the
  build result now includes the server-local ZIP `path` for staging.
- New operator tools across MCP, web AI, and CLI: `deploy_agent_script`,
  `build_go_agent`, plus CLI `agent script|deploy-script|go-build`; parity
  script updated (52 tools).
- Rewrote the `agent-deployment` skill for the fully autonomous chain:
  render/build → `queue_upload` → lateral copy/execute → registration check,
  with `no_active_beacon_url`/profile prerequisites documented.
- Added `tests/test_agent_deploy.py` (13+4 tests) covering render validation,
  endpoint behavior, secret non-disclosure, and server-config fills.

### 2026-10-30 — Add the agent deployment skill

- Added `ai-skills/agent-deployment.md` (`default: false`) documenting how the
  AI deploys an RMM agent on another authorized machine by composing existing
  tools: `get_agent_script` for the template, operator-supplied or reused
  config, `queue_upload`/lateral copy for staging, a lateral execution method,
  and registration verification through `list_sessions`.
- Guardrails: operator intent and authorized scope required, the beacon secret
  and patched script stay out of chat output, and executed/registered/verified
  are reported as distinct states.
- Cross-referenced from the lateral-movement skill; Go agent builds remain a
  WebUI/REST operator action.

### 2026-10-29 — Add the lateral movement technique-selection skill

- Added `ai-skills/lateral-movement.md` (`default: false`) teaching the AI that
  several techniques can reach the same authorized target and that per-technique
  failures are normal: remote services, WMI, WinRM, scheduled tasks, RDP,
  DCOM, pass-the-hash/ticket from Exegol, and MSSQL.
- Documented failure classification (connectivity, authentication,
  authorization, policy, detection) with the guidance to diagnose, then move to
  the next authorized technique instead of stopping at the first error or
  silently broadening scope.
- Review added completion checks and stop conditions, corrected error-code
  namespaces, and required sanitized evidence and cleanup reporting. Outcomes
  distinguish verified success, partial completion, failure, and uncertainty.

### 2026-10-29 — Compact injected AI skills

- Consolidated repeated instructions in dispatch, identity/profile resolution,
  local reconnaissance, AD method selection, embeddings, and pivot reporting.
- Preserved skill IDs and default/always settings. Kept the skills self-contained
  because the current loader injects selected bodies without reference retrieval.
- Replaced the AD collection query cookbook with schema-aware analysis guidance
  and distinguished in-place analysis from artifact transfer.
- Removed raw-secret output examples and invalid/ambiguous AD identity examples;
  retained scoped collection, ownership, runtime limits, and evidence requirements.
- Checked frontmatter preservation, Markdown fences, and diff whitespace. No
  runtime code or operator surfaces changed.

### 2026-10-29 — Add scoped local secret hunting to the baseline skill

- Extended `ai-skills/local-recon-before-network.md` (default-enabled) with a
  secret-hunt stage after the local baseline: scheduled tasks, services,
  web/app configuration, unattend/sysprep files, GPP `cpassword`, autologon
  registry, command histories, and client tool configs, using built-in
  commands first.
- Deployment of compiled situational-awareness tools such as Seatbelt is
  documented as a last resort with operator intent, scoped command groups,
  and the approved RMM upload/plugin path.
- Guardrails: findings are reported as location/type/unlocked account without
  raw values, unrelated user files stay out of scope, and using a found secret
  for a new action requires the operator's intent.

### 2026-10-29 — Rename and extend the AD collection skill into analysis

- Renamed `ai-skills/python-bloodhound.md` to `ai-skills/ad-collection-analysis.md`
  (id `ad-collection-analysis`, still optional and off by default).
- The skill now explains that Python BloodHound is a good way to collect AD
  data, that the AI must download the collected output and analyze it on the
  operator side, and that BloodHound import is optional — direct JSON
  manipulation in Exegol (`jq`/Python) answers most questions.
- Added a curated catalog of common analysis goals with BloodHound Cypher
  queries and their direct-JSON equivalents: Domain Admins, shortest paths,
  Kerberoastable/AS-REP roastable accounts, delegation, DCSync, ACL abuse,
  GPO control, sessions, and local admin reach.
- Updated cross-references in `docs/web-ai-skills.md` and the
  `local-recon-before-network` skill.

### 2026-10-29 — Require a local baseline before network discovery

- Added the default-enabled `local-recon-before-network` AI skill for identity,
  token groups/privileges, OS, local networking, domain membership, and DC hints.
- Linked the pivot skill to this prerequisite; existing recent evidence can be
  reused, and unknown DC information is distinguished from live discovery.

### 2026-10-29 — Add an optional Python BloodHound preference skill

- Added `ai-skills/python-bloodhound.md` with `default: false` for AD graph
  collection from the operator environment.
- Documented precedence over the ADWS-first collection workflow when selected,
  while retaining current-token identity guidance and explicit task scope.

### 2026-10-29 — Add the RMM AI document embeddings skill

- Added `ai-skills/document-embeddings.md` in the server AI skill format,
  covering purpose, profiles, tool execution, workspace ownership limits,
  WebUI usage, copying, and exact-event results.
- Enabled by default for operators without a saved skill selection; existing
  selections can enable it through AI → Skills.

### 2026-10-29 — Expose embedding panel run failures beside the button

- Run validation, submission progress, API failures, and queue confirmation
  now appear beside the run button instead of only at the dialog header.
- Opening the panel prefills an empty session field from the selected session
  while preserving explicit input.
- All 18 embedding UI/shell tests pass. The reported live execution failure
  still needs the actual validation or API error to establish its cause.

### 2026-10-29 — Execute embeddings directly from the WebUI shell

- Added `embeddings run <profile> --document <path>` for the selected session,
  with help and completion support. It directly queues through the embeddings
  API without opening the panel.
- Invalid arguments stay local instead of reaching the Windows interpreter.
- Quoted Windows and UNC paths preserve backslashes; errors do not show a
  successful queued echo. Regression tests cover routing and failure paths.
- Actual plugin runs continue through the existing audited plugin queue.

### 2026-10-29 — Check Go agent Quick Tunnel connection configuration

- Verified authenticated registration through a local HTTPS reverse proxy;
  the beacon header is preserved and incorrect credentials produce HTTP 403.
- Added pre-build checks for a stale Quick Tunnel hostname and a supplied secret
  that differs from the server's active beacon secret. The current-URL button
  refreshes transport metadata rather than using cached state.
- Clarified embedded settings, launcher behavior, and target environment
  precedence. The reported deployment failure still requires its exact error
  to distinguish credentials from URL/origin connectivity.

### 2026-10-29 — Audit and repair shutdown paths

- Added unconditional central cleanup for signals, console exits, partial bind
  failures, accepted sockets, transport helpers, compiler children, and storage.
- Fixed workspace same-thread shutdown deadlocks, interrupted upstream requests,
  worker draining, polling waits, and SQLite cleanup order.
- Fixed WebSocket/SOCKS socket leaks, helper process reaping, late resource starts,
  and partial MCP context initialization cleanup.
- Added Go cancellation propagation and PowerShell process/runspace finalizers;
  the external SOCKS PowerShell plugin now cleans up interrupted relays.
- See [shutdown behavior](shutdown.md) for ownership, tests, graceful termination
  timing, and forced-kill/platform limitations.
- Validation: all 218 Python tests and `make check` pass. Go tests with the race
  detector, `go vet`, Windows/Linux cross-builds, and both executable PowerShell
  cleanup tests pass. Native Windows shutdown remains unverified.

### 2026-10-29 — Restore workspace registry input compatibility

- Preserve trimmed workspace IDs/tokens and the legacy `workspace_id` fallback
  when validating environment overrides and saved configuration.
- Report secret-safe JSON syntax or entry-validation errors at startup instead
  of an uncaught settings traceback. Malformed credentials remain rejected.
- Added regression coverage for both registry formats, normalization, and
  executable startup diagnostics without credential disclosure.

### 2026-10-29 — Validate persistent settings and named tunnel integration

- Completed startup configuration wiring across service consumers and client
  entry points, including flag precedence and active-versus-saved provenance.
- Restricted central settings and transport mutations to administrators and
  removed administrative credential fallback from workspace AI/MCP calls.
  Internal MCP children cannot load unrelated client configuration; saved
  Exegol credentials follow only their configured endpoint.
- Validation: all 195 Python tests, all 39 JavaScript controller tests, and
  `make check` pass. The external connector's 10 tests also pass. Integration
  coverage starts a real local server, checks saved named-profile autostart
  with a fake connector, rotates authentication, and verifies restart behavior.
- Live Cloudflare routing and browser visual QA have not been performed.

### 2026-10-29 — Persistent service configuration and named tunnels

- Added owner-scoped service configuration through API, UI, CLI, MCP, and an
  offline initialization command. Secrets are write-only in configuration read
  views; saved changes apply after service restart. Explicit environment and
  startup flags remain visible overrides for migration.
- Added existing remotely managed Cloudflare named-tunnel configuration alongside
  Quick Tunnels. Central transport remains separate from workspace ownership.
- Documented environment migration, bootstrap exceptions, configuration
  precedence, and persistent-volume initialization. Removed Compose operational
  defaults that would otherwise override saved settings on every restart.
- Validation results are recorded after implementation checks complete.

### 2026-10-29 — Clarify the embedding dialog introduction

- Replaced the developer-oriented introduction with operator-facing guidance
  on classification, reviewing results, and optional local copies. Retained
  processing location and supported-file limitations in the supporting text.

### 2026-10-29 — Share repository-owned embedding defaults across interfaces

- Moved model settings, financial label descriptions, and copy defaults into
  `examples/embedding-profile.json` as the canonical preset. The WebUI loads
  the validated configuration from `GET /api/v1/embeddings/defaults` and no
  longer contains a separate copy of the preset.
- Added `embeddings profiles defaults [--output FILE]` in the CLI and
  `embedding_profiles(action="defaults")` in MCP. Reading defaults does not
  modify workspace records; saving a profile creates the durable snapshot.
- Missing/invalid repository configuration produces an explicit API error;
  the editor stays disabled until defaults load successfully and can retry.
- Tests cover server/workspace access, CLI/MCP retrieval, saved-profile
  preservation, changed repository defaults, and browser error/retry behavior.
  All 159 Python tests, 34 JavaScript controller tests, and `make check` pass.

### 2026-10-29 — Default new embedding profiles to financial classification

- New WebUI profiles use the requested `strategic-financial` and `other`
  descriptions, enable local copying for `strategic-financial`, and require
  a similarity score of at least 0.4. The selected model remains public MiniLM.
- Existing saved/imported profiles retain their settings. New-profile and
  post-delete resets restore the same defaults, with visible copy guidance.
- Regression coverage verifies exact descriptions and settings through
  save/export and resets, alongside legacy and custom profile compatibility.

### 2026-10-29 — Simplify the embedding profile editor

- Added the tested MiniLM preset and collapsed advanced model controls;
  custom profile imports preserve their model, prefixes, and authentication.
- Replaced label JSON with editable name/description rows and copy-label JSON
  with checkboxes. Copy settings appear only when enabled, and selected-label
  mode cannot silently fall back to copying all documents.
- Added optional similarity filtering, visible path examples, contextual help,
  and a live run summary. Existing CLI/REST/MCP profile formats are unchanged.
- Controller regression tests cover old and custom profiles, preset switching,
  duplicate copy selections, label limits, filter toggles, and run validation.
  All 31 JavaScript controller tests and `make check` pass.
  Browser visual QA is unavailable because computer-use permissions are not
  enabled. No plugin rebuild is required for this editor-only change.

### 2026-10-29 — Align embedding editor and CLI with the updated plugin

- Fixed plugin tokenizer truncation inherited from serialized configuration,
  directory-depth counting, and failed-scan deduplication/document accounting.
  Regression tests cover full token retention, the eight/nine-level boundary,
  and explicit paths following a failed directory scan.
- The WebUI now preserves and edits all three copy settings, checks them for
  unsaved changes, and documents chunking, directory/UNC inputs, and local copy
  destinations. Result counts include error rows explicitly.
- CLI profile JSON and full result exports already preserved these fields;
  updated CLI/MCP help and added HTTP-backed CLI round-trip coverage for copy
  settings, directory/UNC dispatch, and result metadata.
- Validation: plugin Go tests and `go vet`, all 26 JavaScript controller tests
  (including six embedding tests), all 157 Python tests (including twelve
  embedding tests), and `make check` pass. Windows native inference and live agent
  execution have not been rerun; an updated DLL must be built and installed
  before using the changed plugin behavior.

### 2026-10-29 — Accept directory paths in embedding requests

- The autonomous document-embeddings DLL now enumerates listed directories
  itself: directory entries expand, in lexical order and without following
  links, to contained supported files up to eight levels deep, bounded by the
  32-document limit; expansion beyond it fails explicitly instead of
  truncating. Files found both explicitly and through a directory are
  embedded once, and unusable paths return per-path error rows.
- Long documents are chunked instead of truncated by the same DLL, and UNC
  SMB paths are covered by validation tests. See the
  [DLL guide](https://github.com/CyrilleFranchet/Minimal-RMM-plugins/blob/feature/autonomous-document-embeddings/docs/document-embeddings.md).
- `result_payload` in `rmm_embeddings.py` now accepts up to 64 result rows
  with at most 32 embedded documents, so enumeration error rows save
  alongside embeddings; covered by
  `tests/test_rmm_embeddings.py`.
- New opt-in profile fields `copy_documents`, `copy_labels`, and
  `copy_threshold` make the autonomous DLL copy embedded documents matching
  the selected labels — and score threshold — into a fresh temporary
  directory on the target, organized by label, reported as `copy_directory`
  and per-row `copied_to` result fields.

### 2026-10-28 — Skip identical installed plugin releases in the UI

- Compare release filenames and SHA-256 digests with the actual runtime
  inventory; dim and disable matching entries and exclude them from Select all.
- Disable successful installations immediately while keeping failed downloads
  and failed workspace synchronization retryable. Failed inventory requests
  display a warning and leave installation available.
- Regression tests cover matching hashes, changed hashes, successful installs,
  unavailable inventory, and failed synchronization.

### 2026-10-28 — Display the connected deployment mode

- Show Standalone, Central in workspace mode, or Workspace with its ID in the
  header and explain storage ownership in Config using live health responses.
- Refresh on connection and health probes; reset to unknown on disconnect.
- Controller coverage verifies each mode and the unknown fallback.

### 2026-10-28 — Make source list loading explicit

- Refresh sources whenever Config opens, independently of session/history
  initialization. Display loading, empty-store, and request errors beside the
  source selector, and reject malformed lists instead of showing a blank list.
- Preserve saved rows on refresh failures and never silently reseed deleted
  sources. Added regression coverage for Config opening and empty/error states.
- The specific failure on the deployed instance remains unconfirmed pending
  its source-load error message.

### 2026-10-28 — Repair source save feedback and separate source editing

- Move New/Edit source into a dedicated dialog with Enter-to-save, visible
  errors, cancel/Escape, immutable existing IDs, and duplicate-ID protection.
- Display the confirmed saved source immediately and retain existing rows
  after refresh failures; show workspace-routing error details.
- Prefill the standard GitHub repository for new sources. The existing backend
  default repository and one-time seeding behavior are unchanged.

### 2026-10-28 — Explain UI fields and collapse Config sections

- Add hover and assistive-technology descriptions to Config and common login,
  agent, pivot, AI, and embedding controls. Source ID and Label also have
  visible definitions with examples.
- Collapse every Config disclosure, each time
  the dialog opens. Form values and saved settings are preserved.

### 2026-10-28 — Simplify Config and plugin selection

- Follow-up: expand Config to a maximum of 76rem with viewport gutters;
  allow source and repository controls to grow into the available space.
- Split Config into plugins, installed assets/manual uploads, beacon transport,
  and import/export sections; widen the dialog and constrain scrolling.
- Replace the plugin dropdown with labeled checkboxes and sequential batch
  installation, preserving release/checksum pins and failed items for retry.
- Show credential presence outside the source editor and clarify that the
  credential field takes a service environment variable name, not an OAuth token.
- Ten plugin controller tests pass, including batch partial failure and retry.
  `make check` also passes. Live OAuth access has not been verified, and browser
  visual QA was unavailable because no browser connector is present.

### 2026-10-28 — Consolidate deployment guidance and fix login prerequisites

- Added one [deployment guide](deployment.md) for Ubuntu central + Exegol
  workspaces, with clearly separated Compose and standalone alternatives.
  Native central/workspace environment templates preserve JSON quoting and
  distinguish administrator, beacon, workspace, and local operator credentials.
- Removed stale shared-plugin-copy and wrapper guidance; documented role-local
  stores, source/version setup, manual claims, namespace access, optional Go
  generation/providers, persistence, and update procedures.
- Fixed workspace login bootstrapping: static GET UI assets load before local
  token authentication, while APIs and other methods remain protected. Added
  real HTTP regression coverage for auth and traversal boundaries.
- Added `iproute2` and CA certificates to the runtime image for Linux TUN and
  HTTPS downloads; image startup still performs no compilation. Corrected
  the beacon-bind help text to match the actual loopback default.
- Validation: `make check`, all 153 Python unit tests, Compose configuration
  parsing, native environment shell/JSON checks, and documentation link checks
  pass. No Docker image build, container deployment, or CI workflow was run.

### 2026-10-28 — Retire the startup build wrapper

- Removed `run_server.py`; `server_rmm.py` is the direct runtime entry point.
  Updated quick-start, profile, plugin, and workspace instructions accordingly.
- Native TUN helper preparation remains an explicit `make tun-build` step or
  part of the Docker image build. Existing TUN readiness checks report a
  missing executable when the operator requests TUN, without a startup build.
- Added migration instructions for service commands, working directories,
  and the removed rebuild flag/environment switch in [server startup](server-startup.md).
- Validation: `make check`, direct server `--help`, and server/workspace
  missing-helper checks pass. No compiler, helper process, or CI build was
  started. Remaining wrapper references are historical notes and migration guidance.

### 2026-10-28 — Saved plugin sources and branch versions

- Added UI, CLI, REST, and MCP source management for multiple repositories and
  branches. Settings persist in the active workspace/server asset store;
  dedicated credential references never include secret values.
- Release browsing selects the configured branch's highest numeric version.
  Installation pins the source revision, exact tag, and digest in the UI;
  editing settings invalidates stale selections. Legacy main SHA releases
  remain supported.
- Plugin publication now uses independent major/minor versions per branch:
  additions/removals/renames increment major, modifications increment minor,
  and unchanged inputs/metadata skip publication. Non-main publication remains
  opt-in through manual dispatch, with verified binary reuse across branches.
- See [source configuration](plugin-releases-operator.md) and
  [version/storage rules](plugin-releases.md).
- Validation: 151 Python tests, eleven Node controller tests, 49-tool parity,
  and repository lint pass. The plugin publisher has eighteen passing tests
  covering version increments, branch isolation, reuse, and publication guards.
- [Main version 1.0](https://github.com/CyrilleFranchet/Minimal-RMM-plugins/releases/tag/plugins-0d6e4079e367-v1.0)
  published successfully in run 40666514314 with both compiler jobs skipped.
  Live saved-source selection, private download, cached retry, and stale-source
  rejection passed. Read-only replanning reports `publish: false` for unchanged
  plugin inputs and metadata.

### 2026-10-28 — Install compiled plugins from private releases

- Added shared GitHub release browsing and checksum-verified installation to
  REST, CLI, WebUI, and MCP. Installs use exact commit tags and optionally pin
  the selected digest. GitHub credentials remain in the storage owner's process.
- Workspace installations persist locally and republish to the workspace's
  central runtime cache. Server mode uses its existing plugin store. Neither
  publication nor installation automatically executes a plugin on an agent.
- Replaced the plugin repository's temporary manual-only publication policy
  with main-branch versioned releases and reuse of unchanged compiled inputs.
  Minimal-RMM's own `main` stays v1; implementation remains on `v2`.
- Added configuration, rollback, integrity, size-limit, and implementation
  documentation in [plugin releases](plugin-releases.md).
- Validation: 137 Python tests and seven Node controller tests pass; final
  focused release tests, lint, and 46-tool MCP parity pass. Tests cover exact
  release selection, credential stripping, checksum failure, cache reuse,
  owner isolation, runtime publication, and partial synchronization failure.
- Hosted [release publication](https://github.com/CyrilleFranchet/Minimal-RMM-plugins/actions/runs/40663841398)
  passed and skipped both compiler jobs. The first durable private release
  contains eight plugin files. A live authenticated download through the new
  installer verified the autonomous DLL digest and cached retry. Local Python
  required `SSL_CERT_FILE=/etc/ssl/cert.pem`; TLS verification remained enabled.

### 2026-10-28 — Equal agent and AI panel widths

- Split the desktop workspace equally between the agent and AI panels when
  AI is open, replacing the fixed 300–360 pixel AI column.
- Preserved the session sidebar, panel divider, and stacked mobile layout.
- Validation: reviewed CSS grid sizing and responsive overrides;
  `git diff --check` passes. Browser visual verification remains pending.

### 2026-10-28 — Stop redundant plugin CI builds

- Removed automatic branch/PR triggers from the MSVC loader fixture. It now
  requires explicit dispatch or a `ci-msvc-*` validation tag; `main` stays v1.
- Plugin-repository tests and builds are manual-only, with explicit switches
  for compilation, bounded concurrency, and retained compiled artifacts.
- Canceled two redundant merge-triggered plugin runs and disabled the three
  obsolete native probe workflows on GitHub.
- Existing compiled bundle and validated ONNX DLL are cataloged with source
  revisions, checksums, expiry, and a verified local download/cache helper.
  Deployment can reuse these binaries without compiler or Actions usage.

### 2026-10-28 — Saved document embedding operator workflow

- Added dedicated profile and result APIs, CLI commands, a WebUI editor, and
  three MCP tools. Profiles persist independently of browser configuration;
  import/export uses JSON. Runtime model/auth/prefix settings remain bounded
  by the validated autonomous DLL's input contract.
- Workspace mode stores records locally in `workspace.db`; server mode uses
  `embeddings.db`. Central workspace requests are refused, including scoped
  workspace credentials against server-owned records.
- Results are saved by explicit session/event selection and can be exported
  or deleted. No automatic job correlation is claimed. Saved collections
  remain independent of transcript retention.
- Documented the required 64 MiB upload/sync limits for the 36.2 MB DLL and
  the distinction between saved `env` authentication preference and an
  already-provisioned agent `HF_TOKEN`.
- Validation: eight targeted HTTP/CLI/storage/server tests and three Node
  UI-controller tests pass. The full Python suite and `make check` pass,
  including 44-tool MCP parity and WebUI contracts. Visual browser
  verification is unavailable because computer-use permission is not granted
  in this environment; controller tests use a minimal DOM adapter.

### 2026-10-27 — Standard Windows loader for autonomous ONNX DLLs

- Added opt-in `RMMRequiresWindowsLoader` export inspection before execution.
  Marked DLLs use `LoadLibraryExW` in a separate agent child, with Windows
  handling CRT, exceptions, static TLS, and new native threads.
- The parent stages the DLL in a random directory with a protected Windows
  DACL, holds a read-sharing-only file handle until child exit, and cleans up
  after success, failure, or cancellation. Input remains on stdin. A forced
  parent termination can leave the temporary file behind.
- Removed the manual TLS and exception-table experiments from the production
  mapper. Unmarked DLLs retain the existing loader path. CLI/MCP descriptions
  now disclose temporary-file loading instead of promising all loads are
  diskless; the command schema remains unchanged.
- Added metadata bounds tests and Windows tests for native thread TLS,
  exceptions, cancellation, error cleanup, and a legacy unmarked DLL. The
  real-model test checks normalized MiniLM embeddings and classification
  through the authenticated parent/child path. Windows lifecycle and legacy
  fixture tests passed in run 40552719824. Local Go tests, Windows amd64/arm64
  and Linux cross-builds, 700k marker fuzz inputs, Python source-manifest tests,
  and `make check` passed. The full ONNX DLL build and real-agent acceptance
  passed in [plugin run 40553323301](https://github.com/CyrilleFranchet/Minimal-RMM-plugins/actions/runs/40553323301)
  with plugin revision `fb963ab` and agent revision `6f18910`.
- The real-model acceptance test now selects both MiniLM (mean pooling) and
  a pinned quantized BGE-small graph (CLS pooling) with the same DLL. It checks
  two document vectors, a strategic label, and a missing-document error for
  each model, then validates invalid-input handling and staging cleanup.
- Both real-model cases passed on Windows: MiniLM in 1.97 seconds and BGE in
  2.38 seconds. Import inspection confirmed only Windows system DLLs. The
  [validated DLL artifact](https://github.com/CyrilleFranchet/Minimal-RMM-plugins/actions/runs/40553323301/artifacts/12763491713)
  is 36,232,192 bytes, with SHA-256
  `a08000ab452a475f708293743f91231ca5f31317f4690b98cb41464841aae2e6`.
  Validation used the actual Go agent process in Windows CI; deployment to a
  managed host is separate. The DLL needs the updated agent and temporary
  on-disk staging, but no separate ONNX Runtime, VC runtime, or Python install.

### 2026-10-27 — Prototype an MSVC plugin loader test

- Added a Windows CI fixture built with MSVC `/MT` and a child-process test of
  the agent's in-memory PE mapper, including a C++ constructor and exception.
- Registered x64 unwind metadata with `RtlAddFunctionTable` before the mapped
  DLL's entry point runs. Corrected the documented mapper limitations.
- Local cross-compilation passed; the statically linked ONNX Runtime probe
  remains to be validated by its separate Windows CI job.
- Windows CI confirmed the `/MT` fixture has no VC runtime DLL import and its
  global constructor runs. `RtlLookupFunctionEntry` finds mapped unwind data,
  but an ordinary caught C++ throw terminated the child with `0xe06d7363`.
  The manual image is not registered for MSVC CRT module-base lookup. A
  fixture-local C bridge that supplies the image base made the same exception
  test pass in Windows CI. ONNX Runtime linking and execution remain open.
- A separate plugin-repository Windows probe linked a Go C archive into an
  MSVC `/MT` DLL. Explicitly starting the Go runtime from its exported entry
  point passed both normal `LoadLibrary` and this agent's in-memory mapper.
  This preserves a possible route to reuse the existing Go document pipeline
  in a single native DLL. The plugin repository now has an ONNX C++ bridge,
  Go autonomous build tag, and Windows combined-DLL workflow. The first
  static ONNX Runtime link succeeded in CI; mapped inference and the combined
  document workflow still require Windows CI validation. A subsequent
  Windows job successfully linked the Go archive and static ONNX Runtime
  into `document-embeddings-autonomous.dll`. Its artifact upload failed while
  traversing an unrelated protected `_deps` directory; the plugin workflow
  now uses the exact DLL path and is rebuilding for import and mapper tests.
- Extended the mapped-plugin fixture test to accept a JSON result substring
  and a three-minute timeout for the public-model end-to-end check.
- The combined DLL passed Windows import inspection with only system DLLs and
  executed under the normal Windows loader. Its first run through the manual
  mapper crashed in an MSVC static TLS access. Added an experimental
  current-thread PE TLS template and callback setup to the mapper; the
  diagnostic workflow is validating the already-built DLL without rebuilding
  ONNX Runtime.
- The validation-only mapped request now reaches the embedded Go pipeline.
  A real model request exposed a second null static-TLS slot after Go entered
  its download path. The plugin branch now restores the mapped TLS block at
  each native ONNX boundary and locks Go execution to one OS thread. Its
  MSVC helper compiled in a short Windows job; the full DLL rebuild and
  model-inference retest are pending. A separate short Windows fixture
  deliberately replaced the thread TLS vector; the helper restored a
  thread-local value through the actual agent mapper.
- The rebuilt single DLL passed Windows dependency inspection: it imports only
  Windows system DLLs and needs no separate ONNX Runtime or VC runtime DLL.
  A pinned public MiniLM model produced an embedding and strategic label under
  the normal Windows loader (plugin CI run 40548809398). The same request
  crashes under the in-memory mapper at a native static-TLS access on an ONNX
  Runtime worker thread (RVA `0xF478D7`, TLS index 4096, null block). The
  current-thread TLS repair cannot cover threads created later. The plugin is
  therefore a prototype, not a working Go-agent feature. The next step is a
  loader design that initializes static TLS for every native thread, or a
  standard Windows loader path for this DLL, followed by the real-model test.

### 2026-10-15 — Add Exegol MCP and RMM pivot routing skill

- Added the default `exegol-rmm-pivot` AI skill to distinguish RMM agent
  control from Exegol command execution and to select SOCKS5 or TUN when an
  Exegol tool needs access to an agent-reachable network.
- Documented live Exegol tool discovery, namespace ownership, agent plugin
  prerequisites, current TCP/UDP-only TUN behavior, and temporary pivot
  cleanup.
- Validation: AI skill loading test and `git diff --check` pass.

### 2026-10-15 — Align Go agent command dispatch

- Matched the Go Windows agent with the PowerShell agent for CMD dispatch:
  exact `ls` maps to `dir`, `cmd:` is explicit, and `PS:` / `powershell:` /
  `pwsh:` accept optional whitespace.
- Added the Windows `pwsh` fallback to `powershell.exe`, WebUI completion
  spacing, command-dispatch regression tests, and updated operator/AI guidance.
- Validation: Go agent tests, WebUI contract checks, Python compilation, and
  `git diff --check` pass.

### 2026-10-14 — Align TUN TCP timeout with Ligolo-ng

- Set the external `tun.dll` target-side TCP CONNECT timeout to five seconds,
  matching Ligolo-ng's agent behavior. A timeout produces no success response,
  so the local socket scanner continues to see the port as filtered.
- Updated the plugin and TUN pivot documentation and added a regression check
  for the timeout value.
- Validation: plugin host tests, TUN race tests, TUN vet, and `git diff --check`
  pass.

### 2026-10-13 — Complete agent and pivot shutdown

- Routed the embedded CLI `kill` command through `RMMServer.kill_session`, so
  it now stops active SOCKS/TUN relays, clears persisted session state, and
  finalizes session history just like the REST path.
- Made Go plugin child shutdown wait for the child runner after cancellation,
  and made persistent plugin downloads context-cancellable.
- Added explicit cleanup for the server's public SOCKS and transport managers
  during process shutdown.
- Added regression coverage for the CLI termination path.

### 2026-10-13 — Unified workspace tabs

- Moved Shell, Files & Screenshots, and Pivots into one main agent workspace
  tab bar. Files and pivot operations remain scoped to the selected live agent.
- Kept Downloads and Screenshots as global application-header controls backed by
  the shared artifact dialog, so each view continues to cover every agent.
- Kept the agent workspace focused on session-scoped operations while the global
  artifact dialog remains available without changing the selected session.
- Updated the WebUI contract checks and operator documentation.

### 2026-10-13 — TUN TCP scan false-positive fix

- Replaced the stock tun2socks TCP forwarder in `server-tun/rmm-tun` with a
  gVisor forwarder that performs the agent-side SOCKS `CONNECT` before sending
  the local SYN-ACK. Failed target connections now produce a local TCP reset
  instead of a successful handshake for every port.
- Kept the Go agent privilege-free and preserved the separate TCP and UDP TUN
  transport. The helper still does not forward target raw packets or ICMP.
- Added focused tests for TUN device parsing and endpoint metadata conversion,
  and documented relay latency and the remaining raw-packet limitation.

### 2026-10-13 — TUN relay close race and helper diagnostics

- Kept a successful private SOCKS `CONNECT` pending until the helper receives
  its success reply when the agent reports `ok` and `closed` in one poll. This
  preserves open-port results for targets that close immediately after
  accepting a TCP connection.
- Forwarded server-helper stderr to the server operator log so failed agent
  `CONNECT` attempts are visible instead of being discarded.
- Added regression coverage for the fast-close relay state and the gVisor TCP
  SYN-ACK/reset decision.

### 2026-10-13 — TUN flow diagnostics and return-path coverage

- Changed the server helper's default log level to `info`, with the
  `RMM_TUN_LOG_LEVEL` environment variable available for `debug` or `warn`.
- Added explicit server-side TCP connect-attempt and target-connect messages so
  a filtered scan can be separated from a missing agent response.
- Added an in-memory end-to-end test proving target TCP response bytes return
  through the gVisor stack to the TUN link after the local handshake.
- Documented that TCP connect scans (`nmap -sT`) are the reliable validation for
  the current socket-based transport; raw SYN scans are timing-sensitive.

### 2026-10-13 — Independent pivots and global artifact views

- Removed the SOCKS/TUN lifecycle coupling in the central server and workspace
  pivot manager. Each relay keeps its own transport manager and the Go agent
  keeps one controller per plugin, so both channels can run for one session.
- Replaced the separate Files and Pivots dialogs with a main workspace tab bar
  containing Files & Screenshots and Pivots views. Downloads and Screenshots
  remain global application-header controls.
- Added `GET /api/v1/artifacts?kind=downloads|screenshots`, including agent
  identity, session status, artifact metadata, and authenticated artifact URLs
  for server and workspace storage modes.
- Updated the WebUI contract checks, focused regression tests, README, wiki
  pages, and downloads-browser roadmap.

### 2026-10-13 — Persistent WebUI configuration and local asset uploads

- Fixed the Config dialog surface color so it remains opaque in both themes.
- Added authenticated local file uploads for plugins, AI skills, and rclone
  `.json` profile files through the existing asset API. The WebUI switches to
  a direct `profiles.json` upload control for rclone.
- Added `rmm_ui_state.py` and the `/api/v1/ui/config` GET/PATCH contract. Server
  mode stores the allowlisted UI state in `RMM_UI_STATE_DB`; workspace mode
  stores it in the existing `workspace.db` SQLite database.
- Migrated operator preferences, skill selection, agent generator values, AI
  provider state, shell history, event cursors, and theme synchronization to
  the authenticated SQLite state while keeping the API token as a browser
  login credential.
- Made the AI Skills section open by default and marked default/always skills
  in the visible catalog. Documentation and WebUI contract checks were updated.

### 2026-10-13 — Dynamic RMM-Profiles and operator asset management

- Split the administration listener from the agent beacon listener. The
  default ports are `8080` for WebUI/API and `8081` for agent and pivot paths;
  each listener rejects the other role's routes.
- Added the generic `minimal-rmm-profile-v1` process contract in
  `rmm_profile.py`. The server starts a trusted profile bundle, waits for a
  newline-delimited `ready` event, publishes its `public_url`, and stops the
  process cleanly. Cloudflared moved to the private
  `CyrilleFranchet/Minimal-RMM-profiles` repository.
- Added automatic Cloudflared startup and `trycloudflare.com` URL discovery
  through `/api/v1/profile` and `/api/v1/transport`, with CLI, MCP, and WebUI
  controls. The agent generators now use the beacon URL.
- Added `rmm_asset_store.py` and the `/api/v1/assets/*` REST surface for URL
  installation, enablement, and removal of `.dll`/`.ps1` plugins, `.md` AI
  skills, and `.json` rclone profiles. The same feature is available through
  the WebUI, CLI, and MCP.
- Workspace asset bytes persist under the operator's Exegol data directory.
  Enabled plugins synchronize to the central runtime cache and are republished
  after a workspace restart. The workspace plugin list still includes seeded
  central artifacts.
- Added `docs/rmm-profiles.md` and `docs/operator-assets.md`, and linked both
  from the documentation wiki, architecture map, startup guide, workspace
  guide, and root README.
- Validation: 102 Python tests, `make check`, `docker compose config`, and
  `git diff --check` pass.

### 2026-10-13 — Documentation wiki and architecture map

- Added `docs/README.md` as the repository wiki index with links grouped by
  deployment, architecture, pivots, agent capabilities, WebUI, AI, and
  planning.
- Added `docs/architecture.md` as the canonical current architecture page with
  Mermaid diagrams for the control plane, Exegol workspaces, plugin loading,
  pivot traffic, storage ownership, and privilege boundaries.
- Marked `progress.md` as historical status and `tech-plan.md` as roadmap
  content so they are not mistaken for current runtime documentation.

### 2026-10-13 — External plugin repository boundary

- Confirmed the intended split: Minimal-RMM remains the control-plane and
  generic agent-host repository; agent plugin sources and release builds move
  to a separate plugin repository.
- Created the private
  `CyrilleFranchet/Minimal-RMM-plugins` repository for plugin source,
  manifests, bundle builds, tests, and CI.
- Removed agent plugin sources, server-side plugin compilation, and the Go
  plugin build panel from Minimal-RMM. The server now inventories and serves
  only artifacts installed in `RMM_PLUGINS_DIR`.
- Kept `server-tun/rmm-tun` in Minimal-RMM because it creates the operator-side
  TUN device and is not delivered to managed hosts.

### 2026-10-13 — Persistent dynamic plugin store

- Added a persistent Docker plugin volume at `/app/plugins` for dynamically
  deployed Go and PowerShell plugin artifacts.
- Added an image seed directory and entrypoint that installs built-in artifacts
  only when the volume does not already contain them, preserving operator
  versions across image updates.
- Documented that plugin commands remain in the plugin artifact and are
  invoked through the agent's generic isolated PE export loader; new command
  logic does not require changes to the server or the main Go agent.
- Added the optional `command` field to the PE operator request. It queues a
  generic `__PLUGIN_COMMAND__` envelope whose `Run` dispatch remains entirely
  inside the dynamically delivered plugin.

### 2026-10-13 — Multi-operator workspace deployment

- Added `RMM_STORAGE_MODE=workspace` with central workspace authentication,
  exclusive session claims, scoped REST access, and bounded transient event
  delivery. The legacy server-owned storage mode remains the default.
- Added `workspace_service.py` and `workspace_pivot.py`. Each operator's
  workspace service persists sessions, transcripts, AI chat, downloads,
  screenshots, and keylogs in a local SQLite/filesystem store. It owns the
  local SOCKS listener and TUN helper, so `/dev/net/tun` and `CAP_NET_ADMIN`
  stay out of the central control-plane container.
- Added central transport-only SOCKS/TUN bridges with task requeue on failed
  workspace handoff, local listener restoration, and stale relay cleanup.
- Forwarded workspace headers through direct and stdio MCP AI tool clients so
  workspace-scoped AI actions cannot escape the claimed session set.
- Added `Dockerfile`, `.dockerignore`, `.env.example`, and
  `docker-compose.yml` for a control-plane service plus an optional privileged
  workspace sidecar. The image builds only the server-side `rmm-tun` helper;
  agent plugin artifacts are mounted from the runtime store.
- Added workspace unit coverage for registry authentication, event cursor
  overflow, local chunk reassembly, artifact/chat persistence, session claims,
  central payload routing, and transport-only bridges.
- Moved workspace-mode rclone profiles, default profile selection, and size
  limits into each operator workspace. The central broker now accepts only the
  workspace-built transient job and exposes plugin/bootstrap capabilities
  without returning workspace profiles.
- Mounted `tools/rclone/` into the Compose workspace service only, added local
  rclone status and exfil routing, and carried `max_bytes` into the Go plugin
  path with source-size enforcement.
- Documented the architecture and operational procedures in
  `docs/workspace-deployment.md`, `docs/server-startup.md`, `docs/tun-pivot.md`,
  `docs/pivot-plugins.md`, `docs/session-history.md`,
  `docs/web-ai-chat-memory.md`, `../README.md`, and this plan.

### 2026-10-12 — Multiple TUN routes and host diagnostics

- Added canonical `routes[]` support across the REST API, CLI, MCP tools, and
  WebUI. The existing single `route` field remains accepted for compatibility.
- The server installs and removes all configured routes with the relay
  lifecycle; the WebUI accepts one IPv4 CIDR per line and the CLI repeats
  `--route`.
- Added actionable Linux TUN errors for missing `/dev/net/tun` and missing
  `CAP_NET_ADMIN`, plus validation for explicit `utun<N>` names on macOS.

### 2026-10-12 — WebUI TUN routing controls

- Added TUN routing controls inside the SOCKS **Pivots** dialog in the live
  session header. Operators can configure the server device,
  target route, TUN address, egress interface, MTU, and UDP timeout.
- Added active TUN inventory, helper and beacon status, start/stop actions, and
  periodic refresh through the existing `/tun` operator endpoints.
- Added a dedicated privilege-free `tun.dll` plugin for TUN routing. It runs
  in its own child process, polls `/tun`, and stays separate from the public
  `socks.dll` plugin and `/socks` channel.
- Moved the server-side `rmm-tun` build output to `tools/rmm-tun`, keeping
  `RMM_logs/` for runtime data and logs.
- Added `run_server.py` to build the server-side TUN helper and report runtime
  plugin artifacts before starting `server_rmm.py`.
- Added WebUI contract coverage and a regression test for private bridge
  filtering.

### 2026-10-12 — Server-owned TUN pivot

- Replaced the external proxy-based TUN prototype with an RMM-owned TUN
  frontend. The server creates the device and starts the checked-in
  `server-tun/rmm-tun` helper; no external proxy console is required.
- Added a dedicated TUN transport with SOCKS5 UDP association support. The
  Windows amd64 Go agent's `tun.dll` plugin opens target-side UDP sockets
  alongside its TCP connections while remaining privilege-free.
- Added `GET /tun` and `POST /sessions/{id}/tun`, matching CLI and MCP tools,
  Linux/macOS device and route lifecycle, helper readiness checks, and cleanup
  on stop, kill, and server shutdown.
- Added `docs/tun-pivot.md` and focused TUN/UDP validation. The first slice
  carries TCP and UDP socket flows; raw
  packet and ICMP semantics remain a separate capability.

### 2026-10-12 — PowerShell screenshot plugin

- Moved the PowerShell screenshot capture implementation into the private
  external plugin repository.
- The agent fetches the deployed artifact through the authenticated plugin endpoint,
  evaluates it once, and preserves the existing screenshot result and operator
  API behavior.
- Added server delivery coverage and documented the runtime contract in
  `docs/go-agent-plugins.md`.

### 2026-10-12 — Make SOCKS protocol explicit in the WebUI

- Added a visible SOCKS5 protocol badge and client configuration guidance to
  the Pivots dialog.
- Documented that the shipped relay accepts unauthenticated TCP `CONNECT`
  through SOCKS5 and does not support SOCKS4 or HTTP proxy mode. This avoids
  confusing a proxy client configuration failure with a relay failure.

### 2026-10-12 — SOCKS relay reliability audit

- Fixed fragmented SOCKS5 handshake and request reads, rejected clients that do
  not offer the supported no-auth method, and buffered fast remote data until
  the local client socket is attached.
- Fixed server task queue behavior: close operations retry until the agent
  acknowledges them, the 32-send poll cap is enforced without replaying
  deferred data, and failed listener binds no longer leave a registered
  running relay.
- Added bounded PowerShell target connects, remote EOF detection, bounded read
  batches, transient `GET /socks` retry behavior, and response batch retries.
  The Go plugin now reuses sockets across repeated connect tasks, retries
  response batches, and completes short TCP writes.
- Added regression tests for fragmentation, task ordering/caps, early remote
  data, listener rollback, and Go short writes. `rmm_rclone.py` remains a
  separate cloud upload module.

### 2026-10-12 — Pivot plugin boundary

- Renamed the WebUI session control to **Pivots** while keeping SOCKS5 as the
  first technical pivot type and preserving the `/socks` API for compatibility.
- Moved the Go agent SOCKS relay into the private external plugin repository.
  Windows amd64 Go agents start it from the `socks_active` lifecycle flag and
  can cancel it without blocking the beacon loop.
- Moved the PowerShell relay implementation into the private external plugin
  repository, fetched through the authenticated plugin endpoint and run in its
  dedicated worker runspace.
- Added plugin readiness checks so a Go pivot cannot start until the required
  `socks.dll` artifact is installed. See `docs/web-socks.md` and
  `docs/go-agent-plugins.md`.

### 2026-10-12 — WebUI pivot controls

- Added a **SOCKS5 relays** dialog to the live session header. Operators can
  start or restart the selected session relay, stop it, choose the listener
  port and bind host, and copy the proxy URL.
- Added a global relay inventory backed by `GET /api/v1/socks`, with agent
  identity, proxy URL, channel, tunnel count, beacon state, and per-relay stop
  actions. Active listener ports also appear in the session sidebar.
- Documented the flow in `docs/web-socks.md` and added a WebUI contract check.

### 2026-10-12 — Plugin exfil password normalization

- Fixed the in-process rclone plugin path to obscure plain backend password
  options before rclone constructs the remote, while preserving values that are
  already rclone-obscured. Plugin jobs now share the profile key mapping used by
  binary jobs. Added regression coverage for both password forms.

### 2026-10-12 — WebUI shell help

- Added local `help` and `?` commands to the WebUI shell. They display the
  browser-handled command reference and no longer queue `help` for `cmd.exe`.
- Added the commands to WebUI Tab completion and documented their behavior in
  `README.md` and `docs/web-shell-completion.md`.

### 2026-10-12 — WebUI file and screenshot overlays

- Replaced the inline **Files & screenshot** and **Downloads from agent**
  sections with dialog overlays opened from the selected session header.
- Sized both overlays against the viewport so the file form and download table
  remain usable even when their contents are short.
- Screenshot previews now expose a translucent **Download** control on hover or
  keyboard focus. It uses the authenticated artifact download path and saves
  the screenshot locally.

### 2026-10-09 — WebUI command completion audit

- Confirmed shell history navigation and Tab/Shift+Tab completion are wired to the selected session, persisted in `sessionStorage`, and rebuilt from session events after reload.
- Documented the existing `pe` operator meta command in `docs/web-shell-completion.md`; the WebUI already includes it in completion candidates and routes it to `POST /api/v1/sessions/{id}/pe`.
- Fixed Tab cycling so repeated Tab and Shift+Tab preserve the original candidate set instead of filtering to the first completed value; history candidates now retain most-recent-first ordering.
- Added `scripts/check_web_contracts.py`, included in `make check`, to enforce completion/documentation alignment and WebUI configuration export/import wiring.
- Moved the PowerShell agent source to `agent-powershell/client_rmm.ps1` to match the Go agent layout; the server API and generated download filename remain `client_rmm.ps1` for compatibility.

### 2026-10-09 — Server-side plugin builds and organized deploy UI

- Moved plugin compilation and release packaging to the private external
  plugin repository. Minimal-RMM only inventories deployed artifacts and
  serves them through the authenticated plugin endpoint.
- The operator surfaces retain plugin inventory and loading; plugin-specific
  build tooling and source browsing are no longer part of this repository.
- Exfil mode selection now supports `auto`, `plugin`, and `binary`. Windows amd64 Go agents advertise `pe` and `rclone-plugin` capabilities; `auto` prefers an available `rclone-exfil*.dll`, while other Go targets, PowerShell agents, and explicit `binary` mode retain the executable fallback.
- Tests: plugin inventory and artifact delivery coverage. Docs updated for the
  external repository and runtime artifact contract.

### 2026-10-09 — In-process rclone exfil plugin

- Moved the rclone exfil plugin source and build metadata into the private
  external plugin repository. Minimal-RMM retains the operator API and the
  generic artifact delivery contract.

### 2026-10-09 — Isolated Go plugin execution

- Replaced in-process manual PE mapping with a Windows child-process runner.
- The authenticated parent fetches a plugin DLL, starts
  `agent.exe --plugin-child`, passes the DLL bytes and export input over stdin,
  and captures stdout. No plugin file is created.
- Plugin crashes and large plugin dependencies are isolated from the beacon
  process; the child has a ten-minute timeout.
- Added `make go-test` for Windows amd64 and Linux amd64 cross-build checks.

### 2026-10-09 — Screenshot plugin

- Moved Go Windows screenshot capture into the private external plugin
  repository.
- `__SCREENSHOT__` now loads `screenshot.dll` through the authenticated,
  isolated child-process plugin path and preserves the existing PNG result
  handling and operator surfaces.
- The plugin uses native GDI capture and returns the existing base64 PNG
  payload; no screenshot DLL is written to the target disk.

### 2026-10-12 — Screenshot plugin output limit

- Increased the child plugin output buffer to 16 MiB so high-resolution PNG
  screenshots do not become truncated base64 payloads.
- The screenshot plugin now returns an explicit overflow error instead of
  writing truncated output that the server cannot decode.

### 2026-10-12 — Server-side plugin lifecycle logging

- Removed plugin lifecycle logging from the Go agent's target-side log.
- The RMM server now logs plugin queueing, authenticated delivery, dispatch, and
  completion or failure with safe metadata, including output size and duration.
- Added an explicit repository rule that plugin lifecycle and operator audit
  logs belong on the server.

### 2026-10-09 — Go agent diskless PE plugin system

- Added the `__PE_LOAD__` command to the Go agent: plugins are fetched from the beacon-authenticated `/tools/plugins/<name>` endpoint on demand and manually mapped into the child process with private allocations. Nothing is written to the target disk; code pages are never RWX (see `docs/go-agent-plugins.md`).
- `agent-go/pe_loader_windows.go` implements parsing (`debug/pe`), writable staging and protected image allocations, base relocations, IAT resolution, per-section protections, `DllMain` attach, export resolution, and child-process cleanup. Windows amd64 only; other builds return explicit unsupported errors.
- Server: `GET /api/v1/plugins` (name/size/SHA-256 listing), `POST /api/v1/sessions/{id}/pe` (queues `__PE_LOAD__` with plugin/export/input validation), and plugin serving from `RMM_logs/plugins/` (`RMM_PLUGINS_DIR` override) with beacon auth plus a registered-session check.
- Full operator parity: `rmm_cli.py pe list` / `pe load`, interactive `pe` verb, MCP tools `list_plugins` and `queue_pe_load`; parity script and README/`docs/mcp-parity.md` tables updated.
- Tests: `tests/test_server_rmm_plugins.py` covers the API routes, plugin listing, and serving; `tests/test_go_agent.py` manifest now includes the new source file.

### 2026-10-08 — Go agent build workflow

- Added the dependency-free `agent-go/` protocol-compatible beacon with command execution, runtime config acknowledgement, chunked file transfer, HTTP proxy support, plugin-managed SOCKS pivot startup, rclone bootstrap/exfiltration, and Windows-specific screenshot/keylog/persistence adapters.
- Added authenticated WebUI source inspection and server-side cross-compilation for Windows/Linux amd64/arm64.
- Added `docs/go-agent.md`; Windows amd64 Go agents use the persistent `socks` plugin, while the PowerShell agent fetches its script plugin on demand.
- Go Windows child commands now use hidden process creation, including PowerShell screenshot capture and explicit PowerShell commands.
- Go Windows screenshot capture now uses native GDI APIs and Go PNG encoding without launching PowerShell.
- Replaced fragile `GetDIBits` screenshot readback with a native GDI DIB section whose pixel buffer is read directly.
- Go agents now exit when registration returns the server's `TERMINATED` response after a session kill.
- Go rclone exfil now obscures plain `*_PASS` profile values like the PowerShell agent before upload.

### 2026-10-08 — AI tool-round diagnostics

- Increased the default web AI tool-round checkpoint from 12 to 32.
- Added automatic continuation across four checkpoints, with an emergency ceiling of 160 rounds.
- Added `RMM_AI_MAX_TOOL_ROUNDS` for server-side checkpoint configuration.
- The web UI now displays the failed request's tool-call trace when the emergency ceiling is reached.

### 2026-10-08 — SOCKS connect race

- Fixed a race where a fast agent response could arrive before the server registered the tunnel wait event, causing a false 45-second connect timeout.
- Added regression coverage for early success and error responses.

| Field | Value |
|-------|--------|
| **Phase** | NDR detection investigation — resolved |
| **Branch** | `main` |
| **Last updated** | 2026-07-03 |
| **HEAD** | NDR detection restored; idle /cmd padding rolled back |
| **Commits** | ~60 since initial import |
| **Tests** | None in-repo (manual lab validation only) |

---

## Repository map (from code)

| Path | Lines (approx.) | Role |
|------|-----------------|------|
| `server_rmm.py` | ~2k | Threaded HTTP server: beacon + `/api/v1` operator API + embedded `--cli` |
| `agent-powershell/client_rmm.ps1` | ~2k | Windows PowerShell beacon, command execution, pivot plugin host |
| `RMM_PLUGINS_DIR` | runtime store | Operator-installed plugin artifacts from the private external repository |
| `rmm_cli.py` | ~1.3k | Operator CLI (`RmmApiClient`), interactive REPL + subcommands |
| `rmm_socks.py` | ~570 | SOCKS5 listener on server; task queue; TCP/UDP relay via pivot plugin |
| `rmm_ws.py` | ~210 | Stdlib WebSocket (operator event hub + agent SOCKS channel) |
| `rmm_tools.py` | ~430 | Shared operator tools (MCP + web AI fallback) |
| `mcp_rmm_server.py` | ~170 | FastMCP server (16 tools) |
| `rmm_mcp_client.py` | ~290 | Spawns MCP over stdio; optional Exegol MCP merge |
| `rmm_ai.py` | ~350 | OpenAI, Anthropic, and Mistral chat loop with RMM (+ Exegol) tools |
| `web/` | static | Operator UI (`/ui/`), WebSocket events, AI panel (`ai.js`) |
| `rmm_run_on_host.py` | ~215 | Batch recon by hostname (API automation example) |
| `rmm_kill_host_sessions.py` | ~115 | Kill all sessions matching hostname |
| `docs/progress.md` | — | This file |
| `docs/README.md` | — | Wiki index and documentation map |
| `docs/architecture.md` | — | Canonical current runtime architecture |
| `CLAUDE.md` | — | Agent onboarding / architecture summary |

Runtime artifacts: `RMM_logs/{downloads,screenshots,keylogs}`, `~/.rmm_cli_state.json`, `~/.rmm_cli_history`.

---

## Architecture (as implemented)

```text
                    ┌─────────────────────────────────────────┐
                    │           server_rmm.py                 │
                    │  RMMServer + RMMHandler (threaded)      │
                    ├─────────────────────────────────────────┤
 Beacon (secret)    │  /register /cmd /result /ping /socks /tun │
                    │  SocksManager × 2 ← rmm_socks.py          │
 Operator (token)   │  /api/v1/*  +  /api/v1/ws (events)      │
                    │  /ui/* static  +  POST /api/v1/ai/chat  │
                    └──────────────┬──────────────────────────┘
                                   │
         ┌─────────────────────────┼─────────────────────────┐
         ▼                         ▼                         ▼
  agent-powershell/         rmm_cli.py / web/          mcp_rmm_server.py
  (main loop +              (REST)                     (FastMCP tools)
   pivot plugin host)
```

**Beacon model:** poll-based, no interactive TCP shell. Latency ≥ one sleep interval (+ jitter). Commands are JSON on `GET /cmd`; results on `POST /result`.

> The [architecture overview](architecture.md) is the canonical current
> topology. The summary below describes the original single-server model kept
> here for historical progress context.

**SOCKS model:** SOCKS5 binds on **operator host** (`127.0.0.1:N`). Bytes traverse: local SOCKS client → server listener → task queue → `socks.dll` (HTTP `/socks`) → remote TCP or UDP socket on agent LAN. The TUN frontend uses a separate private relay manager and `tun.dll` (HTTP `/tun`) with the same task framing. In workspace mode, the local workspace owns the operator listener and TUN device while the central server keeps the transport bridge. The server still exposes the WebSocket transport for compatible future plugins.

---

## Development timeline (git)

1. **Foundation** (`29d7cbb` … `6f519dd`) — minimal server + PS client; REST API; headless mode; `rmm_cli.py`; web UI; beacon secret; WebSocket events; file API.
2. **Operator UX** (`e72b27e` … `89e2a9b`) — interactive CLI default; prompt_toolkit; auth/connection fixes.
3. **Security hardening** (mid history) — dual tokens, session ID validation, artifact path safety, `secure_compare`, default `127.0.0.1` bind.
4. **AI / MCP** — `rmm_tools.py`, `mcp_rmm_server.py`, web AI panel, `rmm_ai.py`, optional Exegol MCP (`rmm_mcp_client.py`).
5. **SOCKS relay** (`594c0cd` … `ec4392e`) — dedicated `/socks` channel; runspace isolation (PS 5.1/7); WebSocket pull protocol; Cloudflare/tunnel fixes; reliability + global `socks list`.

---

## Completed (by subsystem)

### Server (`server_rmm.py`, `rmm_ws.py`)

- [x] `ThreadingHTTPServer` — concurrent beacons, operator API, WebSocket handlers
- [x] Session registry: register, touch, kill, prefix resolution, `beacon_status` (online/stale/offline)
- [x] Command queue: oneshot FIFO, persistent until `__STOP__`, idle `__CONFIG__` push (deferred until `config_synced`; `config_pending` after PATCH)
- [x] Load `sessions.json` on startup — restore sleep/jitter per session id after server restart
- [x] Result handling: `output`, `file_upload`, `cloud_upload`, `exfil_progress`, `download_progress`, `screenshot`, `keylog`, `config_ack`
- [x] Result events: `file_upload` / `screenshot` include `command` for web UI pairing
- [x] Event transcript per session (`deque`, max 500); operator action logging; WebSocket broadcast (`OperatorEventHub`)
- [x] Operator REST `/api/v1`: health, sessions CRUD, config PATCH, commands, exec (blocking), upload, download, exfil, screenshot, socks, events, artifacts, AI chat
- [x] `GET /api/v1/socks` — list active relays with hostname, WS channel, tunnel count
- [x] Embedded `--cli` (readline / prompt_toolkit): full command set including keylog, persist, socks list
- [x] Security: `RMM_API_TOKEN`, `RMM_BEACON_SECRET`, `--insecure` lab flag; `MAX_BODY_BYTES` via `RMM_MAX_BODY_BYTES` (default 32 MB); path traversal guards on artifacts
- [x] Beacon/API responses include explicit `Connection: close` and `close_connection = True` so HTTP/1.1 exchanges are terminated after each request/response (no `Content-Length` — see below)
- [x] Agent `HttpWebResponse` always closed via `try/finally` in `Invoke-RmmRestMethod` and `Save-RmmBeaconFile`; `Get-RmmHttpErrorBody` always closes response in its own `finally` — prevents TCP RST caused by unread data in the receive buffer when GC finalizes an unclosed response
- [x] **TCP RST fix** (`c9702d9` → `54b8d0d` → `f28a0b4` → `843d6fe`): `c9702d9` added `Content-Length` to fix HTTP framing; this caused `ReadToEnd()` to stop early, leaving the 85-byte Cloudflare `TLS close_notify` in the TCP receive buffer — `Socket.Close()` fires RST on unread data. `54b8d0d` removed `Content-Length` (server fix). `f28a0b4` forced `KeepAlive=true` on every `HttpWebRequest`: with `KeepAlive=false` .NET skips the pool-drain step and `Socket.Close()` races against the buffered alert; with `KeepAlive=true` the pool-drain reads those bytes first → FIN. To prevent `KeepAlive=true` from letting Cloudflare multiplex all beacons over one persistent TLS session: `be68622` assigns a random `ConnectionGroupName` per request (no pool sharing between requests) and `843d6fe` calls `ServicePointManager.FindServicePoint(...).CloseConnectionGroup(guid)` in the `finally` block to tear down the idle socket immediately. Net result: one TCP flow per beacon exchange, always closed with FIN.
- [x] Chunked download reassembly (`_save_file_upload`: `.part` staging, `upload_id` / `offset` / `eof`)
- [x] `GET /api/v1/sessions/{id}/downloads` — per-session download artifact index (`download_artifacts`, disk backfill)
- [x] `queue_agent_download` / `register_download_artifact` — track remote path from queue + agent `remote_path` field
- [x] `queue_agent_exfil` — `POST …/exfil` queues `__EXFIL__` (agent rclone upload; `cloud_upload` in events)
- [x] `GET /api/v1/rclone/config` — rclone binary + masked profile status; `GET /tools/rclone.exe` beacon bootstrap
- [x] Session transcript persistence — `RMM_logs/history/{id}/events.jsonl` + `meta.json`; archive on kill; **orphan archive on server restart** (`server_restart`)
- [x] `GET /api/v1/history` — list ended sessions; `GET …/history/{id}/events` read-only transcript

### SOCKS (`rmm_socks.py`)

- [x] `SessionSocksBridge` — SOCKS5 handshake, CONNECT, UDP ASSOCIATE, and per-tunnel TCP/UDP relay
- [x] Task ops: `connect`, `send` (base64), `close`; pending sends until remote connect ack
- [x] `SocksManager` — per-session bridge; `list_relays()` for operator inventory
- [x] Agent WebSocket attach on `GET /socks` upgrade; pull-based task delivery (`pull` → `tasks`)
- [x] HTTP poll fallback when WS disconnected (`fetch_tasks` returns `[]` if WS up)
- [x] Per-tunnel `client_lock` on operator-side SOCKS socket (send vs recv thread safety)
- [x] `MAX_SENDS_PER_PULL` (32) to keep WS frames under proxy limits

### Windows client (`client_rmm.ps1`)

- [x] Config block + env overrides (`RMM_BASE_URL`, `RMM_BEACON_SECRET`, proxy, verbose, persistent HTTP)
- [x] Register with infinite retry; `sync=1` on first register and on `-Reconnect` to adopt script sleep/jitter
- [x] Fast poll after reconnect or config change (`RmmFastPoll`) — skip one sleep cycle for timely `/cmd`
- [x] HTTP transport: IPv4-only tunnel resolution, `Host` header, optional corporate proxy + default credentials
- [x] User commands: bare `cmd.exe`, `cmd:`, `PS:` / `powershell:`, `pwsh:`; cwd tracking via `RMM_CWD_SIG`; **hidden child processes** (no console flash) — see `docs/client-command-execution.md`
- [x] CMD execution — temp `.cmd` batch file + `WorkingDirectory` (no `/S /c ""` or embedded `cd /d`)
- [x] Internal commands: `__DOWNLOAD__`, `__EXFIL__`, `__UPLOAD__`, `__SCREENSHOT__`, `__KEYLOG__`, `__INSTALL_PERSIST__`, `__REMOVE_PERSIST__`, `__STOP__`, `__CONFIG__`
- [x] `__EXFIL__` — bootstrap rclone from server, ephemeral `RCLONE_CONFIG_*` env, `rclone copyto` / `rclone copy` (folders) + optional `link`; live `exfil_progress` POSTs during upload
- [x] Chunked exfil (`Send-RmmFileDownload`, varied **2 / 5 / 10 / 20 MB** chunks → `POST /result` `file_upload`; live `download_progress` POSTs; **paced by default** — `$downloadBurst` / `RMM_DOWNLOAD_BURST` for burst mode)
- [x] Keylogger job (`__KEYLOG__ start|stop|dump`) → temp file → `keylog` result type
- [x] Persistence installer copies script to `%APPDATA%` + Run key (with current URL/sleep/jitter)
- [x] SOCKS lifecycle hook: `Sync-RmmSocksChannelFromServer` starts and stops the fetched `socks.ps1` plugin from the `/cmd` flag
- [x] SOCKS PowerShell plugin: authenticated fetch, HTTP poll, TCP task handling, and dedicated runspace execution
- [x] SOCKS Go plugin: persistent `socks.dll` child for Windows amd64, with cancellation owned by the beacon
- [x] TUN Go plugin: separate persistent `tun.dll` child and `/tun` channel for TUN routing in the configured storage namespace
- [x] Runspace/process isolation: PowerShell `BeginInvoke` and Go plugin child keep relay code outside the main beacon loop

### Operator CLI (`rmm_cli.py`)

- [x] `RmmApiClient` mirrors REST API
- [x] Interactive REPL (default): list, use, info, exec, run, persist, stop, files, screenshot, socks/socks list/socks stop, events, health, background streaming output
- [x] Subcommands: `health`, `sessions list`, `session use|info|kill`, `run`, `exec`, `config set-sleep|set-jitter`, `download`, `upload`, `events`, `socks list`
- [x] Session state `~/.rmm_cli_state.json`; tab completion; `--json` mode
- [x] `print_socks_relays()` for global SOCKS inventory

### Web UI (`web/`)

- [x] Login via API token (`sessionStorage`)
- [x] **Light / dark theme** — default dark; toggle on login + header; `localStorage` `rmm_theme` — see `docs/web-ui-theme.md`
- [x] **Deploy agent** sidebar — generate full `client_rmm.ps1` or config snippet; panel pinned to sidebar bottom (see `docs/web-agent-generator.md`)
- [x] **Resizable sidebar** — drag handle between sidebar and console; width stored in `sessionStorage`
- [x] Session sidebar with beacon status, sleep/jitter display, **first connection time** (`first_seen`); hover **Beacon** (sleep/jitter dialog) and **Kill** on live rows
- [x] Shell: queue command by default (**Enter**), exec wait via **Ctrl+Enter**, kill session; **↑/↓ history + Tab completion** (§4)
- [x] Shell **operator meta commands** — `exfil`, `download`, `screenshot` routed to REST (not agent `cmd.exe`); see `docs/web-shell-completion.md`
- [x] **Queued result placement** (§6) — command blocks; results render under echoed line via `ev.command` / tool kind
- [x] Files: download queue, upload (base64), screenshot, **rclone exfil** (profile dropdown + live upload progress bar, same UI as downloads); panel renamed **Files & screenshot** (beacon config moved to sidebar)
- [x] **Downloads from agent** panel — list `GET …/downloads`, download/preview, WS refresh on `file_upload`; live download progress bar in shell
- [x] Live session list — WebSocket + 12 s poll; client-side beacon status refresh; kill closes console
- [x] **Session history** sidebar — browse archived transcripts (`GET /api/v1/history`); hover **Delete** removes one archive; **Clear all** removes every ended archive (`DELETE /api/v1/history`)
- [x] Beacon config apply (PATCH sleep/jitter) — per-session **Beacon** button opens modal dialog
- [x] **SOCKS5 relays** — start/stop/restart selected session relays and manage the global relay inventory; see `docs/web-socks.md`
- [x] **TUN routing** — configure the device, routes, helper, and private agent
  transport from the selected session; ownership follows storage mode; see
  `docs/tun-pivot.md`
- [x] WebSocket `/api/v1/ws` + polling fallback; shared event transcript with CLI
- [x] AI assistant panel (`ai.js` + `POST /api/v1/ai/chat`); tab-scoped OpenAI, Anthropic, and Mistral keys with live validation and provider-specific model lists; Mistral standard and multi-message completion responses normalize to displayable text, and Mistral tool results include the function name required to end a tool loop; optional Exegol MCP settings; **server skills** (`ai-skills/*.md`, `GET /api/v1/ai/skills`) — see `docs/ai-providers.md` and `docs/web-ai-skills.md`
- [x] **AI task completion reports** — default `task-completion-report` skill requires a concise work summary; successful responses include server-generated UTC task start and completion timestamps
- [x] **Full live results after WS truncation** — large WebSocket event bodies remain bounded, and the web UI fetches the full event body from REST when `body_truncated` is set; see `docs/web-live-full-results.md`
- [x] **AI chat memory** — per-session history on server (`RMM_logs/history/{id}/ai_chat.json`); **Reset chat**; purge on kill/delete — see `docs/web-ai-chat-memory.md`
- [x] **UI configuration export/import** — versioned JSON restore for allowlisted browser settings; secrets excluded by default — see `docs/web-ui-configuration.md`
- [x] Go deployment parameters persist in tab-scoped `sessionStorage` and participate in UI configuration export/import.
- [x] **Server unreachable modal** — gray backdrop + Retry / Disconnect when REST health or API fetch fails (network); periodic health probe while connected

### MCP & AI (`mcp_rmm_server.py`, `rmm_tools.py`, `rmm_ai.py`)

- [x] MCP tools mirror REST operator API — see `docs/mcp-parity.md`; enforced by `make check-parity` (`scripts/check_operator_parity.py`)
- [x] `session_ref` = hostname, id prefix, or full UUID (`_resolve_session_id`)
- [x] Web AI can use MCP stdio or direct `execute_tool` (`RMM_AI_USE_MCP=0`)

### Auxiliary scripts

- [x] `rmm_run_on_host.py` — find session by hostname, set sleep, run default recon command list
- [x] `rmm_kill_host_sessions.py` — kill all sessions for hostname

### Documentation

- [x] `../README.md` — setup, API tables, SOCKS troubleshooting, MCP mapping
- [x] `docs/README.md` — wiki index and documentation map
- [x] `docs/architecture.md` — current deployment and data-flow diagrams
- [x] `docs/plugin-architecture.md` — dynamic plugin volume and command boundary
- [x] `docs/workspace-deployment.md` — multi-operator data-plane ownership
- [x] `docs/server-startup.md` — local wrapper, Docker entrypoint, and plugin store
- [x] `CLAUDE.md` — project overview for agents
- [x] `docs/downloads-browser.md` — web downloads panel + `GET …/downloads` API
- [x] `docs/web-socks.md` — WebUI pivot controls and global SOCKS5 relay inventory
- [x] `docs/tun-pivot.md` — TUN setup, routing, WebUI controls, and limits
- [x] `docs/pivot-plugins.md` — agent-side pivot plugin delivery and lifecycle
- [x] `docs/web-shell-completion.md` — shell ↑/↓ history and Tab completion
- [x] `docs/client-command-execution.md` — hidden CMD/PS process launch on the agent
- [x] `docs/prd.md` — product vision; EDR/AV compatibility as commercial gate
- [x] `mcp.example.json` — Cursor MCP config template

---

## Operator feature parity

| Capability | REST API | CLI interactive | CLI subcommand | MCP | Web UI | Server `--cli` |
|------------|:--------:|:---------------:|:--------------:|:---:|:------:|:--------------:|
| Health check | ✅ | ✅ | ✅ | ✅ | ✅ (on connect) | ❌ |
| List sessions | ✅ | ✅ `list` | ✅ | ✅ | ✅ | ✅ |
| Session detail | ✅ | ✅ `info` | ✅ | ✅ | ✅ (sidebar) | ✅ |
| Kill session | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Queue command | ✅ | ✅ / bare line | ✅ `run` | ✅ | ✅ | ✅ |
| Exec + wait | ✅ | ✅ `exec` | ✅ | ✅ | ✅ | ✅ |
| Persistent cmd | ✅ | ✅ `persist` | via API | ✅ | ❌ | ✅ |
| Stop persistent | ✅ | ✅ `stop` | via API | ✅ | ❌ | ✅ |
| Patch sleep/jitter | ✅ | ✅ `set_*` | ✅ `config` | ✅ | ✅ | ✅ |
| Download file | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Cloud exfil (rclone) | ✅ | ✅ `exfil` | ✅ | ✅ `queue_exfil` | ✅ profile select | ✅ `exfil` |
| List session downloads | ✅ | ❌ | ❌ | ✅ `list_session_downloads` | ✅ | ❌ |
| Global downloads and screenshots | ✅ | ✅ client method | ❌ | ✅ `list_artifacts` | ✅ | ❌ |
| Session history (archived) | ✅ | ❌ | ❌ | ✅ | ✅ | ❌ |
| Delete archived history | ✅ | ❌ | ❌ | ✅ `delete_history` | ✅ per row | ❌ |
| Clear all archived history | ✅ | ❌ | ❌ | ✅ `clear_history` | ✅ header button | ❌ |
| Agent script (`GET /agent/script`) | ✅ | ❌ | ❌ | ✅ `get_agent_script` | ✅ | ❌ |
| Upload file | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Screenshot | ✅ | ✅ | ❌ | ✅ | ✅ | ✅ |
| SOCKS start/stop | ✅ | ✅ | ❌ | ✅ | ✅ dialog | ✅ |
| Pivot list (SOCKS5) | ✅ | ✅ `socks list` | ✅ `socks list` | ✅ | ✅ dialog | ✅ `socks list` |
| TUN start/stop/list | ✅ | ✅ `tun` | ✅ `tun list`, `tun start`, `tun stop` | ✅ | ✅ dialog | ✅ `tun` |
| Events / transcript | ✅ | ✅ | ✅ | ✅ | ✅ WS | ❌ |
| Keylog | queue only | ❌ | ❌ | ✅ `queue_keylog` | ❌ | ✅ |
| Install/remove persist | queue only | ❌ | ❌ | ✅ `install_persistence` / `remove_persistence` | ❌ | ✅ |

**Gaps to note:** CLI subcommands still lack dedicated SOCKS start/stop commands. MCP parity requirement: `docs/mcp-parity.md`.

---

## In Progress

- [ ] None tracked in-repo.

---

## Up Next

- [ ] **Web UI — archived sessions missing entered commands** — see [tech plan §11](tech-plan.md#11-web-ui--archived-sessions-missing-entered-commands-bug): history replay should show operator-typed command lines, not only output or internal `__DOWNLOAD__` tokens
- [ ] **Web UI — traffic & beacon charts** — see [tech plan §1](tech-plan.md#1-beacon--traffic-visualization-web-ui): `GET …/metrics`, poll/byte counters, Chart.js panel
- [ ] **Web UI — interactive shell (cmd / PowerShell)** — see [tech plan §5](tech-plan.md#5-web-ui--interactive-shell-mode-cmd--powershell): shell mode selector, cwd prompt, `PS:` / `pwsh:` dispatch
- [ ] **Chunked upload** (symmetry with download; large `content_b64` still single POST today)
- [ ] **CLI subcommands:** `screenshot`, `socks start|stop` (only interactive today)
- [ ] **Tests:** SOCKS task ordering, chunked download reassembly, API auth, WS handshake
- [ ] **EDR/AV compatibility (commercial gate)** — see [PRD](prd.md#non-negotiable-edr-and-antivirus-compatibility): signing, lab matrix, review persistence/SOCKS/keylog detections
- [ ] **Generic persistent plugin lifecycle** — one-shot plugin commands are
  hot-loaded from the runtime store; arbitrary persistent plugins still need
  explicit lifecycle, cleanup, and operator API support.

---

## Key decisions

| Topic | Decision |
|-------|----------|
| Commercial viability | **EDR/AV must not routinely block the agent** — see `docs/prd.md`; otherwise the product is not sellable |
| Control plane | Beacon HTTP only (`/cmd`); SOCKS control via `socks_active` flag, not shell command |
| SOCKS data plane | Shipped pivot plugins use HTTP `GET/POST /socks`; WebSocket upgrade remains for compatible future plugins |
| Task order | Server returns connect/close before send; agent sorts connect → send → close |
| SOCKS bind | Listener on **RMM server** host; tools use `socks5://127.0.0.1:port` there |
| Downloads | Varied chunk sizes (2 / 5 / 10 / 20 MB raw) on `POST /result` `file_upload`; `upload_id` + `offset` + `eof`; paced by default (`$downloadBurst`) |
| Register sync | First `/register` sends `s`, `j`, `sync=1` so server adopts client script timing |
| Operator surfaces | New features should land REST → CLI → MCP together (`rmm_tools.py`) |
| AI | OpenAI key from browser; server spawns MCP locally; Exegol optional |
| Docker deploy | **Delivered** — central control plane plus optional per-operator workspace sidecar; see `docs/workspace-deployment.md` and `docs/architecture.md` |
| Security default | Dual secrets; localhost bind; no `--insecure` in production |

---

## Deviations from planned docs

- `docs/tech-plan.md` covers traffic charts; `docs/rclone-exfil.md` documents rclone exfil; `docs/downloads-browser.md` documents the web downloads panel (shipped).
- Agent `file_upload` JSON may include `remote_path` (full agent path) alongside `filename`.
- SOCKS uses a custom JSON task protocol over HTTP poll for the shipped pivot plugins, not a generic byte-stream tunnel. The server WebSocket adapter remains available for compatible future plugins.
- Embedded `server_rmm.py --cli` remains alongside `rmm_cli.py` (duplicate UX).
- Keylog + persistence exist on the client and embedded CLI; keylog and persistence wrappers are also exposed through MCP, while the WebUI has no dedicated controls.

---

## NDR detection analysis (2026-07-02 → resolved 2026-07-03)

### Detection pipeline

```text
beacon_detector  →  (beacon topic)  →  beaconator / deep_tunnel_t1
```

- **beacon_detector**: aggregates raw isessions by `(client_ip, server_ip)`. Requires:
  - `flags.isClose = true` (session must be closed), `duration ≤ 300 s`, in-to-out, HTTP/TLS only (no QUIC)
  - ≥ 9 sessions AND stream spans ≥ 10 minutes before the first evaluation fires
  - Evaluates every 1 minute; deletes `client_ja3` buckets with only 1 destination IP
- **beaconator** (decision tree): consumes beacon topic messages. Key filters:
  1. Learning period: **10 days** in production — no alerts during this phase
  2. `filtered_non_novel_ja3_pair`: JA3 pair age > 4 days → filtered. Stored in
     `/data/colossus/state/beaconator/ja3_pair_tracker_age.json` (CouchDB state); age is
     independent of SNI/tunnel URL, only resets when the pair is genuinely new.
  3. `filtered_idle_beacons`: requires variance in `bytes_sent` or `bytes_received`
- **deep_tunnel_t1** (LSTM): consumes beacon topic. Requires SCV of `bytes_sent` or
  `bytes_received` > 0.01. Pure idle polls (constant ~47 B responses) → SCV ≈ 0 → blocked.

### Root cause of detection loss after 2026-06-26

1. The Windows .NET `HttpWebRequest` + Cloudflare JA3 pair (`3b5074b1b5d032e5620f69f9f700ff0e`,
   various JA3S) exceeded 4 days in beaconator's tracker → `filtered_non_novel_ja3_pair` blocked.
   Changing the Cloudflare tunnel URL does **not** help — the JA3 pair is independent of hostname.
2. deep_tunnel_t1's activity filter also blocked idle sessions (SCV ≈ 0 on constant `/cmd` responses).

### Resolution (2026-07-03)

1. **Manually reset the JA3 pair tracker**: edited
   `/data/colossus/state/beaconator/ja3_pair_tracker_age.json`, removed the stale entries.
   → The pair is immediately "novel" again on the next beacon received.
2. **Executed commands via C2**: POSTs to `/result` with varied output sizes (from `whoami`,
   `ipconfig`, `dir`, etc.) create a bimodal `bytes_sent` distribution → SCV >> 0.01.
   This unblocks both beaconator's idle beacon filter and deep_tunnel_t1's activity filter.
3. Detection was confirmed restored after ~2-5 minutes (next beacon_detector evaluation window).

**Key lesson:** an agent that only polls `/cmd` with no command activity becomes invisible to
beaconator and deep_tunnel_t1. Command execution (varied result sizes) is what generates the
detectable traffic signature. Pure idle beaconing produces constant packet sizes → filtered.

**Idle /cmd padding (attempted and rolled back):** a `_p` field with random hex (16–512 bytes)
was added to idle `/cmd` responses to vary `bytes_received`. This was rolled back (`70adc44`)
because beacon_detector briefly stopped publishing after the state reset (10-min window not
yet reached), making it hard to validate. The padding approach remains valid in principle but
was not needed once commands were executed.

**Double request per beacon cycle:** commit `caf9b1a` (2026-05-21) added `Register-RmmSession`
to every beacon cycle. This creates two TCP connections per cycle (~70ms apart), making
beacon_detector's inter-arrival distribution bimodal `[~70ms, ~5000ms]` instead of clean
`[~5000ms]`. This predates the detection loss and is not the root cause.

---

## Known issues

| Issue | Detail |
|-------|--------|
| SMB / “NETBIOS timeout” via SOCKS | The regular SOCKS path carries TCP (`:445`), not 137–139. Windows may show generic timeout on `STATUS_LOGON_FAILURE`. Use target IP. The TUN path adds UDP association support. |
| Upload size | Single base64 POST per file; no chunking (downloads are chunked). |
| SOCKS throughput | Pull-loop latency; adequate for interactive use, not bulk transfer optimized. |
| Pivot throughput | HTTP pull-loop latency; adequate for interactive use, not bulk transfer optimized. |
| ~~Register + Web UI WS deadlock~~ | **Fixed:** single `_io_lock` on operator WS blocked `broadcast_sessions` during idle `recv_json` → Cloudflare 524 (~100s). Split send/recv locks in `rmm_ws.py`; async/debounced session broadcast; lighter register path. |
| ~~Beacon hang after large results~~ | **Fixed:** `/result` waited for history write + full-body WS push before HTTP 200; slow clients could block origin. Now respond 200 immediately, process async; truncate WS event bodies; 15s WS send timeout; client shows `Beacon poll…` and reports failed result POSTs. Web UI hydrates truncated live bodies from REST so operators still see the complete output. |
| No automated tests | Regressions caught manually only. |
| ~~Web UI queued results~~ | **Fixed:** command blocks + `pendingCommandBlocks` map in `web/app.js`; results match via `ev.command` / tool kind (download, exfil, screenshot, upload); history replay uses same pairing. |
| ~~Download > 2 GB Int32~~ | **Fixed:** `Send-RmmFileDownload` uses `[long]` for file size, offset, and `[Math]::Max([long]0, …)` (PowerShell `[Math]::Max(0, …)` picked the Int32 overload). |
| ~~Server restart vs beacon config~~ | **Fixed:** load `sessions.json` on startup; defer idle `__CONFIG__` until `config_synced`; `config_pending` priority after PATCH; agent `-Reconnect` sends `sync=1`; fast poll after reconnect/config change. |
| ~~CMD nested quotes / cwd~~ | **Fixed:** temp `.cmd` under `%TEMP%` runs the operator line literally; `/d /c` passes only the script path; `WorkingDirectory` for cwd (no `/S` + `%CD%` on `H:\`). |
| Web UI archived commands | History sidebar replays events without the operator-entered command line (`rmm> …`) — shows output only, internal tokens (`__DOWNLOAD__`), or `result » cmd` meta; see [tech plan §11](tech-plan.md#11-web-ui--archived-sessions-missing-entered-commands-bug). |
| ~~README stale~~ | **Fixed 2026-10-13:** security section now documents the 32 MB default body cap and `RMM_MAX_BODY_BYTES`. |
| Web ↔ CLI parity | No keylog in web UI; no interactive cmd/PS mode or traffic/beacon charts yet. |

---

## Lab validation notes (2026-06-02)

- SOCKS end-to-end confirmed: SMB negotiate + NTLM through `socks5://127.0.0.1:1080` on server host.
- Wireshark on target path showed `STATUS_LOGON_FAILURE` (credentials), not relay failure.
- WS stability fixes: task order (`824a086`), Aborted recv (`a965e4d`), socket lock (`9fd848c`).

### 2026-10-30 — Deployment review fixes

- Added portable `artifact_ref` responses for configured scripts and Go builds.
  CLI and AI uploads fetch these through the authenticated artifact API, allowing
  MCP and RMM to run on separate filesystems. Local uploads remain supported.
- Reject non-object Go build configuration with HTTP 400 before invoking builds.
- Added regression coverage for remote artifact uploads, reference validation,
  AI tool forwarding, and invalid configuration types.

### 2026-10-30 — Workspace deployment and isolated build artifacts

- Forward generated deployment artifact downloads from workspace services to
  central storage; allow authenticated workspace access to configured scripts
  consistently with Go builds while retaining session-artifact restrictions.
- Give Go compiler outputs and ZIP archives unique paths for every build while
  preserving executable names inside archives. Extend the workspace build proxy
  timeout to cover compilation.
- `DeploymentArtifactTests` covers workspace routing, central artifact access,
  and concurrent builds with distinct binaries, archives, and matching digests.

### 2026-10-30 — Align upload surfaces

- Interactive CLI uploads now accept artifact references like the command CLI.
- MCP and web AI upload descriptions explain queued versus delivered and require
  a fresh matching agent result before dependent actions. Shared responses
  include delivery state and completion guidance.
- Removed the WebUI fallback that associated unrelated upload results with a
  pending upload. Added executable matching regressions for multiple uploads,
  unrelated commands, similar paths, and already completed blocks.

### 2026-10-30 — Server-owned background AI jobs

- Added persisted asynchronous AI jobs with owner-scoped status, idempotent
  submission, progress checkpoints, and restart interruption without replay.
- WebUI submits once and reconnects to job results; workspace proxies short job
  requests. CLI/MCP expose job inspection. Existing synchronous chat remains.
- Documented execution ownership, sensitive result storage, reset behavior,
  and recovery limits in `docs/ai-background-jobs.md`.

### 2026-10-30 — Workspace AI session selection

- Removed the bearer-only precheck from AI session discovery; the API validates
  operator or workspace credentials and filters sessions.
- Resolve references from visible sessions and reject duplicate hostnames or
  ambiguous prefixes. Preserve resolution errors through session tools rather
  than silently choosing the first candidate.
- Added regression coverage for workspace authentication, ambiguity, exact
  matching, and refusal to execute against invisible sessions.

### 2026-10-30 — Direct CLI workspace authentication

- `ensure_client` now sends workspace headers for direct central-server access.
  Workspace credentials take priority over inherited operator credentials;
  explicit `--token` remains available for local or administrator access.
- Incomplete workspace configuration and rejected workspace credentials fail
  without an operator-token fallback. Added authentication precedence tests.

## 2026-12-07 — WMI recovery diagnostics

- Report profile load outcomes and the COM initialization HRESULT when a
  recovery retry after ERROR_KEY_DELETED fails. Retry only ConnectServer before
  process creation, and fail the worker closed if reinitialization or identity
  cleanup fails. Windows cross-compilation does not validate lab behavior.

## 2026-12-10 — Bound oversized autonomous embedding documents

- The autonomous document embeddings DLL now treats its former 65,536-token
  rejection threshold as a bounded inference budget. Very large files retain a
  deterministic spread of natural chunk windows across the source instead of
  failing with a token-limit row error.
- Sampling is capped by both 65,536 model-input tokens and 256 ONNX calls, so
  large routine exports in the Northwind lab do not turn one file into
  unbounded work. An explicit `limits.max_tokens_per_document` value remains
  the operator-selected hard rejection limit.
- Added chunking regression coverage for oversized sampling and tiny-window
  inference-call caps; host plugin tests and the autonomous C-archive compile
  path pass with a sandbox-local Go cache.
