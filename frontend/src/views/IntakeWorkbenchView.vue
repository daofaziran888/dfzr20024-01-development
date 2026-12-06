<template>
  <section class="page iw-page" data-testid="intake-workbench" data-module="intake">
    <header class="page-head">
      <div>
        <h2>修复接收工作台</h2>
        <p class="page-desc">
          报告人选中一笔已确认损坏记录开具带受理范围的修复接收单；视图按古籍与损坏种类排列页段，
          展开已派工项可查看报告来源、关联工单与剩余页，并直达修复工序接单列表。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn" to="/repair-tasks" data-testid="goto-repair-tasks">修复工序接单页</RouterLink>
        <button class="btn" type="button" data-testid="load-demo" :disabled="demoLoading" @click="loadDemo">
          {{ demoLoading ? '载入中…' : '载入 BK-0001 示例场景' }}
        </button>
        <button class="btn primary" type="button" data-testid="open-intake-create" @click="openCreate">
          发起修复接收
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card"><span class="stat-label">修复接收单</span><strong class="stat-value">{{ summary.orders ?? 0 }}</strong></article>
      <article class="stat-card"><span class="stat-label">待受理页</span><strong class="stat-value">{{ summary.pending_pages ?? 0 }}</strong></article>
      <article class="stat-card"><span class="stat-label">待领取工单</span><strong class="stat-value">{{ summary.pending_claim_tasks ?? 0 }}</strong></article>
      <article class="stat-card"><span class="stat-label">已开工工单</span><strong class="stat-value">{{ summary.started_tasks ?? 0 }}</strong></article>
    </div>

    <form class="filter-bar iw-filter" @submit.prevent="reload">
      <label class="filter-item">
        <span>古籍编号</span>
        <input v-model="bookFilter" list="iw-book-options" data-testid="filter-book" placeholder="如 BK-0001" />
        <datalist id="iw-book-options">
          <option v-for="book in bookOptions" :key="book" :value="book"></option>
        </datalist>
      </label>
      <label class="filter-item">
        <span>损坏种类</span>
        <input v-model="kindFilter" data-testid="filter-kind" placeholder="如 虫蛀 / 封面脱落" />
      </label>
      <button class="btn primary" type="submit" data-testid="query-workbench">查询</button>
      <button class="btn ghost" type="button" data-testid="reset-workbench-filter" @click="resetFilters">重置</button>
      <button class="btn ghost" type="button" data-testid="refresh-workbench" @click="reload">刷新</button>
    </form>

    <p v-if="errorMessage" class="error-text iw-error" role="alert" data-testid="workbench-error">
      {{ errorMessage }}
      <button class="link" type="button" @click="reload">重试</button>
    </p>
    <p v-else-if="loading" class="iw-loading" role="status">正在汇总受理页段…</p>

    <div v-if="notice" class="iw-notice" data-testid="workbench-notice" role="status">
      {{ notice }}
      <button class="link" type="button" @click="notice = ''">知道了</button>
    </div>

    <div v-if="!loading && wb && !wb.groups.length" class="iw-empty" data-testid="workbench-empty">
      <p>当前筛选下还没有已确认损坏报告的受理页段。</p>
      <p>可先在「损坏报告」中确认一笔带页段的记录，或点击右上角「载入 BK-0001 示例场景」演练完整流程。</p>
    </div>

    <section
      v-for="group in wb?.groups ?? []"
      :key="`${group.古籍编号}-${group.损坏种类}`"
      class="iw-group"
      :data-testid="`group-${group.古籍编号}-${group.损坏种类}`"
    >
      <header class="iw-group-head">
        <div class="iw-group-title">
          <h3>{{ group.古籍编号 }} · {{ group.损坏类型 }}</h3>
          <span class="iw-kind-tag">种类：{{ group.损坏种类 }}</span>
        </div>
        <div class="iw-group-badges">
          <span class="iw-badge amber">待受理 {{ group.pending_pages.length }} 页</span>
          <span class="iw-badge blue">已领走 {{ group.occupied_pages.length }} 页</span>
          <span class="iw-badge">来源报告 {{ group.reports.length }} 笔</span>
        </div>
      </header>

      <div class="iw-pages" data-testid="page-strip">
        <span
          v-for="page in group.pages"
          :key="String(page.page)"
          class="iw-chip"
          :class="chipClass(page)"
          :data-testid="`page-chip-${page.page}`"
          :title="chipTitle(page)"
        >
          {{ page.label }}
          <em class="iw-chip-state">{{ page.state }}</em>
        </span>
        <span v-if="!group.pages.length" class="iw-muted">暂无页段</span>
      </div>

      <div class="iw-items">
        <article
          v-for="item in group.items"
          :key="item.order_id"
          class="iw-item"
          :data-testid="`intake-item-${item.order_id}`"
          :data-status="item.status"
        >
          <div class="iw-item-main" @click="toggleItem(item.order_id)">
            <div class="iw-item-head">
              <span class="iw-order-no">{{ item.接收单号 }}</span>
              <span class="iw-badge" :class="item.status === '已派工' ? 'green' : 'amber'">{{ item.status }}</span>
              <span class="iw-scope">受理范围：{{ item.受理范围 }}</span>
              <span class="iw-muted">{{ item.created_at }}</span>
              <span class="iw-expand">{{ expanded[item.order_id] ? '收起 ▲' : '展开 ▼' }}</span>
            </div>
            <div class="iw-item-sub">
              报告来源：
              <span v-for="src in item.报告来源" :key="src.damage_id" class="iw-source-chip"
                    :class="{ withdrawn: !src.active }">
                {{ src.报告编号 }}（{{ src.页段 }}·{{ src.status }}）
              </span>
              <span v-if="!item.报告来源.length" class="iw-muted">—</span>
              <span class="iw-remaining">
                剩余页：
                <strong>{{ formatPageList(item.remaining_pages) }}</strong>
              </span>
            </div>
          </div>

          <div class="iw-item-actions">
            <button
              v-if="item.can_dispatch"
              class="btn primary small"
              type="button"
              :data-testid="`dispatch-${item.order_id}`"
              :disabled="dispatchingId === item.order_id"
              @click.stop="dispatch(item)"
            >
              {{ dispatchingId === item.order_id ? '派工中…' : '派工到接单列表' }}
            </button>
            <RouterLink class="btn small" :to="{ path: '/repair-tasks', query: { order: String(item.接收单号) } }">
              查看接单列表
            </RouterLink>
          </div>

          <div v-if="expanded[item.order_id]" class="iw-detail" data-testid="item-detail">
            <div class="iw-detail-block">
              <h4>报告来源（各笔报告编号与对应页段永久保留）</h4>
              <table class="data-table iw-table">
                <thead>
                  <tr><th>报告编号</th><th>损坏类型</th><th>对应页段</th><th>报告状态</th><th>操作</th></tr>
                </thead>
                <tbody>
                  <tr v-for="src in item.报告来源" :key="src.damage_id" :data-testid="`source-row-${src.damage_id}`">
                    <td>{{ src.报告编号 }}</td>
                    <td>{{ src.损坏类型 }}</td>
                    <td>{{ src.页段 }}</td>
                    <td>
                      <span class="iw-badge" :class="src.active ? 'green' : 'red'">{{ src.status }}</span>
                    </td>
                    <td>
                      <button
                        v-if="src.active"
                        class="link danger"
                        type="button"
                        :data-testid="`withdraw-report-${src.damage_id}`"
                        @click="withdrawReport(src)"
                      >
                        撤回该报告
                      </button>
                      <span v-else class="iw-muted">已撤回，依据保留可查</span>
                    </td>
                  </tr>
                  <tr v-if="!item.报告来源.length">
                    <td colspan="5" class="empty-state">该接收单暂无关联报告来源</td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div class="iw-detail-block">
              <h4>派工工单（关联修复工序接单列表）</h4>
              <table class="data-table iw-table">
                <thead>
                  <tr><th>工单编号</th><th>页段</th><th>状态</th><th>修复师</th><th>开工时间</th><th>操作</th></tr>
                </thead>
                <tbody>
                  <tr v-for="task in item.tasks" :key="task.id" :data-testid="`order-task-${task.id}`">
                    <td>{{ task.工单编号 }}</td>
                    <td>{{ task.页段 }}</td>
                    <td><span class="iw-badge" :class="taskStatusClass(task.status)">{{ task.status }}</span></td>
                    <td>{{ task.修复师 || '—' }}</td>
                    <td>{{ task.started_at || '—' }}</td>
                    <td>
                      <RouterLink class="link" :to="{ path: '/repair-tasks', query: { task: String(task.id) } }">
                        {{ task.status === '待领取' ? '去领取/开工' : '查看处理' }}
                      </RouterLink>
                    </td>
                  </tr>
                  <tr v-if="!item.tasks.length">
                    <td colspan="6" class="empty-state">
                      尚未派工；派工后将按未被同类工单占用的剩余页段生成可领取工单
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div v-if="item.overlap_links?.length" class="iw-detail-block">
              <h4>已领走页段关联（不重复发出同类工单）</h4>
              <ul class="iw-links">
                <li v-for="(link, idx) in item.overlap_links" :key="`${link.task_id}-${link.page}-${idx}`">
                  第 {{ typeof link.page === 'number' ? `${link.page} 页` : link.page }}
                  已由工单 <RouterLink class="link" :to="{ path: '/repair-tasks', query: { task: String(link.task_id) } }">{{ link.工单编号 }}</RouterLink>
                  （{{ link.修复师 || '未指派' }} · {{ link.status }}）占用，来源 {{ link.报告编号 }}；
                  本接收单不再为该页发出第二份可开工同类工单。
                </li>
              </ul>
            </div>

            <div class="iw-detail-block">
              <h4>剩余页与派工计划</h4>
              <div class="iw-plan">
                <span class="iw-muted">当前可派工段：</span>
                <span v-for="seg in item.dispatch_plan?.free_segments ?? []" :key="seg.label" class="iw-chip amber">{{ seg.label }}</span>
                <span v-if="!(item.dispatch_plan?.free_segments?.length)" class="iw-muted">无新增页段（受理范围均已被在修工单覆盖）</span>
              </div>
            </div>
          </div>
        </article>
      </div>
    </section>

    <footer class="page-foot">
      <span>工作台数据来自损坏报告、修复接收单与页段工单的实时聚合</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>

    <!-- 发起接收 / 接收单回执 -->
    <div v-if="showCreate" class="modal-backdrop" data-testid="intake-create-modal" @click.self="closeCreate">
      <div class="modal iw-modal">
        <template v-if="!receipt">
          <h3>发起修复接收</h3>
          <p class="iw-modal-desc">选择一笔「已确认」损坏记录，系统将按其古籍与损坏页段开具修复接收单。</p>
          <label class="create-field">
            <span>已确认损坏记录 *</span>
            <select v-model="selectedDamageId" data-testid="select-damage" class="iw-select">
              <option value="" disabled>请选择损坏报告</option>
              <option v-for="r in damageOptions" :key="r.id" :value="r.id">
                {{ r.报告编号 ?? `损坏记录#${r.id}` }}｜{{ r.古籍编号 }}｜{{ r.损坏类型 }}｜{{ r.页段 || '未标注页段' }}
              </option>
            </select>
          </label>
          <div v-if="selectedDamage" class="iw-damage-preview" data-testid="selected-damage-preview">
            <div><span>报告编号：</span><strong>{{ selectedDamage.报告编号 }}</strong></div>
            <div><span>古籍：</span>{{ selectedDamage.古籍编号 }}</div>
            <div><span>损坏种类：</span>{{ selectedDamage.损坏种类 || selectedDamage.损坏类型 }}</div>
            <div><span>对应页段：</span><strong>{{ selectedDamage.页段 || '整册' }}</strong></div>
          </div>
          <label class="create-field">
            <span>报告人</span>
            <input v-model="applicant" data-testid="create-applicant" placeholder="发起接收的报告人" />
          </label>
          <label class="create-field">
            <span>申请幂等键 / 申请编号（网络中断重试时保持不变）</span>
            <input v-model="idempotencyKey" data-testid="create-idempotency-key" />
          </label>
          <p class="iw-hint">同一原报告与同一申请键重试，将找回同一张修复接收单，不会重复派工。</p>
          <div v-if="formError" class="error-text" data-testid="create-error">{{ formError }}</div>
          <div class="page-actions">
            <button class="btn" type="button" @click="closeCreate">取消</button>
            <button class="btn primary" type="button" data-testid="submit-intake" :disabled="creating || !selectedDamageId" @click="submitCreate">
              {{ creating ? '开具中…' : '取得修复接收单' }}
            </button>
          </div>
        </template>

        <template v-else>
          <h3>修复接收单已开具</h3>
          <div class="iw-receipt" data-testid="intake-receipt">
            <p v-if="receipt.idempotent_replay" class="iw-replay">网络重试命中：已找回原申请的同一张接收单，未重复派工。</p>
            <dl>
              <dt>接收单号</dt><dd data-testid="receipt-order-no">{{ receipt.order?.接收单号 ?? receipt.接收单?.接收单号 ?? '—' }}</dd>
              <dt>申请编号</dt><dd>{{ receipt.order?.申请编号 ?? '—' }}</dd>
              <dt>报告来源</dt><dd>{{ receipt.order?.报告编号 }}</dd>
              <dt>古籍编号</dt><dd>{{ receipt.order?.古籍编号 }}</dd>
              <dt>损坏种类</dt><dd>{{ receipt.order?.损坏种类 }}（{{ receipt.order?.损坏类型 }}）</dd>
              <dt>受理范围</dt><dd class="iw-scope-strong" data-testid="receipt-scope">{{ receipt.order?.受理范围 }}</dd>
            </dl>
          </div>
          <div v-if="formError" class="error-text">{{ formError }}</div>
          <div class="page-actions">
            <button class="btn" type="button" @click="closeCreate">关闭</button>
            <button
              class="btn primary"
              type="button"
              data-testid="receipt-dispatch"
              :disabled="dispatchingReceipt"
              @click="dispatchReceipt"
            >
              {{ dispatchingReceipt ? '派工中…' : '立即派工到接单列表' }}
            </button>
          </div>
        </template>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

