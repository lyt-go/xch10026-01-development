<template>
  <section class="supplement-page" data-testid="supplement-view">
    <header class="page-head">
      <div>
        <h2>补录工作单 · 回次缺口闭环</h2>
        <p class="page-desc">
          从钻孔资料的具体回次缺口派单，绑定本孔本回次；领取、交班、接手、核对仪表更正、验收唯一实际日志，
          再沿原终孔申请确认终孔。其他孔同号回次不能结单，同一缺口只有一条有效完工。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" type="button" data-testid="wf-reload" :disabled="busy" @click="reload">刷新台账</button>
        <button class="btn primary" type="button" data-testid="wf-reset" :disabled="busy" @click="resetScenario">
          重置 BH64 故事场景
        </button>
      </div>
    </header>

    <p v-if="banner" class="banner" :class="bannerKind === 'err' ? 'banner-err' : 'banner-ok'"
       role="status" data-testid="wf-banner">{{ banner }}</p>

    <!-- ============ 终孔办理 ============ -->
    <section class="panel" data-testid="final-hole-panel">
      <h3>终孔办理（原终孔申请，断线/重复提交幂等）</h3>
      <div class="fh-controls">
        <label class="ctl">
          <span>钻孔入口</span>
          <select v-model="finalBh" data-testid="final-bh-select" @change="finalResult = null">
            <option value="BH64">BH64（第六回次故事孔）</option>
            <option value="BH65">BH65（邻孔 · 同号第六回次）</option>
          </select>
        </label>
        <label class="ctl">
          <span>提交人</span>
          <input v-model="finalActor" data-testid="final-actor" />
        </label>
        <button class="btn primary" type="button" data-testid="final-hole-submit"
                :disabled="busy" @click="submitFinal(false)">提交原终孔申请</button>
        <button class="btn" type="button" data-testid="final-hole-retry"
                :disabled="busy || !lastFinalPayload" @click="submitFinal(true)">
          重试同一请求
        </button>
      </div>
      <p class="hint" data-testid="final-app-info">
        原申请：{{ currentApplication ? `${currentApplication['申请编号']}｜状态 ${currentApplication['申请状态'] || currentApplication.status}` : '该孔暂无原申请，提交时自动建档' }}
        ；幂等键：{{ currentApplication?.['幂等键'] || '—' }}
      </p>

      <div v-if="finalResult" class="fh-result"
           :class="finalResult.ok ? 'fh-ok' : 'fh-block'" data-testid="final-hole-result">
        <template v-if="finalResult.ok">
          <p class="fh-title">
            ✅ 终孔回执 {{ finalResult.receipt?.['回执编号'] }}
            <span class="tag tag-ok">{{ finalResult.replayed ? '幂等重试 · 同一回执' : '新签发' }}</span>
          </p>
          <p>{{ finalResult.message }}</p>
          <div v-if="finalResult.receipt" class="receipt-detail" data-testid="receipt-detail">
            <p><b>实际采用日志核对：</b></p>
            <table class="mini-table">
              <thead><tr><th>回次</th><th>日志</th><th>记录人</th><th>进尺</th><th>验收凭据</th><th>工单</th></tr></thead>
              <tbody>
                <tr v-for="i in finalResult.receipt['采用回次清单']" :key="i.run_no"
                    :data-testid="`receipt-run-${i.run_no}`"
                    :class="{ 'row-highlight': i.run_no === 6 }">
                  <td>{{ i['回次名称'] }}</td>
                  <td class="mono">{{ i['日志编号'] }}#{{ i.log_id }}</td>
                  <td>{{ i['记录人'] }}</td>
                  <td>{{ i['进尺深度'] }}</td>
                  <td class="mono">{{ i['验收凭据'] || '—' }}</td>
                  <td>{{ i['关联工单'] || '常规验收' }}</td>
                </tr>
              </tbody>
            </table>
            <p v-if="finalResult.receipt['更正仍待复核']" class="warn-line" data-testid="receipt-corr-pending">
              ⚠ 仪表更正仍待复核：{{ (finalResult.receipt['待复核更正'] || []).join('、') }}；
              回执已冻结第六回次实际采用的日志，后续更正核准不替换本回执。
            </p>
            <p v-else class="ok-line">仪表更正快照均已核准。</p>
            <details>
              <summary>查看回执冻结声明与更正/放行快照</summary>
              <p class="hint">{{ finalResult.receipt['回执冻结声明'] }}</p>
              <p class="hint">材料口径：{{ finalResult.receipt['材料口径'] }}</p>
              <pre class="json-box">{{ JSON.stringify({
                仪表更正快照: finalResult.receipt['仪表更正快照'],
                放行快照: finalResult.receipt['放行快照'],
              }, null, 2) }}</pre>
            </details>
          </div>
        </template>
        <template v-else>
          <p class="fh-title">⛔ 终孔被拦截：{{ finalResult.code }}</p>
          <p>{{ finalResult.message }}</p>
          <ul v-if="finalResult.blocked_runs">
            <li v-for="b in finalResult.blocked_runs" :key="`${b.run_no}-${b.code}`"
                :data-testid="`blocked-run-${b.run_no}`">
              <span class="tag tag-warn">{{ b.code }}</span> {{ b.message }}
            </li>
          </ul>
          <p class="hint">处理挂起/验收后，点击「重试同一请求」沿原申请继续，不会产生额外回执。</p>
        </template>
      </div>

      <p v-if="latestReceipt && !finalResult" class="hint" data-testid="latest-receipt-hint">
        该孔已有回执：{{ latestReceipt['回执编号'] }}（{{ latestReceipt['签发时间'] }}），重复提交将幂等返回。
      </p>
    </section>

    <!-- ============ 钻孔回次台账 ============ -->
    <section class="panel" data-testid="materials-panel">
      <h3>钻孔资料视图 · 待补的具体回次</h3>
      <div v-for="m in ledgers" :key="m.borehole_id" class="ledger-block"
           :data-testid="`sup-materials-${m.borehole_id}`">
        <div class="ledger-title">
          <strong>{{ m.borehole_id }}</strong>
          <span class="muted">{{ m.borehole?.['所属项目'] || '—' }}｜钻孔深度 {{ m.borehole?.['钻孔深度'] }}</span>
          <span class="tag" :class="m.summary.pending_gaps ? 'tag-warn' : 'tag-ok'">
            待补 {{ m.summary.pending_gaps }}
          </span>
          <span class="tag tag-info">已验收 {{ m.summary.accepted_runs }}/{{ m.summary.run_total }}</span>
          <span v-if="m.summary.release_pending" class="tag tag-warn">放行待送达 {{ m.summary.release_pending }}</span>
          <span v-if="m.borehole?.status === '已终孔'" class="tag tag-ok">已终孔</span>
        </div>
        <table class="mini-table">
          <thead>
            <tr><th>回次</th><th>缺口状态</th><th>已验收日志/凭据</th><th>工单</th><th>放行</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="r in m.runs" :key="`${m.borehole_id}-${r.run_no}`"
                :data-testid="`sup-run-${m.borehole_id}-${r.run_no}`">
              <td>{{ r.回次名称 }}</td>
              <td><span class="tag" :class="gapClass(r.gap_state)">{{ r.gap_state }}</span></td>
              <td>
                <template v-if="r.accepted">
                  <span class="mono">{{ r.accepted_log?.['日志编号'] || r.accepted_log_id }}</span>
                  <br /><small class="muted">凭据 {{ r.credential_no || '—' }}</small>
                </template>
                <span v-else class="muted">未验收</span>
              </td>
              <td>
                <button v-if="r.order" class="link" type="button"
                        :data-testid="`sup-open-order-${r.order.id}`"
                        @click="openOrder(r.order.id)">
                  {{ r.order['工单编号'] }}（{{ r.order.status }}）
                </button>
                <span v-else class="muted">无工单</span>
              </td>
              <td>
                <span v-if="r.release" class="tag" :class="r.release.status === '已送达' ? 'tag-ok' : 'tag-warn'">
                  {{ r.release.status }}
                </span>
                <span v-else class="muted">—</span>
              </td>
              <td class="row-ops">
                <button v-if="r.order" class="btn mini" type="button"
                        :data-testid="`sup-btn-order-${r.order.id}`" @click="openOrder(r.order.id)">
                  打开工单
                </button>
                <button v-if="r.release && r.release.status !== '已送达'" class="btn mini" type="button"
                        :data-testid="`sup-deliver-${r.release.id}`"
                        @click="deliverRelease(r.release.id)">送达放行</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="dispatch-form" data-testid="dispatch-form">
        <strong>从新缺口派单：</strong>
        <input v-model="dispatchBh" data-testid="dispatch-bh" placeholder="钻孔编号，如 BH64" />
        <input v-model="dispatchRun" data-testid="dispatch-run" placeholder="具体回次，如 第七回次 / 7" />
        <input v-model="dispatchReason" data-testid="dispatch-reason" placeholder="派单原因" class="grow" />
        <button class="btn primary" type="button" data-testid="dispatch-submit" :disabled="busy" @click="dispatchOrder">
          派补录工作单
        </button>
      </div>
    </section>

    <!-- ============ 工单列表 ============ -->
    <section class="panel" data-testid="orders-panel">
      <h3>补录工作单（{{ orders.length }}）</h3>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>工单编号</th><th>钻孔</th><th>回次</th><th>状态</th><th>领取人</th><th>接手人</th>
              <th>完工 / 凭据</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="o in orders" :key="o.id" :data-testid="`order-row-${o.id}`">
              <td class="mono">{{ o['工单编号'] }}</td>
              <td>{{ o['钻孔编号'] }}</td>
              <td>{{ o['回次名称'] }}</td>
              <td><span class="tag" :class="orderClass(o.status)">{{ o.status }}</span></td>
              <td>{{ o['领取人'] || '—' }}</td>
              <td>{{ o['接手人'] || '—' }}</td>
              <td>
                <template v-if="o.completion">
                  <span class="mono small">{{ o.completion['completion_no'] }}</span><br />
                  <small class="muted">{{ o.completion['credential_no'] }}｜采用 {{ o.completion['log_no'] }}</small>
                </template>
                <span v-else class="muted">未完工</span>
              </td>
              <td>
                <button class="link" type="button" :data-testid="`order-manage-${o.id}`"
                        @click="openOrder(o.id)">办理 / 查看时间线</button>
              </td>
            </tr>
            <tr v-if="!orders.length"><td colspan="8" class="empty-state">暂无补录工作单</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- ============ 更正凭证 / 放行 ============ -->
    <section class="panel dual-panel">
      <div class="dual-col" data-testid="corrections-panel">
        <h3>仪表更正凭证（同孔同回次 · 双方签署）</h3>
        <table class="mini-table">
          <thead><tr><th>更正编号</th><th>孔/回次</th><th>差异</th><th>复核</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="c in corrections" :key="c.id" :data-testid="`correction-row-${c.id}`">
              <td class="mono">{{ c['更正编号'] }}</td>
              <td>{{ c['钻孔编号'] }}/{{ c['回次名称'] }}</td>
              <td class="small">{{ c['差异说明'] }}</td>
              <td><span class="tag" :class="c['复核状态'] === '已核准' ? 'tag-ok' : 'tag-warn'">{{ c['复核状态'] }}</span></td>
              <td>
                <button v-if="c['复核状态'] !== '已核准'" class="btn mini primary" type="button"
                        :data-testid="`approve-correction-${c.id}`" @click="approveCorrection(c.id)">
                  核准更正
                </button>
                <span v-else class="muted">{{ c['复核人'] }} {{ c['核准时间'] }}</span>
              </td>
            </tr>
            <tr v-if="!corrections.length"><td colspan="5" class="empty-state">暂无更正凭证</td></tr>
          </tbody>
        </table>
      </div>
      <div class="dual-col" data-testid="releases-panel">
        <h3>回次放行送达
          <button class="btn mini" type="button" data-testid="deliver-all" @click="deliverAll">全部送达</button>
        </h3>
        <table class="mini-table">
          <thead><tr><th>放行编号</th><th>孔/回次</th><th>凭据</th><th>状态</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="r in releases" :key="r.id" :data-testid="`release-row-${r.id}`">
              <td class="mono">{{ r['放行编号'] }}</td>
              <td>{{ r['钻孔编号'] }}/{{ r.run_no }}</td>
              <td class="mono small">{{ r['credential_no'] }}</td>
              <td><span class="tag" :class="r.status === '已送达' ? 'tag-ok' : 'tag-warn'">{{ r.status }}</span></td>
              <td>
                <button v-if="r.status !== '已送达'" class="btn mini" type="button"
                        :data-testid="`release-deliver-${r.id}`" @click="deliverRelease(r.id)">送达</button>
                <span v-else class="muted">{{ r.delivered_at }}</span>
              </td>
            </tr>
            <tr v-if="!releases.length"><td colspan="5" class="empty-state">验收后才会生成放行记录</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- ============ 工单详情/办理弹窗 ============ -->
    <div v-if="currentOrder" class="modal-backdrop" data-testid="order-modal" @click.self="closeOrder">
      <div class="modal wide-modal">
        <div class="modal-head">
          <h3>补录工作单 {{ currentOrder['工单编号'] }}
            <span class="tag" :class="orderClass(currentOrder.status)" data-testid="modal-order-status">{{ currentOrder.status }}</span>
          </h3>
          <button class="btn ghost" type="button" data-testid="order-modal-close" @click="closeOrder">关闭</button>
        </div>

        <div class="detail-grid">
          <div class="detail-field"><label>钻孔 / 回次</label><span>{{ currentOrder['钻孔编号'] }} · {{ currentOrder['回次名称'] }}（run_no={{ currentOrder.run_no }}）</span></div>
          <div class="detail-field"><label>缺口类型</label><span>{{ currentOrder['缺口类型'] }}</span></div>
          <div class="detail-field"><label>派单</label><span>{{ currentOrder['派单人'] }} · {{ currentOrder['派单时间'] }}</span></div>
          <div class="detail-field"><label>领取</label><span>{{ currentOrder['领取人'] || '—' }}（{{ currentOrder['领取班组'] || '—' }}）· {{ currentOrder['领取时间'] }}</span></div>
          <div class="detail-field"><label>交班</label><span>{{ currentOrder['交班人'] || '—' }} · {{ currentOrder['交班时间'] }}</span></div>
          <div class="detail-field"><label>接手</label><span>{{ currentOrder['接手人'] || '—' }} · {{ currentOrder['接手时间'] }}</span></div>
          <div class="detail-field"><label>原日志</label>
            <span class="mono">{{ currentOrder.linked_log?.['日志编号'] || currentOrder['来源日志编号'] }}（#{{ currentOrder['来源日志ID'] }}，{{ currentOrder.linked_log?.status }}）</span>
          </div>
          <div class="detail-field"><label>关联更正</label>
            <span v-if="currentOrder.correction">{{ currentOrder.correction['更正编号'] }} · {{ currentOrder.correction['复核状态'] }}</span>
            <span v-else>—</span>
          </div>
        </div>

        <div v-if="currentOrder['派单原因']" class="reason-box"><b>派单原因：</b>{{ currentOrder['派单原因'] }}</div>
        <div v-if="currentOrder['领取原因']" class="reason-box"><b>原领取原因：</b>{{ currentOrder['领取原因'] }}</div>
        <div v-if="currentOrder.suspend_reason" class="reason-box warn"><b>挂起原因：</b>{{ currentOrder.suspend_reason }}</div>
        <div v-if="currentOrder.correction_warning" class="reason-box warn" data-testid="modal-correction-warning">{{ currentOrder.correction_warning }}</div>

        <div v-if="currentOrder.completion" class="completion-box" data-testid="modal-completion">
          <b>唯一完工记录：</b>{{ currentOrder.completion['completion_no'] }}｜验收凭据
          <span class="mono">{{ currentOrder.completion['credential_no'] }}</span>｜实际采用日志
          <span class="mono">{{ currentOrder.completion['log_no'] }}（#{{ currentOrder.completion['log_id'] }}）</span>
          ｜验收人 {{ currentOrder.completion['accepted_by'] }} · {{ currentOrder.completion['accepted_at'] }}
        </div>

        <!-- 办理动作区 -->
        <div class="action-bar" data-testid="order-action-bar">
          <template v-if="currentOrder.status === '待领取'">
            <button class="btn primary" type="button" data-testid="action-claim"
                    @click="doAction('claim', { actor: '小王' })">小王领取工单</button>
          </template>

          <template v-else-if="currentOrder.status === '已领取'">
            <label class="ctl"><span>交付人</span><input v-model="deliverActor" /></label>
            <button class="btn" type="button" data-testid="action-deliver"
                    @click="doAction('deliver-material', { actor: deliverActor || currentOrder['领取人'] || '小王', log_id: currentOrder['来源日志ID'] })">
              交付已生成的原始材料
            </button>
            <label class="ctl"><span>交班对象</span><input v-model="handoverTo" /></label>
            <button class="btn primary" type="button" data-testid="action-handover"
                    @click="doAction('handover', { from_actor: currentOrder['领取人'] || '小王', to_actor: handoverTo || '接班人', log_id: currentOrder['来源日志ID'] })">
              交班交接（材料随单移交）
            </button>
          </template>

          <template v-else-if="currentOrder.status === '已交接'">
            <label class="ctl"><span>接手人</span><input v-model="receiveActor" /></label>
            <button class="btn primary" type="button" data-testid="action-receive"
                    @click="doAction('receive', { actor: receiveActor || '接班人' })">
              接班人从原单接手并签收材料/更正
            </button>
          </template>

          <template v-else-if="currentOrder.status === '已接手' || currentOrder.status === '已挂起'">
            <label class="ctl"><span>验收人</span><input v-model="acceptActor" /></label>
            <label class="ctl grow">
              <span>验收时只提交一份实际所用日志</span>
              <select v-model="acceptLogId" data-testid="accept-log-select">
                <option v-for="l in holeLogs" :key="l.id" :value="l.id">
                  #{{ l.id }} {{ l['日志编号'] }}｜{{ l['钻进回次'] }}｜{{ l.status }}｜{{ l['记录人'] }}
                </option>
              </select>
            </label>
            <button class="btn primary" type="button" data-testid="action-accept"
                    @click="doAction('accept', { actor: acceptActor || '接班人', log_id: Number(acceptLogId) })">
              验收采用该日志（生成凭据/完工）
            </button>
            <template v-if="currentOrder.status === '已接手'">
              <label class="ctl grow"><span>挂起原因</span><input v-model="suspendReason" /></label>
              <button class="btn" type="button" data-testid="action-suspend"
                      @click="doAction('suspend', { actor: acceptActor || '接班人', reason: suspendReason || '仪表更正差异待核清' })">
                挂起回次（先核更正）
              </button>
            </template>
            <button v-else class="btn" type="button" data-testid="action-resume"
                    @click="doAction('resume', { actor: acceptActor || '接班人' })">
              核清后恢复办理
            </button>
          </template>

          <template v-else-if="currentOrder.status === '已验收'">
            <p class="ok-line" data-testid="action-completed">该缺口已有唯一有效完工记录；重复验收/重复提交均幂等返回，不会新增完工。</p>
          </template>
        </div>

        <!-- 时间线 -->
        <div class="timeline-box">
          <h4>办理时间线（含原领取与更正原因）</h4>
          <ol class="timeline-list" data-testid="order-timeline">
            <li v-for="ev in currentOrder.timeline" :key="ev.seq" :data-testid="`timeline-${ev.seq}`">
              <div class="tl-head">
                <span class="tag tag-info">{{ ev.type }}</span>
                <span class="tl-actor">{{ ev.actor }}</span>
                <span class="tl-at">{{ ev.at }}</span>
              </div>
              <p class="tl-reason">{{ ev.reason }}</p>
            </li>
          </ol>
        </div>

        <div class="modal-foot">
          <button class="btn" type="button" @click="closeOrder">关闭</button>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { scenarioApi } from '@/api/scenario'

