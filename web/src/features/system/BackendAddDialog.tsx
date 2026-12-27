import * as Dialog from "@radix-ui/react-dialog";
import { Plus, X } from "lucide-react";
import { type FormEvent, useState } from "react";
import { ActionButton, FormActions } from "../../components/actions";
import { Switch } from "../../components/ui";
import { text as ui } from "../../strings";

export type BackendAddResult =
  | { ok: true }
  | { ok: false; field?: string; message: string };

type FieldKind = "text" | "number" | "boolean" | "json";

type AddFieldSpec = {
  kind: FieldKind;
  integer?: boolean;
  positive?: boolean;
  required?: boolean;
  help?: string;
};

/**
 * Settings offered when creating a backend, per kind. The lists mirror the
 * server's per-kind option sets; credential kinds collect `api_key` and
 * `api_key_env` through the credential control instead of plain fields.
 */
const ADD_FIELDS: Record<string, Record<string, AddFieldSpec>> = {
  stub: { name: { kind: "text" } },
  ollama: {
    base_url: { kind: "text", required: true, help: ui.backendBaseUrlHelp },
    model: { kind: "text", help: ui.backendModelHelp },
    connect_timeout: { kind: "number", positive: true },
    read_timeout: { kind: "number", positive: true },
    keep_alive: { kind: "text" },
    api_key_env: { kind: "text" },
    think: { kind: "text" },
    options: { kind: "json", help: ui.backendJsonOptionsHelp },
  },
  llamacpp: {
    model_path: { kind: "text" },
    model: { kind: "text", help: ui.backendModelHelp },
    chat_format: { kind: "text" },
    n_ctx: { kind: "number", integer: true, positive: true },
    n_gpu_layers: { kind: "number", integer: true },
    n_batch: { kind: "number", integer: true, positive: true },
    n_threads: { kind: "number", integer: true, positive: true },
    seed: { kind: "number", integer: true },
    supports_tools: { kind: "boolean" },
    verbose: { kind: "boolean" },
  },
  "apple-fm": {
    model: { kind: "text", help: ui.backendModelHelp },
    max_sessions: { kind: "number", integer: true, positive: true },
  },
  reflection: {
    model: { kind: "text", help: ui.backendModelHelp },
    connect_timeout: { kind: "number", positive: true },
    read_timeout: { kind: "number", positive: true },
  },
  openrouter: {
    model: { kind: "text", help: ui.backendModelHelp },
    connect_timeout: { kind: "number", positive: true },
    read_timeout: { kind: "number", positive: true },
  },
  opencode: {
    base_url: { kind: "text", help: ui.backendBaseUrlHelp },
    model: { kind: "text", help: ui.backendModelHelp },
    connect_timeout: { kind: "number", positive: true },
    read_timeout: { kind: "number", positive: true },
  },
};

const CREDENTIAL_KINDS = new Set(["reflection", "openrouter", "opencode"]);
const CREDENTIAL_ENV_DEFAULTS: Record<string, string> = {
  reflection: "REFLECTION_API_KEY",
  openrouter: "OPENROUTER_API_KEY",
  opencode: "OPENCODE_API_KEY",
};
const CREDENTIAL_ENV_NAMES = new Set([
  "REFLECTION_API_KEY",
  "OPENROUTER_API_KEY",
  "OPENCODE_API_KEY",
]);
const ID_PATTERN = /^[A-Za-z0-9_-]{1,128}$/;

/**
 * Dialog that stages one new backend entry through a revision-checked PATCH.
 * Client-side validation covers the id format, id uniqueness against running
 * and pending entries, required fields and value types; everything the server
 * rejects is reported through the returned result beside the offending field.
 */
