/** 订单管理接口。 */

import request from './request'

/** 订单列表 */
export function listOrders(params) {
  return request.get('/orders', { params })
}

/** 新建订单 */
export function createOrder(data) {
  return request.post('/orders', data)
}

/** 订单详情 */
export function getOrder(id) {
  return request.get(`/orders/${id}`)
}

/** 更新订单 */
export function updateOrder(id, data) {
  return request.put(`/orders/${id}`, data)
}

/** 取消订单 */
export function cancelOrder(id, data) {
  return request.post(`/orders/${id}/cancel`, data || {})
}

/** 订单状态时间线 */
export function getOrderTimeline(id) {
  return request.get(`/orders/${id}/timeline`)
}

/** 售后问题分析 */
export function afterSalesAnalysis(id, data) {
  return request.post(`/orders/${id}/after-sales-analysis`, data)
}