import { runAction } from '@/api/backend-service'
import { intakeApi, type Workbench } from '@/api/intake'

const loading = ref(false)
const demoLoading = ref(false)
const errorMessage = ref('')
const notice = ref('')
const bookFilter = ref('')
const kindFilter = ref('')
const wb = ref<Workbench | null>(null)

const expanded = ref<Record<number, boolean>>({})
const dispatchingId = ref<number | null>(null)

const showCreate = ref(false)
const creating = ref(false)
const dispatchingReceipt = ref(false)
const damageOptions = ref<Array<Record<string, any>>>([])
const selectedDamageId = ref<number | ''>('')
const applicant = ref('')
const idempotencyKey = ref('')
const formError = ref('')
const receipt = ref<Record<string, any> | null>(null)

const summary = computed(() => wb.value?.summary ?? {})
const bookOptions = computed(() => {
  const fromWb = wb.value?.books ?? []
  return Array.from(new Set([...fromWb, ...(damageOptions.value.map((r) => String(r.古籍编号 ?? '')).filter(Boolean))]))
})
const selectedDamage = computed(() =>
  damageOptions.value.find((r) => r.id === selectedDamageId.value) ?? null,
)

function chipClass(page: any): string {
  if (page.state?.includes('依据失效') || page.state?.includes('撤回')) return 'red'
  if (page.occupied && page.state?.includes('开工')) return 'blue'
  if (page.occupied) return 'green'
  return 'amber'
}

