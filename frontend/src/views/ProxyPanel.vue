<template>
  <section class="proxy-panel" data-testid="proxy-panel">
    <div class="proxy-grid">
      <!-- 左：同一受理号回查权限 -->
      <div class="proxy-card">
        <h3>受理号权限回查（旧、新班共用）</h3>
        <form class="proxy-lookup" @submit.prevent="lookup">
          <input v-model="acceptNo" data-testid="proxy-accept-no" placeholder="输入受理号，如 SL-TEAM-420-DRAW-0420" />
          <button class="btn primary" data-testid="proxy-lookup-btn" type="submit" :disabled="loading">查询权限</button>
        </form>

        <p v-if="message" class="proxy-message" :class="{ error: !messageOk }" role="status">{{ message }}</p>

        <div v-if="dossier" class="dossier" data-testid="proxy-dossier">
          <div class="dossier-head">
            <strong>{{ dossier.acceptance.受理号 }}</strong>
            <span class="badge" :class="statusClass(dossier.acceptance.status)">{{ dossier.acceptance.status }}</span>
          </div>
          <dl class="dossier-fields">
            <div><dt>团队</dt><dd>{{ dossier.acceptance.团队编号 }}｜{{ dossier.acceptance.团队名称 }}</dd></div>
            <div><dt>图纸</dt><dd>{{ dossier.acceptance.绘图编号 }}（{{ dossier.acceptance.遗址编号 }}／{{ dossier.acceptance.图类 }}）</dd></div>
            <div><dt>当时接收人</dt><dd>{{ dossier.acceptance.接收人 }}（{{ dossier.acceptance.接收班次 }}）</dd></div>
            <div><dt>交来版本</dt><dd>{{ dossier.acceptance.交件版本 }}</dd></div>
            <div><dt>原件清单</dt><dd>{{ dossier.acceptance.原件清单 }}</dd></div>
          </dl>

          <div class="permission-block">
            <h4>签署时点实际有权签名人</h4>
            <div class="signer-chips">
              <span v-for="s in dossier.permission.current_eligible_signers" :key="s.签名人 + s.委托编号"
                    class="chip current" :title="`${s.委托编号}｜${s.值班班次}｜至 ${s.到期日期}`">
                {{ s.签名人 }}<em>{{ s.值班班次 }}</em>
              </span>
              <span v-if="!dossier.permission.current_eligible_signers.length" class="empty-state">
                当前无有效同范围委托授权人
              </span>
            </div>
            <h4>受理时快照原委托授权人（历史凭据，到期不抹除）</h4>
            <div class="signer-chips">
              <span v-for="s in dossier.permission.pinned_case_signers" :key="s.签名人"
                    class="chip pinned" :title="`受理时有效：${s.受理时有效}`">
                {{ s.签名人 }}<em>{{ s.值班班次 || s.委托编号 }}</em>
              </span>
            </div>
          </div>

          <div v-if="dossier.single_signature.已有签名" class="signed-box" data-testid="proxy-signed">
            ✅ 唯一有效归档签名：<strong>{{ dossier.single_signature.归档签名人 }}</strong>
            （{{ dossier.single_signature.签名时间 }}，凭据 {{ dossier.single_signature.签名凭据委托编号 }}）
            归档回执号：{{ dossier.single_signature.归档回执号 }}
          </div>

          <div v-else class="action-block">
            <h4>办理迟到签名（权限核验通过后落唯一签名）</h4>
            <form class="proxy-form-row" @submit.prevent="doSign">
              <input v-model="signer" list="proxy-signer-options" data-testid="proxy-signer" placeholder="签名人姓名" />
              <datalist id="proxy-signer-options">
                <option v-for="name in candidateNames" :key="name" :value="name" />
              </datalist>
              <input v-model="signShift" data-testid="proxy-sign-shift" placeholder="签名班次（可选）" />
              <button class="btn primary" data-testid="proxy-sign-btn" type="submit" :disabled="busy">办理迟到签名</button>
            </form>
            <form class="proxy-form-row" @submit.prevent="doHandover">
              <input v-model="handoverFrom" placeholder="交出人（旧班）" />
              <input v-model="handoverTo" data-testid="proxy-handover-to" placeholder="接收人（新班）" />
              <input v-model="handoverShift" placeholder="接班班次" />
              <button class="btn" data-testid="proxy-handover-btn" type="submit" :disabled="busy">换班交接登记</button>
            </form>
          </div>

          <details class="materials" open>
            <summary>需交接材料（{{ dossier.handover_materials.length }} 项）</summary>
            <ul>
              <li v-for="(m, i) in dossier.handover_materials" :key="i">
                <strong>{{ m.材料 }}</strong>：{{ m.明细 }} <span class="material-status">{{ m.状态 }}</span>
              </li>
            </ul>
          </details>
        </div>
      </div>

      <!-- 右：新图归档请求（独立核验有效委托）+ 委托台账 -->
      <div class="proxy-card">
        <h3>新图送图归档（按遗址及图类独立核委托）</h3>
        <form class="proxy-request-form" @submit.prevent="submitRequest">
          <div class="form-grid">
            <label>团队编号<input v-model="req.团队编号" data-testid="proxy-req-team" placeholder="TEAM-420" required /></label>
            <label>绘图编号<input v-model="req.绘图编号" data-testid="proxy-req-draw" placeholder="DRAW-0421" required /></label>
            <label>遗址编号<input v-model="req.遗址编号" data-testid="proxy-req-site" placeholder="SITE-0420" required /></label>
            <label>图类<input v-model="req.图类" data-testid="proxy-req-type" placeholder="剖面图" required /></label>
            <label>委托编号（可留空自动匹配）<input v-model="req.委托编号" placeholder="WT-... " /></label>
            <label>接收人<input v-model="req.接收人" placeholder="值班接收人" /></label>
            <label>接收班次<input v-model="req.接收班次" placeholder="新班（二班）" /></label>
            <label>图件版本<input v-model="req.交件版本" placeholder="V1.0-..." /></label>
          </div>
          <label>原件清单<input v-model="req.原件清单" placeholder="原件名称、数量、签条" /></label>
          <button class="btn primary" data-testid="proxy-request-btn" type="submit" :disabled="busy">提交归档请求并签发受理单</button>
        </form>

        <h3 class="mt">委托台账（当前基准日 {{ today }}）</h3>
        <table class="data-table proxy-wt-table">
          <thead><tr><th>委托编号</th><th>范围(遗址/图类)</th><th>授权签署人</th><th>有效期</th><th>状态</th></tr></thead>
          <tbody>
            <tr v-for="d in delegations" :key="d.委托编号">
              <td>{{ d.委托编号 }}</td>
              <td>{{ d.遗址编号 }}／{{ d.图类 }}</td>
              <td>{{ d.被授权签署人 }}<br /><em class="muted">{{ d.值班班次 }}</em></td>
              <td>{{ d.生效日期 }} ~ {{ d.到期日期 }}</td>
              <td><span class="badge" :class="d.当前有效 ? 'ok' : 'dead'">{{ d.status }}{{ d.当前有效 ? '·可授权' : '' }}</span></td>
            </tr>
          </tbody>
        </table>

        <h3 class="mt">场景锚点受理单</h3>
        <ul class="anchor-list">
          <li v-for="a in anchors" :key="a.受理号">
            <button type="button" class="link" @click="acceptNo = a.受理号; void lookup()">{{ a.受理号 }}</button>
            <span class="muted">{{ a.团队编号 }}｜{{ a.绘图编号 }}｜{{ a.遗址编号 }}/{{ a.图类 }}｜{{ a.status }}</span>
          </li>
        </ul>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { request } from '@/api/client'

