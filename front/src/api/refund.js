/** 退款管理接口。 */

import request from './request'

/** 退款申请列表 */
export function listRefunds(params) {
  return request.get('/refunds', { params })
}

/** 新建退款申请 */
export function createRefund(data) {
  return request.post('/refunds', data)
}

/** 退款详情 */
export function getRefund(id) {
  return request.get(`/refunds/${id}`)
}

/** 退款资格校验 */
export function checkEligibility(data) {
  return request.post('/refunds/eligibility', data)
}

/** 审批通过 */
export function approveRefund(id, data) {
  return request.post(`/refunds/${id}/approve`, data || {})
}

/** 审批驳回 */
export function rejectRefund(id, data) {
  return request.post(`/refunds/${id}/reject`, data || {})
}
