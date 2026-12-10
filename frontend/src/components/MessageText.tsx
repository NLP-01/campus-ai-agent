import type { ReactNode } from 'react'

// GPT 답변에 자주 나오는 마크다운 일부만 표시한다: **굵게**, `- `/`* ` 목록, `1. ` 번호 목록, ### 소제목.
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

function blocks(text: string): Block[] {
  const result: Block[] = []
  for (const raw of text.split('\n')) {
    const line = raw.trimEnd()
    const bullet = line.match(/^\s*[-*•]\s+(.*)$/)
    const numbered = line.match(/^\s*\d+[.)]\s+(.*)$/)
    const heading = line.match(/^#{1,6}\s+(.*)$/)
    const last = result[result.length - 1]
    if (!line.trim()) {
      result.push({ kind: 'p', lines: [] })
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
  return result.filter((block) => block.kind !== 'p' || block.lines.length > 0)
}

export default function MessageText({ text }: { text: string }) {
  return (
    <>
      {blocks(text).map((block, index) => {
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
