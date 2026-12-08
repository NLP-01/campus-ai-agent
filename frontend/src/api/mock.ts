// P-01(REST API) 전까지 쓰는 목업. 값은 API_SPEC의 응답 예시를 그대로 옮겼다(3장, 4.1, 4.2). 학생 이름만 홍길동으로 바꿨다.
import type { Dashboard, DemoStudentsResponse, Me } from './types'

export const demoStudents: DemoStudentsResponse = {
  students: [
    {
      student_id: 1, name: '홍길동', department: '소프트웨어학과',
      academic_status: 'ENROLLED', scenario: '성적 우수 · 장학 신청 가능',
    },
  ],
}

export const me: Me = {
  student_id: 1, student_no: '20240001', name: '홍길동',
  department: '소프트웨어학과', admission_term_id: '2024-1',
  academic_status: 'ENROLLED', leave_semesters_used: 0,
  demo_date: '2026-11-16',
}

export const dashboard: Dashboard = {
  student: { name: '홍길동', department: '소프트웨어학과', academic_status: 'ENROLLED' },
  current_term: { term_id: '2026-2', label: '2026학년도 2학기' },
  // 문서 예시는 1과목뿐이라, 화면 확인용으로 시드(backend/db/seed_data.py)의 2026-2 강의 6개를 썼다.
  courses: [
    { course_id: 7, course_name: '인공지능개론', professor_name: '가상교수7' },
    { course_id: 9, course_name: '인공지능프로그래밍', professor_name: '가상교수8' },
    { course_id: 10, course_name: '자연어처리', professor_name: '가상교수9' },
    { course_id: 15, course_name: '기계학습', professor_name: '가상교수9' },
    { course_id: 14, course_name: '소프트웨어공학', professor_name: '가상교수11' },
    { course_id: 16, course_name: '웹프로그래밍', professor_name: '가상교수12' },
  ],
  last_term_gpa: { term_id: '2026-1', gpa: 4.2, earned_credits: 18 },
  active_seat: { room_name: '8층 제1열람실', seat_no: '193', assigned_at: '2026-11-16T03:12:45Z' },
  pending_applications: 1,
}
