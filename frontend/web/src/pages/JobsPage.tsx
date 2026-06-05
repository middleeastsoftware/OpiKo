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
  fmtDuration,
} from '../components/admin'
import { KV, Row, MonoValue, SubHead } from '../components/run/detailPrimitives'
import { shortId } from '../components/run/shortId'
import {
  useJobs,
  useJob,
  useRetryJob,
  type JobSummary,
  type IngestErrorSchema,
} from '../api/ingest'

const PAGE_SIZE = 25

/**
 * Jobs — the ingest run ledger. Lists ingest jobs (most recent first) with
 * their per-status document tallies; a row opens a drawer with the full job
 * stats and any recorded errors. A "retry failed" action re-ingests the
 * documents that failed, shown only when the job actually has failures.
 */
export function JobsPage() {
  const [offset, setOffset] = useState(0)
  const [selectedId, setSelectedId] = useState<string | null>(null)

  const jobs = useJobs({ limit: PAGE_SIZE, offset })

  return (
    <div className="flex flex-col gap-[14px]">
      <Card>
        <CardHeader>
          <CardTitle>jobs · ingest ledger</CardTitle>
          <span className="ml-auto font-mono text-[11px] text-faint">GET /ingest/jobs</span>
        </CardHeader>

        <CardBody className="flex flex-col gap-[14px]">
          <JobsTable
            data={jobs.data}
            isLoading={jobs.isLoading}
            isFetching={jobs.isFetching}
            error={jobs.error as Error | null}
            selectedId={selectedId}
            onSelect={setSelectedId}
          />

          {jobs.data && jobs.data.length > 0 && (
            <Pager
              offset={offset}
              limit={PAGE_SIZE}
              count={jobs.data.length}
              onPrev={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}
              onNext={() => setOffset((o) => o + PAGE_SIZE)}
            />
          )}
        </CardBody>
      </Card>

      {selectedId && <JobDrawer jobId={selectedId} onClose={() => setSelectedId(null)} />}
    </div>
  )
}

/* ----------------------------------------------------------------- table -- */

interface JobsTableProps {
  data: JobSummary[] | undefined
  isLoading: boolean
  isFetching: boolean
  error: Error | null
  selectedId: string | null
  onSelect: (id: string) => void
}

function JobsTable({ data, isLoading, isFetching, error, selectedId, onSelect }: JobsTableProps) {
  if (isLoading) return <TableState>◴ loading jobs…</TableState>
  if (error) {
    return (
      <div className="font-mono text-[13px] text-danger text-center py-[40px] border border-dashed border-danger/40 rounded-[var(--radius)] bg-danger/[0.04]">
        ✕ {error.message}
      </div>
    )
  }
  if (!data || data.length === 0) {
    return <TableState>▢ no ingest jobs yet</TableState>
  }

  return (
    <div className={cn('transition-opacity', isFetching && 'opacity-60')}>
      <Table>
        <thead>
          <tr>
            <Th>id</Th>
            <Th>status</Th>
            <Th>collection</Th>
            <Th className="text-right">total</Th>
            <Th className="text-right">ok</Th>
            <Th className="text-right">fail</Th>
            <Th className="text-right">skip</Th>
            <Th>started</Th>
            <Th className="text-right">duration</Th>
          </tr>
        </thead>
        <tbody>
          {data.map((job) => (
            <TableRow key={job.id} active={job.id === selectedId} onClick={() => onSelect(job.id)}>
              <Td className="font-mono text-[12px] text-signal">{shortId(job.id)}</Td>
              <Td>
                <StatusBadge status={job.status} />
              </Td>
              <Td className="font-mono text-[12px] text-dim">{job.collection ?? '—'}</Td>
              <Td className="font-mono text-[12px] text-ink text-right tabular-nums">{job.total_docs}</Td>
              <Td className="font-mono text-[12px] text-signal text-right tabular-nums">{job.succeeded}</Td>
              <Td
                className={cn(
                  'font-mono text-[12px] text-right tabular-nums',
                  job.failed > 0 ? 'text-danger' : 'text-faint',
                )}
              >
                {job.failed}
              </Td>
              <Td className="font-mono text-[12px] text-dim text-right tabular-nums">{job.skipped}</Td>
              <Td className="font-mono text-[11.5px] text-faint whitespace-nowrap">
                {fmtTimestamp(job.started_at)}
              </Td>
              <Td className="font-mono text-[12px] text-dim text-right tabular-nums whitespace-nowrap">
                {fmtDuration(job.duration_seconds)}
              </Td>
            </TableRow>
          ))}
        </tbody>
      </Table>
    </div>
  )
}

/* ---------------------------------------------------------------- drawer -- */

