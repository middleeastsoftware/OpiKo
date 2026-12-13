import { useState } from 'react'
import { Badge, Button, Card, CardBody, CardHeader, CardTitle } from '../components/ui'
import { cn } from '../components/ui/cn'
import { selectLLMConfig, useLLMStore } from '../store/llm'
import { complete } from '../llm'
import {
  useBackendSettings,
  useProviderStatus,
  type ProviderStatus,
  type SettingValueInfo,
} from '../api/settings'

/**
 * Settings — two consoles.
 *
 * (1) Generation: the client-side LLM config (provider/model/key/base URL),
 *     persisted to localStorage. The key lives ONLY in this browser; it is
 *     never sent to the OpiKo backend. A "test connection" probe confirms the
 *     provider call round-trips.
 * (2) Backend (read-only): the resolved server config + provider status,
 *     pulled from GET /settings and GET /settings/providers.
 */
export function SettingsPage() {
  return (
    <div className="flex flex-col gap-[14px]">
      <GenerationConsole />
      <BackendConsole />
    </div>
  )
}

/* ----------------------------------------------- generation (client LLM) -- */

type TestState =
  | { kind: 'idle' }
  | { kind: 'running' }
  | { kind: 'ok'; latencyMs: number; reply: string }
  | { kind: 'error'; message: string }

function GenerationConsole() {
  const provider = useLLMStore((s) => s.provider)
  const model = useLLMStore((s) => s.model)
  const apiKey = useLLMStore((s) => s.apiKey)
  const baseUrl = useLLMStore((s) => s.baseUrl)
  const setProvider = useLLMStore((s) => s.setProvider)
  const setModel = useLLMStore((s) => s.setModel)
  const setApiKey = useLLMStore((s) => s.setApiKey)
  const setBaseUrl = useLLMStore((s) => s.setBaseUrl)

  const [showKey, setShowKey] = useState(false)
  const [test, setTest] = useState<TestState>({ kind: 'idle' })

  const isOllama = provider === 'ollama'
  const needsKey = provider === 'openai'
  const canTest = test.kind !== 'running' && Boolean(model.trim()) && (!needsKey || Boolean(apiKey.trim()))

  async function runTest() {
    setTest({ kind: 'running' })
    const config = selectLLMConfig(useLLMStore.getState())
    const started = performance.now()
    try {
      const reply = await complete(config, [
        { role: 'user', content: 'Reply with OK' },
      ])
      const latencyMs = performance.now() - started
      setTest({ kind: 'ok', latencyMs, reply: reply.trim() || '(empty reply)' })
    } catch (err) {
      setTest({ kind: 'error', message: err instanceof Error ? err.message : String(err) })
    }
  }

  return (
    <Card className="bg-[linear-gradient(180deg,var(--panel2),var(--panel))]">
      <CardHeader>
        <CardTitle>generation · client-side llm</CardTitle>
        <span className="ml-auto font-mono text-[11px] text-faint">
          stored in browser ⟶ localStorage
        </span>
      </CardHeader>

      <CardBody className="flex flex-col gap-[18px]">
        <p className="font-mono text-[11.5px] leading-[1.6] text-dim m-0">
          OpiKo retrieves on the server; <b className="text-ink">generation runs here in your
          browser</b> against your own provider. The key below is saved to
          <span className="text-signal"> localStorage</span> only — it is never sent to the OpiKo
          backend.
        </p>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-[14px]">
          <Field label="provider">
            <SelectField
              value={provider}
              onChange={(v) => {
                setProvider(v as 'openai' | 'ollama')
                setTest({ kind: 'idle' })
              }}
              options={[
                { value: 'openai', label: 'openai' },
                { value: 'ollama', label: 'ollama (local)' },
              ]}
            />
          </Field>

          <Field label="model">
            <TextField
              value={model}
              onChange={setModel}
              placeholder={isOllama ? 'llama3.1' : 'gpt-4o-mini'}
            />
          </Field>
        </div>

        <Field
          label="api key"
          hint={needsKey ? undefined : 'not required for ollama'}
        >
          <div className="flex items-stretch gap-2">
            <TextField
              value={apiKey}
              onChange={setApiKey}
              type={showKey ? 'text' : 'password'}
              placeholder={needsKey ? 'sk-…' : '— optional —'}
              disabled={!needsKey}
              autoComplete="off"
            />
            <button
              type="button"
              onClick={() => setShowKey((v) => !v)}
              className="font-mono text-[11px] text-dim bg-bg2 border border-line rounded-[10px] px-3 hover:text-ink hover:border-line2 transition-colors shrink-0"
              aria-pressed={showKey}
            >
              {showKey ? 'hide' : 'show'}
            </button>
          </div>
        </Field>

        {isOllama && (
          <Field label="base url" hint="ollama server endpoint">
            <TextField
              value={baseUrl ?? ''}
              onChange={setBaseUrl}
              placeholder="http://localhost:11434"
            />
          </Field>
        )}

        <div className="flex items-center gap-3 flex-wrap pt-1">
          <Button onClick={runTest} disabled={!canTest}>
            {test.kind === 'running' ? '◴ testing…' : '▸ test connection'}
          </Button>
          <TestResult test={test} />
        </div>
      </CardBody>
    </Card>
  )
}

