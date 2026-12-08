/** 事件查询接口（事件溯源）。 */

import request from './request'

/** 事件列表（支持 correlation_id / event_type / limit） */
export function listEvents(params) {
  return request.get('/events', { params })
}

/** 事件详情 */
export function getEvent(id) {
  return request.get(`/events/${id}`)
}