function chipTitle(page: any): string {
  const sources = (page.sources ?? [])
    .map((s: any) => `${s.报告编号}(${s.页段},${s.status})`)
    .join('；')
  const tasks = (page.tasks ?? [])
    .map((t: any) => `${t.工单编号}:${t.status}${t.修复师 ? `/${t.修复师}` : ''}`)
    .join('；')
  return `${page.label}｜状态：${page.state}${sources ? `｜报告来源：${sources}` : ''}${tasks ? `｜工单：${tasks}` : ''}`
}

function taskStatusClass(status: string): string {
  if (status === '已开工' || status === '已完成') return 'green'
  if (status === '已领取') return 'blue'
  if (status === '已取消') return 'red'
  return 'amber'
}

function formatPageList(pages: Array<number | string> | null | undefined): string {
  if (!pages || !pages.length) return '无（已全部进入工单）'
  return pages.map((p) => (typeof p === 'number' ? `${p}页` : String(p))).join('、')
}

function toggleItem(orderId: number) {
  expanded.value[orderId] = !expanded.value[orderId]
}

function resetFilters() {
  bookFilter.value = ''
  kindFilter.value = ''
  void reload()
}

async function reload() {
  loading.value = true
  errorMessage.value = ''
  try {
    wb.value = await intakeApi.workbench(bookFilter.value.trim() || undefined, kindFilter.value.trim() || undefined)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '工作台读取失败'
  } finally {
    loading.value = false
  }
}

