import { useState } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import { BookIcon, BulbIcon, CampusIcon, ChevronIcon, UserIcon } from './icons'
import { MENU, type MenuGroup, type MenuSection } from './menu'

const RAIL_ICONS: Record<MenuSection['key'], () => React.JSX.Element> = {
  mypage: UserIcon, undergraduate: CampusIcon, library: BookIcon, competency: BulbIcon,
}

function sectionOf(pathname: string): MenuSection['key'] | null {
  return MENU.find((s) => s.groups.some((g) => g.items.some((i) => i.path === pathname)))?.key ?? null
}

interface Props {
  onUnsupported: (label: string) => void
}

// 평소에는 아이콘 줄만 보인다. 아이콘 줄에 마우스를 올리면 구역 이름이 펼쳐지고,
// 구역을 누르면 그 구역의 메뉴 목록이 옆으로 나온다. 사이드바에서 마우스가 벗어나면 다시 접힌다.
export default function Sidebar({ onUnsupported }: Props) {
  const { pathname } = useLocation()
  const [openKey, setOpenKey] = useState<MenuSection['key'] | null>(null)
  const currentKey = sectionOf(pathname)
  const open = MENU.find((s) => s.key === openKey)

  function pickSection(section: MenuSection) {
    if (section.groups.length === 0) onUnsupported(section.label)
    else setOpenKey(section.key)
  }

  return (
    <aside className={`sidebar${open ? ' is-panel-open' : ''}`} onMouseLeave={() => setOpenKey(null)}>
      <nav className="sidebar-rail" aria-label="메뉴 구역">
        {MENU.map((s) => {
          const RailIcon = RAIL_ICONS[s.key]
          const active = s.key === (openKey ?? currentKey ?? 'undergraduate')
          return (
            <button key={s.key} type="button" aria-label={s.label} aria-expanded={s.key === openKey}
              className={`rail-button${active ? ' is-active' : ''}`} onClick={() => pickSection(s)}>
              <span className="rail-icon"><RailIcon /></span>
              <span className="rail-label">
                <strong>{s.label}</strong>
                <small>{s.subtitle}</small>
              </span>
            </button>
          )
        })}
      </nav>
      <nav className="sidebar-menu" aria-label={open?.label ?? '메뉴'} aria-hidden={!open}>
        <div className="sidebar-search" aria-hidden="true">메뉴검색</div>
        {open?.groups.map((group) => (
          <MenuGroupView key={group.label} group={group} pathname={pathname}
            onUnsupported={onUnsupported} onNavigate={() => setOpenKey(null)} />
        ))}
      </nav>
    </aside>
  )
}

interface GroupProps extends Props {
  group: MenuGroup
  pathname: string
  onNavigate: () => void
}

function MenuGroupView({ group, pathname, onUnsupported, onNavigate }: GroupProps) {
  const [expanded, setExpanded] = useState(() => group.items.some((i) => i.path === pathname))

  // 하위 메뉴가 자기 자신 하나뿐이면(좌석발급) 바로 링크로 보여 준다.
  if (group.items.length === 1 && group.items[0].label === group.label && group.items[0].path) {
    return <NavLink to={group.items[0].path} className="menu-group menu-link" onClick={onNavigate}>{group.label}</NavLink>
  }
  if (group.items.length === 0) {
    return (
      <button type="button" className="menu-group" onClick={() => onUnsupported(group.label)}>
        {group.label}<ChevronIcon />
      </button>
    )
  }
  return (
    <div className={`menu-group-wrap${expanded ? ' is-open' : ''}`}>
      <button type="button" className="menu-group" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
        {group.label}<ChevronIcon open={expanded} />
      </button>
      {expanded && (
        <ul className="menu-items">
          {group.items.map((item) => (
            <li key={item.label}>
              {item.path
                ? <NavLink to={item.path} className="menu-item" onClick={onNavigate}>{item.label}</NavLink>
                : <button type="button" className="menu-item" onClick={() => onUnsupported(item.label)}>{item.label}</button>}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
