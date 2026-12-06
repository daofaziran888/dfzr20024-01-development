<template>
  <section class="page rt-page" data-testid="repair-tasks-page" data-module="repair-tasks">
    <header class="page-head">
      <div>
        <h2>修复工序 · 页段接单</h2>
        <p class="page-desc">
          按修复接收单领取待修页段并录入实际开工；开工记录只增不改。报告撤回后失去依据的页段
          将被拦截登记结果，须先完成实物复核；仍有其他报告依据的页段可由修复师继续处理。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn" to="/intake" data-testid="goto-intake">返回接收工作台</RouterLink>
        <button class="btn ghost" type="button" data-testid="refresh-tasks" @click="reload">刷新列表</button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card"><span class="stat-label">待领取</span><strong class="stat-value">{{ counts.待领取 }}</strong></article>
      <article class="stat-card"><span class="stat-label">已领取</span><strong class="stat-value">{{ counts.已领取 }}</strong></article>
      <article class="stat-card"><span class="stat-label">已开工</span><strong class="stat-value">{{ counts.已开工 }}</strong></article>
      <article class="stat-card"><span class="stat-label">已完成</span><strong class="stat-value">{{ counts.已完成 }}</strong></article>
    </div>

    <form class="filter-bar" @submit.prevent="reload">
      <label class="filter-item">
        <span>状态</span>
        <select v-model="filters.status" data-testid="filter-task-status" class="iw-select">
          <option value="">全部状态</option>
          <option v-for="st in STATUS_OPTIONS" :key="st" :value="st">{{ st }}</option>
        </select>
      </label>
      <label class="filter-item">
        <span>古籍编号</span>
        <input v-model="filters.book" data-testid="filter-task-book" placeholder="如 BK-0001" />
      </label>
      <label class="filter-item">
        <span>接收单号 / 申请编号</span>
        <input v-model="filters.order" data-testid="filter-task-order" placeholder="如 JS-2026-0003" />
      </label>
      <label class="filter-item">
        <span>修复师</span>
        <input v-model="filters.master" data-testid="filter-task-master" placeholder="如 甲师傅" />
      </label>
      <button class="btn primary" type="submit" data-testid="query-tasks">查询</button>
      <button class="btn ghost" type="button" @click="resetFilters">重置</button>
    </form>

    <p v-if="errorMessage" class="error-text" role="alert" data-testid="tasks-error">{{ errorMessage }}</p>
    <p v-else-if="loading" class="iw-loading" role="status">正在读取接单列表…</p>

    <div class="table-scroll">
      <table class="data-table" data-testid="task-table">
        <thead>
          <tr>
            <th>工单编号</th><th>修复接收单</th><th>报告来源</th><th>古籍编号</th>
            <th>损坏种类</th><th>页段</th><th>状态</th><th>修复师</th><th>开工时间</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="task in tasks" :key="task.id" :data-testid="`task-row-${task.id}`" :data-status="task.status">
            <td class="rt-mono">{{ task.工单编号 }}</td>
            <td>{{ task.接收单号 }}</td>
            <td>{{ task.报告编号 }}</td>
            <td>{{ task.古籍编号 }}</td>
            <td>{{ task.损坏类型 || task.损坏种类 }}</td>
            <td>{{ task.页段 }}</td>
            <td><span class="iw-badge" :class="statusClass(task.status)">{{ task.status }}</span></td>
            <td>{{ task.修复师 || '—' }}</td>
            <td>{{ task.started_at || '—' }}</td>
            <td class="row-actions">
              <button class="link" type="button" :data-testid="`open-task-${task.id}`" @click="openTask(task.id)">
                {{ task.status === '待领取' ? '领取并开工' : '详情/登记结果' }}
              </button>
            </td>
          </tr>
          <tr v-if="!tasks.length">
            <td colspan="10" class="empty-state">暂无页段工单；请先在修复接收工作台对接收单执行派工。</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 工单处理抽屉式弹窗 -->
    <div v-if="detail" class="modal-backdrop" data-testid="task-detail-modal" @click.self="closeDetail">
      <div class="modal iw-modal rt-modal">
        <header class="rt-detail-head">
          <div>
            <h3>{{ detail.task.工单编号 }} <span class="iw-badge" :class="statusClass(detail.task.status)">{{ detail.task.status }}</span></h3>
            <p class="iw-muted">{{ detail.task.古籍编号 }} · {{ detail.task.损坏类型 }} · 页段 {{ detail.task.页段 }}</p>
          </div>
          <button class="btn ghost" type="button" data-testid="close-task-detail" @click="closeDetail">关闭</button>
        </header>

        <div v-if="detailLoading" class="iw-loading">加载工单详情…</div>
        <template v-else>
          <!-- 依据判定 -->
          <section class="rt-block" data-testid="readiness-panel">
            <h4>报告依据与登记资格</h4>
            <p class="rt-readiness-msg" :class="{ blocked: detail.task.readiness?.blocked_pages?.length }" data-testid="readiness-message">
              {{ detail.task.readiness?.message }}
            </p>
            <div class="rt-basis-grid">
              <div v-for="basis in detail.task.readiness?.page_basis ?? []" :key="String(basis.page)" class="rt-basis-card"
                   :class="{ blocked: !basis.allowed }" :data-testid="`basis-page-${basis.page}`">
                <strong>第 {{ typeof basis.page === 'number' ? `${basis.page} 页` : basis.page }}</strong>
                <span v-if="basis.report_basis" class="iw-badge green">有报告依据</span>
                <span v-else-if="basis.reinspection_passed" class="iw-badge green">实物复核通过</span>
                <span v-else class="iw-badge red">失去依据</span>
                <small v-for="src in basis.reports" :key="src.damage_id" class="rt-src">
                  {{ src.报告编号 }}（{{ src.status }}·{{ src.页段 }}）
                </small>
                <small v-if="!basis.reports.length && !basis.reinspection_passed" class="rt-src danger-text">
                  原报告已撤回且无其他有效报告覆盖，须等实物复核
                </small>
              </div>
            </div>
            <button class="btn" type="button" data-testid="toggle-reinspect" @click="showReinspect = !showReinspect">
              {{ showReinspect ? '收起实物复核' : '提交实物复核' }}
            </button>
            <form v-if="showReinspect" class="rt-form" @submit.prevent="submitReinspect">
              <label class="create-field">
                <span>复核页段（默认阻断页）</span>
                <div class="rt-checks">
                  <label v-for="key in detail.task.page_keys" :key="String(key)" class="rt-check">
                    <input type="checkbox" :value="key" v-model="reinspectPages" /> {{ typeof key === 'number' ? `${key}页` : key }}
                  </label>
                </div>
              </label>
              <label class="create-field">
                <span>复核人</span>
                <input v-model="reinspectInspector" data-testid="reinspect-inspector" placeholder="如 赵研究员" />
              </label>
              <label class="create-field">
                <span>复核结论</span>
                <textarea v-model="reinspectConclusion" rows="2" data-testid="reinspect-conclusion"
                          placeholder="如：实物复核确认第10、11页虫蛀损伤仍存在，需继续修复"></textarea>
              </label>
              <div v-if="actionError" class="error-text" data-testid="reinspect-error">{{ actionError }}</div>
              <button class="btn primary" type="submit" data-testid="submit-reinspect" :disabled="actionBusy">
                {{ actionBusy ? '提交中…' : '提交复核结论' }}
              </button>
            </form>
          </section>

          <!-- 开工记录（永久可查） -->
          <section class="rt-block" data-testid="start-record-card">
            <h4>实际开工记录（只增不改）</h4>
            <div v-if="detail.task.start_record" class="rt-start-record">
              <p><span>修复师：</span><strong>{{ detail.task.start_record.operator }}</strong></p>
              <p><span>开工时间：</span>{{ detail.task.start_record.at }}</p>
              <p v-if="detail.task.start_record.note"><span>备注：</span>{{ detail.task.start_record.note }}</p>
            </div>
            <p v-else class="iw-muted">尚未录入实际开工。</p>
          </section>

          <!-- 动作区 -->
          <section class="rt-block">
            <h4>工序操作</h4>

            <form v-if="detail.task.status === '待领取'" class="rt-form" @submit.prevent="submitClaim">
              <label class="create-field">
                <span>领取修复师 *</span>
                <input v-model="claimMaster" data-testid="claim-master" placeholder="如 甲师傅" />
              </label>
              <div v-if="actionError" class="error-text" data-testid="claim-error">{{ actionError }}</div>
              <button class="btn primary" type="submit" data-testid="submit-claim" :disabled="actionBusy">领取该页段</button>
            </form>

            <form v-else-if="detail.task.status === '已领取'" class="rt-form" @submit.prevent="submitStart">
              <label class="create-field">
                <span>修复师</span>
                <input v-model="startMaster" data-testid="start-master" />
              </label>
              <label class="create-field">
                <span>实际开工时间</span>
                <input v-model="startTime" data-testid="start-time" placeholder="YYYY-MM-DD HH:mm" />
              </label>
              <label class="create-field">
                <span>开工备注</span>
                <input v-model="startNote" data-testid="start-note" placeholder="开工情况备注" />
              </label>
              <div v-if="actionError" class="error-text" data-testid="start-error">{{ actionError }}</div>
              <button class="btn primary" type="submit" data-testid="submit-start" :disabled="actionBusy">录入实际开工</button>
            </form>

            <form v-else-if="detail.task.status === '已开工' || detail.task.status === '已完成'" class="rt-form" @submit.prevent="submitResult">
              <label class="create-field">
                <span>登记结果的页段</span>
                <div class="rt-checks">
                  <label v-for="key in detail.task.page_keys" :key="String(key)" class="rt-check">
                    <input type="checkbox" :value="key" v-model="resultPages" data-testid="result-page-check" />
                    {{ typeof key === 'number' ? `${key}页` : key }}
                    <em v-if="!pageAllowed(key)" class="danger-text">（当前无依据，需复核）</em>
                  </label>
                </div>
              </label>
              <label class="create-field">
                <span>修复师</span>
                <input v-model="resultOperator" data-testid="result-operator" />
              </label>
              <label class="create-field">
                <span>实际修复结果 *</span>
                <textarea v-model="resultText" rows="3" data-testid="result-text"
                          placeholder="如：虫蛀补洞完成，纸面强度恢复"></textarea>
              </label>
              <label class="rt-check-inline">
                <input type="checkbox" v-model="resultComplete" data-testid="result-complete" />
                本次登记后工单完工
              </label>
              <div v-if="actionError" class="error-text" data-testid="result-error">{{ actionError }}</div>
              <div v-if="actionNotice" class="iw-notice" data-testid="result-notice">{{ actionNotice }}</div>
              <button class="btn primary" type="submit" data-testid="submit-result" :disabled="actionBusy">登记实际修复结果</button>
            </form>

            <p v-else-if="detail.task.status === '已取消'" class="iw-muted">该工单已取消。</p>
          </section>

          <!-- 事件流 -->
          <section class="rt-block">
            <h4>流转与操作记录</h4>
            <ol class="rt-timeline" data-testid="task-events">
              <li v-for="ev in detail.task.events ?? []" :key="ev.id" class="rt-event">
                <span class="rt-event-dot"></span>
                <div>
                  <strong>{{ eventLabel(ev.type) }}</strong>
                  <span class="iw-muted">{{ ev.at }} · {{ ev.actor || '系统' }}</span>
                  <p>{{ ev.detail }}</p>
                </div>
              </li>
              <li v-if="!(detail.task.events?.length)" class="iw-muted">暂无事件</li>
            </ol>
          </section>
        </template>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'

