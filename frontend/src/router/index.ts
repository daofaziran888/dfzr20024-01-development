import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import IntakeWorkbenchView from '@/views/IntakeWorkbenchView.vue'
import RepairTaskView from '@/views/RepairTaskView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/intake', name: 'intake-workbench', component: IntakeWorkbenchView },
    { path: '/repair-tasks', name: 'repair-tasks', component: RepairTaskView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
