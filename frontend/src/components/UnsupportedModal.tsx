import { useEffect, useRef } from 'react'

// 미지원 메뉴를 눌렀을 때 뜨는 안내. 문구는 고정이다.
export default function UnsupportedModal({ onClose }: { onClose: () => void }) {
  const button = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    button.current?.focus()
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" role="alertdialog" aria-modal="true" aria-labelledby="unsupported-message"
        onClick={(event) => event.stopPropagation()}>
        <p id="unsupported-message">현재 지원하지 않는 메뉴입니다.</p>
        <button ref={button} type="button" className="modal-button" onClick={onClose}>확인</button>
      </div>
    </div>
  )
}
