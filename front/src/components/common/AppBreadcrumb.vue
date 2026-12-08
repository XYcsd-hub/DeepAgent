<template>
  <el-breadcrumb separator="/" class="app-breadcrumb">
    <el-breadcrumb-item v-for="(item, index) in crumbs" :key="`${item.path}-${index}`">
      <span v-if="index === crumbs.length - 1" class="app-breadcrumb__current">
        {{ item.title }}
      </span>
      <router-link v-else-if="item.clickable" :to="item.path" class="app-breadcrumb__link">
        {{ item.title }}
      </router-link>
      <span v-else class="app-breadcrumb__text">{{ item.title }}</span>
    </el-breadcrumb-item>
  </el-breadcrumb>
</template>

<script setup>
/** 页面面包屑：按路径逐段生成，详情页显示「列表 / 详情」。 */
import { computed } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()

/** 一级/二级路径固定标题 */
const TITLE_MAP = {
  '/dashboard': '工作台',
  '/chat': '智能客服',
  '/chat/history': '历史会话',
  '/customers': '客户管理',
  '/orders': '订单管理',
  '/logistics': '物流管理',
  '/refunds': '退款管理',
  '/complaints': '投诉管理',
  '/tickets': '工单管理',
  '/tickets/board': '工单看板',
  '/agents': 'Agent 管理',
  '/harness': 'Harness 管理',
  '/harness/runtime': 'Runtime 管理',
  '/harness/lifecycle': '生命周期',
  '/harness/tools': '工具管理',
  '/harness/permissions': '权限策略',
  '/harness/memory': '记忆管理',
  '/harness/skills': '技能管理',
  '/harness/events': '事件管理',
  '/harness/state': '状态管理',
  '/knowledge': '知识库',
  '/knowledge/documents': '文档管理',
  '/knowledge/retrieval': '检索测试',
  '/permission': '权限审批',
  '/permission/roles': '角色管理',
  '/permission/manage': '权限配置',
  '/permission/approvals': '审批中心',
  '/monitor': '系统监控',
  '/monitor/dashboard': '监控总览',
  '/monitor/tasks': '任务监控',
  '/monitor/events': '事件追踪',
  '/monitor/logs': '执行日志',
  '/monitor/performance': '性能指标',
  '/users': '用户管理',
  '/profile': '个人中心'
}

const crumbs = computed(() => {
  const list = []
  const segments = route.path.split('/').filter(Boolean)
  let acc = ''
  segments.forEach((segment, index) => {
    acc += `/${segment}`
    const isLast = index === segments.length - 1
    const mapped = TITLE_MAP[acc]
    if (mapped) {
      list.push({ title: mapped, path: acc, clickable: !isLast })
    } else if (isLast) {
      list.push({ title: route.meta?.title || '详情', path: route.path, clickable: false })
    } else {
      list.push({ title: '详情', path: acc, clickable: true })
    }
  })
  if (!list.length) return [{ title: '工作台', path: '/dashboard', clickable: false }]
  return list
})
</script>

<style scoped>
.app-breadcrumb {
  font-size: 13px;
  line-height: 1.5;
}

.app-breadcrumb__link {
  color: var(--cs-text-muted);
  transition: color 0.16s ease;
}

.app-breadcrumb__link:hover {
  color: var(--cs-primary);
}

.app-breadcrumb__text {
  color: var(--cs-text-muted);
}

.app-breadcrumb__current {
  color: var(--cs-text);
  font-weight: 500;
}
</style>
