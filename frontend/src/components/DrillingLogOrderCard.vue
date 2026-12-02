<template>
  <div v-if="data" class="log-order-card" data-testid="drilling-log-order-card">
    <h4>原补录工单关联</h4>
    <div v-if="data.order" class="card-body">
      <p class="card-line">
        <span class="k">工单编号</span>
        <strong>{{ data.order['工单编号'] }}</strong>
        <span class="tag" :class="stateClass(data.order.status)">{{ data.order.status }}</span>
      </p>
      <p class="card-line">
        <span class="k">孔 / 回次</span>
        {{ data.order['钻孔编号'] }} · {{ data.order['回次名称'] }}
      </p>
      <p class="card-line">
        <span class="k">领取人</span>{{ data.order['领取人'] || '—' }}
        <span class="sep">｜</span>
        <span class="k">接手人</span>{{ data.order['接手人'] || '—' }}
      </p>
      <p v-if="data.order.completion" class="card-line credential">
        <span class="k">验收凭据</span>
        <strong>{{ data.order.completion['credential_no'] }}</strong>
        <span class="muted">（完工号 {{ data.order.completion['completion_no'] }}，
          采用日志 {{ data.order.completion['log_no'] }}）</span>
      </p>
      <p v-if="data.order.correction" class="card-line">
        <span class="k">仪表更正</span>
        {{ data.order.correction['更正编号'] }} · {{ data.order.correction['复核状态'] }}
        <span class="muted">（{{ data.order.correction['差异说明'] }}）</span>
      </p>
      <p v-if="data.order.correction_warning" class="warn">{{ data.order.correction_warning }}</p>
      <button class="btn primary" type="button" data-testid="open-original-order"
              @click="openOrder(data.order.id)">
        从日志详情打开原工单接手 / 办理
      </button>
    </div>
    <p v-else class="muted">该回次暂无补录工作单；如存在回次缺口，请在钻孔记录视图派单。</p>
  </div>
  <div v-else-if="error" class="log-order-card">
    <p class="warn">{{ error }}</p>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { scenarioApi } from '@/api/scenario'

const props = defineProps<{ logId: number | string }>()
const router = useRouter()
const data = ref<any>(null)
const error = ref('')

async function load() {
  data.value = null
  error.value = ''
  try {
    data.value = await scenarioApi.originalOrder(props.logId)
  } catch (e) {
    error.value = e instanceof Error ? e.message : '原工单查询失败'
  }
}

function openOrder(orderId: number) {
  void router.push({ path: '/supplement_order', query: { orderId: String(orderId) } })
}

function stateClass(status: string) {
  if (status === '已验收') return 'tag-ok'
  if (status === '已挂起') return 'tag-warn'
  if (status === '已接手' || status === '已交接') return 'tag-info'
  return 'tag-warn'
}

onMounted(load)
watch(() => props.logId, load)
</script>

<style scoped>
.log-order-card { margin: 12px 0; padding: 10px 12px; background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 6px; }
.log-order-card h4 { margin: 0 0 8px; font-size: 13px; color: #166534; }
.card-body { display: flex; flex-direction: column; gap: 4px; }
.card-line { margin: 0; font-size: 12.5px; color: #1f2937; display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.k { color: #64748b; }
.sep { color: #cbd5e1; }
.muted { color: #64748b; font-size: 12px; }
.credential strong { color: #166534; font-family: ui-monospace, monospace; }
.warn { color: #92400e; font-size: 12px; margin: 4px 0; }
.tag { display: inline-block; padding: 1px 8px; border-radius: 10px; font-size: 11px; font-weight: 600; }
.tag-ok { background: #dcfce7; color: #166534; }
.tag-warn { background: #fef3c7; color: #92400e; }
.tag-info { background: #dbeafe; color: #1e40af; }
.btn.primary { background: var(--brand, #175849); border-color: var(--brand, #175849); color: #fff; margin-top: 6px; }
</style>
