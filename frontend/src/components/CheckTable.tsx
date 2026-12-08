import type { Check } from '../api/types'
import { describeCheck } from './checkLabels'

// 장학·휴복학 판정의 검사 항목 표(API_SPEC 4.5 checks[]). 규칙 ID·코드값은 checkLabels에서 화면 문구로 바꾼다.
export default function CheckTable({ checks }: { checks: Check[] }) {
  return (
    <table className="data-table check-table">
      <thead><tr><th>검사 항목</th><th>기준</th><th>현재</th><th>결과</th><th>근거 규정</th></tr></thead>
      <tbody>
        {checks.map((check) => {
          const row = describeCheck(check)
          return (
            <tr key={check.rule} className={check.passed === false ? 'is-failed' : ''}>
              <td>{row.label}</td>
              <td>{row.required}</td>
              <td>{row.actual}</td>
              <td className="result">{row.result}</td>
              <td className="source">{row.sources}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}
