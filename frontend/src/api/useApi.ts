import { useEffect, useState } from 'react'

interface Loaded<T> {
  key: string
  data: T | null
  error: unknown
}

// 화면이 열릴 때(또는 key가 바뀔 때) API를 한 번 부르고 결과·에러를 돌려준다.
// key가 바뀌면 이전 결과는 버리고 다시 '불러오는 중'으로 본다.
export function useApi<T>(load: () => Promise<T>, key: string | number = ''): { data: T | null; error: unknown } {
  const id = String(key)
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
    // load는 화면마다 새로 만든 함수라 key로만 다시 부른다.
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  }, [id])

  return loaded && loaded.key === id ? loaded : { data: null, error: null }
}
