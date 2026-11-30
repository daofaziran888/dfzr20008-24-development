<template>
  <section class="page" data-module="meal_relief">
    <header class="page-head">
      <div>
        <h2>助餐接替工作台</h2>
        <p class="page-desc">
          按片区和交付期限查可接替配送单；只有愿意承接该片区的在岗配送员能领取，
          其他片区不出现在结果中。一户只保留一份有效送达结果。
        </p>
      </div>
    </header>

    <!-- 1. 筛选可接替配送：片区 + 交付期限 + 配送员承接校验 -->
    <form class="filter-bar relief-filter" @submit.prevent="loadCandidates">
      <label class="filter-item">
        <span>片区</span>
        <input v-model="area" data-testid="relief-filter-area" placeholder="如：朝阳区" required />
      </label>
      <label class="filter-item">
        <span>交付期限</span>
        <input
          v-model="deadline"
          data-testid="relief-filter-deadline"
          placeholder="如：2025-11-26 12:30（可空）"
        />
      </label>
      <label class="filter-item">
        <span>领取配送员</span>
        <select v-model.number="riderId" data-testid="relief-filter-rider">
          <option v-for="rider in riders" :key="Number(rider.id)" :value="Number(rider.id)">
            {{ rider.配送员姓名 }}（承接：{{ rider.承接片区 }}）
          </option>
        </select>
      </label>
      <button class="btn primary" data-testid="relief-query" type="submit">查可接替清单</button>
    </form>

    <p v-if="notice" class="status-legend" data-testid="relief-notice">{{ notice }}</p>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">可接替（份）</span>
        <strong class="stat-value">{{ candidates.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">占用中（份）</span>
        <strong class="stat-value">{{ occupied.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">可领取配送员</span>
        <strong class="stat-value">{{ eligibleRiders.join('、') || '—' }}</strong>
      </article>
    </div>

    <!-- 2. 可接替清单：领取 / 取消 / 补原回执 / 改派 -->
    <h3 class="relief-sub">可接替配送单</h3>
    <table class="data-table">
      <thead>
        <tr>
          <th>配送单</th><th>片区</th><th>交付期限</th><th>原配送时段</th>
          <th>原配送员</th><th>接替状态</th><th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="item in candidates" :key="item.relief_id" :data-testid="`candidate-${item.meal_id}`">
          <td>{{ item.登记编号 }}（#{{ item.meal_id }}）</td>
          <td>{{ item.片区 }}</td>
          <td>{{ item.交付期限 }}</td>
          <td>{{ item.原配送时段 }}</td>
          <td>{{ item.原配送员 }}</td>
          <td>{{ item.接替状态 }}</td>
          <td class="row-actions">
            <button
              class="link"
              type="button"
              data-testid="claim"
              :disabled="!riderId"
              @click="onClaim(item.meal_id)"
            >
              领取接替
            </button>
            <button class="link" type="button" @click="onCancel(item.meal_id)">管家取消接替</button>
            <button
              class="link"
              type="button"
              @click="onOriginalReceipt(item.meal_id)"
            >
              补原司机回执
            </button>
            <button
              class="link"
              type="button"
              :disabled="!riderId"
              @click="onReassign(item.meal_id)"
            >
              改派给当前配送员
            </button>
          </td>
        </tr>
        <tr v-if="!candidates.length">
          <td colspan="7" class="empty-state">该片区当前没有可接替配送单</td>
        </tr>
      </tbody>
    </table>

    <!-- 3. 占用中清单：值班人解除原占用入口 -->
    <h3 class="relief-sub">占用中（已领取待出发）</h3>
    <table class="data-table">
      <thead>
        <tr><th>配送单</th><th>占用配送员</th><th>原配送员</th><th>交付期限</th><th>操作</th></tr>
      </thead>
      <tbody>
        <tr v-for="item in occupied" :key="item.relief_id" :data-testid="`occupied-${item.meal_id}`">
          <td>#{{ item.meal_id }}</td>
          <td>{{ item.占用配送员 }}</td>
          <td>{{ item.原配送员 }}</td>
          <td>{{ item.交付期限 }}</td>
          <td class="row-actions">
            <button class="link" type="button" @click="onRelease(item.relief_id)">
              值班人解除占用
            </button>
          </td>
        </tr>
        <tr v-if="!occupied.length">
          <td colspan="5" class="empty-state">暂无占用中的清单</td>
        </tr>
      </tbody>
    </table>

    <!-- 4. 旧清单归档：凭原配送时段查原配送员与实际送达回执 -->
    <h3 class="relief-sub">旧清单归档查询</h3>
    <form class="filter-bar" @submit.prevent="loadArchive">
      <label class="filter-item">
        <span>原配送时段</span>
        <input v-model="archivePeriod" data-testid="archive-period" placeholder="如：2025-11-26 午餐" required />
      </label>
      <label class="filter-item">
        <span>片区（可空）</span>
        <input v-model="archiveArea" data-testid="archive-area" placeholder="如：朝阳区" />
      </label>
      <button class="btn" data-testid="archive-query" type="submit">查旧清单</button>
    </form>
    <table class="data-table">
      <thead>
        <tr>
          <th>配送单</th><th>原配送员</th><th>接替状态</th><th>接替配送员</th>
          <th>原送达回执</th><th>接替送达回执</th><th>有效送达结果</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in archiveItems" :key="row.relief_id" :data-testid="`archive-${row.meal_id}`">
          <td>#{{ row.meal_id }}</td>
          <td>{{ row.原配送员 }}</td>
          <td>{{ row.接替状态 }}</td>
          <td>{{ row.接替配送员 || '—' }}</td>
          <td>{{ row.原送达回执 || '—' }}</td>
          <td>{{ row.接替送达回执 || '—' }}</td>
          <td>{{ row.有效送达结果 || '—' }}</td>
        </tr>
        <tr v-if="archiveQueried && !archiveItems.length">
          <td colspan="7" class="empty-state">该时段没有查到旧接替清单</td>
        </tr>
      </tbody>
    </table>

    <!-- 5. 照护计划：依据关联清单实际送达结果决定是否上门核实 -->
    <h3 class="relief-sub">照护计划上门核实</h3>
    <form class="filter-bar" @submit.prevent="loadVerification">
      <label class="filter-item">
        <span>照护计划ID</span>
        <input v-model.number="carePlanId" data-testid="care-plan-id" type="number" required />
      </label>
      <button class="btn" type="submit">查送达核实结论</button>
    </form>
    <p v-if="verification" class="status-legend" data-testid="care-verification">
      {{ verification.message }}
    </p>
    <table v-if="verification?.households?.length" class="data-table">
      <thead>
        <tr><th>配送单</th><th>片区</th><th>接替状态</th><th>有效送达结果</th><th>需要上门确认</th></tr>
      </thead>
      <tbody>
        <tr v-for="h in verification.households" :key="h.meal_id">
          <td>#{{ h.meal_id }}</td>
          <td>{{ h.片区 }}</td>
          <td>{{ h.接替状态 }}</td>
          <td>{{ h.有效送达结果 }}</td>
          <td>{{ h.需要上门确认 ? '是' : '否' }}</td>
        </tr>
      </tbody>
    </table>
    <button
      v-if="verification?.needs_home_verification"
      class="btn primary"
      data-testid="request-home-verification"
      type="button"
      @click="onRequestVisit"
    >
      申请上门核实
    </button>

    <footer class="page-foot">
      <span v-if="errorMessage" class="error-text" data-testid="relief-error">{{ errorMessage }}</span>
      <span v-else>提示：同一配送员同一时间只能领用一份未出发的接替餐。</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  cancelRelief,
  claimRelief,
  fetchCarePlanVerification,
  fetchReliefArchive,
  fetchReliefCandidates,
  fetchRiders,
  reassignOpenRider,
  recordOriginalReceipt,
  releaseOccupancy,
  requestHomeVerification,
} from '@/api/relief-service'
import type {
  CarePlanVerification,
  DeliveryRider,
  ReliefArchiveItem,
  ReliefCandidate,
} from '@/data/types'

const riders = ref<DeliveryRider[]>([])
const area = ref('朝阳区')
const deadline = ref('')
const riderId = ref<number | undefined>(undefined)

const candidates = ref<ReliefCandidate[]>([])
const occupied = ref<ReliefCandidate[]>([])
const eligibleRiders = ref<string[]>([])
const notice = ref('')
const errorMessage = ref('')

const archivePeriod = ref('2025-11-26 午餐')
const archiveArea = ref('')
const archiveItems = ref<ReliefArchiveItem[]>([])
const archiveQueried = ref(false)

const carePlanId = ref<number | undefined>(undefined)
const verification = ref<CarePlanVerification | null>(null)

function fail(error: unknown) {
  errorMessage.value = error instanceof Error ? error.message : '操作失败'
}

async function loadCandidates() {
  errorMessage.value = ''
  notice.value = ''
  try {
    const data = await fetchReliefCandidates({
      area: area.value,
      deadline: deadline.value || undefined,
      riderId: riderId.value,
    })
    if (!data.ok) {
      errorMessage.value = data.message
      candidates.value = []
      occupied.value = []
      eligibleRiders.value = []
      return
    }
    candidates.value = data.items
    occupied.value = data.occupied ?? []
    eligibleRiders.value = data.可领取配送员 ?? []
    notice.value = data.message
  } catch (error) {
    fail(error)
  }
}

async function refreshAfterAction(message: string) {
  notice.value = message
  await loadCandidates()
  if (archiveQueried) await loadArchive()
  if (verification.value?.care_plan_id) await loadVerification()
}

async function onClaim(mealId: number) {
  if (!riderId.value) {
    errorMessage.value = '请先选择领取配送员'
    return
  }
  try {
    const data = await claimRelief(mealId, riderId.value)
    if (!data.ok) {
      errorMessage.value = `${data.message}${data.释放入口 ? `；释放入口：${data.释放入口.join('，')}` : ''}`
      return
    }
    await refreshAfterAction(data.message)
  } catch (error) {
    fail(error)
  }
}

async function onCancel(mealId: number) {
  try {
    const data = await cancelRelief(mealId, '社区管家')
    if (!data.ok) {
      errorMessage.value = data.message
      return
    }
    await refreshAfterAction(data.message)
  } catch (error) {
    fail(error)
  }
}

async function onRelease(reliefId: number) {
  try {
    const data = await releaseOccupancy(reliefId, '值班管家')
    if (!data.ok) {
      errorMessage.value = data.message
      return
    }
    await refreshAfterAction(data.message)
  } catch (error) {
    fail(error)
  }
}

async function onOriginalReceipt(mealId: number) {
  const receipt = window.prompt('请输入原司机送达回执', '原司机回执迟到，餐已交本人')
  if (!receipt) return
  try {
    const data = await recordOriginalReceipt(mealId, receipt)
    if (!data.ok) {
      errorMessage.value = data.message
      return
    }
    await refreshAfterAction(data.message)
  } catch (error) {
    fail(error)
  }
}

async function onReassign(mealId: number) {
  if (!riderId.value) {
    errorMessage.value = '请先选择配送员'
    return
  }
  try {
    const data = await reassignOpenRider(riderId.value, mealId)
    if (!data.ok) {
      errorMessage.value = `${data.message}${data.释放入口 ? `；释放入口：${data.释放入口.join('，')}` : ''}`
      return
    }
    await refreshAfterAction(data.message)
  } catch (error) {
    fail(error)
  }
}

async function loadArchive() {
  errorMessage.value = ''
  try {
    const data = await fetchReliefArchive(archivePeriod.value, archiveArea.value || undefined)
    archiveQueried.value = true
    if (!data.ok) {
      errorMessage.value = data.message
      archiveItems.value = []
      return
    }
    archiveItems.value = data.items
  } catch (error) {
    fail(error)
  }
}

async function loadVerification() {
  if (!carePlanId.value) return
  errorMessage.value = ''
  try {
    verification.value = await fetchCarePlanVerification(carePlanId.value)
    if (!verification.value.ok) errorMessage.value = verification.value.message
  } catch (error) {
    fail(error)
  }
}

async function onRequestVisit() {
  if (!carePlanId.value) return
  try {
    const data = await requestHomeVerification(carePlanId.value, '护理员-张')
    notice.value = data.message
    await loadVerification()
  } catch (error) {
    fail(error)
  }
}

onMounted(async () => {
  try {
    riders.value = await fetchRiders()
    if (riders.value.length) riderId.value = Number(riders.value[0].id)
    await loadCandidates()
  } catch (error) {
    fail(error)
  }
})
</script>

<style scoped>
.relief-filter {
  align-items: flex-end;
  flex-wrap: wrap;
  gap: 12px;
}
.relief-sub {
  margin: 20px 0 8px;
  font-size: 15px;
}
</style>
