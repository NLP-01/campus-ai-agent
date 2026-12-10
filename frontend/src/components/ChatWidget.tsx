import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { clearChat, decideAction, getChat, sendChat } from '../api/chat'
import { ApiError } from '../api/client'
import { requestRefresh } from '../api/refresh'
import type { ChatMessage, ChatResponse, DraftStatus } from '../api/types'
import ApprovalCard from './ApprovalCard'
import { ChatIcon } from './icons'
import MessageText from './MessageText'

// 오른쪽 아래에 떠 있는 AI 도우미 버튼과 채팅창(F-03, API_SPEC 5~6장).
// PortalLayout에 한 번만 붙어 있어 메뉴 화면을 옮겨 다녀도 대화가 이어진다.

const EXAMPLES = [
  '지난 학기 평점하고 과목별 성적 보여줘',
  '내가 받을 수 있는 장학금 확인해 줘',
  '8층 도서관 창가 자리 신청해 줘',
  'AI개론 이번 학기 결석 몇 번 했어?',
]

function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.body?.code === 'LLM_USAGE_LIMIT') return 'AI 사용량 한도에 도달했습니다. 잠시 후 다시 시도해 주세요.'
    if (error.body?.message) return error.body.message
  }
  return '요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.'
}

// 서버가 기억하는 승인 카드 상태(API_SPEC 5.3). 대화가 없거나 불러오지 못하면 빈 목록.
async function cardStatuses(conversationId: string | null): Promise<Map<string, DraftStatus>> {
  const response = conversationId ? await getChat(conversationId).catch(() => null) : null
  const statuses = new Map<string, DraftStatus>()
  response?.messages.forEach((m) => m.type === 'approval_card' && statuses.set(m.card.action_id, m.card.status))
  return statuses
}

function withStatuses(messages: ChatMessage[], statuses: Map<string, DraftStatus>): ChatMessage[] {
  return messages.map((m) => {
    const status = m.type === 'approval_card' ? statuses.get(m.card.action_id) : undefined
    return m.type === 'approval_card' && status ? { ...m, card: { ...m.card, status } } : m
  })
}

// 화면에 그릴 단위. 연달아 실행된 툴 실행 줄은 한 덩어리로 묶는다(F-05).
type ChatRow =
  | { kind: 'message'; message: Exclude<ChatMessage, { type: 'tool_activity' }> }
  | { kind: 'activity'; labels: string[] }

function toRows(messages: ChatMessage[]): ChatRow[] {
  const rows: ChatRow[] = []
  for (const message of messages) {
    const last = rows[rows.length - 1]
    if (message.type !== 'tool_activity') rows.push({ kind: 'message', message })
    else if (last?.kind === 'activity') last.labels.push(message.label)
    else rows.push({ kind: 'activity', labels: [message.label] })
  }
  return rows
}

// 비스트리밍이라(API_SPEC 5.4) 기다리는 동안 어떤 툴이 도는지는 알 수 없다. 툴 이름 없이 진행 문구만 바꾼다.
type Pending = 'chat' | 'decide'
const WAITING_TEXT: Record<Pending, [string, string]> = {
  chat: ['답변을 준비하고 있어요', '학사 정보를 확인하고 있어요'],
  decide: ['요청을 처리하고 있어요', '처리 결과를 확인하고 있어요'],
}
const WAITING_SWITCH_MS = 4000

// 새로고침 복원용(API_SPEC 5.3). 학생마다 따로 기억한다.
function storageKey(studentId: number) {
  return `chat_conversation_${studentId}`
}

