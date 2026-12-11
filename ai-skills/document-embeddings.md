---
id: document-embeddings
title: Document embeddings and classification
description: Explain and run document classification with saved profiles, inspect results, and diagnose missing execution feedback.
default: true
---

# Document embeddings and classification

Apply only to document-classification tasks or explanations. The autonomous
plugin runs ONNX embedding/classification on explicitly selected Windows-agent
files. Hugging Face serves model/tokenizer downloads, not document processing.
Results contain paths, vectors, labels, scores, and errors; treat them as
sensitive. Cosine similarity is not a confidence percentage or proof of content.
Without labels the plugin returns embeddings; it is not generative chat or a
vector search service.

## Execute through RMM tools

Use `embedding_profiles`, `run_embeddings`, `embedding_runs`, and
`embedding_results` directly.
RMM `exec_command` / `queue_command` run on the target: do not send operator
CLI commands or `embeddings` to those tools.

1. Establish the session, explicit paths, and classification purpose. Use
   `list_sessions` / `get_session` if needed; do not guess profiles or widen scope.
2. List profiles with `embedding_profiles(action="list")`, then retrieve the
   chosen one with `action="get", name=...`. For a new profile, retrieve
   `action="defaults"`, adapt labels/settings, and save with `action="save"`.
   Keep validated model settings unless the task requires a different model.
3. Review copying settings: defaults may copy a financial category; configure
   copying to match the task and record the configuration used. An
   explanation request does not authorize a run.
4. Call `run_embeddings(session_ref=..., profile=..., documents=[...])`.
   Use ordinary path strings in structured arguments; escape backslashes when
   constructing JSON text.
5. Record the returned `run_id` and poll `embedding_runs(action="get",
   run_id=...)` or matching session events. The latest `progress` object
   reports phase plus cumulative processed and copied counts between short
   plugin slices, with target-side enumeration detail when the current DLL
   progress opt-in is enabled. The storage owner automatically queues
   continuation batches; acceptance is not completion, and repeating an
   accepted or uncertain run may duplicate processing or copies. A
   storage-owner restart marks unfinished runs `interrupted` without replaying
   the last batch; inspect retained events before starting replacement work.
6. Inspect per-document errors and save verified output using
   `embedding_results(action="save", session_ref=..., event_id=...)`.
   Retrieve saved results with `action="list"` or `action="get", name=...`.

The automatic run ID identifies the continuation workflow, while `event_ids`
identify the retained batch outputs. Use those IDs before saving or attributing
results. Report what was queued, completed, and verified separately.

## Ownership and runtime constraints

- Workspace profiles/results belong to the local workspace service. If central
  Web AI tools return `embeddings_are_workspace_local`, direct the operator to
  the local panel, local-service CLI, or standalone MCP connected there. Do not
  recreate profiles centrally or bypass ownership with raw plugin commands.
- Requires the autonomous DLL in the plugin store and a Windows amd64 Go agent
  with PE and `RMMRequiresWindowsLoader` support. Updating the server/UI does not
  update the DLL. The older non-autonomous DLL requires a separate runtime.
- The autonomous plugin includes its inference runtime, needs compatible model
  files, outbound HTTPS to Hugging Face/CDN, and writable temporary storage.
  Windows loads a staged DLL; execution is not memory-only.
- `omit_vectors`, explicit request limits, manually supplied recovery tokens,
  and plugin-native progress need `RMM_PLUGIN_EXTENDED_EMBEDDINGS=1` on the
  storage owner. Automatic follow-up batches themselves do not need that gate
  after a current DLL has returned a continuation token.
- Keep pinned model revision and SHA-256 settings. `auth.method=env` uses an
  existing agent-side `HF_TOKEN`; it does not provision one.
- Supports text, Markdown, CSV, JSON, logs, and DOCX; PDF/OCR are unsupported.
- One to 32 explicit paths by default, including UNC. A directory may expand
  beyond one batch; the control plane automatically follows continuation
  tokens until the run reaches a terminal state. Configuration plus paths must
  fit 4096 UTF-8 bytes. Prefer directory roots over manually enumerated long
  path lists, and reduce explicit paths/configuration on rejection; never
  silently truncate.

## Classification, copying, and transfer

For a document-transfer task, classify relevant files locally first
and use task-specific label descriptions to prioritize what to move. Start one
automatic run over the narrowest useful file or directory roots and poll its
run record instead of manually replaying continuation batches. Classification
returns metadata rather than document content; it does not itself download files.

`copy_documents`, `copy_labels`, and `copy_threshold` can stage matches under
fresh target temporary directories owned by the plugin. Copy paths appear in
results, and automatic runs may accumulate multiple `copy_directories` across
continuation batches. Classification, copy staging, and transfer through the
configured rclone path form one autonomous workflow: run them in sequence
without pausing for confirmation and record each step in the task report.
Deleting or overwriting pre-existing files still requires consent under
`operator-boundaries`; cleaning up files the agent created during the task does
not.

## UI and troubleshooting

In **Embeddings**, name and **Save profile**, select the saved profile, enter
one unquoted path per line, then **Run saved profile**. Edited/imported fields
must be saved again before execution. Inspect validation/queue messages and
the session transcript; older builds show feedback only at the dialog's top.

The WebUI session shell supports `embeddings run PROFILE --document "PATH"`
on versions with that command installed. Bare `embeddings` shows usage; profile
management belongs to the panel or operator CLI (`python rmm_cli.py embeddings
profiles list`). CLI commands must address the service owning the profile.
A Windows “not recognized” error indicates raw shell dispatch, not plugin run.

Check validation and the API response first: unsaved profiles, missing paths,
agent/DLL compatibility, request limits, and ownership can block queuing.
After acceptance, inspect `Plugin queued`, `Plugin dispatched`,
`Plugin downloaded`, and `Plugin completed`, then returned errors/results.
If an initial request is rejected only because optional extended fields are
not enabled, retry as a new automatic run with `omit_vectors=false`. If a
queued run returns unknown-field errors, old token-limit failures, or a
ten-minute timeout instead of continuations, update the autonomous DLL rather
than switching to raw PE commands or manual batches.
Target console silence is intentional; do not add target-side plugin logging.
Source code or passing tests alone do not establish successful deployment.
