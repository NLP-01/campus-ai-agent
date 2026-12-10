import { useSyncExternalStore } from 'react'

// 채팅에서 승인한 작업이 DB를 바꾸면(API_SPEC 6.1 `invalidate`) 열려 있는 메뉴 화면이 데이터를 다시 불러오게 한다.
// 채팅창이 떠 있는 동안 보이는 화면은 하나뿐이라, 어떤 화면이 무엇을 쓰는지 나누지 않고 버전 하나로 알린다.
let version = 0
const listeners = new Set<() => void>()

export function requestRefresh() {
  version += 1
  listeners.forEach((listener) => listener())
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function useRefreshVersion(): number {
  return useSyncExternalStore(subscribe, () => version)
}
