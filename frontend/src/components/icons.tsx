// 사이드바·상단 바에 쓰는 단순한 선 아이콘(외부 아이콘 라이브러리 없이).
import type { SVGProps } from 'react'

function Icon({ children, ...props }: SVGProps<SVGSVGElement>) {
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}>
      {children}
    </svg>
  )
}

export const UserIcon = () => (
  <Icon><circle cx="12" cy="8" r="4" /><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6" /></Icon>
)
export const CampusIcon = () => (
  <Icon><path d="M3 9l9-5 9 5" /><path d="M5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 21h18" /></Icon>
)
export const BookIcon = () => (
  <Icon><path d="M3 6c3-1.5 6-1.5 9 0 3-1.5 6-1.5 9 0v13c-3-1.5-6-1.5-9 0-3-1.5-6-1.5-9 0z" /><path d="M12 6v13" /></Icon>
)
export const BulbIcon = () => (
  <Icon><path d="M9 18h6M10 21h4" /><path d="M12 3a6 6 0 0 0-3.5 10.9V16h7v-2.1A6 6 0 0 0 12 3z" /></Icon>
)
export const ChatIcon = () => (
  <Icon><path d="M4 5h16v11H9l-5 4z" /><path d="M8 10h8M8 13h5" /></Icon>
)
export const ChevronIcon = ({ open }: { open?: boolean }) => (
  <Icon width="14" height="14" style={{ transform: open ? 'rotate(90deg)' : undefined }}>
    <path d="M9 6l6 6-6 6" />
  </Icon>
)
export const MenuIcon = () => (
  <Icon><path d="M4 7h12M4 12h9M4 17h12M20 9l-3 3 3 3" /></Icon>
)