const route = useRoute()
const busy = ref(false)
const banner = ref('')
const bannerKind = ref<'ok' | 'err'>('ok')

const modules = ref<Record<string, any[]>>({})
const ledgers = ref<any[]>([])

const orders = computed(() => modules.value.supplement_order || [])
const corrections = computed(() => modules.value.instrument_correction || [])
const releases = computed(() => modules.value.run_release || [])
const applications = computed(() => modules.value.final_hole_application || [])
const receipts = computed(() => modules.value.final_hole_receipt || [])
const allLogs = computed(() => modules.value.drilling_log || [])

const finalBh = ref('BH64')
const finalActor = ref('班长')
const finalResult = ref<any>(null)
const lastFinalPayload = ref<Record<string, unknown> | null>(null)

const currentOrder = ref<any>(null)
const deliverActor = ref('小王')
const handoverTo = ref('接班人')
const receiveActor = ref('接班人')
const acceptActor = ref('接班人')
const acceptLogId = ref<number | string>('')
const suspendReason = ref('仪表更正与夜班记录差异待核清，先挂起该回次。')

const dispatchBh = ref('BH64')
const dispatchRun = ref('')
const dispatchReason = ref('')

const currentApplication = computed(() =>
  applications.value.find((a) => String(a['钻孔编号']) === finalBh.value) || null)
