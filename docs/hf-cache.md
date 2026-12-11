# Using Hugging Face Hub Models with the Llama.cpp Backend

The `aodev run` and `aodev chat` commands support running inference against models hosted on the Hugging Face Hub. Instead of specifying a local `model_path`, you can specify a Hugging Face Hub model ID using the `model` parameter in your backend configuration.

## Specifying a Hugging Face Model

In your `aodev.toml`, you can specify either a local `model_path` or a Hugging Face Hub `model`:

```toml
[[backends]]
id = "my-llama"
kind = "llamacpp"

# Option 1: Local GGUF file path
model_path = "/models/llama-2-7b-chat.Q4_K_M.gguf"

# Option 2: Hugging Face Hub model ID (resolved via HF cache)
model = "meta-llama/Llama-2-7b-chat-hf"
```

When `model` is specified, `aodev` resolves it to a local GGUF file using the Hugging Face Hub cache:

1. If the model is already cached locally (from a prior `huggingface-cli download` or `transformers` download), it is used directly.
2. If the model is not cached, it is downloaded automatically on first use.

## Selecting a quantization

When a Hub repository contains multiple GGUF quantizations, append `:QUANT` to
the repository ID to select the matching file. The llama.cpp backend uses the
same selector in the agent's **Model** field and in the backend's `model`
setting. It looks for a GGUF filename ending in `-QUANT.gguf` in the local
cache, then downloads that file from the Hub if it is not cached. If the
quantization is omitted, the backend keeps its default behavior and selects the
first GGUF filename it finds.

For example, the IBM Granite repository contains
`granite-4.0-h-350m-Q2_K.gguf`, `granite-4.0-h-350m-Q3_K_M.gguf`, and
`granite-4.0-h-350m-Q4_K_M.gguf`. To select Q4_K_M, use this model ID:

```text
ibm-granite/granite-4.0-h-350m-GGUF:Q4_K_M
```

The selector resolves to `granite-4.0-h-350m-Q4_K_M.gguf`; you do not need to
download the file or enter its local path yourself. See the
[Granite GGUF repository](https://huggingface.co/ibm-granite/granite-4.0-h-350m-GGUF/tree/main)
for its available quantizations.

## Listing Cached Models

Use `aodev hf cache list` to see which models are currently cached locally:

```bash
uv run aodev hf cache list
```

Output example:

```
Listing files under ~/.cache/huggingface/hub

Models:
meta-llama/Llama-2-7b-chat-hf:
    /home/user/.cache/huggingface/hub/models--meta-llama--Llama-2-7b-chat-hf/snapshots/abc123/model.gguf (12.3 GB)
mistralai/Mistral-7B-v0.1:
    /home/user/.cache/huggingface/hub/models--mistralai--Mistral-7B-v0.1/snapshots/def456/model.safetensors (4.5 GB)
```

If no models are cached, the output will indicate an empty cache.

## Notes

- Model resolution happens lazily: the model is downloaded (if needed) only on the first inference request or when running `aodev backends check ID --load`.
- The model file must be a GGUF-format file compatible with llama.cpp.
- Model IDs on Hugging Face Hub follow the format `author/model-name` (e.g. `meta-llama/Llama-2-7b-chat-hf`).
