// 아직 만들지 않은 화면의 자리. 메뉴 화면은 F-02, 채팅은 F-03, Mock 승인 패널은 F-04에서 채운다.
export default function PlaceholderPage({ title, backlog }: { title: string; backlog: string }) {
  return (
    <section className="placeholder">
      <h1>{title}</h1>
      <p>이 화면은 {backlog}에서 만듭니다.</p>
    </section>
  )
}
