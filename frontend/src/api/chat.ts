// 채팅·승인 카드 API(API_SPEC 5~6장). 세션 쿠키로 학생을 정한다.
import { apiFetch } from './client'
import type { ChatResponse, DecisionResponse } from './types'

export const sendChat = (message: string, conversationId: string | null) =>
  apiFetch<ChatResponse>('/chat', {
    method: 'POST',
    body: JSON.stringify(conversationId ? { message, conversation_id: conversationId } : { message }),
  })
export const getChat = (conversationId: string) => apiFetch<ChatResponse>(`/chat/${encodeURIComponent(conversationId)}`)
export const clearChat = (conversationId: string) =>
  apiFetch<void>(`/chat/${encodeURIComponent(conversationId)}`, { method: 'DELETE' })

export const decideAction = (actionId: string, confirm: boolean) =>
  apiFetch<DecisionResponse>(`/actions/${encodeURIComponent(actionId)}/${confirm ? 'confirm' : 'decline'}`,
    { method: 'POST' })
