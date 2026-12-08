/** 工具管理接口。 */

import request from './request'

/** 工具列表（可按角色过滤） */
export function listTools(params) {
  return request.get('/tools', { params })
}

/** 工具详情 */
export function getTool(name) {
  return request.get(`/tools/${name}`)
}

/** 执行工具（调试用，高风险工具会触发审批） */
export function executeTool(name, data) {
  return request.post(`/tools/${name}/execute`, data || {})
}