const latestReceipt = computed(() =>
  receipts.value.filter((r) => String(r['钻孔编号']) === finalBh.value).sort((a, b) => b.id - a.id)[0] || null)
const holeLogs = computed(() =>
  currentOrder.value ? allLogs.value.filter((l) => String(l['钻孔编号']) === String(currentOrder.value['钻孔编号'])) : [])

function showBanner(message: string, kind: 'ok' | 'err' = 'ok') {
  banner.value = message
  bannerKind.value = kind
}

async function reload() {
  busy.value = true
  try {
    const state = await scenarioApi.state()
    modules.value = state.modules || {}
    ledgers.value = [state.materials?.BH64, state.materials?.BH65].filter(Boolean)
    if (currentOrder.value) {
      const detail = await scenarioApi.orderDetail(currentOrder.value.id)
      if (detail.ok) currentOrder.value = detail.order
    }
  } catch (e) {
    showBanner(e instanceof Error ? e.message : '场景数据刷新失败', 'err')
  } finally {
    busy.value = false
  }
}

async function openOrder(id: number | string) {
  try {
    const detail = await scenarioApi.orderDetail(id)
    if (!detail.ok) {
      showBanner(detail.message || '工单不存在', 'err')
      return
    }
    currentOrder.value = detail.order
    acceptLogId.value = detail.order['来源日志ID'] ?? ''
    deliverActor.value = detail.order['领取人'] || '小王'
    handoverTo.value = '接班人'
    receiveActor.value = detail.order['接手人'] || '接班人'
    acceptActor.value = detail.order['接手人'] || '接班人'
    suspendReason.value = '仪表更正与夜班记录差异待核清，先挂起该回次。'
  } catch (e) {
    showBanner(e instanceof Error ? e.message : '工单打开失败', 'err')
  }
}

