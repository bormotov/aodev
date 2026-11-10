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
