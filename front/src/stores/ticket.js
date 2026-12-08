/** 工单状态：列表、统计、看板分组与状态流转。 */

import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import * as ticketApi from '@/api/ticket'
import { TICKET_BOARD_COLUMNS } from '@/utils/constants'
import { pickItems, pickTotal } from '@/utils/format'

export const useTicketStore = defineStore('ticket', () => {
  const tickets = ref([])
  const total = ref(0)
  const loading = ref(false)
  const stats = ref({})
  const boardLoading = ref(false)
  const boardSource = ref([])

  /** 看板：按状态分组 */
  const board = computed(() => {
    const grouped = {}
    TICKET_BOARD_COLUMNS.forEach((status) => {
      grouped[status] = []
    })
    boardSource.value.forEach((ticket) => {
      const status = TICKET_BOARD_COLUMNS.includes(ticket.status) ? ticket.status : 'open'
      grouped[status].push(ticket)
    })
    return grouped
  })

  /** 工单列表 */
  async function loadTickets(params = {}) {
    loading.value = true
    try {
      const data = await ticketApi.listTickets({ page: 1, page_size: 10, ...params })
      tickets.value = pickItems(data)
      total.value = pickTotal(data, tickets.value.length)
      return data
    } finally {
      loading.value = false
    }
  }

  /** 工单统计 */
  async function loadStats() {
    try {
      stats.value = (await ticketApi.getTicketStats()) || {}
    } catch {
      stats.value = {}
    }
    return stats.value
  }

  /** 看板数据（一次拉取较多数据后前端分组） */
  async function loadBoard(params = {}) {
    boardLoading.value = true
    try {
      const data = await ticketApi.listTickets({ page: 1, page_size: 200, ...params })
      boardSource.value = pickItems(data)
    } catch {
      boardSource.value = []
    } finally {
      boardLoading.value = false
    }
  }

  /** 状态流转（看板拖拽/点击） */
  async function changeStatus(id, status, extra = {}) {
    await ticketApi.updateTicketStatus(id, { status, ...extra })
    const target = boardSource.value.find((item) => String(item.id) === String(id))
    if (target) target.status = status
    const row = tickets.value.find((item) => String(item.id) === String(id))
    if (row) row.status = status
  }

  /** 本地更新一条工单（分配/更新后） */
  function patchTicket(id, patch) {
    const target = boardSource.value.find((item) => String(item.id) === String(id))
    if (target) Object.assign(target, patch)
    const row = tickets.value.find((item) => String(item.id) === String(id))
    if (row) Object.assign(row, patch)
  }

  return {
    tickets,
    total,
    loading,
    stats,
    board,
    boardLoading,
    boardSource,
    loadTickets,
    loadStats,
    loadBoard,
    changeStatus,
    patchTicket
  }
})