async function loadDamageOptions() {
  try {
    const data = await intakeApi.confirmedDamage(bookFilter.value.trim() || undefined)
    damageOptions.value = data.items ?? []
  } catch {
    damageOptions.value = []
  }
}

function openCreate() {
  formError.value = ''
  receipt.value = null
  selectedDamageId.value = ''
  applicant.value = ''
  idempotencyKey.value = `WEB-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
  showCreate.value = true
  void loadDamageOptions()
}

function closeCreate() {
  showCreate.value = false
  receipt.value = null
  formError.value = ''
}

async function submitCreate() {
  if (!selectedDamageId.value) return
  creating.value = true
  formError.value = ''
  try {
    const result = await intakeApi.createOrder({
      damage_id: Number(selectedDamageId.value),
      报告人: applicant.value.trim(),
      idempotency_key: idempotencyKey.value.trim(),
    })
    if (!result.ok) {
      formError.value = result.message || '发起修复接收失败'
      return
    }
    receipt.value = result
    if (result.order?.id) expanded.value[result.order.id] = true
    await reload()
  } catch (error) {
    formError.value = error instanceof Error ? error.message : '发起修复接收失败'
  } finally {
    creating.value = false
  }
}

async function dispatch(item: Record<string, any>) {
  dispatchingId.value = item.order_id as number
  errorMessage.value = ''
  try {
    const result = await intakeApi.dispatchOrder(item.order_id)
    if (!result.ok) {
      errorMessage.value = result.message || '派工失败'
      return
    }
    notice.value = result.message || '派工完成'
    expanded.value[item.order_id] = true
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '派工失败'
  } finally {
    dispatchingId.value = null
  }
}

async function dispatchReceipt() {
  const orderId = receipt.value?.order?.id
  if (!orderId) return
  dispatchingReceipt.value = true
  formError.value = ''
  try {
    const result = await intakeApi.dispatchOrder(orderId)
    if (!result.ok) {
      formError.value = result.message || '派工失败'
      return
    }
    notice.value = result.message || '派工完成'
    closeCreate()
    await reload()
  } catch (error) {
    formError.value = error instanceof Error ? error.message : '派工失败'
  } finally {
    dispatchingReceipt.value = false
  }
}

async function withdrawReport(src: Record<string, any>) {
  const ok = window.confirm(`确认撤回损坏报告 ${src.报告编号}（${src.页段}）？\n撤回后报告编号与页段仍保留；仍有其他有效报告覆盖的页段不会失去依据。`)
  if (!ok) return
  errorMessage.value = ''
  try {
    const result = await runAction('damage', Number(src.damage_id), '撤回记录')
    if (!result.ok) {
      errorMessage.value = result.message || '撤回失败'
      return
    }
    notice.value = `报告 ${src.报告编号} 已撤回，工作台已按剩余有效报告重新计算页段依据`
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '撤回失败'
  }
}

async function loadDemo() {
  demoLoading.value = true
  errorMessage.value = ''
  try {
    const result = await intakeApi.loadDemo(false)
    if (!result.ok) {
      errorMessage.value = result.message || '示例场景载入失败'
      return
    }
    bookFilter.value = 'BK-0001'
    kindFilter.value = ''
    notice.value = result.message || '示例场景已载入'
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '示例场景载入失败'
  } finally {
    demoLoading.value = false
  }
}

onMounted(reload)
</script>
