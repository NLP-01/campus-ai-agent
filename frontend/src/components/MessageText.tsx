import type { ReactNode } from 'react'

// GPT 답변에 자주 나오는 마크다운 일부만 표시한다: **굵게**, `- `/`* ` 목록, `1. ` 번호 목록, ### 소제목, | 표 |.
// 문자열을 React 노드로만 만들고 HTML로 해석하지 않는다(서버·모델 출력이 그대로 DOM에 들어가지 않게).

function inline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, index) =>
    part.startsWith('**') && part.endsWith('**') && part.length > 4
      ? <strong key={index}>{part.slice(2, -2)}</strong>
      : part,
  )
}

type Block =
  | { kind: 'p'; lines: string[] }
  | { kind: 'ul' | 'ol'; items: string[] }
  | { kind: 'h'; text: string }
  | { kind: 'table'; rows: string[] }

const TABLE_RULE = /^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?$/

function cells(row: string): string[] {
  return row.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((cell) => cell.trim())
}

// `|`로 시작하는 줄 묶음이 둘째 줄에 `|---|` 구분선을 가질 때만 표로 본다. 아니면 문단으로 되돌린다.
function settle(block: Block): Block {
  if (block.kind !== 'table') return block
  return block.rows.length >= 2 && TABLE_RULE.test(block.rows[1].trim()) ? block : { kind: 'p', lines: block.rows }
}

function blocks(text: string): Block[] {
  const result: Block[] = []
  for (const raw of text.split('\n')) {
    const line = raw.trimEnd()
    const bullet = line.match(/^\s*[-*•]\s+(.*)$/)
    const numbered = line.match(/^\s*\d+[.)]\s+(.*)$/)
    const heading = line.match(/^#{1,6}\s+(.*)$/)
    const row = line.trim().startsWith('|')
    const last = result[result.length - 1]
    if (!line.trim()) {
      result.push({ kind: 'p', lines: [] })
    } else if (row) {
      if (last && last.kind === 'table') last.rows.push(line)
      else result.push({ kind: 'table', rows: [line] })
    } else if (heading) {
      result.push({ kind: 'h', text: heading[1] })
    } else if (bullet || numbered) {
      const kind = bullet ? 'ul' : 'ol'
      const item = (bullet ?? numbered)![1]
      if (last && last.kind === kind) last.items.push(item)
      else result.push({ kind, items: [item] })
    } else if (last && last.kind === 'p' && last.lines.length > 0) {
      last.lines.push(line)
    } else {
      result.push({ kind: 'p', lines: [line] })
    }
  }
  return result.map(settle).filter((block) => block.kind !== 'p' || block.lines.length > 0)
}

export default function MessageText({ text }: { text: string }) {
  return (
    <>
      {blocks(text).map((block, index) => {
        if (block.kind === 'table') {
          const [head, , ...body] = block.rows.map(cells)
          return (
            <div key={index} className="chat-md-table">
              <table>
                <thead><tr>{head.map((cell, i) => <th key={i}>{inline(cell)}</th>)}</tr></thead>
                <tbody>
                  {body.map((cols, r) => <tr key={r}>{cols.map((cell, i) => <td key={i}>{inline(cell)}</td>)}</tr>)}
                </tbody>
              </table>
            </div>
          )
        }
        if (block.kind === 'h') return <p key={index} className="chat-md-heading">{inline(block.text)}</p>
        if (block.kind === 'p') {
          return (
            <p key={index}>
              {block.lines.map((line, i) => <span key={i}>{i > 0 && <br />}{inline(line)}</span>)}
            </p>
          )
        }
        const List = block.kind
        return <List key={index}>{block.items.map((item, i) => <li key={i}>{inline(item)}</li>)}</List>
      })}
    </>
  )
}
