import type { Check } from '../api/types'

// 판정 검사 항목(API_SPEC 4.5 checks[])을 화면 문구로 바꾼다. API는 규칙 ID와 DB 코드값을 그대로 내려
// 주므로(policies/rules/*.json), 학생이 읽을 이름·단위·근거 규정명은 여기서 붙인다.

interface RuleLabel {
  label: string
  unit?: string
  // 값이 아니라 '있음/없음'만 의미 있는 검사(중복 신청 등)
  presence?: boolean
}

const RULES: Record<string, RuleLabel> = {
  // 휴학 (rules/leave.json)
  'LEAVE-STATUS': { label: '학적 상태' },
  'LEAVE-SEMESTERS-PER-APPLICATION': { label: '1회 신청 학기 수', unit: '학기' },
  'LEAVE-CONSECUTIVE-LIMIT': { label: '신청 시 연속 휴학 학기', unit: '학기' },
  'LEAVE-TOTAL-LIMIT': { label: '신청 시 통산 휴학 학기', unit: '학기' },
  'LEAVE-NOT-ENTRY-TERM': { label: '입학 학기 휴학 제한' },
  'LEAVE-APPLICATION-WINDOW': { label: '휴학 신청 기간' },
  'LEAVE-RE-LEAVE-WINDOW': { label: '재휴학 신청 기간' },
  'LEAVE-RE-LEAVE-TARGET': { label: '재휴학 대상 학기' },
  'LEAVE-NO-ACTIVE-APPLICATION': { label: '같은 학기 휴·복학 신청', presence: true },
  // 복학 (rules/return.json)
  'RETURN-STATUS': { label: '학적 상태' },
  'RETURN-APPLICATION-WINDOW': { label: '복학 신청 기간' },
  'RETURN-NO-ACTIVE-APPLICATION': { label: '같은 학기 휴·복학 신청', presence: true },
  // 장학 공통 (rules/scholarship.json common_rules)
  'SCH-NOT-ACADEMIC-WARNING': { label: '학사경고 아님 (기준 학기 평점)' },
  'SCH-STATUS': { label: '대상 학기 학적' },
  'SCH-REGULAR-TERM': { label: '정규 학기 이내 (대상 학기차)', unit: '학기차' },
  'SCH-APPLICATION-WINDOW': { label: '장학 신청 기간' },
  'SCH-NO-DUPLICATE': { label: '같은 장학금 신청', presence: true },
}

// 장학금별 조건은 `SCH-MERIT.gpa`처럼 `<장학금 규칙>.<조건>` 모양이다.
const SCHOLARSHIP_FIELDS: Record<string, RuleLabel> = {
  earned_credits: { label: '기준 학기 취득학점', unit: '학점' },
  gpa: { label: '기준 학기 평점' },
  income_bracket: { label: '소득구간' },
  gpa_improvement: { label: '평점 향상폭 (직전 학기 대비)' },
  prior_gpa: { label: '직전 학기 평점' },
}

const CODES: Record<string, string> = {
  ENROLLED: '재학',
  ON_LEAVE: '휴학',
  GRADUATED: '졸업',
  BASIC_LIVELIHOOD: '기초생활수급',
  NEAR_POOR: '차상위',
}

// 근거 조항 ID 앞부분 → 규정 이름(policies/chunks.jsonl의 regulation, 학교 이름은 뺐다)
const REGULATIONS: Record<string, string> = {
  HAKCHIK: '학칙',
  LEAVE: '휴·복학에 관한 규정',
  SCHOLAR: '장학금 지급 규정',
  GRADE: '시험 및 성적에 관한 규정',
  WARN: '학사경고에 관한 규정',
  SUGANG: '수강신청 시행세칙',
  CLASS: '수업 운영 규정',
  LIB: '학술정보관 규정',
  READMIT: '재입학 시행세칙',
  FAQ: '학사 안내(FAQ·공지)',
}

function ruleOf(rule: string): RuleLabel {
  if (RULES[rule]) return RULES[rule]
  const field = rule.includes('.') ? rule.slice(rule.lastIndexOf('.') + 1) : ''
  return SCHOLARSHIP_FIELDS[field] ?? { label: rule }
}

function code(token: string): string {
  if (CODES[token]) return CODES[token]
  const bracket = /^Q(\d+)$/.exec(token)
  return bracket ? `소득 ${bracket[1]}구간` : token
}

// 소득구간 목록은 Q1~Q9처럼 길어서 연속 구간을 묶는다.
function codeList(values: unknown[]): string {
  const named = values.filter((v) => !/^Q\d+$/.test(String(v))).map((v) => code(String(v)))
  const brackets = values.map((v) => /^Q(\d+)$/.exec(String(v))?.[1]).filter(Boolean).map(Number)
  if (brackets.length > 2) named.push(`소득 ${Math.min(...brackets)}~${Math.max(...brackets)}구간`)
  else named.push(...brackets.map((n) => `소득 ${n}구간`))
  return named.join(', ')
}

function text(value: unknown, unit?: string): string {
  if (value === null || value === undefined || value === '') return '-'
  if (Array.isArray(value)) return codeList(value)
  if (typeof value === 'number') return unit ? `${value}${unit}` : String(value)
  const raw = String(value)
  const compare = /^(>=|<=|!=)\s*(.+)$/.exec(raw)
  if (compare) {
    const [, op, operand] = compare
    // "3.0"처럼 소수 자릿수를 살리려고 숫자로 바꾸지 않고 글자 그대로 단위를 붙인다.
    const shown = /^\d+(\.\d+)?$/.test(operand) ? `${operand}${unit ?? ''}` : text(operand, unit)
    return op === '>=' ? `${shown} 이상` : op === '<=' ? `${shown} 이하` : `${shown} 제외`
  }
  return raw
    .replace(/\b[A-Z][A-Z_]+[A-Z]\b|\bQ\d+\b/g, (token) => code(token))
    .replace(/(\d{4}-\d{2}-\d{2})\s*~\s*(\d{4}-\d{2}-\d{2})/, '$1 ~ $2')
}

export interface CheckRow {
  label: string
  required: string
  actual: string
  result: string
  sources: string
}

export function describeCheck(check: Check): CheckRow {
  const rule = ruleOf(check.rule)
  const result = check.passed === null ? '판정 보류' : check.passed ? '충족' : '미충족'
  const required = rule.presence ? '없어야 함' : text(check.required, rule.unit)
  const actual = rule.presence
    ? (check.passed ? '없음' : '있음')
    : check.passed === null && (check.actual === null || check.actual === undefined) ? '성적 미확정' : text(check.actual, rule.unit)
  return { label: rule.label, required, actual, result, sources: regulations(check.source) }
}

export function regulations(sources: string[]): string {
  const names = sources.map((id) => id === 'DEMO_ASSUMPTION' ? '데모 운영 가정' : REGULATIONS[id.split('-')[1]] ?? id)
  return [...new Set(names)].join(', ')
}
