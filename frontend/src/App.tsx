import { Route, Routes } from 'react-router-dom'

// 화면 배치(포털 레이아웃·메뉴 페이지)는 F-01 후속 작업에서 채운다.
export default function App() {
  return (
    <Routes>
      <Route path="*" element={<main>학사 행정 AI 에이전트</main>} />
    </Routes>
  )
}