function closeOrder() {
  currentOrder.value = null
}

async function doAction(action: string, payload: Record<string, unknown>) {
  if (!currentOrder.value) return
  busy.value = true
  try {
    const res = await scenarioApi.act(currentOrder.value.id, action, payload)
    if (!res.ok) {
      showBanner(`${res.code ? `[${res.code}] ` : ''}${res.message || '操作失败'}`, 'err')
      return
    }
    showBanner(res.message || '操作完成', 'ok')
    await reload()
    await openOrder(currentOrder.value.id)
  } catch (e) {
    showBanner(e instanceof Error ? e.message : '操作请求失败', 'err')
  } finally {
    busy.value = false
  }
}

async function resetScenario() {
  busy.value = true
  try {
    const res = await scenarioApi.reset()
    showBanner(res.message || '场景已重置', 'ok')
    currentOrder.value = null
    finalResult.value = null
    lastFinalPayload.value = null
    await reload()
    const qid = route.query.orderId
    if (qid) await openOrder(String(qid))
  } catch (e) {
    showBanner(e instanceof Error ? e.message : '重置失败', 'err')
  } finally {
    busy.value = false
  }
}

function buildFinalPayload(): Record<string, unknown> {
  const app = currentApplication.value
  const payload: Record<string, unknown> = { actor: finalActor.value || '班长' }
  if (app) {
    payload.application_no = app['申请编号']
    payload.idempotency_key = app['幂等键']
  }
  return payload
}

