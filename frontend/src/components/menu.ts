// 사이드바 메뉴 트리. `path`가 있으면 지원 메뉴(페이지 이동), 없으면 미지원 메뉴(버튼만 있음).

export interface MenuItem {
  label: string
  path?: string
}

export interface MenuGroup {
  label: string
  items: MenuItem[]
}

export interface MenuSection {
  key: 'mypage' | 'undergraduate' | 'library' | 'competency'
  label: string
  subtitle: string
  groups: MenuGroup[]
}

export const MENU: MenuSection[] = [
  { key: 'mypage', label: '마이페이지', subtitle: 'My Page', groups: [] },
  {
    key: 'undergraduate', label: '학부', subtitle: 'Undergraduate Portal',
    groups: [
      { label: '학적', items: [
        { label: '휴학 신청', path: '/leave' },
        { label: '복학 신청', path: '/return' },
        { label: '전공 신청' },
        { label: '전공 배정 신청 및 결과' },
      ] },
      { label: '강의', items: [
        { label: '내 강의 조회', path: '/courses' },
        { label: '강의계획서' },
        { label: '강의평가' },
        { label: '출결조회', path: '/attendance' },
        { label: '보건결석 신청' },
        { label: '수강철회 신청' },
        { label: '선수강신청' },
      ] },
      { label: '성적', items: [
        { label: '학기별 성적 조회', path: '/grades' },
        { label: '성적확인 및 이의신청' },
      ] },
      { label: '등록', items: [] },
      { label: '장학', items: [
        { label: '장학조회', path: '/scholarships' },
        { label: '장학신청', path: '/scholarships/apply' },
      ] },
      { label: '졸업', items: [] },
      { label: '비교과 프로그램', items: [] },
      { label: '증명 및 발급', items: [] },
    ],
  },
  {
    key: 'library', label: '학술정보관', subtitle: 'Library',
    groups: [{ label: '좌석발급', items: [{ label: '좌석발급', path: '/seats' }] }],
  },
  { key: 'competency', label: '학생역량개발시스템', subtitle: 'Competency Platform', groups: [] },
]

// 상단 바 경로 표시(예: "학술정보관 > 좌석발급")에 쓴다.
export function findMenuTrail(pathname: string): string[] {
  for (const section of MENU) {
    for (const group of section.groups) {
      const item = group.items.find((i) => i.path === pathname)
      if (item) return group.label === item.label ? [section.label, item.label] : [group.label, item.label]
    }
  }
  return []
}
