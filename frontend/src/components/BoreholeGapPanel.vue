<template>
  <section class="gap-panel" data-testid="borehole-gap-panel">
    <header class="gap-head">
      <div>
        <h3>回次缺口与补录联动</h3>
        <p class="gap-sub">
          钻孔资料视图按已验收回次核对缺口；待补回次关联补录工作单，验收凭据与回次放行独立送达。
        </p>
      </div>
      <button class="btn" type="button" data-testid="gap-refresh" @click="load">刷新台账</button>
    </header>

    <p v-if="error" class="gap-error" role="alert">{{ error }}</p>
    <p v-if="loading" class="gap-loading">正在读取回次台账…</p>

    <div v-for="m in materials" :key="m.borehole_id" class="bh-gap-card" :data-testid="`gap-materials-${m.borehole_id}`">
      <div class="bh-gap-title">
        <strong>{{ m.borehole_id }}</strong>
        <span class="bh-name">{{ m.borehole?.['所属项目'] || '—' }}</span>
        <span class="chip" :class="m.summary.pending_gaps ? 'chip-warn' : 'chip-ok'">
          待补缺口 {{ m.summary.pending_gaps }}
        </span>
        <span class="chip chip-info">已验收 {{ m.summary.accepted_runs }}/{{ m.summary.run_total }}</span>
        <span v-if="m.summary.release_pending" class="chip chip-warn">放行待送达 {{ m.summary.release_pending }}</span>
        <span v-if="m.borehole?.status === '已终孔'" class="chip chip-ok">已终孔 {{ m.borehole?.final_receipt_no }}</span>
      </div>

      <table class="gap-table">
        <thead>
          <tr><th>回次</th><th>缺口状态</th><th>采用日志 / 验收凭据</th><th>补录工单</th><th>放行</th><th>操作</th></tr>
        </thead>
        <tbody>
          <tr v-for="r in m.runs" :key="r.run_no" :data-testid="`gap-run-${m.borehole_id}-${r.run_no}`">
            <td>{{ r.回次名称 }}</td>
            <td><span class="tag" :class="stateClass(r.gap_state)">{{ r.gap_state }}</span></td>
            <td class="mono">
              <template v-if="r.accepted">
                {{ r.accepted_log?.['日志编号'] || r.accepted_log_id }}
                <br /><small>凭据 {{ r.credential_no || '—' }}</small>
              </template>
              <span v-else class="muted">尚未验收</span>
            </td>
            <td>
              <button v-if="r.order" class="link" type="button"
                      :data-testid="`gap-open-order-${r.order.id}`"
                      @click="openOrder(r.order.id)">
                {{ r.order['工单编号'] }}（{{ r.order.status }}）
              </button>
              <span v-else class="muted">未派单</span>
            </td>
            <td>
              <span v-if="r.release" :class="r.release.status === '已送达' ? 'tag tag-ok' : 'tag tag-warn'">
                {{ r.release.status }}
              </span>
              <span v-else class="muted">—</span>
            </td>
            <td class="row-ops">
              <button v-if="r.order" class="btn mini" type="button"
                      :data-testid="`gap-go-order-${r.order.id}`"
                      @click="openOrder(r.order.id)">打开原工单</button>
              <button v-if="r.release && r.release.status !== '已送达'" class="btn mini" type="button"
                      :data-testid="`gap-deliver-${r.release.id}`"
                      @click="deliver(r.release.id, m.borehole_id)">送达放行</button>
              <button v-if="m.borehole_id === 'BH64'" class="btn mini primary" type="button"
                      data-testid="gap-final-hole" @click="submitFinal(m)">提交原终孔申请</button>
            </td>
          </tr>
        </tbody>
      </table>

      <div v-if="finalResult" class="final-box" :class="finalResult.ok ? 'final-ok' : 'final-block'">
        <template v-if="finalResult.ok">
          <strong>终孔回执 {{ finalResult.receipt?.['回执编号'] }}（{{ finalResult.replayed ? '幂等重试' : '新签发' }}）</strong>
          <p>{{ finalResult.message }}</p>
          <p v-if="finalResult.receipt?.['更正仍待复核']" class="warn-line">
            仪表更正仍待复核：{{ (finalResult.receipt['待复核更正'] || []).join('、') }}；回执采用日志已冻结。
          </p>
        </template>
        <template v-else>
          <strong>终孔被拦截（{{ finalResult.code }}）</strong>
          <p>{{ finalResult.message }}</p>
          <ul v-if="finalResult.blocked_runs">
            <li v-for="b in finalResult.blocked_runs" :key="b.run_no">{{ b.message }}</li>
          </ul>
        </template>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { scenarioApi } from '@/api/scenario'