async function submitFinal(retry: boolean) {
  busy.value = true
  try {
    const payload = retry && lastFinalPayload.value ? lastFinalPayload.value : buildFinalPayload()
    if (!retry) lastFinalPayload.value = payload
    finalResult.value = await scenarioApi.finalHole(finalBh.value, payload)
    if (!finalResult.value.ok) {
      showBanner(`${finalResult.value.code || 'FINAL_HOLE_BLOCKED'}：${finalResult.value.message}`, 'err')
    } else {
      showBanner(finalResult.value.message || '终孔请求已处理', 'ok')
    }
    await reload()
  } catch (e) {
    showBanner(e instanceof Error ? e.message : '终孔请求失败（可重试同一请求）', 'err')
  } finally {
    busy.value = false
  }
}

async function dispatchOrder() {
  if (!dispatchBh.value.trim() || !dispatchRun.value.trim()) {
    showBanner('派单必须填写钻孔编号与具体回次', 'err')
    return
  }
  busy.value = true
  try {
    const res: any = await scenarioApi.dispatch({
      钻孔编号: dispatchBh.value.trim(),
      回次名称: dispatchRun.value.trim(),
      reason: dispatchReason.value.trim() || '从钻孔资料回次缺口派补录工作单。',
      actor: '班长',
    })
    if (!res.ok) {
      showBanner(`${res.code ? `[${res.code}] ` : ''}${res.message}`, 'err')
      return
    }
    showBanner(res.message || '派单成功', 'ok')
    dispatchRun.value = ''
    dispatchReason.value = ''
    await reload()
    if (res.order?.id) await openOrder(res.order.id)
  } catch (e) {
    showBanner(e instanceof Error ? e.message : '派单失败', 'err')
  } finally {
    busy.value = false
  }
}

