/** 纯前端数据层的公共类型：与全栈版后端返回的结构保持一致，换回后端时页面不用改。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

/** 可接替配送单（按片区+交付期限筛选，其他片区不返回）。 */
export type ReliefCandidate = {
  meal_id: number
  relief_id: number
  登记编号?: string
  餐食类型?: string
  配送地址?: string
  片区: string
  交付期限: string
  原配送时段: string
  原配送员: string
  接替状态: string
  关联老人ID?: number
  /** 占用中清单额外返回当前占用配送员。 */
  占用配送员?: string
}

export type ReliefCandidateResult = {
  ok: boolean
  message: string
  area?: string
  deadline?: string
  items: ReliefCandidate[]
  occupied: ReliefCandidate[]
  可领取配送员: string[]
  查询配送员?: string
  释放入口?: string[]
  blocking_relief_id?: number
  blocking_meal_id?: number
  relief_id?: number
  released_rider?: string
  visit_id?: number | null
  entry?: EntryRow
}

export type DeliveryRider = EntryRow

export type ReliefArchiveItem = {
  relief_id: number
  meal_id: number
  片区: string
  原配送时段: string
  原配送员: string
  接替状态: string
  接替配送员: string
  原送达回执: string
  原送达时间: string
  接替送达回执: string
  接替送达时间: string
  有效送达结果: string
  操作历史: { 时间: string; 动作: string; 操作人: string; 说明: string }[]
}

export type CarePlanVerification = {
  ok: boolean
  message: string
  care_plan_id?: number
  needs_home_verification?: boolean
  未送达户数?: number
  households?: {
    meal_id: number
    登记编号?: string
    片区: string
    接替状态: string
    有效送达结果: string
    需要上门确认: boolean
  }[]
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