function TestResult({ test }: { test: TestState }) {
  if (test.kind === 'idle') {
    return (
      <span className="font-mono text-[11px] text-faint">
        sends “Reply with OK” to verify the connection
      </span>
    )
  }
  if (test.kind === 'running') {
    return <span className="font-mono text-[11px] text-dim">probing provider…</span>
  }
  if (test.kind === 'ok') {
    return (
      <div className="flex items-center gap-2 flex-wrap">
        <Badge tone="signal">✓ ok · {test.latencyMs.toFixed(0)} ms</Badge>
        <span className="font-mono text-[11px] text-dim truncate max-w-[420px]">
          reply: {test.reply}
        </span>
      </div>
    )
  }
  return (
    <Badge tone="danger" className="max-w-full">
      <span className="truncate inline-block max-w-[520px] align-bottom">
        ✕ {test.message}
      </span>
    </Badge>
  )
}

/* -------------------------------------------------- backend (read-only) -- */

function BackendConsole() {
  const settings = useBackendSettings()
  const providers = useProviderStatus()

  return (
    <Card>
      <CardHeader>
        <CardTitle>backend · read-only</CardTitle>
        <span className="ml-auto font-mono text-[11px] text-faint">GET /settings</span>
      </CardHeader>

      <CardBody className="flex flex-col gap-6">
        {settings.isLoading && <Loading label="loading config…" />}
        {settings.error && <ErrorRow message={(settings.error as Error).message} />}
        {settings.data && <SettingsGroups data={settings.data.settings} />}

        <div className="border-t border-line -mx-[18px]" />

        <div>
          <h3 className="font-mono text-[11px] tracking-[2px] uppercase text-dim font-semibold m-0 mb-[14px]">
            providers
          </h3>
          {providers.isLoading && <Loading label="loading providers…" />}
          {providers.error && <ErrorRow message={(providers.error as Error).message} />}
          {providers.data && <ProviderGrid providers={providers.data.providers} />}
        </div>
      </CardBody>
    </Card>
  )
}

/** The useful, render-worthy backend fields (skip the noisy long tail). */
const KEY_FIELDS: Array<{ key: string; label: string }> = [
  { key: 'embedding_provider', label: 'embedding provider' },
  { key: 'embedding_model', label: 'embedding model' },
  { key: 'chunking_strategy', label: 'chunking strategy' },
  { key: 'refine_rerank_provider', label: 'rerank provider' },
  { key: 'refine_rerank_model', label: 'rerank model' },
  { key: 'evaluate_judge_model', label: 'judge model' },
  { key: 'pg_host', label: 'postgres host' },
  { key: 'mongo_host', label: 'mongo host' },
  { key: 'qdrant_host', label: 'qdrant host' },
  { key: 'default_collection', label: 'default collection' },
  { key: 'log_level', label: 'log level' },
  { key: 'otel_enabled', label: 'otel enabled' },
]

function SettingsGroups({ data }: { data: Record<string, SettingValueInfo> }) {
  // Show the curated key fields that are present, in declared order.
  const rows = KEY_FIELDS.filter(({ key }) => key in data)
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-8 gap-y-[2px]">
      {rows.map(({ key, label }) => (
        <SettingRow key={key} label={label} info={data[key]} />
      ))}
    </div>
  )
}

function SettingRow({ label, info }: { label: string; info: SettingValueInfo }) {
  return (
    <div className="flex items-center justify-between gap-3 py-[9px] border-b border-line">
      <span className="font-mono text-[11.5px] text-dim shrink-0">{label}</span>
      <span className="flex items-center gap-2 min-w-0">
        <span className="font-mono text-[12px] text-ink truncate">{renderValue(info.value)}</span>
        <SourceBadge source={info.source} />
      </span>
    </div>
  )
}