type AnyRecord = Record<string, any>

const emit = defineEmits<{ changed: [] }>()

const acceptNo = ref('SL-TEAM-420-DRAW-0420')
const dossier = ref<AnyRecord | null>(null)
const delegations = ref<AnyRecord[]>([])
const anchors = ref<AnyRecord[]>([])
const today = ref('')
const loading = ref(false)
const busy = ref(false)
const message = ref('')
const messageOk = ref(true)

const signer = ref('')
const signShift = ref('')
const handoverFrom = ref('')
const handoverTo = ref('')
const handoverShift = ref('')
const req = ref<Record<string, string>>({
  团队编号: 'TEAM-420',
  绘图编号: 'DRAW-0421',
  遗址编号: 'SITE-0420',
  图类: '剖面图',
  委托编号: '',
  接收人: '郑值守',
  接收班次: '新班（二班）',
  交件版本: 'V1.2-20261128',
  原件清单: 'DRAW-0421剖面图原件1张',
})

const candidateNames = computed<string[]>(() => {
  if (!dossier.value) return []
  const names = new Set<string>()
  for (const s of dossier.value.permission?.current_eligible_signers ?? []) names.add(s.签名人)
  for (const s of dossier.value.permission?.pinned_case_signers ?? []) names.add(s.签名人)
  return [...names]
})