import { intakeApi } from '@/api/intake'

const STATUS_OPTIONS = ['待领取', '已领取', '已开工', '已完成', '已取消']
const EVENT_LABELS: Record<string, string> = {
  task_created: '派工生成',
  task_claimed: '修复师领取',
  task_started: '录入实际开工',
  result_registered: '登记修复结果',
  reinspection_requested: '申请实物复核',
  reinspection_done: '实物复核完成',
  task_completed: '工单完工',
  task_cancelled: '工单取消',
  order_created: '接收单开具',
  order_dispatched: '接收单派工',
  order_withdrawn: '接收单撤回',
}

const route = useRoute()
const loading = ref(false)
const errorMessage = ref('')
const tasks = ref<Array<Record<string, any>>>([])
const filters = ref({ status: '', book: '', order: '', master: '' })

const detail = ref<{ task: Record<string, any> } | null>(null)
const detailLoading = ref(false)
const actionBusy = ref(false)
const actionError = ref('')
const actionNotice = ref('')
const showReinspect = ref(false)

const claimMaster = ref('')
const startMaster = ref('')
const startTime = ref('')
const startNote = ref('')
const resultPages = ref<Array<number | string>>([])
const resultText = ref('')
const resultOperator = ref('')
const resultComplete = ref(false)
const reinspectPages = ref<Array<number | string>>([])
const reinspectInspector = ref('')
const reinspectConclusion = ref('')

