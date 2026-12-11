# Design

## Context

See proposal.md for the user need. Agent model IDs already travel in `CompletionRequest`, but the llama.cpp adapter currently ignores that field and uses a single backend-configured source. The WebUI already loads agents with cursor pagination and uses an `<select>` for model choice. The installed `llama-cpp-python` accepts `n_ctx=0` to select the model's declared training context length.

## Goals / Non-Goals

**Goals:**
- Let llama.cpp agents select a Hugging Face model ID and have that ID select the model used for inference.
- Suggest IDs already bound to agents using the selected backend.
- Keep the backend default path and all catalog-backed provider validation unchanged.

**Non-Goals:**
- Discover all models in the Hugging Face Hub or add a new backend catalog endpoint.
- Change how llama.cpp backend configuration resolves `model_path` and `model` when an agent has no explicit model.

## Decisions

- Use an editable model input with native suggestions for llama.cpp. The empty value represents backend default; suggestions are distinct non-null model IDs from saved agents with the same backend ID. Query every page of the existing eligible-agent list before deriving suggestions so older agents outside the first page are included. Existing backend scoping and server eligibility continue to govern which agents the UI can read.
- Send the typed value through the existing `model` field. The server accepts it for configured llama.cpp backends without a catalog request; catalog-backed backend validation remains unchanged. Existing null values remain the opt-in to the backend default.
- Resolve the request model ID as a Hugging Face Hub ID in the llama.cpp adapter, using the existing cache and download behavior. Accept llama.cpp's `:QUANT` suffix to select a matching `.gguf` file within a repository, both in cache and on download; without a suffix retain the existing first-file behavior. Keep the backend's serialized generation boundary and hold only the currently selected loaded model per backend; when the requested model changes, release the previous loaded model before loading the next one. This bounds native model memory use at the cost of reload time when agents alternate models.
- For tool-enabled turns, decode `<tool_call>` JSON content frames in addition to structured provider deltas and Gemma 4 frames. Keep JSON parsing strict so malformed model output fails safely instead of guessing arguments.
- Default llama.cpp `n_ctx` to zero, which tells `llama-cpp-python` to use the selected GGUF's context length metadata. Keep positive `n_ctx` values as operator overrides.
- Keep model loading lazy. Agent creation and editing only store the identifier; model availability and Hub access are reported through the existing generation failure classification when the model is first used.

## Risks / Trade-offs

- Switching between agents with different models can incur a model unload and reload on the next turn → serialize the switch with generation and release the prior native model before loading another.
- A typo or inaccessible Hub repository is accepted at agent save time → preserve existing model-not-found and access failure reporting when inference resolves the ID.
- Fetching all eligible agents for suggestions can add list requests → reuse query caching and existing pagination, and derive only distinct IDs for the selected backend.
- Model metadata can declare a much larger context than the former 4096-token default, increasing RAM/VRAM allocation or causing load failure → document the positive `n_ctx` override for operators who need a smaller context.

## Migration Plan

No data migration is required. Existing agents with `model: null` continue using their configured backend model source. Existing non-null llama.cpp agent model values begin selecting that source on generation, which is the intended meaning of the stored binding. An unset backend `n_ctx` now selects the model metadata context; deployments that need the prior 4096-token limit can set `n_ctx = 4096` explicitly.