export default function ChatWidget({ studentId }: { studentId: number }) {
  const key = storageKey(studentId)
  const [open, setOpen] = useState(false)
  const [conversationId, setConversationId] = useState<string | null>(() => sessionStorage.getItem(key))
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [draft, setDraft] = useState('')
  const [pending, setPending] = useState<Pending | null>(null)
  const busy = pending !== null
  // 창을 닫아 둔 사이에 답이 오면 플로팅 버튼에 점을 띄운다.
  const [unread, setUnread] = useState(false)
  const openRef = useRef(open)
  const listRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    openRef.current = open
    if (open) setUnread(false)
  }, [open])

  const arrived = useCallback(() => {
    if (!openRef.current) setUnread(true)
  }, [])

  const remember = useCallback((id: string | null) => {
    if (id) sessionStorage.setItem(key, id)
    else sessionStorage.removeItem(key)
    setConversationId(id)
  }, [key])

  // 새로고침·재접속: 저장된 대화가 서버에 남아 있으면 불러오고, 없으면(서버 재시작 등) 잊는다.
  useEffect(() => {
    const stored = sessionStorage.getItem(key)
    if (!stored) return
    let alive = true
    getChat(stored).then(
      (response) => alive && setMessages(response.messages),
      () => {
        if (!alive) return
        sessionStorage.removeItem(key)
        setConversationId(null)
      },
    )
    return () => {
      alive = false
    }
  }, [key])

  useEffect(() => {
    const list = listRef.current
    if (list) list.scrollTop = list.scrollHeight
  }, [messages, busy, open])

  useEffect(() => {
    if (!open) return
    inputRef.current?.focus()
    const onKey = (event: globalThis.KeyboardEvent) => event.key === 'Escape' && setOpen(false)
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open])

  const notice = (text: string): ChatMessage => ({ type: 'notice', text })

  async function send(text: string) {
    const message = text.trim()
    if (!message || busy) return
    setDraft('')
    setPending('chat')
    setMessages((current) => [...current, { type: 'user', role: 'user', text: message }])
    try {
      const response: ChatResponse = await sendChat(message, conversationId)
      remember(response.conversation_id)
      // 승인 대기 중에 새 메시지를 보내면 서버가 그 초안을 SUPERSEDED로 바꾼다(API_SPEC 5.2).
      setMessages((current) => [
        ...current.map((m) => m.type === 'approval_card' && m.card.status === 'PREPARED'
          ? { ...m, card: { ...m.card, status: 'SUPERSEDED' as const } } : m),
        ...response.messages,
      ])
    } catch (error) {
      // 실패해도 서버가 대기 초안을 이미 SUPERSEDED로 바꿨을 수 있으니 카드 상태를 서버 기준으로 맞춘다.
      const statuses = await cardStatuses(conversationId)
      setMessages((current) => [...withStatuses(current, statuses), notice(errorText(error))])
    } finally {
      setPending(null)
      arrived()
    }
  }

  async function decide(actionId: string, confirm: boolean) {
    if (busy) return
    setPending('decide')
    try {
      const response = await decideAction(actionId, confirm)
      setMessages((current) => [
        ...current.map((m) => m.type === 'approval_card' && m.card.action_id === actionId
          ? { ...m, card: { ...m.card, status: response.action.status } } : m),
        ...response.messages,
      ])
      if (response.invalidate.length > 0) requestRefresh()
    } catch (error) {
      // 만료(410)·이미 처리됨(409): 카드 상태를 서버의 현재 상태로 맞춘다.
      const statuses = await cardStatuses(conversationId)
      setMessages((current) => [...withStatuses(current, statuses), notice(errorText(error))])
    } finally {
      setPending(null)
      arrived()
    }
  }

  async function newConversation() {
    if (busy) return
    if (conversationId) await clearChat(conversationId).catch(() => undefined)
    remember(null)
    setMessages([])
    setDraft('')
    inputRef.current?.focus()
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    void send(draft)
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      void send(draft)
    }
  }

  return (
    <>
      {open && (
        <section className="chat-panel" role="dialog" aria-label="AI 학사 도우미">
          <header className="chat-header">
            <div>
              <h2>AI 학사 도우미</h2>
              <p>성적·장학·휴복학·열람실·출결을 도와드려요</p>
            </div>
            <div className="chat-header-actions">
              <button type="button" className="chat-new" onClick={newConversation} disabled={busy}>새 대화</button>
              <button type="button" className="chat-close" onClick={() => setOpen(false)} aria-label="닫기">×</button>
            </div>
          </header>

          <div className="chat-messages" ref={listRef} aria-live="polite">
            {messages.length === 0 && !busy && (
              <div className="chat-empty">
                <p>무엇을 도와드릴까요?</p>
                <div className="chat-examples">
                  {EXAMPLES.map((example) => (
                    <button key={example} type="button" onClick={() => void send(example)}>{example}</button>
                  ))}
                </div>
              </div>
            )}
            {toRows(messages).map((row, index) => row.kind === 'activity'
              ? <ActivityLines key={index} labels={row.labels} />
              : <ChatLine key={index} message={row.message} busy={busy} onDecide={decide} />)}
            {pending && <Waiting pending={pending} />}
          </div>

          <form className="chat-input" onSubmit={onSubmit}>
            <textarea ref={inputRef} rows={2} value={draft} disabled={busy}
              placeholder={busy ? '답변을 기다리는 중…' : '메시지를 입력하세요 (Shift+Enter 줄바꿈)'}
              onChange={(event) => setDraft(event.target.value)} onKeyDown={onKeyDown} />
            <button type="submit" disabled={busy || !draft.trim()}>전송</button>
          </form>
        </section>
      )}

      <button type="button" className={`chat-fab${open ? ' is-open' : ''}`} onClick={() => setOpen((v) => !v)}
        aria-label={open ? 'AI 학사 도우미 닫기' : unread ? 'AI 학사 도우미 열기 (새 답변)' : 'AI 학사 도우미 열기'}
        aria-expanded={open}>
        {open ? <span className="chat-fab-close">×</span> : <ChatIcon />}
        {!open && unread && <span className="chat-fab-dot" aria-hidden="true" />}
      </button>
    </>
  )
}

// 이번 턴에 실행이 끝난 읽기 툴(API_SPEC 5.2). 응답이 온 뒤에 보이므로 "조회 중"이 아니라 완료로 표시한다.
function ActivityLines({ labels }: { labels: string[] }) {
  return (
    <ul className="chat-activity" aria-label="확인한 정보">
      {labels.map((label, index) => <li key={index}>{label}</li>)}
    </ul>
  )
}

function Waiting({ pending }: { pending: Pending }) {
  const [late, setLate] = useState(false)
  useEffect(() => {
    const timer = window.setTimeout(() => setLate(true), WAITING_SWITCH_MS)
    return () => window.clearTimeout(timer)
  }, [])
  const text = WAITING_TEXT[pending][late ? 1 : 0]
  return (
    <div className="chat-typing" role="status">
      <span className="chat-typing-dots" aria-hidden="true"><span /><span /><span /></span>
      <span className="chat-typing-text">{text}</span>
    </div>
  )
}

function ChatLine({ message, busy, onDecide }: {
  message: Exclude<ChatMessage, { type: 'tool_activity' }>
  busy: boolean
  onDecide: (actionId: string, confirm: boolean) => void
}) {
  switch (message.type) {
    case 'user':
      return <div className="chat-bubble is-user">{message.text}</div>
    case 'text':
      return <div className="chat-bubble is-assistant"><MessageText text={message.text} /></div>
    case 'notice':
      return <div className="chat-notice">{message.text}</div>
    case 'approval_card':
      return <ApprovalCard card={message.card} disabled={busy} onDecide={onDecide} />
  }
}
