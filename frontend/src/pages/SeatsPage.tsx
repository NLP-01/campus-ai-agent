import { useState } from 'react'
import { getMyApplications, getRoomSeats, listRooms } from '../api/portal'
import type { RoomSeats } from '../api/types'
import { useApi } from '../api/useApi'
import { OPERATION_LABEL, formatDateTime } from '../components/labels'
import PageShell, { Loading } from '../components/PageShell'

// 좌석발급(API_SPEC 4.7). 열람실 카드에서 잔여 좌석·운영 상태를 보고, 누르면 배치도를 연다.
// 조회 전용: 발급·반납은 AI 도우미에서 한다.
const FILTERS = [
  { key: 'all', label: '전체' },
  { key: 'window', label: '창가' },
  { key: 'outlet', label: '콘센트' },
] as const
type Filter = (typeof FILTERS)[number]['key']

const STATE_LABEL = { AVAILABLE: '사용 가능', IN_USE: '사용 중', DISABLED: '사용 불가', MINE: '내 좌석' }

export default function SeatsPage() {
  const { data, error } = useApi(async () => {
    const [{ rooms }, mine] = await Promise.all([listRooms(), getMyApplications()])
    return { rooms: await Promise.all(rooms.map((r) => getRoomSeats(r.room_id))), seat: mine.active_seat }
  })
  const [roomId, setRoomId] = useState<number | null>(null)

  if (!data) return <PageShell title="좌석발급"><Loading error={error} /></PageShell>
  const room = data.rooms.find((r) => r.room.room_id === roomId)

  return (
    <PageShell title="좌석발급">
      <section className="card my-seat">
        <h2 className="card-title">내 좌석</h2>
        {data.seat
          ? <p><strong>{data.seat.room_name} {data.seat.seat_no}번</strong> <span className="history-meta">발급 {formatDateTime(data.seat.assigned_at)}</span></p>
          : <p className="empty">이용 중인 좌석이 없습니다. 좌석 발급은 오른쪽 아래 AI 도우미에서 할 수 있습니다.</p>}
      </section>
      {room ? <SeatMap room={room} onBack={() => setRoomId(null)} /> : (
        <div className="room-grid">
          {data.rooms.map((r) => (
            <button key={r.room.room_id} type="button" className="card room-card" onClick={() => setRoomId(r.room.room_id)}>
              <span className="room-location">{r.room.location}</span>
              <strong>{r.room.name}</strong>
              <span className="room-count"><em>{r.counts.available}</em> / {r.counts.total} 석 사용 가능</span>
              <span className={`badge${r.operation.open_now ? ' is-eligible' : ''}`}>
                {OPERATION_LABEL[r.operation.mode]}{r.operation.mode !== 'CLOSED' && ` ${r.operation.hours}`}
                {!r.operation.open_now && ' · 지금은 발급 불가'}
              </span>
            </button>
          ))}
        </div>
      )}
    </PageShell>
  )
}

function SeatMap({ room, onBack }: { room: RoomSeats; onBack: () => void }) {
  const [filter, setFilter] = useState<Filter>('all')
  const matches = (seat: RoomSeats['seats'][number]) =>
    filter === 'all' || (filter === 'window' ? seat.is_window : seat.has_outlet)

  return (
    <section className="card">
      <div className="seat-head">
        <button type="button" className="text-link" onClick={onBack}>‹ 열람실 목록</button>
        <h2 className="card-title">{room.room.name}</h2>
        <span className="history-meta">
          사용 가능 {room.counts.available} · 사용 중 {room.counts.in_use} · 사용 불가 {room.counts.disabled}
        </span>
      </div>
      <div className="tabs seat-tabs" role="tablist">
        {FILTERS.map((f) => (
          <button key={f.key} type="button" role="tab" aria-selected={f.key === filter}
            className={`tab${f.key === filter ? ' is-active' : ''}`} onClick={() => setFilter(f.key)}>{f.label}</button>
        ))}
      </div>
      <div className="seat-map">
        <div className="seat-window" aria-hidden="true">창문</div>
        <div className="seat-grid">
          {room.seats.map((seat) => (
            <div key={seat.seat_id} title={`${seat.seat_no}번 · ${STATE_LABEL[seat.state]}`}
              className={`seat is-${seat.state.toLowerCase()}${matches(seat) ? '' : ' is-dimmed'}`}>
              <span>{seat.seat_no}</span>
              <small>{[seat.is_window && '창가', seat.has_outlet && '콘센트'].filter(Boolean).join('·')}</small>
            </div>
          ))}
        </div>
      </div>
      <ul className="seat-legend">
        {Object.entries(STATE_LABEL).map(([state, label]) => (
          <li key={state}><span className={`seat-dot is-${state.toLowerCase()}`} />{label}</li>
        ))}
      </ul>
    </section>
  )
}
