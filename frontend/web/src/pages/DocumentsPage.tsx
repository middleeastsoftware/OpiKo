import { useState } from 'react'
import { Badge, Button, Card, CardBody, CardHeader, CardTitle } from '../components/ui'
import { cn } from '../components/ui/cn'
import {
  StatusBadge,
  DetailDrawer,
  Table,
  Th,
  Td,
  TableRow,
  TableState,
  Pager,
  fmtTimestamp,
  fmtBytes,
  basename,
} from '../components/admin'
import { KV, Row, MonoValue, SubHead } from '../components/run/detailPrimitives'
import { shortId } from '../components/run/shortId'
import {
  useDocuments,
  useDocument,
  useRunEmbed,
  useRunEnrich,
  DOCUMENT_STATUSES,
  type DocumentSummary,
  type ChunkSummary,
  type CountResponse,
} from '../api/ingest'

const PAGE_SIZE = 25

/**
 * Documents — the ingest registry inspector. Lists documents from PostgreSQL
 * (the source of truth) with collection/status filters and pagination; a row
 * opens a right-docked drawer with the document's fields and every chunk it
 * produced (embedding/enrichment status + content preview). A toolbar drains
 * pending embeddings and enrichments globally.
 */
export function DocumentsPage() {
  const [collection, setCollection] = useState('verify')
  const [status, setStatus] = useState('')
  const [offset, setOffset] = useState(0)
  const [selectedId, setSelectedId] = useState<string | null>(null)

  const docs = useDocuments({ collection, status, limit: PAGE_SIZE, offset })

  // Reset to the first page whenever a filter changes — paging into a narrower
  // result set from a deep offset would otherwise show an empty page.
  function setFilter(next: () => void) {
    next()
    setOffset(0)
  }

  return (
    <div className="flex flex-col gap-[14px]">
      <Toolbar />

      <Card>
        <CardHeader>
          <CardTitle>documents · registry</CardTitle>
          <span className="ml-auto font-mono text-[11px] text-faint">GET /ingest/documents</span>
        </CardHeader>

        <CardBody className="flex flex-col gap-[14px]">
          <Filters
            collection={collection}
            status={status}
            onCollection={(v) => setFilter(() => setCollection(v))}
            onStatus={(v) => setFilter(() => setStatus(v))}
          />

          <DocumentsTable
            data={docs.data}
            isLoading={docs.isLoading}
            isFetching={docs.isFetching}
            error={docs.error as Error | null}
            selectedId={selectedId}
            onSelect={setSelectedId}
          />

          {docs.data && docs.data.length > 0 && (
            <Pager
              offset={offset}
              limit={PAGE_SIZE}
              count={docs.data.length}
              onPrev={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}
              onNext={() => setOffset((o) => o + PAGE_SIZE)}
            />
          )}
        </CardBody>
      </Card>

      {selectedId && (
        <DocumentDrawer docId={selectedId} onClose={() => setSelectedId(null)} />
      )}
    </div>
  )
}

/* --------------------------------------------------------------- toolbar -- */

type RunState =
  | { kind: 'idle' }
  | { kind: 'running' }
  | { kind: 'ok'; count: number }
  | { kind: 'error'; message: string }

function Toolbar() {
  const embed = useRunEmbed()
  const enrich = useRunEnrich()
  const [embedState, setEmbedState] = useState<RunState>({ kind: 'idle' })
  const [enrichState, setEnrichState] = useState<RunState>({ kind: 'idle' })

  function run(
    mutate: (vars: void, opts: { onSuccess: (d: CountResponse) => void; onError: (e: Error) => void }) => void,
    setState: (s: RunState) => void,
  ) {
    setState({ kind: 'running' })
    mutate(undefined, {
      onSuccess: (d) => setState({ kind: 'ok', count: d.count }),
      onError: (e) => setState({ kind: 'error', message: e.message }),
    })
  }

  return (
    <Card className="bg-[linear-gradient(180deg,var(--panel2),var(--panel))]">
      <CardHeader>
        <CardTitle>pipeline · background jobs</CardTitle>
        <span className="ml-auto font-mono text-[11px] text-faint">operates on all pending items</span>
      </CardHeader>
      <CardBody className="flex flex-col gap-3">
        <p className="font-mono text-[11.5px] leading-[1.6] text-dim m-0">
          Embedding and enrichment run lazily after ingest. These drain the{' '}
          <b className="text-ink">global</b> backlog of pending chunks across every collection.
        </p>
        <div className="flex items-center gap-3 flex-wrap">
          <Button onClick={() => run(embed.mutate, setEmbedState)} disabled={embedState.kind === 'running'}>
            {embedState.kind === 'running' ? '◴ embedding…' : '▸ run embed'}
          </Button>
          <RunResult state={embedState} verb="embedded" />
          <span className="w-px h-5 bg-line mx-1" />
          <Button onClick={() => run(enrich.mutate, setEnrichState)} disabled={enrichState.kind === 'running'}>
            {enrichState.kind === 'running' ? '◴ enriching…' : '▸ run enrich'}
          </Button>
          <RunResult state={enrichState} verb="enriched" />
        </div>
      </CardBody>
    </Card>
  )
}

