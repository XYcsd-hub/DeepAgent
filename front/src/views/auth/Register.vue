<template>
  <div class="register">
    <h2 class="register__title">创建账号</h2>
    <p class="register__sub">注册后可进入智能客服工作台，默认根据角色分配权限</p>

    <el-form
      ref="formRef"
      :model="form"
      :rules="rules"
      size="large"
      label-position="top"
      @submit.prevent="submit"
    >
      <el-form-item label="用户名" prop="username">
        <el-input v-model="form.username" placeholder="3-64 个字符" clearable />
      </el-form-item>
      <el-form-item label="邮箱" prop="email">
        <el-input v-model="form.email" placeholder="name@example.com" clearable />
      </el-form-item>
      <el-alert
        type="info"
        :closable="false"
        title="公开注册默认创建「客户」账号；客服/管理员账号需由管理员在用户管理中开通"
        class="register__hint"
      />
      <el-form-item label="密码" prop="password">
        <el-input v-model="form.password" type="password" show-password placeholder="至少 6 位" />
      </el-form-item>
      <el-form-item label="确认密码" prop="confirmPassword">
        <el-input
          v-model="form.confirmPassword"
          type="password"
          show-password
          placeholder="再次输入密码"
          @keyup.enter="submit"
        />
      </el-form-item>

      <el-button type="primary" class="register__submit" :loading="loading" @click="submit">
        注 册
      </el-button>
    </el-form>

    <div class="register__footer">
      已有账号？<router-link to="/login">返回登录</router-link>
    </div>
  </div>
</template>

<script setup>
/** 注册页：校验通过后调用 POST /auth/register，成功跳转登录页。 */
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import * as authApi from '@/api/auth'
import { errorText } from '@/utils/format'

const router = useRouter()
const formRef = ref(null)
const loading = ref(false)

const form = reactive({
  username: '',
  email: '',
  password: '',
  confirmPassword: ''
})

const validateConfirm = (rule, value, callback) => {
  if (!value) {
    callback(new Error('请再次输入密码'))
  } else if (value !== form.password) {
    callback(new Error('两次输入的密码不一致'))
  } else {
    callback()
  }
}

const rules = {
  username: [
    { required: true, message: '请输入用户名', trigger: 'blur' },
    { min: 3, max: 64, message: '用户名长度为 3-64 个字符', trigger: 'blur' }
  ],
  email: [
    { required: true, message: '请输入邮箱', trigger: 'blur' },
    { type: 'email', message: '邮箱格式不正确', trigger: 'blur' }
  ],
  password: [
    { required: true, message: '请输入密码', trigger: 'blur' },
    { min: 6, max: 64, message: '密码长度为 6-64 个字符', trigger: 'blur' }
  ],
  confirmPassword: [{ required: true, validator: validateConfirm, trigger: 'blur' }]
}

async function submit() {
  if (!formRef.value) return
  try {
    await formRef.value.validate()
  } catch {
    return
  }

  loading.value = true
  try {
    await authApi.register({
      username: form.username.trim(),
      email: form.email.trim(),
      password: form.password
    })
    ElMessage.success('注册成功，请使用新账号登录')
    router.push('/login')
  } catch (error) {
    ElMessage.error(errorText(error, '注册失败，请稍后重试'))
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.register__title {
  margin: 0 0 6px;
  font-size: 22px;
  font-weight: 600;
  color: var(--cs-text);
}

.register__sub {
  margin: 0 0 16px;
  font-size: 13px;
  color: var(--cs-text-muted);
  line-height: 1.7;
}

.register__submit {
  width: 100%;
  height: 42px;
  font-size: 15px;
  letter-spacing: 3px;
  border-radius: 10px;
  background: linear-gradient(135deg, #5b7bff, #3f5be0);
  border: none;
  margin-top: 4px;
}

.register__hint {
  margin-bottom: 16px;
  border-radius: 8px;
}

.register__footer {
  margin-top: 16px;
  text-align: center;
  font-size: 13px;
  color: var(--cs-text-muted);
}
</style>
