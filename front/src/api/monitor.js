/** 系统监控接口。 */

import request from './request'

/** 监控总览 */
export function getOverview() {
  return request.get('/monitor/overview')
}

/** 运行中任务 */
export function getTasks(params) {
  return request.get('/monitor/tasks', { params })
}

/** 工具调用统计 */
export function getTools(params) {
  return request.get('/monitor/tools', { params })
}

/** 事件流监控 */
export function getEvents(params) {
  return request.get('/monitor/events', { params })
}

/** 执行日志 */
export function getLogs(params) {
  return request.get('/monitor/logs', { params })
}

/** 性能指标 */
export function getMetrics() {
  return request.get('/monitor/metrics')
}

/** 异常监控（失败任务/工具/事件 + 依赖健康） */
export function getExceptions() {
  return request.get('/monitor/exceptions')
}

/** 工具执行日志 */
export function getToolLogs(params) {
  return request.get('/monitor/tool-logs', { params })
}

/** 健康检查（根路径 /health） */
export function getHealth() {
  return request.get('/health')
}

/** 存活探针 */
export function getHealthLive() {
  return request.get('/health/live')
}

/** 就绪探针（依赖组件状态） */
export function getHealthReady() {
  return request.get('/health/ready')
}
