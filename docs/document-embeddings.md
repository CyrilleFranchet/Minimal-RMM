# Document embedding profiles and saved results

See the [documentation index](README.md) and [workspace architecture](architecture.md).
The **Embeddings** button opens a dedicated editor in the WebUI. The
`embeddings` CLI command and MCP tools use the same authenticated REST API.
Profiles and saved result collections survive browser and service restarts.

## Install the runtime first

Use the updated Windows amd64 Go agent with `RMMRequiresWindowsLoader`
support, and install `document-embeddings-autonomous.dll` through the existing
[asset manager](operator-assets.md). The
[validated DLL artifact](https://github.com/CyrilleFranchet/Minimal-RMM-plugins/actions/runs/40553323301/artifacts/12763491713)
is 36,232,192 bytes; SHA-256:
`a08000ab452a475f708293743f91231ca5f31317f4690b98cb41464841aae2e6`.
It includes ONNX Runtime and needs no separate Python, ONNX Runtime, or VC
runtime installation. Windows system libraries and HTTPS access to Hugging
Face/CDN remain required. The agent temporarily writes this DLL to disk,
loads it with the Windows loader, and removes it after its child exits.

That artifact records the initial native-runtime acceptance, not the current
directory, chunking, and copy-option changes. Build and install an autonomous
DLL from the updated plugin source before using these fields. Updating the
WebUI/server alone does not update the installed DLL; older binaries can
reject the new request fields.

After installing a DLL built from the current source, set
`RMM_PLUGIN_EXTENDED_EMBEDDINGS=1` on the storage-owner service when using
explicit `limits`, `omit_vectors`, a manually supplied recovery token, or
plugin-native progress reporting. Automatic follow-up batches do not require
that switch once the DLL itself has returned a continuation token, because that
output proves continuation support; the initial progress opt-in still uses the
switch so a newer DLL does not break an older control plane with an unknown
response field.

Before queuing work, the workspace embeddings API now checks the central
plugin catalog under the current workspace identity. The exact installed name
must be `document-embeddings-autonomous.dll`. A missing artifact returns HTTP
409 `embedding_plugin_unavailable` with `required_plugin`; an unavailable or
malformed catalog returns `embedding_plugin_catalog_unavailable`. Neither
condition queues agent work. This verifies catalog availability, not the DLL's
version, export compatibility, or continued availability after the check.

Use `run_embeddings` with a saved profile. It supplies `export=Run` and raw JSON
input through the PE endpoint. Do not substitute `document-embeddings.dll` or
retry with `queue_pe_load(command="Run")`: the command mode wraps input in a
`{"command":"Run","input":"..."}` object, which this plugin does not accept.
The plugin's strict decoder can report `invalid JSON input` for unknown fields
as well as malformed JSON. That message alone does not prove broken quoting.
Install the correct current artifact in the owning workspace before retrying.
Inspect profile copy options first; classification profiles can also copy
matching documents when `copy_documents` is enabled.

A later AI `provider_output_truncated` failure is independent of plugin
execution. If diagnostics show the full output allowance consumed by reasoning,
adjust `RMM_AI_OUTPUT_RESERVE` in the central worker's service settings within
the selected model's limits, then restart that worker. Recovery does not replay
prior calls; inspect matching session events before resubmitting classification.

For **browser upload or workspace plugin synchronization**, configure these
limits before starting the corresponding services:

```bash
# Central server (base64 upload/synchronization is about 48.3 MB)
export RMM_MAX_BODY_BYTES=67108864
# Local workspace service (browser upload)
export RMM_WORKSPACE_MAX_BODY=67108864
```

The defaults are 32 MiB and cannot accept this DLL as a base64 JSON upload.
For Docker Compose, add these values to the corresponding service's environment
mapping or save them in its persistent settings. Adding an unused variable to
`.env` alone does not pass it into a container. Recreate or restart the services
after changing their effective settings.
The asset download limit defaults to 64 MiB. Install through the workspace's
local asset manager; it owns the source
artifact and synchronizes its runtime copy to the central broker.

## Storage ownership

| Mode | Durable database | Scope |
| --- | --- | --- |
| Workspace | `RMM_WORKSPACE_DATA/workspace.db` | One operator workspace |

Legacy `RMM_logs/embeddings.db` is preserved as an archive during migration,
not automatically imported into the workspace database.

Profiles and results use the `embedding_records` table, separately from the
browser configuration blob. The database and containing directory are
owner-only. Do not share a workspace data directory between operators.
In workspace mode, point CLI and standalone MCP at the **local workspace
service URL** and use its local token. The central API rejects embedding
storage operations with `409 embeddings_are_workspace_local`; a workspace
token cannot access the shared server embedding store either.

The WebUI Config export does not include profiles or result collections.
Use the Embeddings panel's explicit JSON export/import controls instead.
An exported profile can be imported into another workspace and saved there.
No browser storage entry is the source of truth for profiles or results.

## Configure and run from the CLI

The example is an English-oriented MiniLM encoder. It does not establish
French classification quality. Start with the checked-in
[profile example](../examples/embedding-profile.json):

```bash
python rmm_cli.py embeddings profiles save strategy --file examples/embedding-profile.json
python rmm_cli.py embeddings profiles list
python rmm_cli.py embeddings profiles get strategy --output strategy.json
python rmm_cli.py embeddings run strategy --session SESSION_ID \
  --document 'C:\Lab\strategy.docx' --document 'C:\Lab\notes.txt'
python rmm_cli.py embeddings run strategy --session SESSION_ID \
  --document 'C:\Lab Docs' --document '\\fileserver\share\Lab Docs'
python rmm_cli.py events --session SESSION_ID
```

That JSON file is the canonical default profile for the server and workspace,
including model settings, label descriptions, and copy filters. The WebUI
loads it through the authenticated `GET /api/v1/embeddings/defaults` endpoint;
it no longer embeds a separate preset in JavaScript. CLI and MCP can retrieve
the same validated configuration without having a checkout on the client:

```bash
python rmm_cli.py embeddings profiles defaults --output default-profile.json
python rmm_cli.py embeddings profiles save financial --file default-profile.json
```

For MCP, call `embedding_profiles(action="defaults")`, then pass the returned
configuration to `embedding_profiles(action="save", name="financial", config=…)`.
Reading defaults never creates or overwrites a saved profile. A saved profile
is a workspace/server database snapshot and is not changed by later edits to
the repository JSON. Deploy that file with the service; Docker includes it.
The API returns `500 default_embedding_profile_unavailable` if the file is
missing or invalid. The WebUI keeps the editor disabled and offers a retry by
closing and reopening it, rather than falling back to different defaults.

Edit the JSON and save the same name to update it. Profile names allow letters,
digits, dots, underscores, and hyphens, up to 64 characters. Exported records
and plain configuration objects are both accepted by `profiles save --file`.
The command group is available in the standalone CLI; the existing interactive
shell retains generic `/pe` execution. The WebUI session shell also supports
direct execution using a saved profile:

```text
/embeddings run strategy --document "C:\Lab Docs" --document "\\fileserver\share\Docs"
```

This uses the selected session and queues the plugin through the same
authenticated embeddings API as the panel. It does not open a dialog.
Repeat `--document` for one to 32 paths; quotes preserve Windows and UNC
backslashes. `/embeddings` without arguments prints usage locally. Invalid slash-command arguments never
reach the target interpreter. Help and completion include the command.
The shell echoes a successful queued command and matches its plugin output;
the server records the existing plugin queue, dispatch, download, and
completion lifecycle. API failures appear in the shell without a queued echo.
`dispatchShellMetaCommand` handles this routing; `parseShellWords` uses literal
backslashes for embedding arguments. The shell regression fixture in
`tests/test_embeddings_shell.cjs` checks routing, paths, and error handling.
Directory and UNC paths use the same repeatable `--document` argument as files.
Copy options belong in the saved profile JSON; profile import/export preserves
them, and result export preserves copy destinations and directory error rows.

A profile contains:

- `model`: Hugging Face repository, pinned 40-character revision, relative
  ONNX and tokenizer paths, ONNX SHA-256, ordered input tensor names,
  output tensor name, and `mean`, `cls`, or `direct` pooling.
- `auth.method`: `none` for public downloads or `env` to use `HF_TOKEN`
  **already present in the agent process environment**. This preference does
  not provision a token on the target. Raw tokens and unknown configuration
  fields are rejected. Prompts and labels may contain operator-provided values.
- `prompt` and `label_prompt`: literal embedding prefixes, up to 512 UTF-8
  bytes each. Empty label prefix uses the document prefix. These are not
  generative chat instructions.
- `max_tokens`: 8–512. The autonomous DLL chunks longer documents into
  `max_tokens`-sized windows instead of truncating them.
- `labels`: up to 16 `{ "name", "text" }` descriptions; label text is limited
  to 512 UTF-8 bytes. Omit labels for embeddings without classification.
- `copy_documents`: optional boolean, default `false`. When true, the plugin
  copies embedded documents matching your selection into a fresh
  `rmm-embeddings-<random>` directory under the agent temporary directory,
  organized by label subdirectory, and reports it as `copy_directory` plus a
  `copied_to` path per document row. The directory remains on the target
  after the run and must be collected and deleted manually.
- `copy_labels`: optional list of label names that trigger a copy; documents
  classified with another label are not copied, and listing several names
  copies a document matching any of them. Names must match defined
  labels, and the field requires `copy_documents`. `copy_threshold`
  (0 to 1, default 0 = disabled) additionally requires the classification
  score to reach the threshold.

Each run supplies one to `max_documents` document paths (default 32), and each
path may be a file or a directory: the plugin enumerates listed directories
itself. The complete serialized plugin input must fit **4096 UTF-8 bytes**;
oversize batches are rejected before queuing rather than silently truncated.

### Per-request limits

All surfaces (REST, CLI, MCP, WebUI) accept an optional `limits` object with
five integer keys. Omitted keys use the default; values above the hard ceiling
or below 1 are rejected, except `max_tokens_per_document: 0`, which disables
that optional preflight token limit.

| Key | Default | Hard ceiling | Purpose |
| --- | ---: | ---: | --- |
| `max_file_bytes` | 20 MiB | 64 MiB | Maximum size per input file |
| `max_docx_xml_bytes` | 8 MiB | 32 MiB | Maximum decompressed XML per DOCX |
| `max_tokens_per_document` | 0 (disabled) | 262 144 | Optional hard preflight token reject per document |
| `max_documents` | 32 | 256 | Documents per batch |
| `max_depth` | 8 | 16 | Directory recursion depth |

CLI flags: `--max-file-bytes`, `--max-docx-xml-bytes`, `--max-tokens-per-document`,
`--max-documents`, `--max-depth`. The WebUI exposes them in a collapsible
**Limits** section under the run controls.

### Automatic continuation

When a directory contains more files than one batch allows, when a slow share
needs more enumeration or document-read time, or when the autonomous DLL
reaches a one-minute scan or processing slice inside the agent's ten-minute
child execution timeout, the plugin may return `has_more: true` and a
`continuation_token` in the result. A progress-only scan/read batch can contain
an empty `results` list. With a current DLL and
`RMM_PLUGIN_EXTENDED_EMBEDDINGS=1`, the control plane opts into cumulative
plugin-native `progress` with `phase`, `enumerated_files`, `processed_files`,
`copied_files`, and an optional `current_path`. Without that opt-in the run
ledger still derives completed-row and copy counts between batches, but it does
not claim target-side enumeration detail. The storage owner treats the token as
an internal transport detail:
`POST /api/v1/embeddings/run` creates an automatic run record, watches the
matching plugin output event, and queues the next batch with the same ordered
document list until the plugin stops returning `has_more`.

A single document that consumes repeated active work slices is returned as a
per-document error so continuation advances instead of repeating the same
timeout forever. A filesystem operation that stalls across two enumeration or
document-read slices becomes a per-path error so later requested paths can
still run. The token remains an opaque base64url-encoded string carrying either
the older file cursor or a resumable target-side scan checkpoint. The REST
request still accepts `continuation_token` for recovery from an older manually
managed run, but normal WebUI, CLI, and MCP callers do not need to replay it.

```bash
python rmm_cli.py embeddings run strategy --session SESSION_ID \
  --document 'C:\Lab' --max-documents 64

# Inspect automatic progress without resubmitting work:
python rmm_cli.py embeddings runs list
python rmm_cli.py embeddings runs get RUN_ID
```

The initial run response includes `run_id` and `automatic_continuation: true`.
Run status includes retained batch `event_ids`, `batch_count`, document/error/
copy counts, the latest cumulative `progress` object, and terminal `succeeded`,
`failed`, or `interrupted` state. Batch output events remain in session history
as evidence; the run ledger does not duplicate their vectors. If the
storage-owner service restarts while a run is queued or running, it marks that
run `interrupted` and does not replay the last command because its final side
effects are uncertain. Inspect retained events before starting replacement
work. The WebUI polls the run record after submission; CLI and MCP callers can
poll `embedding_runs`. The lower-level `continuation_token` field remains
available only for recovery and backwards compatibility.

For plugin-native snapshots, `progress.enumerated_files` counts unique file candidates discovered so far.
`progress.processed_files` counts file candidates consumed by embedding work,
including per-file read or embedding errors but not directory inspection error
rows. `progress.copied_files` counts successful local copy operations and is
also reflected in the run's top-level `copied_count`.

The agent gives one-shot DLL download, PE inspection, and private staging a
separate bounded preparation phase before the ten-minute child execution
timeout starts. This matters for the large autonomous DLL: transfer and
staging time no longer consume the plugin's nine-minute continuation budget
before `Run` begins.

The autonomous DLL also keeps very large individual documents bounded without
turning them into row errors. After 65,536 model-input tokens or 256 ONNX calls,
it embeds a deterministic spread of natural chunk windows across the document
instead of rejecting the file. This is approximate coverage, and the tokenizer
still parses the full document once before selecting those windows. An explicit
`limits.max_tokens_per_document` value still remains a hard operator-selected
limit.

### Omit vectors

Pass `omit_vectors: true` (CLI `--omit-vectors`) when only classifications
are needed. The plugin skips vector output, reducing response size and
execution time. The WebUI includes an **Omit vectors** checkbox.

Model/tokenizer compatibility, CPU graph constraints, supported file formats,
per-document limits, and directory enumeration rules remain as specified by the
[DLL guide](https://github.com/CyrilleFranchet/Minimal-RMM-plugins/blob/feature/autonomous-document-embeddings/docs/document-embeddings.md).
Text, Markdown, CSV, JSON, logs, and DOCX are supported; PDF/OCR is not.

## Web workflow

New WebUI profiles start with the public English MiniLM model and two labels:
`strategic-financial` describes confidential financial figures, plans, deals,
pricing, payment details, and decisions; `other` describes routine,
operational, technical, or public content without confidential financial
information. Local copying is enabled for `strategic-financial` only, with
`copy_threshold: 0.4`. Both descriptions and all copy settings remain editable.
The copy controls and run summary display these enabled defaults.

These defaults apply when first opening the editor, choosing **New profile**,
or resetting the form after deleting a profile. Saved and imported profiles
retain their own settings, including empty labels or disabled copying. The
REST/CLI default for an omitted `copy_documents` field remains `false`.

The dialog groups the workflow into five numbered steps (profile, classification
labels, local copies, run, save results) so the form reads as a sequence
instead of one long undifferentiated page. Its header (`.embedding-dialog-header`)
stays sticky while the body scrolls, keeping the title and the **×** close
control reachable without scrolling back to the top. The dialog itself now
follows the same `var(--surface)`/`var(--text)`/`var(--border)` theming as the
other modal dialogs instead of the browser's default (previously unstyled)
white dialog chrome, so it matches the selected light/dark theme.

1. Connect to the server or your local workspace service and click **Embeddings**.
2. Select a saved profile, import a JSON profile, or use **Repository default**
   (currently the tested English MiniLM preset). **Advanced settings** starts
   collapsed for the default and contains model files, revision, digest, tensors, authentication,
   prefixes, and chunk size. Custom models open this section automatically.
   Choosing the repository default restores its model settings, authentication,
   prefixes, and chunk size while keeping labels and copy preferences.
3. Use **Add label** to enter a category name and description. No JSON editing
   is needed. With no labels, the plugin generates embeddings without
   classification. Names must be unique and every row needs a description.
   Under **Optional local copies**, enable copying to reveal its controls.
   Choose all successfully embedded documents or select label checkboxes.
   Selected-label mode requires at least one checked label; removing the last
   selected label never silently switches to copying all documents. Optionally
   enable a minimum similarity score greater than zero and at most one.
   The threshold requires labels and represents cosine similarity, not a
   confidence percentage.
4. Click **Save profile**. Unsaved edits must be saved before running.
5. Enter a session ID or unique prefix and one Windows file or directory path
   per line, including UNC paths when needed.
   Opening the panel fills an empty session field from the selected WebUI
   session; an explicitly entered session is preserved. Run validation errors,
   submission progress, and queue confirmation appear beside **Run saved
   profile**, so they remain visible without scrolling to the dialog header.
   Review the live summary of session, input-path count, model, labels, and
   local copy behavior. Click **Run saved profile** and inspect the session
   transcript. Missing sessions or invalid path counts are rejected before
   queuing.
6. Click **Load output events for this session**, select its exact output
   event ID, and click **Save selected result**.
7. Use **Export JSON** on a saved collection to download it, or delete the
   saved copy. Refresh the result list after changes from another client.

The editor preserves all three copy options when importing, saving, reloading,
or exporting a profile, and detects unsaved changes to these options before
running. Older profiles default to copying disabled. Copying creates files on
the target only; it does not download them. The exported result includes
`copy_directory` and per-document `copied_to` paths for manual collection and
cleanup. Counts in the result list and event picker represent result rows,
including directory failures, rather than only successfully embedded files.
Disabling copying keeps the current filter controls in the form for toggling
back on, but saves and exports disabled copying with no filters. Reloading that
saved profile restores the disabled state. Copy-label order and duplicate
entries from older API profiles do not count as unsaved edits. CLI, REST, and
MCP continue using the same JSON schema; the visual editor only changes how
operators enter it.

The event picker reads up to ten pages of 1000 events per click and advances
its cursor. Click again to continue through long workspace histories or to
load new output. Server history starts with its latest page; an older known
ID can still be entered explicitly. Paths and vectors can be sensitive;
exports should be handled like the source documents.

## Result selection and retention

The existing plugin protocol does not supply a reliable run ID. This feature
therefore saves the **explicitly selected session/event**, never the next
output received after queuing. It validates the embedding result shape and
finite vector values, but does not prove that the selected output came from a
particular profile or DLL. It records the source session and event ID along
with the model, revision, vectors, document errors, and classifications.

```bash
python rmm_cli.py embeddings results save --session SESSION_ID --event 42
python rmm_cli.py embeddings results list
python rmm_cli.py embeddings results get RESULT_ID --output embeddings.json
python rmm_cli.py embeddings results delete RESULT_ID
python rmm_cli.py embeddings profiles delete strategy
```

Repeated saving of the same session/event is idempotent. Result listings omit
vectors; REST/CLI `get` returns the full exportable collection, while MCP
returns the vector-free projection described below. Saved collections remain
until explicitly deleted, independently of transcript/history deletion.
Deleting a saved collection does not delete its original transcript event.
There is no automatic result retention limit or vector search index.
Classification scores are cosine similarity, not calibrated probabilities.

## MCP results and agent-local copies

MCP supports the same saved-profile copy options as the UI and CLI. Read the
profile with `embedding_profiles(action="get", name="strategy")`, keep its
model/label configuration, and save it with the intended `copy_documents`,
`copy_labels`, and `copy_threshold` values. Then call `run_embeddings` with
that profile and the explicit document or directory paths. Copying runs on
the agent host; `copy_directory` and each successful `copied_to` identify its
local destinations. This does not download files into the operator workspace.
An accepted queue request proves neither classification nor successful copying;
inspect the matching session output and per-document errors.

AI/MCP output now omits embedding vectors whether copying is enabled or not.
`compact_embedding_payload` recognizes validated plugin output and produces
a separate tool-facing projection. It retains model/revision, document paths,
classification labels and cosine scores, copy paths, errors, and continuation
fields (`has_more`, `continuation_token`) and `progress` when present. Successful
rows include `embedding_dimensions`; the result includes `vectors_omitted`,
`document_count`, `error_count`, and `copied_count`.
`document_count` counts returned result rows, including enumeration/error rows;
it is not a count of successfully classified files. `copied_count` counts
reported `copied_to` paths; it is not an independent filesystem verification.

This applies to session events, synchronous command output, historical event
reads, and saved-result save/get responses through the shared AI/MCP tool
serializer. It does not add another API call or ask the model to read vectors.
Unrelated JSON and unrecognized/malformed plugin output are left unchanged.
Summaries can still be paged by the AI context archive when paths/error text
are long; this removes vector growth, not every source of context pressure.

The original session event and saved workspace collection remain intact.
REST/CLI result retrieval and the UI JSON export retain complete vectors.
Context archives of new AI tool responses hold the summary, not a second raw
vector copy. Older chat/evidence already containing vectors is not rewritten.

`tests/test_embedding_tool_projection.py` covers copy/no-copy projection,
event/command/saved-result reads, preservation of source data and unrelated
JSON, and a full 32-document vector batch. The workspace integration regression
also verifies saved MCP copy filters, raw export dispatch, and unchanged REST
retrieval. These use fixtures and mocked plugin execution, not live copying.

The review also checked the plugin's source contract: a copy failure clears
its vector and classification and returns a document error, which remains
visible in the MCP projection. An all-error response retains its errors and
reports zero copied paths. The standard `make check-ai` (and therefore
`make check`) includes both the embeddings API and projection suites. A
provider-loop regression checks OpenAI, Anthropic, and Mistral follow-up
requests for retained classifications/copy paths and absence of vector values.

Scope: this is an AI response projection, not a change to the DLL wire format,
network transfer size, stored result size, or classification/copy behavior.
Unknown schemas and malformed output remain unmodified for diagnosis and can
still use the normal context archive. New plugin result fields require a
corresponding validator update before they receive the compact projection.
Invalid Unicode or excessive JSON nesting also falls back to the original
output rather than turning a diagnostic event into a tool-serialization failure.

## REST and MCP

All routes use the existing operator authentication. Workspace ownership is
established by the service, never by a `user_id` or namespace in input JSON.

| Method and path | Body / response | MCP |
| --- | --- | --- |
| `GET /api/v1/embeddings/defaults` | Repository preset as `{ "config": { … } }` | `embedding_profiles(action="defaults")` |
| `GET /api/v1/embeddings/profiles` | `profiles` list | `embedding_profiles(action="list")` |
| `GET /api/v1/embeddings/profiles/{name}` | Full `record` | `embedding_profiles(action="get", name=…)` |
| `POST /api/v1/embeddings/profiles/{name}` | `{ "config": { … } }` | `embedding_profiles(action="save", name=…, config=…)` |
| `DELETE /api/v1/embeddings/profiles/{name}` | `{ "ok": true }` | `embedding_profiles(action="delete", name=…)` |
| `POST /api/v1/embeddings/run` | `{ "session_ref", "profile", "documents": […], "limits"?: {…}, "continuation_token"?: "…", "omit_vectors"?: bool }` -> `{ "run_id", "automatic_continuation": true, … }` | `run_embeddings` |
| `GET /api/v1/embeddings/runs` | Recent automatic run metadata | `embedding_runs(action="list")` |
| `GET /api/v1/embeddings/runs/{id}` | One automatic run, including batch event IDs, counts, and latest progress | `embedding_runs(action="get", run_id=…)` |
| `GET /api/v1/embeddings/results` | Collection metadata | `embedding_results(action="list")` |
| `GET /api/v1/embeddings/results/{id}` | Full `record`, including `result` | `embedding_results(action="get", name=…)` |
| `POST /api/v1/embeddings/results` | `{ "session_ref", "event_id": 42 }` | `embedding_results(action="save", session_ref=…, event_id=42)` |
| `DELETE /api/v1/embeddings/results/{id}` | `{ "ok": true }` | `embedding_results(action="delete", name=…)` |

These tools are registered in MCP and the Web AI tool catalog. Workspace Web
AI executes centrally, but its authenticated operator relay dispatches embedding
operations to the owning workspace. Local WebUI, CLI, and standalone MCP use
that workspace directly. Direct central requests without the owner relay receive
a workspace-local error; there is no shared server-owned profile fallback.

## Code and validation reference

| Symbol | Responsibility |
| --- | --- |
| `EmbeddingError`, `EmbeddingRunConflict` | Invalid configuration/request/result errors and active-run conflicts |
| `encode`, `text`, `fields` | Strict JSON, bounded UTF-8 strings, and field allowlists |
| `profile_config`, `plugin_request`, `automatic_plugin_request`, `plugin_command`, `result_payload`, `validate_progress_transition` | Normalize profiles, bound final requests, drop optional progress only when needed to fit the plugin envelope, derive exact PE commands, validate selected output and cumulative progress |
| `validate_limits` | Merge optional per-request limits with defaults, reject values above hard ceilings |
| `encode_continuation_token`, `decode_continuation_token` | Base64url token encoding/decoding for stateless and resumable batch continuation |
| `DEFAULT_LIMITS`, `HARD_CEILINGS` | Per-request limit defaults and hard ceilings |
| `DEFAULT_PROFILE_PATH`, `default_profile` | Locate, read, and validate the canonical repository preset independently of the working directory |
| `EmbeddingStore.__init__`, `close` | Owner-only SQLite setup and progress-column migration, restart interruption of unfinished runs, and connection lifecycle |
| `EmbeddingStore.get`, `put`, `delete` | Parameterized record access and atomic writes |
| `EmbeddingStore._public_run`, `_run_error`, `begin_run`, `advance_run`, `fail_run`, `get_run`, `list_runs` | Project safe run metadata, bound stored errors, persist run state, correlate output events, and queue bounded continuations |
| `embedding_api` | Shared profile, queue, and result REST dispatch |
| `RMMServer.embedding_store`, `queue_embedding_request`, `advance_embedding_run` | Server-owned run storage, PE dispatch, and output-driven continuation |
| `RMMHandler._handle_embeddings`, nested `queue`/`event` | Server scope guard, execution, exact history lookup |
| `WorkspaceService._embedding_api`, `_queue_embedding_request`, `_advance_embedding_run` | Local persistence, central execution forwarding, and output-driven continuation |
| `RmmApiClient.embedding_profiles`, `run_embeddings`, `embedding_runs`, `embedding_results` | CLI/MCP HTTP operations |
| `cmd_embeddings` | CLI JSON import/export and command dispatch |
| `tool_embedding_profiles`, `tool_run_embeddings`, `tool_embedding_runs`, `tool_embedding_results` | Shared AI/MCP tool handlers |
| `compact_embedding_payload` | Vector-free AI/MCP projection; leaves persisted results unchanged |
| MCP `embedding_profiles`, `run_embeddings`, `embedding_runs`, `embedding_results` | Typed FastMCP wrappers |
| JS `message`, `request`, `stopRunPolling`, `formatRunStatus`, `pollRun`, `perform` | Status messages, authenticated API calls, automatic run polling, busy/error handling |
| JS `readForm`, `fillForm`, `download` | Edit/import/export configuration and result JSON |
| JS `modelFromForm`, `fillModel`, `syncPreset` | Preserve model settings and identify the tested preset or custom configuration |
| JS `addLabel`, `renderLabels`, `updateEditor` | Build labeled category rows, keep copy checkboxes aligned, and reveal optional controls |
| JS `savedFormConfig`, `sameConfig` | Compare normalized saved profiles, treating copy labels as a set |
| JS `documentPaths`, `updateSummary` | Parse input paths and preview the current session, model, labels, and copy behavior |
| JS `refreshProfiles`, `refreshResults` | Load saved data and create safe text-only result controls |
| `_check_embedding_contract` | Check editor HTML/controller/documentation wiring in `make check` |
| JS test `fixture`, `Element`, `request`, `get`, `click`, `change`, `label` | Minimal DOM/API adapter and editable label access for controller tests without a browser |
| `EmbeddingValidationTests`, `EmbeddingWorkspaceTests`, `EmbeddingServerTests`, `EmbeddingLimitsAndContinuationTests`, `output_event` | Validation, reopen persistence, owner isolation, exact-event selection, HTTP/CLI/server checks, configurable limits, continuation tokens, omit_vectors, progress compatibility and monotonicity |

`EmbeddingWorkspaceTests.test_cli_copy_profile_directory_run_and_result_round_trip`
exercises CLI profile import/export/reimport, directory and UNC dispatch, and
copy-result export through the local HTTP API. The UI controller tests also
cover copy-setting round trips, legacy profiles, unsaved copy edits, and
exporting directory failures alongside copied documents.
Additional controller coverage checks preset/custom model preservation, label
validation and removal, optional filters, duplicate legacy copy selections,
and summary/run validation.
The new-profile regression and its `assertDefaults` helper check exact label
descriptions, copy settings, export/save behavior, and form reset paths.
Shared-default coverage checks CLI/MCP retrieval, export/save round trips,
workspace snapshot preservation, authenticated access, missing/invalid files,
and browser loading failures and retry. The UI fixture reads the repository
JSON or a test override, so model-setting changes do not require a second
browser preset.

Run `make check`, the embedding/workspace/plugin Python tests, and
`node --check web/embeddings.js`, and `node --test tests/test_embeddings_ui.cjs`. The native DLL's two-model acceptance is
recorded separately in [the progress log](progress.md).
