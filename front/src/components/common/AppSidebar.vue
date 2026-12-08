<template>
  <div class="sidebar" :class="{ 'sidebar--collapsed': collapsed }">
    <!-- 品牌区 -->
    <div class="sidebar__brand">
      <img src="/logo.svg" class="sidebar__logo" alt="系统 Logo" />
      <div v-show="!collapsed" class="sidebar__brand-text">
        <span class="sidebar__name">智服工单台</span>
        <span class="sidebar__sub">AI SERVICE DESK</span>
      </div>
    </div>

    <!-- 菜单分组 -->
    <el-scrollbar class="sidebar__scroll">
      <el-menu
        :default-active="activeMenu"
        :default-openeds="defaultOpeneds"
        :collapse="collapsed"
        :collapse-transition="false"
        router
        class="sidebar__menu"
        background-color="transparent"
        text-color="#a7b3cc"
        active-text-color="#ffffff"
      >
        <el-sub-menu v-for="group in visibleGroups" :key="group.title" :index="group.title">
          <template #title>
            <el-icon><component :is="group.icon" /></el-icon>
            <span>{{ group.title }}</span>
          </template>
          <el-menu-item v-for="item in group.items" :key="item.path" :index="item.path">
            <el-icon><component :is="item.icon" /></el-icon>
            <template #title>{{ item.title }}</template>
          </el-menu-item>
        </el-sub-menu>
      </el-menu>
    </el-scrollbar>

    <!-- 底部状态 -->
    <div class="sidebar__footer">
      <template v-if="!collapsed">
        <div class="sidebar__status">
          <span class="dot dot--pulse"></span>
          <span>Harness 运行中</span>
        </div>
        <span class="sidebar__version">v1.0.0</span>
      </template>
      <span v-else class="dot dot--pulse"></span>
    </div>
  </div>
</template>

<script setup>
/** 深色侧边栏：8 个业务分组，支持折叠，详情页高亮所属父菜单。 */
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { MENU_GROUPS } from '@/utils/constants'
import { useUserStore } from '@/stores/user'

defineProps({
  collapsed: { type: Boolean, default: false }
})

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()

const MENU_PATHS = MENU_GROUPS.flatMap((group) => group.items.map((item) => item.path))

/** 按当前用户角色过滤菜单（路由 meta.roles 为唯一依据） */
const visibleGroups = computed(() => {
  const roles = userStore.roles?.length
    ? userStore.roles
    : [userStore.role].filter(Boolean)
  return MENU_GROUPS.map((group) => ({
    ...group,
    items: group.items.filter((item) => {
      const resolved = router.resolve(item.path)
      const required = resolved.meta?.roles
      return !required || required.some((role) => roles.includes(role))
    })
  })).filter((group) => group.items.length)
})

/** 当前高亮菜单：精确匹配优先，其次匹配最长父路径 */
const activeMenu = computed(() => {
  const path = route.path
  if (MENU_PATHS.includes(path)) return path
  const matched = MENU_PATHS.filter(
    (item) => item !== '/dashboard' && (path === item || path.startsWith(`${item}/`))
  ).sort((a, b) => b.length - a.length)
  return matched[0] || '/dashboard'
})

/** 默认展开当前菜单所在分组 */
const defaultOpeneds = computed(() => {
  const group = MENU_GROUPS.find((item) =>
    item.items.some((menu) => menu.path === activeMenu.value)
  )
  return group ? [group.title] : ['概览']
})
</script>

<style scoped>
.sidebar {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: linear-gradient(180deg, #111a2e 0%, #0d1526 100%);
  color: #ffffff;
}

.sidebar__brand {
  height: 64px;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 0 18px;
  flex-shrink: 0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
  overflow: hidden;
}

.sidebar--collapsed .sidebar__brand {
  justify-content: center;
  padding: 0;
}

.sidebar__logo {
  width: 32px;
  height: 32px;
  border-radius: 9px;
  flex-shrink: 0;
  box-shadow: 0 4px 14px rgba(79, 110, 247, 0.4);
}

.sidebar__brand-text {
  display: flex;
  flex-direction: column;
  white-space: nowrap;
}

.sidebar__name {
  font-size: 15px;
  font-weight: 600;
  letter-spacing: 0.5px;
}

.sidebar__sub {
  font-size: 10px;
  color: rgba(255, 255, 255, 0.4);
  letter-spacing: 1.4px;
}

.sidebar__scroll {
  flex: 1;
  min-height: 0;
}

.sidebar__menu {
  border-right: none;
  padding: 8px 8px 12px;
}

.sidebar__menu:not(.el-menu--collapse) {
  width: 100%;
}

/* 折叠时去掉左右内边距，保证 64px 宽度完整显示图标 */
.sidebar--collapsed .sidebar__menu {
  padding: 8px 0 12px;
}

.sidebar__menu.el-menu--collapse {
  width: 100%;
}

/* 兜底基础文字色（Element Plus 菜单主题属性变更时仍保持深色侧栏可读） */
.sidebar__menu :deep(.el-menu-item),
.sidebar__menu :deep(.el-sub-menu__title) {
  color: #a7b3cc;
}

/* 一级分组标题 */
.sidebar__menu :deep(.el-sub-menu__title) {
  height: 42px;
  line-height: 42px;
  border-radius: 8px;
  margin: 2px 0;
  font-size: 13px;
}

.sidebar__menu :deep(.el-sub-menu__title:hover) {
  background: rgba(255, 255, 255, 0.06);
  color: #ffffff;
}

.sidebar__menu :deep(.el-menu-item) {
  height: 38px;
  line-height: 38px;
  border-radius: 8px;
  margin: 2px 0;
  font-size: 13px;
}

.sidebar__menu :deep(.el-menu-item:hover) {
  background: rgba(255, 255, 255, 0.07);
  color: #ffffff;
}

.sidebar__menu :deep(.el-menu-item.is-active) {
  background: linear-gradient(90deg, #4f6ef7 0%, #3f5be0 100%);
  color: #ffffff;
  box-shadow: 0 6px 16px rgba(79, 110, 247, 0.38);
}

.sidebar__menu :deep(.el-sub-menu .el-menu) {
  background: transparent;
  padding-left: 6px;
}

.sidebar__menu :deep(.el-sub-menu.is-active > .el-sub-menu__title) {
  color: #ffffff;
}

.sidebar__footer {
  flex-shrink: 0;
  border-top: 1px solid rgba(255, 255, 255, 0.06);
  padding: 12px 18px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-height: 48px;
  align-items: center;
  justify-content: center;
}

.sidebar__status {
  display: flex;
  align-items: center;
  font-size: 12px;
  color: rgba(255, 255, 255, 0.62);
}

.sidebar__version {
  font-size: 11px;
  color: rgba(255, 255, 255, 0.28);
  letter-spacing: 0.5px;
}
</style>