async function approveCorrection(id: number) {
  busy.value = true
  try {
    const res = await scenarioApi.approveCorrection(id, { actor: '技术负责人' })
    if (!res.ok) showBanner(res.message || '核准失败', 'err')
    else showBanner(res.message || '更正已核准', 'ok')
    await reload()
    if (currentOrder.value) await openOrder(currentOrder.value.id)
  } catch (e) {
    showBanner(e instanceof Error ? e.message : '核准失败', 'err')
  } finally {
    busy.value = false
  }
}

async function deliverRelease(id: number) {
  busy.value = true
  try {
    const res = await scenarioApi.deliverRelease(id)
    if (!res.ok) showBanner(res.message || '送达失败', 'err')
    else showBanner(res.message || '放行已送达', 'ok')
    await reload()
  } catch (e) {
    showBanner(e instanceof Error ? e.message : '送达失败', 'err')
  } finally {
    busy.value = false
  }
}

async function deliverAll() {
  busy.value = true
  try {
    const res = await scenarioApi.deliverAll()
    if (!res.ok) showBanner(res.message || '送达失败', 'err')
    else showBanner(res.message || '已全部送达', 'ok')
    await reload()
  } catch (e) {
    showBanner(e instanceof Error ? e.message : '送达失败', 'err')
  } finally {
    busy.value = false
  }
}