const counts = computed(() => {
  const result: Record<string, number> = { 待领取: 0, 已领取: 0, 已开工: 0, 已完成: 0, 已取消: 0 }
  for (const task of tasks.value) result[String(task.status)] = (result[String(task.status)] ?? 0) + 1
  return result
})

function statusClass(status: string): string {
  if (status === '已开工' || status === '已完成') return 'green'
  if (status === '已领取') return 'blue'
  if (status === '已取消') return 'red'
  return 'amber'
}

function eventLabel(type: string): string {
  return EVENT_LABELS[type] ?? type
}

function nowText(): string {
  const d = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

function resetFilters() {
  filters.value = { status: '', book: '', order: '', master: '' }
  void reload()
}

async function reload() {
  loading.value = true
  errorMessage.value = ''
  try {
    const params: Record<string, string> = {}
    if (filters.value.status) params.status = filters.value.status
    if (filters.value.book) params.古籍编号 = filters.value.book.trim()
    if (filters.value.order) params.order_id = filters.value.order.trim()
    if (filters.value.master) params.修复师 = filters.value.master.trim()
    const data = await intakeApi.listTasks(params)
    tasks.value = data.items ?? []
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '工单列表读取失败'
  } finally {
    loading.value = false
  }
}

function pageAllowed(key: number | string): boolean {
  const basis = detail.value?.task?.readiness?.page_basis ?? []
  const hit = basis.find((b: any) => String(b.page) === String(key))
  return Boolean(hit?.allowed)
}

async function openTask(taskId: number | string) {
  detail.value = { task: {} }
  detailLoading.value = true
  actionError.value = ''
  actionNotice.value = ''
  showReinspect.value = false
  try {
    const data = await intakeApi.taskDetail(taskId)
    if (!data.ok) {
      errorMessage.value = data.message || '工单详情读取失败'
      detail.value = null
      return
    }
    detail.value = { task: data.task }
    const task = data.task
    claimMaster.value = task.修复师 || ''
    startMaster.value = task.修复师 || ''
    startTime.value = nowText()
    startNote.value = ''
    resultOperator.value = task.修复师 || ''
    resultText.value = ''
    resultComplete.value = false
    resultPages.value = [...(task.page_keys ?? [])]
    const blocked = task.readiness?.blocked_pages ?? []
    reinspectPages.value = blocked.length ? [...blocked] : [...(task.page_keys ?? [])]
    reinspectInspector.value = task.修复师 || ''
    reinspectConclusion.value = ''
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '工单详情读取失败'
    detail.value = null
  } finally {
    detailLoading.value = false
  }
}

function closeDetail() {
  detail.value = null
  actionError.value = ''
  actionNotice.value = ''
}

async function refreshDetail() {
  if (!detail.value?.task?.id) return
  const id = detail.value.task.id
  const data = await intakeApi.taskDetail(id)
  if (data.ok) detail.value = { task: data.task }
}

async function submitClaim() {
  if (!detail.value) return
  actionBusy.value = true
  actionError.value = ''
  try {
    const data = await intakeApi.claimTask(detail.value.task.id, claimMaster.value.trim())
    if (!data.ok) {
      actionError.value = data.message || '领取失败'
      return
    }
    actionNotice.value = data.message
    await Promise.all([refreshDetail(), reload()])
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : '领取失败'
  } finally {
    actionBusy.value = false
  }
}

async function submitStart() {
  if (!detail.value) return
  actionBusy.value = true
  actionError.value = ''
  try {
    const data = await intakeApi.startTask(detail.value.task.id, {
      修复师: startMaster.value.trim(),
      开工时间: startTime.value.trim() || nowText(),
      备注: startNote.value.trim(),
    })
    if (!data.ok) {
      actionError.value = data.message || '开工登记失败'
      return
    }
    actionNotice.value = data.message
    await Promise.all([refreshDetail(), reload()])
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : '开工登记失败'
  } finally {
    actionBusy.value = false
  }
}

async function submitResult() {
  if (!detail.value) return
  actionBusy.value = true
  actionError.value = ''
  actionNotice.value = ''
  try {
    const data = await intakeApi.registerResult(detail.value.task.id, {
      修复师: resultOperator.value.trim(),
      修复结果: resultText.value.trim(),
      pages: resultPages.value,
      complete: resultComplete.value,
    })
    if (!data.ok) {
      actionError.value = data.message || '结果登记被拒绝'
      await refreshDetail()
      return
    }
    actionNotice.value = data.message || '修复结果已登记'
    resultText.value = ''
    resultComplete.value = false
    await Promise.all([refreshDetail(), reload()])
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : '结果登记失败'
  } finally {
    actionBusy.value = false
  }
}

async function submitReinspect() {
  if (!detail.value) return
  actionBusy.value = true
  actionError.value = ''
  try {
    const data = await intakeApi.reinspect(detail.value.task.id, {
      复核人: reinspectInspector.value.trim(),
      复核结论: reinspectConclusion.value.trim(),
      pages: reinspectPages.value,
    })
    if (!data.ok) {
      actionError.value = data.message || '复核提交失败'
      return
    }
    actionNotice.value = data.message
    showReinspect.value = false
    await Promise.all([refreshDetail(), reload()])
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : '复核提交失败'
  } finally {
    actionBusy.value = false
  }
}

onMounted(async () => {
  const orderQuery = route.query.order
  if (typeof orderQuery === 'string' && orderQuery) filters.value.order = orderQuery
  const bookQuery = route.query.book
  if (typeof bookQuery === 'string' && bookQuery) filters.value.book = bookQuery
  await reload()
  const taskQuery = route.query.task
  if (typeof taskQuery === 'string' && taskQuery) await openTask(taskQuery)
})
</script>
