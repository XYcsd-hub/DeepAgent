<template>
  <div class="document-upload card">
    <div class="card__head">
      <span class="card__title">知识录入</span>
      <el-tag size="small" type="info" round>支持 .md / .txt / .pdf / .docx</el-tag>
    </div>

    <div class="card__body">
      <el-tabs v-model="activeTab">
        <el-tab-pane label="上传文档" name="file">
          <el-upload
            v-model:file-list="fileList"
            drag
            multiple
            :auto-upload="false"
            :limit="10"
            accept=".md,.txt,.pdf,.docx"
            class="uploader"
          >
            <el-icon class="uploader__icon"><UploadFilled /></el-icon>
            <div class="uploader__text">将文件拖到此处，或<em>点击选择文件</em></div>
            <div class="uploader__hint">单个文件建议不超过 10MB，上传后将自动切分并写入向量库</div>
          </el-upload>

          <div class="upload-actions">
            <el-button
              type="primary"
              :loading="uploading"
              :disabled="!fileList.length"
              @click="submitFiles"
            >
              <el-icon><Upload /></el-icon>开始上传（{{ fileList.length }}）
            </el-button>
            <el-button :disabled="!fileList.length" @click="fileList = []">清空列表</el-button>
            <span v-if="progressText" class="text-muted text-small">{{ progressText }}</span>
          </div>
        </el-tab-pane>

        <el-tab-pane label="文本导入" name="text">
          <el-form label-position="top">
            <el-form-item label="文档标题">
              <el-input v-model="textForm.title" maxlength="120" placeholder="例如：七天无理由退货政策" />
            </el-form-item>
            <el-form-item label="正文内容">
              <el-input
                v-model="textForm.content"
                type="textarea"
                :rows="8"
                maxlength="20000"
                show-word-limit
                placeholder="粘贴知识文本，例如售后政策、产品说明、话术模板…"
              />
            </el-form-item>
          </el-form>
          <el-button type="primary" :loading="importing" @click="submitText">
            <el-icon><DocumentAdd /></el-icon>导入文本知识
          </el-button>
        </el-tab-pane>
      </el-tabs>
    </div>
  </div>
</template>

<script setup>
/** 知识文档上传组件：el-upload 手动上传 + 文本导入。 */
import { reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import * as knowledgeApi from '@/api/knowledge'
import { errorText } from '@/utils/format'

const emit = defineEmits(['uploaded'])

const activeTab = ref('file')
const fileList = ref([])
const uploading = ref(false)
const importing = ref(false)
const progressText = ref('')

const textForm = reactive({ title: '', content: '' })

/** 逐个上传，避免一次性 FormData 多文件不符合后端字段 */
async function submitFiles() {
  if (!fileList.value.length) return
  uploading.value = true
  let success = 0
  try {
    for (let index = 0; index < fileList.value.length; index += 1) {
      const file = fileList.value[index]
      const raw = file.raw
      if (!raw) continue
      progressText.value = `正在上传 ${index + 1}/${fileList.value.length}：${raw.name}`
      const formData = new FormData()
      formData.append('file', raw)
      formData.append('filename', raw.name)
      try {
        await knowledgeApi.uploadDocument(formData, (event) => {
          if (event.total) {
            const percent = Math.round((event.loaded / event.total) * 100)
            progressText.value = `正在上传 ${index + 1}/${fileList.value.length}：${raw.name}（${percent}%）`
          }
        })
        success += 1
      } catch (error) {
        ElMessage.error(`${raw.name} 上传失败：${errorText(error)}`)
      }
    }
    if (success) {
      ElMessage.success(`已成功上传 ${success} 个文档`)
      fileList.value = []
      emit('uploaded')
    }
  } finally {
    uploading.value = false
    progressText.value = ''
  }
}

async function submitText() {
  if (!textForm.content.trim()) {
    ElMessage.warning('请填写正文内容')
    return
  }
  importing.value = true
  try {
    await knowledgeApi.importText({
      title: textForm.title.trim() || undefined,
      content: textForm.content.trim()
    })
    ElMessage.success('文本知识已导入')
    textForm.title = ''
    textForm.content = ''
    emit('uploaded')
  } catch (error) {
    ElMessage.error(errorText(error, '导入失败'))
  } finally {
    importing.value = false
  }
}
</script>

<style scoped>
.uploader :deep(.el-upload-dragger) {
  border-radius: var(--cs-radius);
  border: 1px dashed #c9d3e8;
  background: #fafbff;
  padding: 26px;
  transition: border-color 0.16s ease;
}

.uploader :deep(.el-upload-dragger:hover) {
  border-color: var(--cs-primary);
}

.uploader__icon {
  font-size: 40px;
  color: var(--cs-primary);
  margin-bottom: 8px;
}

.uploader__text {
  font-size: 13px;
  color: var(--cs-text-secondary);
}

.uploader__text em {
  color: var(--cs-primary);
  font-style: normal;
}

.uploader__hint {
  margin-top: 6px;
  font-size: 12px;
  color: var(--cs-text-muted);
}

.upload-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 14px;
  flex-wrap: wrap;
}
</style>
