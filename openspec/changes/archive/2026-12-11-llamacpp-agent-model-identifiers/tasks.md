# Tasks

## 1. Agent model input and suggestions

- [x] 1.1 Replace the llama.cpp model select with an accessible editable field that keeps backend default as the empty value, and verify create/edit submit the exact entered ID through `Agents.test.tsx`.
- [x] 1.2 Gather distinct non-null model IDs from all eligible agent list pages for the selected backend, and verify suggestions include older pages but exclude other backends and clear on backend changes.

## 2. Agent API validation

- [x] 2.1 Accept explicit model IDs without catalog lookup for `llamacpp` on agent create and patch while preserving other backend validation, and verify valid, invalid, unchanged, and concurrent backend/model cases in API tests.

## 3. llama.cpp request model selection

- [x] 3.1 Resolve an explicit completion model ID ahead of configured `model` and `model_path`, retain configured-source behavior when absent, and verify each path in llama.cpp backend tests.
- [x] 3.2 Serialize model changes and release the previously loaded native model before loading another, and verify alternating IDs do not overlap or retain multiple loaded models.
- [x] 3.3 Allow an explicit agent model to satisfy the llama.cpp generation model-source requirement, and verify `model_required` still occurs when the request and backend have no source.

## 4. Integration verification

- [x] 4.1 Run the focused WebUI, server API, core, and llama.cpp test suites for the changed behavior and confirm existing catalog-backed backend model selection still passes.
- [x] 4.2 Run OpenSpec validation for `llamacpp-agent-model-identifiers` and resolve any requirement, scenario, or artifact errors.

## 5. Model-derived context size

- [x] 5.1 Default llama.cpp `n_ctx` to zero and accept zero while rejecting negative values and booleans; verify parser and backend-constructor defaults in inference tests.
- [x] 5.2 Verify the default zero reaches `llama-cpp-python` for metadata-derived context and a positive `n_ctx` remains an explicit override in backend tests.
- [x] 5.3 Set built-in llama.cpp defaults to auto and update the example configuration and operator docs with the positive override and memory trade-off; verify managed defaults and documentation are consistent.

## 6. Hugging Face quantization selection

- [x] 6.1 Parse the llama.cpp `:QUANT` suffix and match the corresponding GGUF file in the local cache or Hub repository; preserve the current first-GGUF behavior when no suffix is present.
- [x] 6.2 Test cached and downloaded quantization selection and validate the updated OpenSpec artifacts.

## 7. JSON-wrapped tool-call frames

- [x] 7.1 Decode `<tool_call>` JSON frames from tool-enabled llama.cpp response content, accepting object or JSON-string arguments while rejecting malformed frames safely.
- [x] 7.2 Test streaming frame decoding, backend tool-call emission, malformed payload rejection, and OpenSpec validation.