function gapClass(state: string) {
  if (state === '已补齐') return 'tag-ok'
  if (state === '已验收待放行') return 'tag-info'
  return 'tag-warn'
}

function orderClass(status: string) {
  if (status === '已验收') return 'tag-ok'
  if (status === '已挂起' || status === '待领取') return 'tag-warn'
  if (status === '已交接' || status === '已接手') return 'tag-info'
  return 'tag-warn'
}

onMounted(async () => {
  await reload()
  const qid = route.query.orderId
  if (qid) await openOrder(String(qid))
})
</script>

<style scoped>
.supplement-page { display: flex; flex-direction: column; gap: 14px; }
.page-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.page-head h2 { margin: 0; }
.page-desc { margin: 4px 0 0; font-size: 13px; color: var(--muted, #64748b); max-width: 860px; }
.page-actions { display: flex; gap: 8px; flex-shrink: 0; }
.banner { margin: 0; padding: 8px 12px; border-radius: 6px; font-size: 13px; }
.banner-ok { background: #f0fdf4; border: 1px solid #bbf7d0; color: #166534; }
.banner-err { background: #fef2f2; border: 1px solid #fecaca; color: #b42318; }
.panel { background: #fff; border: 1px solid var(--border-color, #d8dee6); border-radius: 10px; padding: 14px 16px; }
.panel h3 { margin: 0 0 10px; font-size: 15px; display: flex; align-items: center; gap: 10px; }
.hint { font-size: 12px; color: #64748b; margin: 6px 0; }
.muted { color: #94a3b8; font-size: 12px; }
.mono { font-family: ui-monospace, SFMono-Regular, monospace; font-size: 12px; }
.small { font-size: 11.5px; }
.tag { display: inline-block; padding: 1px 8px; border-radius: 10px; font-size: 11px; font-weight: 600; white-space: nowrap; }
.tag-ok { background: #dcfce7; color: #166534; }
.tag-warn { background: #fef3c7; color: #92400e; }
.tag-info { background: #dbeafe; color: #1e40af; }
.link { border: none; background: none; color: var(--brand, #175849); cursor: pointer; padding: 0; font-size: 12.5px; }
.btn.mini { padding: 3px 8px; font-size: 12px; }
.ctl { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: #64748b; }
.ctl input, .ctl select { border: 1px solid var(--border-color, #d8dee6); border-radius: 6px; padding: 6px 8px; font-size: 13px; min-width: 140px; }
.ctl.grow { flex: 1; min-width: 220px; }
.fh-controls { display: flex; gap: 10px; align-items: flex-end; flex-wrap: wrap; }
.fh-result { margin-top: 12px; padding: 12px; border-radius: 8px; font-size: 13px; }
.fh-ok { background: #f0fdf4; border: 1px solid #bbf7d0; }
.fh-block { background: #fef2f2; border: 1px solid #fecaca; }
.fh-title { font-weight: 700; margin: 0 0 6px; display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.fh-result p { margin: 4px 0; }
.warn-line { color: #92400e; font-weight: 600; }
.ok-line { color: #166534; }
.receipt-detail { margin-top: 8px; }
.mini-table { width: 100%; border-collapse: collapse; margin-top: 6px; background: #fff; }
.mini-table th, .mini-table td { border: 1px solid #e2e8f0; padding: 5px 7px; font-size: 12px; text-align: left; vertical-align: top; }
.mini-table th { background: #f1f5f9; }
.row-highlight { background: #fffbeb; }
.json-box { background: #1e293b; color: #e2e8f0; border-radius: 6px; padding: 10px; font-size: 11px; overflow-x: auto; max-height: 260px; }
.ledger-block { margin-bottom: 14px; }
.ledger-title { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 6px; font-size: 13px; }
.row-ops { display: flex; gap: 6px; flex-wrap: wrap; }
.dispatch-form { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin-top: 10px; padding-top: 10px; border-top: 1px dashed #cbd5e1; font-size: 13px; }
.dispatch-form input { border: 1px solid var(--border-color, #d8dee6); border-radius: 6px; padding: 6px 8px; font-size: 13px; min-width: 150px; }
.dispatch-form input.grow { flex: 1; min-width: 200px; }
.dual-panel { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
.dual-col { min-width: 0; }
.wide-modal { width: min(920px, 100%); }
.modal-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
.modal-head h3 { display: flex; align-items: center; gap: 10px; margin: 0; font-size: 16px; }
.detail-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px 16px; margin: 12px 0; }
.detail-field { display: flex; flex-direction: column; gap: 2px; font-size: 13px; }
.detail-field label { font-size: 11px; color: #94a3b8; }
.reason-box { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; padding: 8px 10px; font-size: 12.5px; margin: 6px 0; line-height: 1.6; }
.reason-box.warn { background: #fffbeb; border-color: #fde68a; color: #92400e; }
.completion-box { background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 6px; padding: 8px 10px; font-size: 12.5px; margin: 8px 0; line-height: 1.8; }
.action-bar { display: flex; gap: 10px; align-items: flex-end; flex-wrap: wrap; padding: 12px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; margin: 12px 0; }
.timeline-box { margin-top: 8px; }
.timeline-box h4 { margin: 0 0 8px; font-size: 14px; }
.timeline-list { list-style: none; margin: 0; padding: 0; max-height: 260px; overflow-y: auto; }
.timeline-list li { border-left: 2px solid #bbf7d0; padding: 6px 0 6px 12px; margin-left: 6px; }
.tl-head { display: flex; gap: 8px; align-items: center; font-size: 12px; }
.tl-actor { font-weight: 600; }
.tl-at { color: #94a3b8; margin-left: auto; }
.tl-reason { margin: 3px 0 0; font-size: 12.5px; color: #374151; line-height: 1.6; }
.modal-foot { display: flex; justify-content: flex-end; margin-top: 12px; }
@media (max-width: 900px) {
  .dual-panel { grid-template-columns: 1fr; }
  .detail-grid { grid-template-columns: 1fr; }
}
</style>
