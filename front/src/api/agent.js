/** Agent 管理接口。 */

import request from './request'

/** Agent 配置列表 */
export function listAgents(params) {
  return request.get('/agents', { params })
}

/** 新建 Agent 配置 */
export function createAgent(data) {
  return request.post('/agents', data)
}

/** Agent 详情 */
export function getAgent(id) {
  return request.get(`/agents/${id}`)
}

/** 更新 Agent 配置 */
export function updateAgent(id, data) {
  return request.put(`/agents/${id}`, data)
}

/** 删除 Agent */
export function deleteAgent(id) {
  return request.delete(`/agents/${id}`)
}

/** 手动运行 Agent */
export function runAgent(id, data) {
  return request.post(`/agents/${id}/run`, data)
}

/** Agent 运行状态 */
export function getAgentStatus(id) {
  return request.get(`/agents/${id}/status`)
}

/** Agent 关联任务列表 */
export function getAgentTasks(id, params) {
  return request.get(`/agents/${id}/tasks`, { params })
}
