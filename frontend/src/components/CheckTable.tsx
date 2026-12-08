import type { Check } from '../api/types'
import { formatValue } from './labels'

// 장학·휴복학 판정의 검사 항목 표(API_SPEC 4.5 checks[]). 통과 여부와 근거 조항을 함께 보여 준다.
export default function CheckTable({ checks }: { checks: Check[] }) {
  return (
    <table className="data-table check-table">
      <thead><tr><th>검사 항목</th><th>기준</th><th>현재</th><th>결과</th><th>근거</th></tr></thead>
      <tbody>
        {checks.map((check) => (
          <tr key={check.rule} className={check.passed === false ? 'is-failed' : ''}>
            <td><code>{check.rule}</code></td>
            <td>{formatValue(check.required)}</td>
            <td>{formatValue(check.actual)}</td>
            <td>{check.passed === null ? '판정 보류' : check.passed ? '충족' : '미충족'}</td>
            <td className="source">{check.source.join(', ')}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