function RunResult({ state, verb }: { state: RunState; verb: string }) {
  if (state.kind === 'idle') return null
  if (state.kind === 'running') {
    return <span className="font-mono text-[11px] text-dim">working…</span>
  }
  if (state.kind === 'ok') {
    return (
      <Badge tone="signal">
        ✓ {state.count} chunk{state.count === 1 ? '' : 's'} {verb}
      </Badge>
    )
  }
  return (
    <Badge tone="danger" className="max-w-full">
      <span className="truncate inline-block max-w-[360px] align-bottom">✕ {state.message}</span>
    </Badge>
  )
}

/* --------------------------------------------------------------- filters -- */

interface FiltersProps {
  collection: string
  status: string
  onCollection: (v: string) => void
  onStatus: (v: string) => void
}

function Filters({ collection, status, onCollection, onStatus }: FiltersProps) {
  return (
    <div className="flex gap-2 items-center flex-wrap">
      <FieldChip label="collection">
        <input
          value={collection}
          onChange={(e) => onCollection(e.target.value)}
          spellCheck={false}
          placeholder="all"
          className="bg-transparent border-0 outline-none text-ink font-semibold font-mono w-[88px] placeholder:text-faint placeholder:font-normal"
        />
      </FieldChip>

      <span className="font-mono text-[11px] text-dim bg-bg2 border border-line rounded-[8px] pl-[11px] pr-[6px] py-[7px] flex gap-2 items-center focus-within:border-signal-dim">
        status
        <select
          value={status}
          onChange={(e) => onStatus(e.target.value)}
          className="bg-transparent border-0 outline-none text-ink font-semibold font-mono cursor-pointer pr-1"
        >
          <option value="" className="bg-panel">all</option>
          {DOCUMENT_STATUSES.map((s) => (
            <option key={s} value={s} className="bg-panel">
              {s}
            </option>
          ))}
        </select>
      </span>

      {(collection || status) && (
        <button
          type="button"
          onClick={() => {
            onCollection('')
            onStatus('')
          }}
          className="font-mono text-[11px] text-faint hover:text-ink cursor-pointer px-2"
        >
          ✕ clear
        </button>
      )}
    </div>
  )
}

function FieldChip({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <span className="font-mono text-[11px] text-dim bg-bg2 border border-line rounded-[8px] px-[11px] py-[7px] flex gap-2 items-center focus-within:border-signal-dim">
      {label}
      {children}
    </span>
  )
}

/* ----------------------------------------------------------------- table -- */

interface DocumentsTableProps {
  data: DocumentSummary[] | undefined
  isLoading: boolean
  isFetching: boolean
  error: Error | null
  selectedId: string | null
  onSelect: (id: string) => void
}

function DocumentsTable({ data, isLoading, isFetching, error, selectedId, onSelect }: DocumentsTableProps) {
  if (isLoading) return <TableState>◴ loading documents…</TableState>
  if (error) {
    return (
      <div className="font-mono text-[13px] text-danger text-center py-[40px] border border-dashed border-danger/40 rounded-[var(--radius)] bg-danger/[0.04]">
        ✕ {error.message}
      </div>
    )
  }
  if (!data || data.length === 0) {
    return <TableState>▢ no documents match these filters</TableState>
  }

  return (
    <div className={cn('transition-opacity', isFetching && 'opacity-60')}>
      <Table>
        <thead>
          <tr>
            <Th>id</Th>
            <Th>source</Th>
            <Th>type</Th>
            <Th>status</Th>
            <Th>collection</Th>
            <Th className="text-right">chunks</Th>
            <Th>created</Th>
          </tr>
        </thead>
        <tbody>
          {data.map((doc) => (
            <TableRow key={doc.id} active={doc.id === selectedId} onClick={() => onSelect(doc.id)}>
              <Td className="font-mono text-[12px] text-signal">{shortId(doc.id)}</Td>
              <Td className="font-mono text-[12px] text-ink max-w-[280px]">
                <span className="truncate block" title={doc.source}>
                  {basename(doc.source)}
                </span>
              </Td>
              <Td className="font-mono text-[11.5px] text-dim">{doc.file_type}</Td>
              <Td>
                <StatusBadge status={doc.status} />
              </Td>
              <Td className="font-mono text-[12px] text-dim">{doc.collection}</Td>
              <Td className="font-mono text-[12px] text-ink text-right tabular-nums">
                {doc.total_chunks ?? '—'}
              </Td>
              <Td className="font-mono text-[11.5px] text-faint whitespace-nowrap">
                {fmtTimestamp(doc.created_at)}
              </Td>
            </TableRow>
          ))}
        </tbody>
      </Table>
    </div>
  )
}

