/** 知识库管理接口（RAG 文档与检索）。 */

import request from './request'

/** 文档列表 */
export function listDocuments(params) {
  return request.get('/knowledge/documents', { params })
}

/** 上传文档（multipart/form-data，手动上传） */
export function uploadDocument(formData, onUploadProgress) {
  return request.post('/knowledge/documents/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 60000,
    onUploadProgress
  })
}

/** 文本导入（直接粘贴知识文本） */
export function importText(data) {
  return request.post('/knowledge/documents/text', data)
}

/** 更新文档（标题/正文/分类，正文变更会重建索引） */
export function updateDocument(docId, data) {
  return request.put(`/knowledge/documents/${docId}`, data)
}

/** 删除文档 */
export function deleteDocument(docId) {
  return request.delete(`/knowledge/documents/${docId}`)
}

/** 知识检索（BM25 + 向量 + RRF 融合） */
export function searchKnowledge(data) {
  return request.post('/knowledge/search', data, { timeout: 30000 })
}

/** 知识库统计 */
export function getStats() {
  return request.get('/knowledge/stats')
}
