import type { AcademicStatus } from '../api/types'

export const STATUS_LABEL: Record<AcademicStatus, string> = {
  ENROLLED: '재학',
  ON_LEAVE: '휴학',
  GRADUATED: '졸업',
}
