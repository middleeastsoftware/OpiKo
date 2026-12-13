import type { EvalResult } from '../../api/evaluate'
import { Badge } from '../ui/Badge'
import { ScoreMeter } from '../run/ScoreMeter'
import { cn } from '../ui/cn'

interface EvalScoresProps {
  result: EvalResult
}

/** The metrics rendered as compact meter cells, in display order. */
const METRICS: Array<{ key: keyof EvalResult; label: string; inverted?: boolean }> = [
  { key: 'faithfulness', label: 'faith' },
  { key: 'answer_relevancy', label: 'relevancy' },
  { key: 'context_precision', label: 'precision' },
  { key: 'context_recall', label: 'recall' },
  { key: 'hallucination', label: 'halluc', inverted: true },
  { key: 'citation_accuracy', label: 'citation' },
]

/**
 * Compact RAGAS + citation score row for an evaluated answer.
 *
 * The overall score leads as a toned badge; each metric follows as a labelled
 * meter cell. `hallucination` is inverted (lower is better), so its meter fills
 * from the complement and the danger tone kicks in when it climbs. Mirrors the
 * Run page's meter aesthetic.
 */
export function EvalScores({ result }: EvalScoresProps) {
  return (
    <div className="mt-3 border border-line rounded-[10px] bg-bg2 px-[13px] py-[11px]">
      <div className="flex items-center gap-2 mb-[10px]">
        <span className="font-mono text-[10px] tracking-[1.5px] uppercase text-faint">
          evaluation
        </span>
        <Badge tone={overallTone(result.overall_score)}>
          overall {result.overall_score.toFixed(2)}
        </Badge>
        {result.feedback_target && (
          <Badge tone="amber" title={result.feedback_reason ?? undefined}>
            ⤳ {result.feedback_target}
          </Badge>
        )}
        <span className="ml-auto font-mono text-[10px] text-faint">
          judge · {result.judge_model}
        </span>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 gap-x-5 gap-y-[7px]">
        {METRICS.map((m) => {
          const value = Number(result[m.key])
          // Hallucination is inverted: a high raw value is bad, so the meter
          // shows its complement and turns red as the raw value rises.
          const meterValue = m.inverted ? 1 - value : value
          return (
            <div key={String(m.key)} className="flex items-center gap-2">
              <span className="font-mono text-[10.5px] text-faint w-[58px] shrink-0">
                {m.label}
              </span>
              <ScoreMeter
                value={meterValue}
                max={1}
                className={cn(m.inverted && value > 0.3 && 'bg-danger/20')}
              />
              <span className="font-mono text-[11px] text-dim tabular-nums w-[34px] text-right">
                {value.toFixed(2)}
              </span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

/** Tone the overall badge by score band — signal (good) → amber → danger. */
function overallTone(score: number): 'signal' | 'amber' | 'danger' {
  if (score >= 0.7) return 'signal'
  if (score >= 0.4) return 'amber'
  return 'danger'
}
