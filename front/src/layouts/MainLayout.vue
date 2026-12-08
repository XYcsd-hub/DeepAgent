<template>
  <el-container class="main-layout">
    <!-- 深色侧边栏：可折叠，宽度随折叠状态变化 -->
    <el-aside class="main-aside" :width="sidebarWidth">
      <AppSidebar :collapsed="collapsed" />
    </el-aside>

    <el-container class="main-container" direction="vertical">
      <AppHeader :collapsed="collapsed" @toggle="toggleCollapse" />
      <el-main class="main-content">
        <AppBreadcrumb />
        <router-view v-slot="{ Component }">
          <transition name="fade" mode="out-in">
            <component :is="Component" :key="route.fullPath" />
          </transition>
        </router-view>
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup>
/** 管理后台主布局：侧边栏 + 顶栏 + 内容区，小于 1200px 自动收起侧边栏。 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import AppSidebar from '@/components/common/AppSidebar.vue'
import AppHeader from '@/components/common/AppHeader.vue'
import AppBreadcrumb from '@/components/common/AppBreadcrumb.vue'
import { useUserStore } from '@/stores/user'

const COLLAPSE_KEY = 'cs_sidebar_collapsed'

const route = useRoute()
const userStore = useUserStore()
const collapsed = ref(localStorage.getItem(COLLAPSE_KEY) === '1')

const sidebarWidth = computed(() => (collapsed.value ? '64px' : '232px'))

function toggleCollapse() {
  collapsed.value = !collapsed.value
  localStorage.setItem(COLLAPSE_KEY, collapsed.value ? '1' : '0')
}

/** 窄屏自动收起（< 1200px） */
function handleResize() {
  if (window.innerWidth < 1200) {
    collapsed.value = true
  }
}

onMounted(() => {
  handleResize()
  window.addEventListener('resize', handleResize)
  // 刷新页面后恢复用户资料（失败不阻塞布局）
  if (userStore.isLoggedIn && !userStore.profile) {
    userStore.loadProfile().catch(() => {})
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
})
</script>

<style scoped>
.main-layout {
  height: 100vh;
  width: 100%;
  overflow: hidden;
  background: var(--cs-bg);
}

.main-aside {
  background: var(--cs-sidebar-bg);
  transition: width 0.22s ease;
  overflow: hidden;
  box-shadow: 2px 0 12px rgba(9, 15, 28, 0.18);
  z-index: 10;
}

.main-container {
  min-width: 0;
  height: 100vh;
}

.main-content {
  padding: 18px 22px 24px;
  background: var(--cs-bg);
  overflow-y: auto;
}

@media (max-width: 768px) {
  .main-content {
    padding: 12px;
  }
}
</style>
