/** 物流管理接口。 */

import request from './request'

/** 物流列表 */
export function listLogistics(params) {
  return request.get('/logistics', { params })
}

/** 物流详情 */
export function getLogistics(id) {
  return request.get(`/logistics/${id}`)
}

/** 按运单号查询轨迹 */
export function trackLogistics(trackingNo) {
  return request.get(`/logistics/track/${trackingNo}`)
}

/** 上报物流异常 */
export function reportIssue(id, data) {
  return request.post(`/logistics/${id}/report-issue`, data)
}

/** 物流状态分析（停滞时长、异常类型与建议） */
export function analyzeLogistics(id) {
  return request.get(`/logistics/${id}/analysis`)
}
