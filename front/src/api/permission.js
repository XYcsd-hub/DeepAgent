/** 权限与审批接口。 */

import request from './request'

/** 角色列表 */
export function listRoles() {
  return request.get('/permissions/roles')
}

/** 指定角色的权限集合 */
export function getRolePermissions(role) {
  return request.get(`/permissions/roles/${role}/permissions`)
}

/** 保存角色权限（提交 { permissions } 结构） */
export function updateRolePermissions(role, data) {
  return request.put(`/permissions/roles/${role}/permissions`, data)
}

/** 审批单列表（可按 status 过滤，config 可传 { silent: true }） */
export function listApprovals(params, config = {}) {
  return request.get('/permissions/approvals', { params, ...config })
}

/** 同意审批 */
export function approveApproval(approvalNo, data) {
  return request.post(`/permissions/approvals/${approvalNo}/approve`, data || {})
}

/** 驳回审批 */
export function rejectApproval(approvalNo, data) {
  return request.post(`/permissions/approvals/${approvalNo}/reject`, data || {})
}
