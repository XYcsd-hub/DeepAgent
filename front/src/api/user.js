/** 用户管理接口（后台操作员账号）。 */

import request from './request'

/** 用户列表（分页 + 关键字/角色筛选） */
export function listUsers(params) {
  return request.get('/users', { params })
}

/** 新建用户 */
export function createUser(data) {
  return request.post('/users', data)
}

/** 用户详情 */
export function getUser(id) {
  return request.get(`/users/${id}`)
}

/** 更新用户 */
export function updateUser(id, data) {
  return request.put(`/users/${id}`, data)
}

/** 删除用户 */
export function deleteUser(id) {
  return request.delete(`/users/${id}`)
}

/** 重置用户密码 */
export function resetPassword(id, data) {
  return request.post(`/users/${id}/reset-password`, data)
}
