// 가상 브랜딩(헌장 VII): 실제 학교 로고·이름을 쓰지 않는다.
export default function Brand({ large = false }: { large?: boolean }) {
  return (
    <span className={`brand${large ? ' brand-large' : ''}`}>
      <span className="brand-mark" aria-hidden="true" />
      <span className="brand-name">가상대학교</span>
      <span className="brand-divider" aria-hidden="true">|</span>
      <span className="brand-portal">포털</span>
    </span>
  )
}
