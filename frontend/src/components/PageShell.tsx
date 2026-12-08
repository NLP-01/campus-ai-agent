import type { ReactNode } from 'react'

// 메뉴 화면 공통 틀: 파란 배너(제목, 학기 선택 같은 조회 조건) + 본문.
export default function PageShell({ title, controls, children }: { title: string; controls?: ReactNode; children: ReactNode }) {
  return (
    <>
      <section className="page-banner">
        <h1>{title} <span>{title} 화면입니다</span></h1>
        {controls && <div className="page-controls">{controls}</div>}
      </section>
      <div className="page-body">{children}</div>
    </>
  )
}

export function TermSelect({ terms, value, onChange, allLabel }: {
  terms: { term_id: string; label: string }[]
  value: string
  onChange: (termId: string) => void
  allLabel?: string
}) {
  return (
    <label className="page-select">
      <span>학기</span>
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        {allLabel && <option value="">{allLabel}</option>}
        {terms.map((term) => <option key={term.term_id} value={term.term_id}>{term.label}</option>)}
      </select>
    </label>
  )
}

export function Loading({ error }: { error?: unknown }) {
  return <p className="page-message">{error ? '정보를 불러오지 못했습니다.' : '불러오는 중…'}</p>
}