function statusClass(status: string): string {
  if (status === '已归档') return 'ok'
  if (status === '已签名') return 'warn'
  return 'warn'
}

async function postJson(path: string, body: Record<string, unknown>): Promise<AnyRecord> {
  const resp = await request(path, { method: 'POST', body: JSON.stringify(body) })
  return (await resp.json()) as AnyRecord
}

async function loadScenario() {
  try {
    const resp = await request('/api/drawing-proxy/scenario')
    const data = (await resp.json()) as AnyRecord
    today.value = data.today || ''
    delegations.value = data.delegations || []
    anchors.value = data.acceptances || []
  } catch {
    /* 面板辅助数据失败不阻塞列表 */
  }
}

async function lookup() {
  if (!acceptNo.value.trim()) {
    message.value = '请输入受理号'
    messageOk.value = false
    return
  }
  loading.value = true
  message.value = ''
  try {
    const resp = await request(`/api/drawing-proxy/acceptance/${encodeURIComponent(acceptNo.value.trim())}`)
    if (!resp.ok) {
      dossier.value = null
      messageOk.value = false
      message.value = `受理号 ${acceptNo.value} 不存在（${resp.status}）`
      return
    }
    dossier.value = (await resp.json()) as AnyRecord
    messageOk.value = true
    message.value = ''
  } catch (error) {
    messageOk.value = false
    message.value = error instanceof Error ? error.message : '权限回查失败'
  } finally {
    loading.value = false
  }
}

async function doSign() {
  if (!signer.value.trim()) {
    messageOk.value = false
    message.value = '请填写签名人（可从候选名单选择）'
    return
  }
  busy.value = true
  try {
    const result = await postJson('/api/drawing-proxy/sign', {
      受理号: acceptNo.value.trim(),
      签名人: signer.value.trim(),
      班次: signShift.value.trim(),
    })
    messageOk.value = Boolean(result.ok)
    message.value = result.message || (result.ok ? '签名完成' : '签名核验未通过')
    if (result.ok) {
      signer.value = ''
      await lookup()
      await loadScenario()
      emit('changed')
    }
  } catch (error) {
    messageOk.value = false
    message.value = error instanceof Error ? error.message : '签名请求失败'
  } finally {
    busy.value = false
  }
}

async function doHandover() {
  busy.value = true
  try {
    const result = await postJson(
      `/api/drawing-proxy/acceptance/${encodeURIComponent(acceptNo.value.trim())}/handover`,
      { from: handoverFrom.value, to: handoverTo.value, shift: handoverShift.value },
    )
    messageOk.value = Boolean(result.ok)
    message.value = result.message || '交接已登记'
    if (result.ok) {
      handoverFrom.value = ''
      handoverTo.value = ''
      handoverShift.value = ''
      await lookup()
      emit('changed')
    }
  } catch (error) {
    messageOk.value = false
    message.value = error instanceof Error ? error.message : '交接登记失败'
  } finally {
    busy.value = false
  }
}