const router = useRouter()
const materials = ref<any[]>([])
const loading = ref(false)
const error = ref('')
const finalResult = ref<any>(null)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [bh64, bh65] = await Promise.all([
      scenarioApi.materials('BH64'),
      scenarioApi.materials('BH65'),
    ])
    materials.value = [bh64, bh65]
  } catch (e) {
    error.value = e instanceof Error ? e.message : '回次台账读取失败'
  } finally {
    loading.value = false
  }
}

function openOrder(orderId: number) {
  void router.push({ path: '/supplement_order', query: { orderId: String(orderId) } })
}

async function deliver(releaseId: number, bh: string) {
  try {
    const res = await scenarioApi.deliverRelease(releaseId)
    if (!res.ok) error.value = res.message || '放行送达失败'
    await load()
    void bh
  } catch (e) {
    error.value = e instanceof Error ? e.message : '放行送达失败'
  }
}

async function submitFinal(m: any) {
  finalResult.value = null
  const app = (m.applications || [])[0]
  const payload: Record<string, unknown> = { actor: '班长' }
  if (app) {
    payload.application_no = app['申请编号']
    payload.idempotency_key = app['幂等键']
  }
  try {
    finalResult.value = await scenarioApi.finalHole(m.borehole_id, payload)
    await load()
  } catch (e) {
    error.value = e instanceof Error ? e.message : '终孔提交失败'
  }
}

function stateClass(state: string) {
  if (state === '已补齐') return 'tag-ok'
  if (state === '已验收待放行') return 'tag-info'
  if (state === '挂起待核') return 'tag-warn'
  return 'tag-warn'
}

onMounted(load)
</script>

<style scoped>
.gap-panel { margin: 12px 0; padding: 12px 16px; background: #fff; border: 1px solid var(--border-color, #d8dee6); border-radius: 8px; }
.gap-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.gap-head h3 { margin: 0 0 4px; font-size: 15px; }
.gap-sub { margin: 0; font-size: 12px; color: var(--muted, #64748b); max-width: 720px; }
.gap-error { color: #b42318; font-size: 13px; }
.gap-loading { font-size: 13px; color: #64748b; }
.bh-gap-card { margin-top: 12px; border: 1px solid #e2e8f0; border-radius: 8px; padding: 10px 12px; background: #f8fafc; }
.bh-gap-title { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 8px; font-size: 13px; }
.bh-name { color: #64748b; }
.chip { padding: 1px 8px; border-radius: 10px; font-size: 11px; font-weight: 600; background: #e5e7eb; color: #374151; }
.chip-ok { background: #dcfce7; color: #166534; }
.chip-warn { background: #fef3c7; color: #92400e; }
.chip-info { background: #dbeafe; color: #1e40af; }
.gap-table { width: 100%; border-collapse: collapse; background: #fff; }
.gap-table th, .gap-table td { border: 1px solid #e2e8f0; padding: 6px 8px; font-size: 12px; text-align: left; vertical-align: top; }
.gap-table th { background: #f1f5f9; }
.mono { font-family: ui-monospace, monospace; font-size: 12px; }
.muted { color: #94a3b8; }
.tag { display: inline-block; padding: 1px 8px; border-radius: 10px; font-size: 11px; font-weight: 600; white-space: nowrap; }
.tag-ok { background: #dcfce7; color: #166534; }
.tag-warn { background: #fef3c7; color: #92400e; }
.tag-info { background: #dbeafe; color: #1e40af; }
.row-ops { display: flex; gap: 6px; flex-wrap: wrap; }
.btn.mini { padding: 3px 8px; font-size: 12px; }
.link { border: none; background: none; color: var(--brand, #175849); cursor: pointer; padding: 0; font-size: 12px; text-align: left; }
.final-box { margin-top: 10px; padding: 10px 12px; border-radius: 6px; font-size: 13px; }
.final-ok { background: #f0fdf4; border: 1px solid #bbf7d0; }
.final-block { background: #fef2f2; border: 1px solid #fecaca; }
.final-box p { margin: 4px 0 0; }
.warn-line { color: #92400e; }
.final-box ul { margin: 6px 0 0; padding-left: 18px; }
</style>
