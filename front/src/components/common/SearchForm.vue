<template>
  <div class="search-form card">
    <el-form :model="model" inline class="search-form__form" @submit.prevent>
      <el-form-item v-for="field in fields" :key="field.prop" :label="field.label">
        <!-- 下拉筛选 -->
        <el-select
          v-if="field.type === 'select'"
          v-model="model[field.prop]"
          :placeholder="field.placeholder || `请选择${field.label}`"
          :style="{ width: field.width || '150px' }"
          clearable
          @change="field.immediate !== false && emit('search')"
        >
          <el-option
            v-for="option in field.options || []"
            :key="option.value"
            :label="option.label"
            :value="option.value"
          />
        </el-select>

        <!-- 日期范围 -->
        <el-date-picker
          v-else-if="field.type === 'daterange'"
          v-model="model[field.prop]"
          type="daterange"
          range-separator="至"
          start-placeholder="开始日期"
          end-placeholder="结束日期"
          value-format="YYYY-MM-DD"
          :style="{ width: field.width || '240px' }"
        />

        <!-- 数字 -->
        <el-input-number
          v-else-if="field.type === 'number'"
          v-model="model[field.prop]"
          :min="field.min ?? 0"
          :controls="false"
          :style="{ width: field.width || '130px' }"
        />

        <!-- 默认文本输入 -->
        <el-input
          v-else
          v-model="model[field.prop]"
          :placeholder="field.placeholder || `请输入${field.label}`"
          :style="{ width: field.width || '180px' }"
          clearable
          @keyup.enter="emit('search')"
        />
      </el-form-item>

      <el-form-item class="search-form__actions">
        <el-button type="primary" :loading="loading" @click="emit('search')">
          <el-icon><Search /></el-icon>查询
        </el-button>
        <el-button @click="handleReset">
          <el-icon><Refresh /></el-icon>重置
        </el-button>
        <slot name="extra" />
      </el-form-item>
    </el-form>
  </div>
</template>

<script setup>
/**
 * 通用搜索表单：字段驱动渲染，支持 input / select / daterange / number。
 * 用法：
 * <SearchForm :fields="fields" v-model="query" :loading="loading" @search="fetchList" />
 */
import { computed } from 'vue'

const props = defineProps({
  fields: { type: Array, default: () => [] },
  modelValue: { type: Object, default: () => ({}) },
  loading: { type: Boolean, default: false }
})

const emit = defineEmits(['update:modelValue', 'search', 'reset'])

const model = computed(() => props.modelValue)

function handleReset() {
  props.fields.forEach((field) => {
    model.value[field.prop] = field.type === 'select' ? '' : ''
  })
  emit('update:modelValue', model.value)
  emit('reset')
  emit('search')
}
</script>

<style scoped>
.search-form {
  padding: 16px 20px 0;
}

.search-form__form :deep(.el-form-item) {
  margin-bottom: 16px;
  margin-right: 18px;
}

.search-form__form :deep(.el-form-item__label) {
  font-size: 13px;
  color: var(--cs-text-secondary);
}

.search-form__actions {
  margin-right: 0 !important;
}
</style>
