/** 助餐配送接替工作台接口：筛选、领取、释放、回执、改派、归档、照护计划核实。 */
import { request } from './client'
import type {
  ActionResult,
  CarePlanVerification,
  DeliveryRider,
  PageResult,
  ReliefArchiveItem,
  ReliefCandidateResult,
} from '@/data/types'

function params(query: Record<string, string | number | undefined | null>): string {
  const search = new URLSearchParams()
  Object.entries(query).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') search.set(key, String(value))
  })
  return search.toString()
}

async function readJson<T>(response: Response): Promise<T> {
  if (!response.ok) throw new Error(`接口返回 ${response.status}，操作未生效`)
  return (await response.json()) as T
}

/** 按片区和交付期限查可接替配送单；可带配送员ID校验承接片区。 */
export async function fetchReliefCandidates(input: {
  area: string
  deadline?: string
  riderId?: number
}): Promise<ReliefCandidateResult> {
  const response = await request(
    `/api/business/meal-relief/candidates?${params({
      area: input.area,
      deadline: input.deadline,
      rider_id: input.riderId,
    })}`,
  )
  return readJson<ReliefCandidateResult>(response)
}

/** 配送员领取某户接替清单（取餐资格）。 */
export async function claimRelief(mealId: number, riderId: number): Promise<ReliefCandidateResult> {
  const response = await request(
    `/api/business/meal-relief/${mealId}/claim?${params({ rider_id: riderId })}`,
    { method: 'POST' },
  )
  return readJson<ReliefCandidateResult>(response)
}

/** 管家取消某户接替，释放已领用配送员的占用。 */
export async function cancelRelief(mealId: number, operator: string): Promise<ActionResult> {
  const response = await request(
    `/api/business/meal-relief/${mealId}/cancel?${params({ operator })}`,
    { method: 'POST' },
  )
  return readJson<ActionResult>(response)
}

/** 值班人入口：按清单ID解除原占用。 */
export async function releaseOccupancy(reliefId: number, operator: string): Promise<ActionResult> {
  const response = await request(
    `/api/business/meal-relief/relief/${reliefId}/release-occupancy?${params({ operator })}`,
    { method: 'POST' },
  )
  return readJson<ActionResult>(response)
}

/** 补录原司机送达回执；已领用未出发时后端自动释放接替占用。 */
export async function recordOriginalReceipt(
  mealId: number,
  receipt: string,
  deliveredAt?: string,
): Promise<ReliefCandidateResult> {
  const response = await request(
    `/api/business/meal-deliver/${mealId}/original-receipt?${params({
      receipt,
      delivered_at: deliveredAt,
    })}`,
    { method: 'POST' },
  )
  return readJson<ReliefCandidateResult>(response)
}

/** 接替配送员登记实际送达回执。 */
export async function recordReliefDelivery(
  mealId: number,
  riderId: number,
  receipt: string,
): Promise<ReliefCandidateResult> {
  const response = await request(
    `/api/business/meal-relief/${mealId}/relief-delivery?${params({
      rider_id: riderId,
      receipt,
    })}`,
    { method: 'POST' },
  )
  return readJson<ReliefCandidateResult>(response)
}

/** 接替工作台：把配送员当前在途领取（甲户）自动改排给目标户（乙户）。 */
export async function reassignOpenRider(riderId: number, toMealId: number)
: Promise<ReliefCandidateResult> {
  const response = await request(
    `/api/business/meal-relief/reassign-open?${params({
      rider_id: riderId,
      to_meal_id: toMealId,
    })}`,
    { method: 'POST' },
  )
  return readJson<ReliefCandidateResult>(response)
}

/** 旧清单归档：凭原配送时段查原配送员与实际送达回执。 */
export async function fetchReliefArchive(period: string, area?: string)
: Promise<{ ok: boolean; message: string; items: ReliefArchiveItem[] }> {
  const response = await request(
    `/api/business/meal-relief/archive?${params({ period, area })}`,
  )
  return readJson(response)
}

/** 照护计划依据关联接替清单的实际送达结果判断是否需要上门确认。 */
export async function fetchCarePlanVerification(carePlanId: number)
: Promise<CarePlanVerification> {
  const response = await request(`/api/business/care-plan/${carePlanId}/meal-verification`)
  return readJson<CarePlanVerification>(response)
}

/** 照护计划发起上门核实申请。 */
export async function requestHomeVerification(
  carePlanId: number,
  visitor: string,
  reason?: string,
): Promise<ReliefCandidateResult> {
  const response = await request(
    `/api/business/care-plan/${carePlanId}/home-verification?${params({ visitor, reason })}`,
    { method: 'POST' },
  )
  return readJson<ReliefCandidateResult>(response)
}

/** 读取愿意承接片区的在岗配送员列表。 */
export async function fetchRiders(): Promise<DeliveryRider[]> {
  const response = await request('/api/delivery_rider?size=200')
  const page = await readJson<PageResult>(response)
  return page.items
}
