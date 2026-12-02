import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import SupplementView from '@/views/SupplementView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 补录工作单是跨回次缺口闭环的专属工作台，需在动态模块路由之前匹配
    { path: '/supplement_order', name: 'supplement-order', component: SupplementView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
