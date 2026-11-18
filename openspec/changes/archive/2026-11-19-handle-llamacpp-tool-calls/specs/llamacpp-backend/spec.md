# Spec Delta

## MODIFIED Requirements

### Requirement: The llamacpp backend streams completion chunks

The `llamacpp` kind SHALL load a GGUF model file and stream chat completions as text deltas, tool-call chunks and a final `Done` chunk, exactly like other streaming backends. Structured tool calls SHALL support object arguments and JSON object arguments split across deltas. Calls SHALL retain provider IDs when present and receive one generated ID per call otherwise.

#### Scenario: Streamed text

- **WHEN** the backend streams chat completion tokens
- **THEN** each token fragment becomes one `TextDelta` in order
- **AND** the stream ends with exactly one final `Done` chunk carrying a finish reason

#### Scenario: Tool-call chunks

- **WHEN** the model emits tool calls and `supports_tools` is true
- **THEN** each complete tool call becomes one `ToolCallChunk`
- **AND** partial tool-call arguments are not streamed

#### Scenario: Interleaved structured deltas

- **WHEN** one completion streams fragments for multiple indexed calls
- **THEN** the adapter emits the assembled calls in index order before the terminal chunk

## ADDED Requirements

### Requirement: Gemma 4 tool-call frames are recognized

For a recognized Gemma 4 chat template and a request with advertised tools, the adapter SHALL translate complete model tool-call frames into typed calls if the provider exposes the frames as response content. It SHALL preserve surrounding text and prevent duplicate dispatch when the same call is also represented in structured deltas.

#### Scenario: Tool frame split across chunks

- **WHEN** a Gemma 4 response streams a complete tool-call frame across multiple chunks
- **THEN** its name and arguments arrive as one typed call
- **AND** the frame is absent from assistant text

#### Scenario: Plain text is displayed

- **WHEN** a reply contains ordinary prose, JSON without a tool-call frame, or markers outside the supported template or tool-enabled request
- **THEN** that text is not dispatched as a tool call

### Requirement: Malformed tool-call responses fail before dispatch

An invalid, incomplete or ambiguous tool-call response SHALL fail with backend error kind `bad_response`. Tool arguments SHALL decode to an object. Error details SHALL omit raw arguments.

#### Scenario: Incomplete tool call

- **WHEN** generation ends with an incomplete tool-call frame or incomplete structured arguments
- **THEN** no tool in that completion is dispatched and the turn reports `bad_response`

### Requirement: Tool results continue the llama.cpp turn

The backend SHALL represent prior assistant calls and the corresponding tool results in the next model request, preserving their association. Execution SHALL use the agent loop and its existing registry and turn limits.

#### Scenario: Workspace call and continuation

- **WHEN** a model calls an available workspace tool
- **THEN** the agent emits and stores the call and its result with the same identifier
- **AND** the next generation receives the result and can produce the final reply