function SourceBadge({ source }: { source: string }) {
  const tone =
    source === 'database' ? 'signal' : source === 'environment' ? 'cyan' : 'default'
  const glyph = source === 'database' ? 'db' : source === 'environment' ? 'env' : 'def'
  return (
    <Badge tone={tone} className="shrink-0">
      {glyph}
    </Badge>
  )
}

function ProviderGrid({ providers }: { providers: ProviderStatus[] }) {
  if (providers.length === 0) {
    return <span className="font-mono text-[11px] text-faint">no providers reported</span>
  }
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 gap-[10px]">
      {providers.map((p) => (
        <div
          key={`${p.provider}-${p.type}`}
          className="flex items-center gap-2 bg-bg2 border border-line rounded-[10px] px-[13px] py-[10px]"
        >
          <span className="font-mono text-[12px] text-ink font-semibold">{p.provider}</span>
          <span className="font-mono text-[10.5px] text-faint">{p.type}</span>
          <span className="flex-1" />
          {p.has_env_key && <Badge tone="cyan">env key</Badge>}
          {p.has_db_credential && <Badge tone="signal">db cred</Badge>}
          {!p.has_env_key && !p.has_db_credential && <Badge tone="default">no key</Badge>}
        </div>
      ))}
    </div>
  )
}

/* ------------------------------------------------------------- primitives -- */

function Field({
  label,
  hint,
  children,
}: {
  label: string
  hint?: string
  children: React.ReactNode
}) {
  return (
    <label className="flex flex-col gap-[7px]">
      <span className="font-mono text-[10.5px] tracking-[1.5px] uppercase text-dim font-semibold flex items-center gap-2">
        {label}
        {hint && <span className="text-faint normal-case tracking-normal font-normal">· {hint}</span>}
      </span>
      {children}
    </label>
  )
}

/** A mono text input matching the prototype's sunken `.qfield` well. */
function TextField({
  value,
  onChange,
  type = 'text',
  placeholder,
  disabled,
  autoComplete,
}: {
  value: string
  onChange: (v: string) => void
  type?: 'text' | 'password'
  placeholder?: string
  disabled?: boolean
  autoComplete?: string
}) {
  return (
    <input
      type={type}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      placeholder={placeholder}
      disabled={disabled}
      autoComplete={autoComplete}
      spellCheck={false}
      className={cn(
        'w-full bg-bg2 border border-line rounded-[10px] px-[14px] py-[11px]',
        'font-mono text-[13.5px] text-ink tracking-[0.2px] outline-none',
        'placeholder:text-faint',
        'focus:border-signal-dim focus:shadow-[0_0_0_3px_rgba(198,242,78,0.08)]',
        'transition-[border-color,box-shadow] duration-150',
        'disabled:opacity-50 disabled:cursor-not-allowed',
      )}
    />
  )
}

/** A mono select styled to match the input wells (native control, themed). */
function SelectField({
  value,
  onChange,
  options,
}: {
  value: string
  onChange: (v: string) => void
  options: Array<{ value: string; label: string }>
}) {
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className={cn(
        'w-full bg-bg2 border border-line rounded-[10px] px-[14px] py-[11px]',
        'font-mono text-[13.5px] text-ink tracking-[0.2px] outline-none cursor-pointer',
        'focus:border-signal-dim focus:shadow-[0_0_0_3px_rgba(198,242,78,0.08)]',
        'transition-[border-color,box-shadow] duration-150',
        // native dropdown arrow inherits color in most browsers; keep it simple.
        'appearance-none',
        "bg-[image:url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='10' height='6'><path d='M1 1l4 4 4-4' fill='none' stroke='%238b8b81' stroke-width='1.5'/></svg>\")]",
        'bg-no-repeat bg-[right_14px_center]',
      )}
    >
      {options.map((o) => (
        <option key={o.value} value={o.value} className="bg-panel text-ink">
          {o.label}
        </option>
      ))}
    </select>
  )
}

function Loading({ label }: { label: string }) {
  return <span className="font-mono text-[11px] text-faint">◴ {label}</span>
}

function ErrorRow({ message }: { message: string }) {
  return (
    <div className="font-mono text-[11.5px] text-danger border border-dashed border-danger/40 rounded-[10px] bg-danger/[0.04] px-[14px] py-3">
      ✕ {message}
    </div>
  )
}

/** Render a masked/scalar setting value as a compact string. */
function renderValue(value: unknown): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'boolean') return value ? 'true' : 'false'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}
