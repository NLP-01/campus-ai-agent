import { useEffect, useState } from 'react'
import { useRefreshVersion } from './refresh'

interface Loaded<T> {
  key: string
  data: T | null
  error: unknown
}

// 화면이 열릴 때(또는 key가 바뀔 때) API를 한 번 부르고 결과·에러를 돌려준다.
// key가 바뀌면 이전 결과는 버리고 다시 '불러오는 중'으로 본다.
// 채팅 승인으로 데이터가 바뀌면(refresh 버전 증가) 같은 key로 다시 부르되, 새 결과가 올 때까지 이전 결과를 보여준다.
export function useApi<T>(load: () => Promise<T>, key: string | number = ''): { data: T | null; error: unknown } {
  const id = String(key)
  const version = useRefreshVersion()
  const [loaded, setLoaded] = useState<Loaded<T> | null>(null)

  useEffect(() => {
    let alive = true
    load().then(
      (data) => alive && setLoaded({ key: id, data, error: null }),
      (error) => alive && setLoaded({ key: id, data: null, error }),
    )
    return () => {
      alive = false
    }
    // load는 화면마다 새로 만든 함수라 key와 refresh 버전으로만 다시 부른다.
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  }, [id, version])

  return loaded && loaded.key === id ? loaded : { data: null, error: null }
}
