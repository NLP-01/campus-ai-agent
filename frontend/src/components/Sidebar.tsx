import { useState } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import { BookIcon, BulbIcon, CampusIcon, ChevronIcon, UserIcon } from './icons'
import { MENU, type MenuGroup, type MenuSection } from './menu'

const RAIL_ICONS: Record<MenuSection['key'], () => React.JSX.Element> = {
  mypage: UserIcon, undergraduate: CampusIcon, library: BookIcon, competency: BulbIcon,
}

function sectionOf(pathname: string): MenuSection['key'] {
  const found = MENU.find((s) => s.groups.some((g) => g.items.some((i) => i.path === pathname)))
  return found?.key ?? 'undergraduate'
}

interface Props {
  onUnsupported: (label: string) => void
}

export default function Sidebar({ onUnsupported }: Props) {
  const { pathname } = useLocation()
  const [sectionKey, setSectionKey] = useState(() => sectionOf(pathname))
  const section = MENU.find((s) => s.key === sectionKey)!

  function pickSection(next: MenuSection) {
    if (next.groups.length === 0) onUnsupported(next.label)
    else setSectionKey(next.key)
  }

  return (
    <aside className="sidebar">
      <nav className="sidebar-rail" aria-label="메뉴 구역">
        {MENU.map((s) => {
          const RailIcon = RAIL_ICONS[s.key]
          return (
            <button key={s.key} type="button" aria-label={s.label}
              className={`rail-button${s.key === sectionKey ? ' is-active' : ''}`} onClick={() => pickSection(s)}>
              <span className="rail-icon"><RailIcon /></span>
              <span className="rail-label">
                <strong>{s.label}</strong>
                <small>{s.subtitle}</small>
              </span>
            </button>
          )
        })}
      </nav>
      <nav className="sidebar-menu" aria-label={section.label}>
        <div className="sidebar-search" aria-hidden="true">메뉴검색</div>
        {section.groups.map((group) => (
          <MenuGroupView key={group.label} group={group} pathname={pathname} onUnsupported={onUnsupported} />
        ))}
      </nav>
    </aside>
  )
}

function MenuGroupView({ group, pathname, onUnsupported }: { group: MenuGroup; pathname: string } & Props) {
  const containsCurrent = group.items.some((i) => i.path === pathname)
  const [open, setOpen] = useState(containsCurrent)

  // 하위 메뉴가 자기 자신 하나뿐이면(좌석발급) 바로 링크로 보여 준다.
  if (group.items.length === 1 && group.items[0].label === group.label && group.items[0].path) {
    return <NavLink to={group.items[0].path} className="menu-group menu-link">{group.label}</NavLink>
  }
  if (group.items.length === 0) {
    return (
      <button type="button" className="menu-group" onClick={() => onUnsupported(group.label)}>
        {group.label}<ChevronIcon />
      </button>
    )
  }
  return (
    <div className={`menu-group-wrap${open ? ' is-open' : ''}`}>
      <button type="button" className="menu-group" aria-expanded={open} onClick={() => setOpen(!open)}>
        {group.label}<ChevronIcon open={open} />
      </button>
      {open && (
        <ul className="menu-items">
          {group.items.map((item) => (
            <li key={item.label}>
              {item.path
                ? <NavLink to={item.path} className="menu-item">{item.label}</NavLink>
                : <button type="button" className="menu-item" onClick={() => onUnsupported(item.label)}>{item.label}</button>}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