async function submitRequest() {
  busy.value = true
  try {
    const result = await postJson('/api/drawing-proxy/archival-request', { ...req.value })
    messageOk.value = Boolean(result.ok)
    message.value = result.message || (result.ok ? '受理单已签发' : '归档请求被拒绝')
    if (result.ok) {
      acceptNo.value = result.acceptance?.受理号 || req.value.团队编号 + '-' + req.value.绘图编号
      await loadScenario()
      await lookup()
      emit('changed')
    }
  } catch (error) {
    messageOk.value = false
    message.value = error instanceof Error ? error.message : '归档请求失败'
  } finally {
    busy.value = false
  }
}

onMounted(() => {
  void loadScenario()
  void lookup()
})
</script>

<style scoped>
.proxy-panel { margin: 16px 0; }
.proxy-grid { display: grid; grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr); gap: 16px; }
@media (max-width: 1100px) { .proxy-grid { grid-template-columns: 1fr; } }
.proxy-card { background: #f8f9fa; border: 1px solid #e0e0e0; border-radius: 8px; padding: 16px; }
.proxy-card h3 { margin: 0 0 12px; font-size: 15px; color: #333; }
.proxy-card h4 { margin: 12px 0 6px; font-size: 13px; color: #4e342e; }
.mt { margin-top: 18px; }
.proxy-lookup { display: flex; gap: 8px; }
.proxy-lookup input { flex: 1; }
.proxy-message { margin: 10px 0; padding: 8px 10px; border-radius: 6px; font-size: 13px; background: #e8f5e9; color: #2e7d32; }
.proxy-message.error { background: #fdecea; color: #c62828; }
.dossier { background: #fff; border: 1px solid #e6e6e6; border-radius: 6px; padding: 12px; margin-top: 10px; }
.dossier-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 8px; }
.dossier-fields { margin: 0; display: grid; gap: 4px; }
.dossier-fields div { display: flex; gap: 8px; font-size: 12px; }
.dossier-fields dt { min-width: 84px; color: #888; flex: none; }
.dossier-fields dd { margin: 0; color: #333; }
.badge { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 11px; background: #fff3e0; color: #e65100; border: 1px solid #ffcc80; white-space: nowrap; }
.badge.ok { background: #e8f5e9; color: #2e7d32; border-color: #a5d6a7; }
.badge.dead { background: #f5f5f5; color: #777; border-color: #ddd; }
.signer-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.chip { display: inline-flex; flex-direction: column; padding: 4px 10px; border-radius: 6px; font-size: 12px; border: 1px solid; }
.chip em { font-style: normal; font-size: 10px; opacity: 0.75; }
.chip.current { background: #e3f2fd; border-color: #90caf9; color: #1565c0; }
.chip.pinned { background: #fff8e1; border-color: #ffe082; color: #8d6e00; }
.signed-box { margin-top: 12px; padding: 10px; border-radius: 6px; background: #e8f5e9; border: 1px solid #a5d6a7; color: #1b5e20; font-size: 13px; }
.action-block { margin-top: 10px; }
.proxy-form-row { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }
.proxy-form-row input { flex: 1 1 120px; min-width: 110px; }
.materials { margin-top: 10px; font-size: 12px; }
.materials summary { cursor: pointer; font-weight: 600; color: #4e342e; }
.materials ul { margin: 8px 0 0; padding-left: 18px; display: grid; gap: 4px; }
.material-status { color: #888; margin-left: 6px; }
.proxy-request-form label { display: block; font-size: 12px; color: #666; margin-bottom: 8px; }
.proxy-request-form input { width: 100%; margin-top: 3px; }
.form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.proxy-request-form .btn { margin-top: 4px; }
.proxy-wt-table { font-size: 11px; }
.muted { color: #999; font-size: 11px; }
.anchor-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 6px; }
.anchor-list li { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; font-size: 12px; }
</style>
