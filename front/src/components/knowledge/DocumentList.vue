<template>
  <div class="document-list card">
    <div class="card__head">
      <div class="card__title">
        文档列表
        <el-tag size="small" type="info" round>{{ documents.length }} 个</el-tag>
      </div>
      <el-button text size="small" :loading="loading" @click="load">
        <el-icon><Refresh /></el-icon>刷新
      </el-button>
    </div>

    <div v-loading="loading" class="card__body card__body--flush">
      <el-table v-if="documents.length" :data="documents" size="small" border>
        <el-table-column prop="doc_id" label="文档 ID" min-width="180">
          <template #default="{ row }">
            <span class="mono">{{ row.doc_id || row.id || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="name" label="文档名称" min-width="220">
          <template #default="{ row }">
            {{ row.name || row.title || row.filename || '未命名文档' }}
          </template>
        </el-table-column>
        <el-table-column prop="chunks" label="切片数" width="90" align="center">
          <template #default="{ row }">{{ row.chunks ?? row.chunk_count ?? '—' }}</template>
        </el-table-column>
        <el-table-column prop="size" label="大小" width="110" align="right">
          <template #default="{ row }">{{ formatSize(row.size) }}</template>
        </el-table-column>
        <el-table-column prop="created_at" label="上传时间" width="170">
          <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="160" align="center" fixed="right">
          <template #default="{ row }">
            <el-button text size="small" type="primary" @click="openEdit(row)">
              <el-icon><Edit /></el-icon>编辑
            </el-button>
            <el-button text size="small" type="danger" @click="remove(row)">
              <el-icon><Delete /></el-icon>删除
            </el-button>
          </template>
        </el-table-column>
        <template #empty>
          <el-empty description="暂无知识文档" :image-size="76" />
        </template>
      </el-table>

      <el-empty v-else :description="error || '暂无知识文档，请先上传或导入'" :image-size="80" />
    </div>

    <el-dialog
      v-model="editVisible"
      title="编辑知识文档"
      width="640px"
      :close-on-click-modal="false"
    >
      <el-form label-width="80px">
        <el-form-item label="标题">
          <el-input v-model="editForm.title" maxlength="200" show-word-limit />
        </el-form-item>
        <el-form-item label="分类">
          <el-input v-model="editForm.category" maxlength="100" placeholder="例如：退款 / 物流 / 会员" />
        </el-form-item>
        <el-form-item label="正文">
          <el-input
            v-model="editForm.content"
            type="textarea"
            :rows="10"
            placeholder="修改正文后保存会重建分块与向量索引"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submitEdit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
/** 知识文档列表：展示切片情况，支持编辑与删除。 */
import { reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import * as knowledgeApi from '@/api/knowledge'
import { errorText, formatDateTime, pickItems } from '@/utils/format'

const emit = defineEmits(['changed'])

const documents = ref([])
const loading = ref(false)
const error = ref('')
const editVisible = ref(false)
const saving = ref(false)
const editingId = ref('')
const editForm = reactive({ title: '', content: '', category: '' })

function formatSize(size) {
  const bytes = Number(size)
  if (!Number.isFinite(bytes) || bytes <= 0) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    documents.value = pickItems(await knowledgeApi.listDocuments())
  } catch (err) {
    documents.value = []
    error.value = '文档列表加载失败，请确认后端知识库接口已启动'
  } finally {
    loading.value = false
  }
}

function openEdit(row) {
  editingId.value = row.id || row.doc_id
  editForm.title = row.title || row.name || ''
  editForm.content = row.content || ''
  editForm.category = row.category || row.metadata?.category || ''
  editVisible.value = true
}

async function submitEdit() {
  if (!editingId.value) {
    ElMessage.warning('缺少文档 ID，无法保存')
    return
  }
  if (!editForm.title.trim()) {
    ElMessage.warning('请填写文档标题')
    return
  }
  if (!editForm.content.trim()) {
    ElMessage.warning('请填写正文内容')
    return
  }
  saving.value = true
  try {
    await knowledgeApi.updateDocument(editingId.value, {
      title: editForm.title.trim(),
      content: editForm.content.trim(),
      category: editForm.category.trim() || undefined
    })
    ElMessage.success('文档已更新，索引已重建')
    editVisible.value = false
    await load()
    emit('changed')
  } catch (err) {
    ElMessage.error(errorText(err, '更新失败'))
  } finally {
    saving.value = false
  }
}

async function remove(row) {
  const docId = row.doc_id || row.id
  try {
    await ElMessageBox.confirm(`确认删除文档「${row.name || row.title || docId}」？`, '删除文档', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  try {
    await knowledgeApi.deleteDocument(docId)
    ElMessage.success('文档已删除')
    documents.value = documents.value.filter((item) => (item.doc_id || item.id) !== docId)
    emit('changed')
  } catch (err) {
    ElMessage.error(errorText(err, '删除失败'))
  }
}

defineExpose({ load })

load()
</script>
