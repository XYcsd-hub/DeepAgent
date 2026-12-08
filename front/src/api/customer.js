/** 客户管理接口。 */

import request from './request'

/** 客户列表（关键字 / 会员等级 / 手机号） */
export function listCustomers(params) {
  return request.get('/customers', { params })
}

/** 新建客户 */
export function createCustomer(data) {
  return request.post('/customers', data)
}

/** 客户详情 */
export function getCustomer(id) {
  return request.get(`/customers/${id}`)
}

/** 更新客户资料 */
export function updateCustomer(id, data) {
  return request.put(`/customers/${id}`, data)
}

/** 删除客户 */
export function deleteCustomer(id) {
  return request.delete(`/customers/${id}`)
}

/** 客户的订单列表 */
export function getCustomerOrders(id, params) {
  return request.get(`/customers/${id}/orders`, { params })
}

/** 客户历史记录（会话/工单/投诉等） */
export function getCustomerHistory(id, params) {
  return request.get(`/customers/${id}/history`, { params })
}