export function BackendAddDialog({
  kinds,
  existingIds,
  onCancel,
  onSubmit,
}: {
  kinds: readonly string[];
  existingIds: readonly string[];
  onCancel: () => void;
  onSubmit: (backend: Record<string, unknown>) => Promise<BackendAddResult>;
}) {
  const [id, setId] = useState("");
  const [kind, setKind] = useState("");
  const [values, setValues] = useState<Record<string, string>>({});
  const [credentialKind, setCredentialKind] = useState<"env" | "direct">("env");
  const [apiKeyEnv, setApiKeyEnv] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState("");
  const [busy, setBusy] = useState(false);

  const fields = kind ? (ADD_FIELDS[kind] ?? {}) : {};
  const usesCredential = CREDENTIAL_KINDS.has(kind);
  const knownFields = new Set([
    "id",
    "kind",
    "api_key",
    "api_key_env",
    ...Object.keys(fields),
  ]);

  function chooseKind(next: string) {
    setKind(next);
    setFieldErrors({});
    setFormError("");
    const fallback = CREDENTIAL_ENV_DEFAULTS[next];
    if (
      fallback &&
      (!apiKeyEnv.trim() || CREDENTIAL_ENV_NAMES.has(apiKeyEnv.trim()))
    ) {
      setApiKeyEnv(fallback);
    }
  }

  function setField(key: string, value: string) {
    setValues((current) => ({ ...current, [key]: value }));
    setFieldErrors((current) => {
      if (!(key in current)) return current;
      const next = { ...current };
      delete next[key];
      return next;
    });
    setFormError("");
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    const errors: Record<string, string> = {};
    const trimmedId = id.trim();
    if (!trimmedId) {
      errors.id = ui.backendFieldRequired(ui.backendId);
    } else if (!ID_PATTERN.test(trimmedId)) {
      errors.id = ui.backendIdFormat;
    } else if (existingIds.includes(trimmedId)) {
      errors.id = ui.backendIdExists;
    }
    if (!kind) errors.kind = ui.backendFieldRequired(ui.backendKind);

    const backend: Record<string, unknown> = { id: trimmedId, kind };
    if (kind) {
      for (const [key, spec] of Object.entries(ADD_FIELDS[kind] ?? {})) {
        if (spec.kind === "boolean") {
          if (values[key] === "true") backend[key] = true;
          continue;
        }
        const raw = (values[key] ?? "").trim();
        if (!raw) {
          if (spec.required) errors[key] = ui.backendFieldRequired(key);
          continue;
        }
        if (spec.kind === "number") {
          const number = Number(raw);
          if (!Number.isFinite(number)) {
            errors[key] = ui.configInvalidNumber;
            continue;
          }
          if (spec.integer && !Number.isInteger(number)) {
            errors[key] = ui.configIntegerRequired;
            continue;
          }
          if (spec.positive && number <= 0) {
            errors[key] = ui.backendPositiveNumber(key);
            continue;
          }
          backend[key] = number;
          continue;
        }
        if (spec.kind === "json") {
          try {
            const parsed: unknown = JSON.parse(raw);
            if (
              typeof parsed !== "object" ||
              parsed === null ||
              Array.isArray(parsed)
            )
              throw new Error("not an object");
            backend[key] = parsed;
          } catch {
            errors[key] = ui.backendInvalidJson;
          }
          continue;
        }
        backend[key] = raw;
      }
      if (usesCredential) {
        if (credentialKind === "env") {
          const env = apiKeyEnv.trim();
          if (!env) errors.api_key_env = ui.backendCredentialRequired;
          else backend.api_key_env = env;
        } else {
          const key = apiKey.trim();
          if (!key) errors.api_key = ui.backendCredentialRequired;
          else backend.api_key = key;
        }
      }
    }

    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      setFormError("");
      return;
    }

    setFieldErrors({});
    setFormError("");
    setBusy(true);
    try {
      const result = await onSubmit(backend);
      if (result.ok) return;
      if (result.field && knownFields.has(result.field)) {
        setFieldErrors({ [result.field]: result.message });
      } else {
        setFormError(result.message);
      }
    } finally {
      setBusy(false);
    }
  }

  function renderField(key: string, spec: AddFieldSpec) {
    const error = fieldErrors[key];
    const inputId = `backend-add-${key}`;
    if (spec.kind === "boolean") {
      return (
        <div className="backend-add-field" key={key}>
          <Switch
            label={key}
            checked={(values[key] ?? "false") === "true"}
            className="config-switch"
            inputProps={{
              id: inputId,
              "aria-invalid": error ? true : undefined,
              "aria-describedby": error ? `${inputId}-error` : undefined,
            }}
            onChange={(checked) => setField(key, checked ? "true" : "false")}
          />
          {error && (
            <p role="alert" id={`${inputId}-error`}>
              {error}
            </p>
          )}
        </div>
      );
    }
    return (
      <div className="backend-add-field" key={key}>
        <label htmlFor={inputId}>{key}</label>
        {spec.kind === "json" ? (
          <textarea
            id={inputId}
            rows={3}
            value={values[key] ?? ""}
            aria-invalid={error ? true : undefined}
            aria-describedby={
              error
                ? `${inputId}-error`
                : spec.help
                  ? `${inputId}-help`
                  : undefined
            }
            onChange={(event) => setField(key, event.currentTarget.value)}
          />
        ) : (
          <input
            id={inputId}
            type={spec.kind === "number" ? "number" : "text"}
            step={spec.kind === "number" ? "any" : undefined}
            value={values[key] ?? ""}
            aria-invalid={error ? true : undefined}
            aria-describedby={
              error
                ? `${inputId}-error`
                : spec.help
                  ? `${inputId}-help`
                  : undefined
            }
            onChange={(event) => setField(key, event.currentTarget.value)}
          />
        )}
        {spec.help && (
          <p className="muted" id={`${inputId}-help`}>
            {spec.help}
          </p>
        )}
        {error && (
          <p role="alert" id={`${inputId}-error`}>
            {error}
          </p>
        )}
      </div>
    );
  }

  return (
    <Dialog.Root
      open
      onOpenChange={(open) => {
        if (!open) onCancel();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="ui-dialog-overlay" />
        <Dialog.Content
          className="ui-dialog backend-add-dialog"
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            document.getElementById("backend-add-id")?.focus();
          }}
        >
          <Dialog.Title className="ui-dialog-title">
            {ui.backendAddTitle}
          </Dialog.Title>
          <Dialog.Description className="ui-dialog-description">
            {ui.backendAddDescription}
          </Dialog.Description>
          {formError && <p role="alert">{formError}</p>}
          <form onSubmit={submit} noValidate>
            <div className="backend-add-field">
              <label htmlFor="backend-add-id">{ui.backendId}</label>
              <input
                id="backend-add-id"
                value={id}
                aria-invalid={fieldErrors.id ? true : undefined}
                aria-describedby={
                  fieldErrors.id
                    ? "backend-add-id-error"
                    : "backend-add-id-help"
                }
                onChange={(event) => {
                  setId(event.currentTarget.value);
                  setFieldErrors((current) => {
                    if (!("id" in current)) return current;
                    const next = { ...current };
                    delete next.id;
                    return next;
                  });
                  setFormError("");
                }}
              />
              <p className="muted" id="backend-add-id-help">
                {ui.backendIdHelp}
              </p>
              {fieldErrors.id && (
                <p role="alert" id="backend-add-id-error">
                  {fieldErrors.id}
                </p>
              )}
            </div>
            <div className="backend-add-field">
              <label htmlFor="backend-add-kind">{ui.backendKind}</label>
              <select
                id="backend-add-kind"
                value={kind}
                aria-invalid={fieldErrors.kind ? true : undefined}
                aria-describedby={
                  fieldErrors.kind ? "backend-add-kind-error" : undefined
                }
                onChange={(event) => chooseKind(event.currentTarget.value)}
              >
                <option value="">{ui.backendKindPlaceholder}</option>
                {kinds.map((option) => (
                  <option key={option} value={option}>
                    {option}
                  </option>
                ))}
              </select>
              {fieldErrors.kind && (
                <p role="alert" id="backend-add-kind-error">
                  {fieldErrors.kind}
                </p>
              )}
            </div>
            {usesCredential && (
              <fieldset className="backend-add-credentials">
                <legend>{ui.backendCredentialSource}</legend>
                <label>
                  <input
                    type="radio"
                    name="backend-add-credential"
                    checked={credentialKind === "env"}
                    onChange={() => {
                      setCredentialKind("env");
                      setFieldErrors({});
                    }}
                  />
                  {ui.backendEnvReference}
                </label>
                <label>
                  <input
                    type="radio"
                    name="backend-add-credential"
                    checked={credentialKind === "direct"}
                    onChange={() => {
                      setCredentialKind("direct");
                      setFieldErrors({});
                    }}
                  />
                  {ui.backendDirectKey}
                </label>
                {credentialKind === "env" ? (
                  <div className="backend-add-field">
                    <label htmlFor="backend-add-api-key-env">
                      {ui.backendEnvVar}
                    </label>
                    <input
                      id="backend-add-api-key-env"
                      value={apiKeyEnv}
                      aria-invalid={fieldErrors.api_key_env ? true : undefined}
                      aria-describedby={
                        fieldErrors.api_key_env
                          ? "backend-add-api-key-env-error"
                          : "backend-add-api-key-env-help"
                      }
                      onChange={(event) => {
                        setApiKeyEnv(event.currentTarget.value);
                        setFieldErrors({});
                        setFormError("");
                      }}
                    />
                    <p className="muted" id="backend-add-api-key-env-help">
                      {ui.backendEnvVarHelp}
                    </p>
                    {fieldErrors.api_key_env && (
                      <p role="alert" id="backend-add-api-key-env-error">
                        {fieldErrors.api_key_env}
                      </p>
                    )}
                  </div>
                ) : (
                  <div className="backend-add-field">
                    <label htmlFor="backend-add-api-key">
                      {ui.backendApiKey}
                    </label>
                    <input
                      id="backend-add-api-key"
                      type="password"
                      autoComplete="new-password"
                      value={apiKey}
                      aria-invalid={fieldErrors.api_key ? true : undefined}
                      aria-describedby={
                        fieldErrors.api_key
                          ? "backend-add-api-key-error"
                          : undefined
                      }
                      onChange={(event) => {
                        setApiKey(event.currentTarget.value);
                        setFieldErrors({});
                        setFormError("");
                      }}
                    />
                    {fieldErrors.api_key && (
                      <p role="alert" id="backend-add-api-key-error">
                        {fieldErrors.api_key}
                      </p>
                    )}
                  </div>
                )}
              </fieldset>
            )}
            {Object.entries(fields).map(([key, spec]) =>
              renderField(key, spec),
            )}
            <FormActions
              optOut={
                <ActionButton
                  icon={<X size={16} />}
                  onClick={onCancel}
                  disabled={busy}
                >
                  {ui.cancel}
                </ActionButton>
              }
            >
              <ActionButton
                icon={<Plus size={16} />}
                type="submit"
                variant="primary"
                disabled={busy || !id.trim()}
              >
                {busy ? ui.backendAddBusy : ui.backendAddSubmit}
              </ActionButton>
            </FormActions>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