function JobDrawer({ jobId, onClose }: { jobId: string; onClose: () => void }) {
  const detail = useJob(jobId)
  const retry = useRetryJob()
  const job = detail.data?.job
  const errors = detail.data?.errors ?? []
  const hasFailures = Boolean(job && job.failed > 0)

  return (
    <DetailDrawer
      title={`job · ${shortId(jobId)}`}
      headerExtra={
        hasFailures ? (
          <Button
            className="!px-[14px] !py-[7px] !text-[11px]"
            onClick={() => retry.mutate(jobId)}
            disabled={retry.isPending}
          >
            {retry.isPending ? '◴ retrying…' : '↻ retry failed'}
          </Button>
        ) : undefined
      }
      onClose={onClose}
    >
      {detail.isLoading && <span className="font-mono text-[11px] text-faint">◴ loading job…</span>}
      {detail.error && (
        <div className="font-mono text-[11.5px] text-danger border border-dashed border-danger/40 rounded-[10px] bg-danger/[0.04] px-[14px] py-3">
          ✕ {(detail.error as Error).message}
        </div>
      )}

      {retry.isError && (
        <div className="font-mono text-[11.5px] text-danger border border-dashed border-danger/40 rounded-[10px] bg-danger/[0.04] px-[14px] py-3">
          ✕ retry failed — {retry.error.message}
        </div>
      )}
      {retry.isSuccess && (
        <Badge tone="signal">✓ {retry.data.message}</Badge>
      )}

      {job && (
        <>
          <div>
            <div className="mb-2">
              <StatusBadge status={job.status} />
            </div>
            <KV>
              <Row label="id">
                <MonoValue className="break-all">{job.id}</MonoValue>
              </Row>
              <Row label="collection">
                <MonoValue>{job.collection ?? '—'}</MonoValue>
              </Row>
              <Row label="profile">
                <MonoValue>{job.profile ?? '—'}</MonoValue>
              </Row>
              <Row label="started">
                <MonoValue>{fmtTimestamp(job.started_at)}</MonoValue>
              </Row>
              <Row label="completed">
                <MonoValue>{fmtTimestamp(job.completed_at)}</MonoValue>
              </Row>
              <Row label="duration">
                <MonoValue>{fmtDuration(job.duration_seconds)}</MonoValue>
              </Row>
            </KV>
          </div>

          <div>
            <SubHead>document tally</SubHead>
            <div className="grid grid-cols-4 gap-2">
              <Stat label="total" value={job.total_docs} tone="ink" />
              <Stat label="ok" value={job.succeeded} tone="signal" />
              <Stat label="failed" value={job.failed} tone={job.failed > 0 ? 'danger' : 'faint'} />
              <Stat label="skipped" value={job.skipped} tone="dim" />
            </div>
          </div>

          <div>
            <SubHead>errors · {errors.length}</SubHead>
            {errors.length === 0 ? (
              <div className="font-mono text-faint text-[12px] py-3 text-center border border-dashed border-line rounded-[9px]">
                ▢ no errors recorded
              </div>
            ) : (
              <div className="flex flex-col gap-2">
                {errors.map((err) => (
                  <ErrorRow key={err.id} error={err} />
                ))}
              </div>
            )}
          </div>
        </>
      )}
    </DetailDrawer>
  )
}

function Stat({
  label,
  value,
  tone,
}: {
  label: string
  value: number
  tone: 'ink' | 'signal' | 'danger' | 'dim' | 'faint'
}) {
  const color = {
    ink: 'text-ink',
    signal: 'text-signal',
    danger: 'text-danger',
    dim: 'text-dim',
    faint: 'text-faint',
  }[tone]
  return (
    <div className="bg-bg2 border border-line rounded-[10px] px-3 py-[10px] text-center">
      <div className={cn('font-mono text-[20px] font-semibold tabular-nums leading-none', color)}>
        {value}
      </div>
      <div className="font-mono text-[10px] tracking-[1px] uppercase text-faint mt-[6px]">{label}</div>
    </div>
  )
}

function ErrorRow({ error }: { error: IngestErrorSchema }) {
  return (
    <div className="border border-danger/30 rounded-[10px] bg-danger/[0.04] p-3">
      <div className="flex items-center gap-2 mb-[6px] flex-wrap">
        <Badge tone="danger">{error.error_type}</Badge>
        <Badge tone="default">{error.step}</Badge>
        <span className="flex-1" />
        {error.document_id && (
          <span className="font-mono text-[11px] text-faint" title={error.document_id}>
            doc {shortId(error.document_id)}
          </span>
        )}
      </div>
      <p className="font-mono text-[12px] leading-[1.6] text-ink/90 m-0 whitespace-pre-wrap break-words">
        {error.message}
      </p>
    </div>
  )
}