/* ---------------------------------------------------------------- drawer -- */

function DocumentDrawer({ docId, onClose }: { docId: string; onClose: () => void }) {
  const detail = useDocument(docId)
  const doc = detail.data?.document
  const chunks = detail.data?.chunks ?? []

  return (
    <DetailDrawer title={`document · ${shortId(docId)}`} onClose={onClose}>
      {detail.isLoading && <span className="font-mono text-[11px] text-faint">◴ loading document…</span>}
      {detail.error && (
        <div className="font-mono text-[11.5px] text-danger border border-dashed border-danger/40 rounded-[10px] bg-danger/[0.04] px-[14px] py-3">
          ✕ {(detail.error as Error).message}
        </div>
      )}

      {doc && (
        <>
          <div>
            <div className="flex items-center gap-2 mb-2">
              <StatusBadge status={doc.status} />
              <Badge tone="default">{doc.file_type}</Badge>
              {doc.has_archived_file && <Badge tone="cyan">archived</Badge>}
            </div>
            <KV>
              <Row label="id">
                <MonoValue className="break-all">{doc.id}</MonoValue>
              </Row>
              <Row label="source">
                <MonoValue className="break-all">{doc.source}</MonoValue>
              </Row>
              <Row label="collection">
                <MonoValue>{doc.collection}</MonoValue>
              </Row>
              <Row label="profile">
                <MonoValue>{doc.profile ?? '—'}</MonoValue>
              </Row>
              <Row label="source type">
                <MonoValue>{doc.source_type ?? '—'}</MonoValue>
              </Row>
              <Row label="total chunks">
                <MonoValue>{doc.total_chunks ?? '—'}</MonoValue>
              </Row>
              <Row label="file size">
                <MonoValue>{fmtBytes(doc.file_size_bytes)}</MonoValue>
              </Row>
              <Row label="content hash">
                <MonoValue className="break-all text-[11px] text-dim">{doc.content_hash}</MonoValue>
              </Row>
              <Row label="created">
                <MonoValue>{fmtTimestamp(doc.created_at)}</MonoValue>
              </Row>
              <Row label="updated">
                <MonoValue>{fmtTimestamp(doc.updated_at)}</MonoValue>
              </Row>
            </KV>
          </div>

          <div>
            <SubHead>chunks · {chunks.length}</SubHead>
            {chunks.length === 0 ? (
              <div className="font-mono text-faint text-[12px] py-3 text-center border border-dashed border-line rounded-[9px]">
                ▢ no chunks
              </div>
            ) : (
              <div className="flex flex-col gap-2">
                {chunks.map((chunk) => (
                  <ChunkRow key={chunk.id} chunk={chunk} />
                ))}
              </div>
            )}
          </div>
        </>
      )}
    </DetailDrawer>
  )
}

function ChunkRow({ chunk }: { chunk: ChunkSummary }) {
  return (
    <div className="border border-line rounded-[10px] bg-bg2 p-3">
      <div className="flex items-center gap-2 mb-2 flex-wrap">
        <span className="font-mono text-[11px] font-semibold rounded-[6px] px-[7px] py-[2px] border text-dim border-line2">
          #{chunk.chunk_index}
        </span>
        {chunk.section_title && (
          <span className="font-mono text-[11px] text-dim truncate max-w-[200px]" title={chunk.section_title}>
            {chunk.section_title}
          </span>
        )}
        <span className="flex-1" />
        <span className="flex items-center gap-1">
          <span className="font-mono text-[10px] text-faint">embed</span>
          <StatusBadge status={chunk.embedding_status} />
        </span>
        <span className="flex items-center gap-1">
          <span className="font-mono text-[10px] text-faint">enrich</span>
          <StatusBadge status={chunk.enrichment_status} />
        </span>
      </div>
      <p className="font-sans text-[12.5px] leading-[1.6] text-ink/90 m-0 whitespace-pre-wrap line-clamp-4">
        {chunk.content.trim() || '(empty)'}
      </p>
    </div>
  )
}
