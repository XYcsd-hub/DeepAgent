/** 工单管理接口。 */

import request from './request'

/** 工单列表 */
export function listTickets(params) {
  return request.get('/tickets', { params })
}

/** 新建工单 */
export function createTicket(data) {
  return request.post('/tickets', data)
}

/** 工单详情 */
export function getTicket(id) {
  return request.get(`/tickets/${id}`)
}

/** 更新工单 */
export function updateTicket(id, data) {
  return request.put(`/tickets/${id}`, data)
}

/** 分配工单 */
export function assignTicket(id, data) {
  return request.post(`/tickets/${id}/assign`, data)
}

/** 变更工单状态 */
export function updateTicketStatus(id, data) {
  return request.post(`/tickets/${id}/status`, data)
}

/** 关闭工单 */
export function closeTicket(id, data) {
  return request.post(`/tickets/${id}/close`, data || {})
}

/** 工单统计概览 */
export function getTicketStats() {
  return request.get('/tickets/stats/overview')
}

/** 升级工单 */
export function escalateTicket(id, data) {
  return request.post(`/tickets/${id}/escalate`, data)
}

/** 工单处理日志 */
export function getTicketLogs(id) {
  return request.get(`/tickets/${id}/logs`)
}

/** 追加工单处理记录 */
export function addTicketLog(id, data) {
  return request.post(`/tickets/${id}/logs`, data)
}

/** 重新分类工单 */
export function classifyTicket(id) {
  return request.post(`/tickets/${id}/classify`)
}
