<template>
  <div class="data-table">
    <el-table
      v-loading="loading"
      :data="data"
      :row-key="rowKey"
      :height="height"
      :max-height="maxHeight"
      :border="border"
      :stripe="stripe"
      style="width: 100%"
      @row-click="handleRowClick"
      @selection-change="handleSelectionChange"
    >
      <el-table-column v-if="selectable" type="selection" width="46" align="center" />
      <el-table-column v-if="showIndex" type="index" label="#" width="56" align="center" />

      <el-table-column
        v-for="col in columns"
        :key="col.prop || col.label"
        :prop="col.prop"
        :label="col.label"
        :width="col.width"
        :min-width="col.minWidth || 110"
        :align="col.align || 'left'"
        :fixed="col.fixed"
        :sortable="col.sortable || false"
        :show-overflow-tooltip="col.tooltip !== false"
      >
        <template #default="scope">
          <slot
            :name="`col-${col.prop}`"
            :row="scope.row"
            :index="scope.$index"
            :value="scope.row[col.prop]"
          >
            {{ renderCell(col, scope.row) }}
          </slot>
        </template>
      </el-table-column>

      <el-table-column
        v-if="$slots.actions"
        label="操作"
        :width="actionWidth"
        fixed="right"
        align="center"
      >
        <template #default="scope">
          <div class="data-table__actions">
            <slot name="actions" :row="scope.row" :index="scope.$index" />
          </div>
        </template>
      </el-table-column>

      <template #empty>
        <el-empty :description="emptyText" :image-size="76" />
      </template>
    </el-table>

    <div v-if="showPagination" class="data-table__footer">
      <el-pagination
        background
        layout="total, sizes, prev, pager, next, jumper"
        :total="total"
        :current-page="page"
        :page-size="pageSize"
        :page-sizes="pageSizes"
        @current-change="handlePageChange"
        @size-change="handleSizeChange"
      />
    </div>
  </div>
</template>

<script setup>
/**
 * 通用数据表格：Element Plus el-table 封装 + 分页 + 空状态。
 * 列配置：{ prop, label, width, minWidth, align, fixed, sortable, format(row) }
 * 单元格定制：<template #col-status="{ row }">...</template>
 */
import { PAGE_SIZES } from '@/utils/constants'

const props = defineProps({
  columns: { type: Array, default: () => [] },
  data: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
  total: { type: Number, default: 0 },
  page: { type: Number, default: 1 },
  pageSize: { type: Number, default: 10 },
  pageSizes: { type: Array, default: () => PAGE_SIZES },
  showPagination: { type: Boolean, default: true },
  selectable: { type: Boolean, default: false },
  showIndex: { type: Boolean, default: false },
  rowKey: { type: String, default: 'id' },
  emptyText: { type: String, default: '暂无数据' },
  height: { type: [String, Number], default: undefined },
  maxHeight: { type: [String, Number], default: undefined },
  border: { type: Boolean, default: true },
  stripe: { type: Boolean, default: true },
  actionWidth: { type: [String, Number], default: 170 },
  clickable: { type: Boolean, default: false }
})

const emit = defineEmits(['update:page', 'update:pageSize', 'change', 'row-click', 'selection-change'])

/** 单元格默认渲染 */
function renderCell(col, row) {
  const value = row?.[col.prop]
  if (typeof col.format === 'function') return col.format(value, row)
  if (value === null || value === undefined || value === '') return '—'
  return value
}

function handlePageChange(page) {
  emit('update:page', page)
  emit('change')
}

function handleSizeChange(size) {
  emit('update:pageSize', size)
  emit('update:page', 1)
  emit('change')
}

function handleSelectionChange(rows) {
  emit('selection-change', rows)
}

function handleRowClick(row, column, event) {
  if (!props.clickable) return
  emit('row-click', row, column, event)
}
</script>

<style scoped>
.data-table {
  background: var(--cs-card-bg);
  border-radius: var(--cs-radius);
  box-shadow: var(--cs-shadow);
  border: 1px solid rgba(232, 236, 244, 0.8);
  padding: 4px 0 0;
  overflow: hidden;
}

.data-table__actions {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 2px;
  flex-wrap: wrap;
}

.data-table__actions :deep(.el-button) {
  padding: 4px 6px;
  font-size: 13px;
}

.data-table__footer {
  display: flex;
  justify-content: flex-end;
  padding: 12px 16px 14px;
  border-top: 1px solid var(--cs-border);
}
</style>
