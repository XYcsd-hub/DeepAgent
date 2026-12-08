/** 客户状态：列表分页、详情、订单与历史记录缓存。 */

import { ref } from 'vue'
import { defineStore } from 'pinia'
import * as customerApi from '@/api/customer'
import { pickItems, pickTotal } from '@/utils/format'

export const useCustomerStore = defineStore('customer', () => {
  const customers = ref([])
  const total = ref(0)
  const loading = ref(false)
  const current = ref(null)
  const orders = ref([])
  const history = ref([])

  /** 客户列表 */
  async function loadCustomers(params = {}) {
    loading.value = true
    try {
      const data = await customerApi.listCustomers({ page: 1, page_size: 10, ...params })
      customers.value = pickItems(data)
      total.value = pickTotal(data, customers.value.length)
      return data
    } finally {
      loading.value = false
    }
  }

  /** 客户详情 */
  async function loadCustomer(id) {
    loading.value = true
    try {
      current.value = await customerApi.getCustomer(id)
      return current.value
    } finally {
      loading.value = false
    }
  }

  /** 客户订单 */
  async function loadOrders(id, params = {}) {
    try {
      orders.value = pickItems(await customerApi.getCustomerOrders(id, params))
    } catch {
      orders.value = []
    }
    return orders.value
  }

  /** 客户历史记录 */
  async function loadHistory(id, params = {}) {
    try {
      history.value = pickItems(await customerApi.getCustomerHistory(id, params))
    } catch {
      history.value = []
    }
    return history.value
  }

  function clearCurrent() {
    current.value = null
    orders.value = []
    history.value = []
  }

  return {
    customers,
    total,
    loading,
    current,
    orders,
    history,
    loadCustomers,
    loadCustomer,
    loadOrders,
    loadHistory,
    clearCurrent
  }
})
