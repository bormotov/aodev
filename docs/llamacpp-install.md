# Installing `llama-cpp-python` on Apple Silicon

`llama-cpp-python` is a required dependency of `aodev-inference`. On Apple Silicon (arm64 macOS), you
want a build with Metal GPU support for fast inference. There are two options:

## Option 1: Prebuilt Metal wheel (recommended)

The project maintains a wheel index with prebuilt `llama-cpp-python` wheels for Apple Silicon. Add
the index to your `uv` configuration:

```toml
# ~/.uv.toml
[[index]]
url = "https://wheels.aodev.dev/simple"
```

Then install:

```bash
uv sync
```

Prebuilt wheels exist only for certain Python versions. Check `.python-version` and
`requires-python` before moving to a newer Python.

## Option 2: Source build with Metal

If no prebuilt wheel is available for your Python version, build from source with Metal support:

```bash
CMAKE_ARGS="-DGGML_METAL=on" uv sync --reinstall aodev-inference
```

This requires the Xcode command-line tools and a C++ compiler.

## Verification

After installation, verify that GPU offload is actually active:

```bash
uv run aodev backends check llamacpp --load
```

The output should include `GPU offload: n_gpu_layers=<N>` with a non-negative layer count. If
`n_gpu_layers=0`, the model is running on CPU only.

## Requirements

- An arm64-native Python is required. An x86_64 Python running under Rosetta 2 will produce a slow,
  non-Metal build even if `GGML_METAL=on` is set.

## Context size

By default, llama.cpp uses the context length declared in the loaded GGUF metadata
(`n_ctx = 0`, also the behavior when `n_ctx` is omitted). Models with larger
contexts can use substantially more RAM or VRAM and may fail to load on limited
hardware. Set a positive `n_ctx` in `aodev.toml` to cap the context, for example
`n_ctx = 4096`.

## Tool calling

Tool calling for the `llamacpp` backend is opt-in via `supports_tools = true` in
`aodev.toml`. With that setting the backend advertises the registered tools to
the model; with it unset (the default) a request that carries tools is rejected
before generation, and the reply is always plain assistant text.

Three model reply representations are recognized:

- **Structured tool-call deltas** — streamed call fragments carrying a provider
  `index`, with `function.name` and `function.arguments` as either a JSON object
  or JSON text split across deltas. Fragments are assembled per index and
  validated at the end of the completion; a malformed completion fails with
  `bad_response` and dispatches no tool.
- **Gemma 4 tool-call frames** — when the active chat template is the model's
  embedded Gemma 4 template (or `chat_format = "gemma"`/`"gemma-4"`), or the
  configured model name contains `gemma-4`, and the request advertises tools,
  frames in the response content are decoded as calls and kept out of the
  displayed assistant text. The format follows the model's canonical chat
  template:

  ```
  <|tool_call>call:cd{path:<|"|>src<|"|>}<tool_call|>
  ```

  The frame body is the tool name followed by its arguments in the template's
  `format_argument` grammar: keys are bare, strings are delimited by `<|"|>`
  (so quotes and newlines inside strings need no escaping), and objects, arrays
  and bare number/boolean/null tokens nest. A response that ends inside a frame
  is malformed and fails with `bad_response`.
- **JSON tool-call frames** — any tool-enabled request may return content wrapped
  in `<tool_call>...</tool_call>`. The body is a JSON object with a non-empty
  `name` and `arguments`; arguments may be an object or a JSON-encoded object
  string. Valid calls are removed from visible text. Invalid frames fail with
  `bad_response` and dispatch no tool.

  ```
  <tool_call>{"name":"ask_user","arguments":{"questions":[]}}</tool_call>
  ```

When multiple representations describe the same ordered calls, the structured form
takes precedence (it carries the provider's call ids). Without advertised tools,
marker text stays ordinary assistant content. Each result is returned to the
model for the next completion, so a workspace call continues the turn to its
final reply.

Gemma frame decoding requires a Gemma 4 GGUF model
(for example `google/gemma-4-12B-it-qat-q4_0-gguf`) using the model's embedded
chat template (the default, `chat_format` unset), or a `chat_format` of `gemma`
or `gemma-4`. Use the embedded template for tool round trips: llama.cpp's legacy
`gemma` formatter does not render tool declarations into the prompt.
