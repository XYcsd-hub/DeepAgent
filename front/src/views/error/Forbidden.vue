<template>
  <div class="page">
    <div class="card card--pad forbidden">
      <el-result
        icon="warning"
        title="无权访问该页面"
        sub-title="当前账号没有访问权限。如需开通，请联系管理员分配角色。"
      >
        <template #extra>
          <el-button type="primary" @click="router.push('/dashboard')">
            返回工作台
          </el-button>
          <el-button @click="router.back()">返回上一页</el-button>
        </template>
      </el-result>
      <div class="forbidden__hint text-muted text-small">
        当前角色：{{ userStore.roles?.join(' / ') || userStore.role || '未知' }}
      </div>
    </div>
  </div>
</template>

<script setup>
/** 403 页面：角色无权访问时展示，并提供返回入口。 */
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'

const router = useRouter()
const userStore = useUserStore()
</script>

<style scoped>
.forbidden {
  min-height: 420px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
}

.forbidden__hint {
  margin-top: 4px;
}
</style>
