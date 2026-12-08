/** 记忆管理接口。 */

import request from './request'

/** 查询指定 owner 的记忆（客户画像 / 长期记忆） */
export function getMemory(ownerId, params) {
  return request.get(`/memory/${ownerId}`, { params })
}

/** 写入一条长期记忆 */
export function remember(data) {
  return request.post('/memory/remember', data)
}

/** 语义召回 */
export function recall(data) {
  return request.post('/memory/recall', data)
}

/** 删除记忆 */
export function deleteMemory(id) {
  return request.delete(`/memory/${id}`)
}
