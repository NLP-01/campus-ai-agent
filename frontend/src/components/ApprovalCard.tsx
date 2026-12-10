import { useEffect, useState } from 'react'
import type { ApprovalCard as Card, DraftStatus } from '../api/types'

// 승인 카드(API_SPEC 5.2). 대상·항목은 서버 템플릿 값을 그대로 보여주고, [네]/[아니요]만 실행 수단이다.
const STATUS_TEXT: Record<Exclude<DraftStatus, 'PREPARED'>, string> = {
  CONFIRMED: '처리 완료',
  CANCELLED: '진행하지 않음',
  EXPIRED: '승인 시간 만료',
  FAILED: '처리 실패',
  SUPERSEDED: '새 요청으로 취소됨',
}

function useExpired(expiresAt: string, active: boolean): boolean {
  const [now, setNow] = useState(() => Date.now())
  const deadline = Date.parse(expiresAt)
  useEffect(() => {
    if (!active || Number.isNaN(deadline)) return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [active, deadline])
  return active && !Number.isNaN(deadline) && now >= deadline
}

function remaining(expiresAt: string): string {
  const seconds = Math.max(0, Math.floor((Date.parse(expiresAt) - Date.now()) / 1000))
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
}

interface Props {
  card: Card
  disabled: boolean
  onDecide: (actionId: string, confirm: boolean) => void
}

export default function ApprovalCard({ card, disabled, onDecide }: Props) {
  const pending = card.status === 'PREPARED'
  const expired = useExpired(card.expires_at, pending)
  const status: DraftStatus = expired ? 'EXPIRED' : card.status

  return (
    <div className={`approval-card is-${status.toLowerCase()}`}>
      <div className="approval-head">
        <span className="approval-title">{card.title}</span>
        {status === 'PREPARED'
          ? <span className="approval-timer" title="승인 가능 시간">{remaining(card.expires_at)}</span>
          : <span className={`approval-status is-${status.toLowerCase()}`}>{STATUS_TEXT[status]}</span>}
      </div>
      <p className="approval-question">{card.question}</p>
      {card.fields.length > 0 && (
        <dl className="approval-fields">
          {card.fields.map((field) => (
            <div key={field.label}><dt>{field.label}</dt><dd>{field.value}</dd></div>
          ))}
        </dl>
      )}
      {card.warning && <p className="approval-warning">{card.warning}</p>}
      {status === 'PREPARED' && (
        <div className="approval-buttons">
          <button type="button" className="approval-yes" disabled={disabled}
            onClick={() => onDecide(card.action_id, true)}>네</button>
          <button type="button" className="approval-no" disabled={disabled}
            onClick={() => onDecide(card.action_id, false)}>아니요</button>
        </div>
      )}
    </div>
  )
}
