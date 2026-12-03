<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <div class="stats-grid">
        <div class="stat-card info">
          <div class="stat-label">{{ t('restocking.budget') }}</div>
          <div class="stat-value">{{ money(budget) }}</div>
        </div>
        <div class="stat-card success">
          <div class="stat-label">{{ t('restocking.orderTotal') }}</div>
          <div class="stat-value">{{ money(selectedTotal) }}</div>
        </div>
        <div class="stat-card warning">
          <div class="stat-label">{{ t('restocking.remaining') }}</div>
          <div class="stat-value">{{ money(remaining) }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('restocking.longestLeadTime') }}</div>
          <div class="stat-value">{{ t('restocking.days', { count: longestLeadTime }) }}</div>
        </div>
      </div>

      <div class="card budget-card">
        <label class="budget-label" for="budget-slider">
          {{ t('restocking.budget') }}: <strong>{{ money(budget) }}</strong>
        </label>
        <input
          id="budget-slider"
          v-model.number="budget"
          class="budget-slider"
          type="range"
          min="0"
          :max="maxBudget"
          :step="sliderStep"
        />
        <div class="budget-scale">
          <span>{{ money(0) }}</span>
          <span>{{ money(maxBudget) }}</span>
        </div>
        <p class="budget-help">{{ t('restocking.budgetHelp') }}</p>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">
            {{ t('restocking.recommended') }}
            <span class="selected-count">
              ({{ t('restocking.itemsSelected', { selected: selectedItems.length, count: recommended.length }) }})
            </span>
          </h3>
        </div>

        <div v-if="recommended.length === 0" class="empty-state">
          {{ t('restocking.empty') }}
        </div>
        <div v-else class="table-container">
          <table class="restock-table">
            <thead>
              <tr>
                <th class="col-select">{{ t('restocking.table.select') }}</th>
                <th>{{ t('restocking.table.item') }}</th>
                <th>{{ t('restocking.table.trend') }}</th>
                <th class="num">{{ t('restocking.table.forecast') }}</th>
                <th class="num">{{ t('restocking.table.onHand') }}</th>
                <th class="num">{{ t('restocking.table.quantity') }}</th>
                <th class="num">{{ t('restocking.table.unitCost') }}</th>
                <th class="num">{{ t('restocking.table.lineCost') }}</th>
                <th class="num">{{ t('restocking.table.leadTime') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="item in recommended"
                :key="item.item_sku"
                :class="{ unselected: excluded[item.item_sku] }"
              >
                <td class="col-select">
                  <input
                    type="checkbox"
                    :checked="!excluded[item.item_sku]"
                    :aria-label="`${t('restocking.table.select')} ${item.item_name}`"
                    @change="toggleItem(item.item_sku)"
                  />
                </td>
                <td>
                  <strong>{{ item.item_name }}</strong>
                  <div class="sku">
                    {{ item.item_sku }}
                    <span v-if="item.has_backlog" class="backlog-tag">{{ t('restocking.openBacklog') }}</span>
                  </div>
                </td>
                <td>
                  <span :class="['badge', item.trend]">{{ t(`restocking.trend.${item.trend}`) }}</span>
                </td>
                <td class="num">{{ item.forecasted_demand.toLocaleString() }}</td>
                <td class="num">{{ item.stock_on_hand.toLocaleString() }}</td>
                <td class="num"><strong>{{ item.shortfall.toLocaleString() }}</strong></td>
                <td class="num">{{ money(item.unit_cost, 2) }}</td>
                <td class="num"><strong>{{ money(item.shortfall_cost, 2) }}</strong></td>
                <td class="num">{{ t('restocking.days', { count: item.lead_time_days }) }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="order-bar">
          <div class="order-summary">
            {{ money(selectedTotal) }} / {{ money(budget) }}
          </div>
          <button
            type="button"
            class="place-order-btn"
            :disabled="selectedItems.length === 0 || submitting"
            @click="placeOrder"
          >
            {{ submitting ? t('restocking.placing') : t('restocking.placeOrder') }}
          </button>
        </div>

        <div v-if="placedOrder" class="banner success-banner" role="status">
          {{ t('restocking.orderPlaced', { orderNumber: placedOrder.order_number, days: placedOrder.lead_time_days }) }}
          <router-link to="/orders" class="banner-link">{{ t('restocking.viewOrders') }}</router-link>
        </div>
        <div v-if="submitError" class="banner error-banner" role="alert">
          {{ submitError }}
        </div>
      </div>

      <div v-if="covered.length > 0" class="card covered-card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.covered') }}</h3>
        </div>
        <p class="covered-note">{{ t('restocking.coveredNote') }}</p>
        <ul class="covered-list">
          <li v-for="item in covered" :key="item.item_sku">
            {{ item.item_name }} <span class="sku">({{ item.item_sku }})</span>
          </li>
        </ul>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, computed, onMounted } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'
import { formatCurrencyWithDecimals } from '../utils/currency'

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency } = useI18n()

    const loading = ref(true)
    const error = ref(null)
    const candidates = ref([])

    // Budget is held in USD; money() converts for display (JPY in Japanese mode)
    const budget = ref(0)
    // SKUs the user has unticked, e.g. { 'FLT-405': true }
    const excluded = ref({})

    const submitting = ref(false)
    const submitError = ref(null)
    const placedOrder = ref(null)

    // The server returns candidates already ranked by priority
    const needsRestock = computed(() => candidates.value.filter(c => c.shortfall > 0))
    const covered = computed(() => candidates.value.filter(c => c.shortfall === 0))

    // Slider tops out at the cost of restocking everything, rounded up to the next 1,000
    const maxBudget = computed(() => {
      const total = needsRestock.value.reduce((sum, c) => sum + c.shortfall_cost, 0)
      return Math.max(1000, Math.ceil(total / 1000) * 1000)
    })
    const sliderStep = 100

    // Walk the ranked list and take each item that still fits in what is left of the
    // budget. Items that don't fit are skipped (not a stopping point) so cheaper,
    // lower-priority items can still use the remaining money.
    const recommended = computed(() => {
      let left = budget.value
      const picked = []
      for (const item of needsRestock.value) {
        // Small epsilon so an item that costs exactly the remaining budget still fits
        if (item.shortfall_cost <= left + 1e-9) {
          picked.push(item)
          left -= item.shortfall_cost
        }
      }
      return picked
    })

    const selectedItems = computed(() => recommended.value.filter(item => !excluded.value[item.item_sku]))
    const selectedTotal = computed(() => selectedItems.value.reduce((sum, item) => sum + item.shortfall_cost, 0))
    const remaining = computed(() => Math.max(0, budget.value - selectedTotal.value))
    const longestLeadTime = computed(() => {
      return selectedItems.value.reduce((max, item) => Math.max(max, item.lead_time_days), 0)
    })

    const money = (amount, decimals = 0) => {
      return formatCurrencyWithDecimals(amount, currentCurrency.value, decimals)
    }

    const toggleItem = (sku) => {
      // Replace the object so the change is picked up by every computed that reads it
      excluded.value = { ...excluded.value, [sku]: !excluded.value[sku] }
      placedOrder.value = null
    }

    const loadCandidates = async () => {
      try {
        loading.value = true
        error.value = null
        candidates.value = await api.getRestockCandidates()
        // Start the slider part-way so the page opens with a sensible recommendation
        budget.value = Math.round((maxBudget.value * 0.5) / sliderStep) * sliderStep
      } catch (err) {
        error.value = t('restocking.loadError') + ': ' + err.message
        console.error('Load error:', err)
      } finally {
        loading.value = false
      }
    }

    const placeOrder = async () => {
      if (selectedItems.value.length === 0 || submitting.value) return

      submitting.value = true
      submitError.value = null
      placedOrder.value = null
      try {
        placedOrder.value = await api.createRestockOrder({
          budget: budget.value,
          items: selectedItems.value.map(item => ({
            item_sku: item.item_sku,
            quantity: item.shortfall
          }))
        })
      } catch (err) {
        // FastAPI sends a string for our own errors and a list for request validation errors
        const detail = err.response?.data?.detail
        submitError.value = typeof detail === 'string' ? detail : t('restocking.placeError')
        console.error('Place order error:', err)
      } finally {
        submitting.value = false
      }
    }

    onMounted(loadCandidates)

    return {
      t,
      loading,
      error,
      budget,
      maxBudget,
      sliderStep,
      excluded,
      recommended,
      covered,
      selectedItems,
      selectedTotal,
      remaining,
      longestLeadTime,
      submitting,
      submitError,
      placedOrder,
      money,
      toggleItem,
      placeOrder
    }
  }
}
</script>

<style scoped>
.budget-card {
  margin-bottom: 1.5rem;
}

.budget-label {
  display: block;
  margin-bottom: 0.75rem;
  color: var(--text-strong);
  font-size: 1rem;
}

.budget-slider {
  width: 100%;
  accent-color: #3b82f6;
  cursor: pointer;
}

.budget-scale {
  display: flex;
  justify-content: space-between;
  margin-top: 0.25rem;
  color: var(--text-muted);
  font-size: 0.813rem;
}

.budget-help {
  margin: 0.75rem 0 0;
  color: var(--text-muted);
  font-size: 0.875rem;
}

.selected-count {
  color: var(--text-muted);
  font-weight: 400;
  font-size: 0.875rem;
}

.restock-table th.num,
.restock-table td.num {
  text-align: right;
  white-space: nowrap;
}

.col-select {
  width: 64px;
  text-align: center;
}

.restock-table tr.unselected td {
  opacity: 0.45;
}

.sku {
  color: var(--text-muted);
  font-size: 0.813rem;
}

.backlog-tag {
  margin-left: 0.5rem;
  padding: 0.125rem 0.5rem;
  border-radius: 6px;
  background: var(--danger-bg);
  color: var(--danger-text);
  font-size: 0.688rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.025em;
}

.empty-state {
  padding: 2rem 1rem;
  color: var(--text-muted);
  text-align: center;
}

.order-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  margin-top: 1rem;
  padding-top: 1rem;
  border-top: 1px solid var(--border);
}

.order-summary {
  color: var(--text-strong);
  font-size: 1.125rem;
  font-weight: 600;
}

.place-order-btn {
  padding: 0.625rem 1.5rem;
  border: none;
  border-radius: 8px;
  background: var(--btn-primary);
  color: white;
  font-size: 0.938rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.2s ease;
}

.place-order-btn:hover:not(:disabled) {
  background: var(--btn-primary-hover);
}

.place-order-btn:disabled {
  background: var(--border-strong);
  cursor: not-allowed;
}

.banner {
  margin-top: 1rem;
  padding: 0.75rem 1rem;
  border-radius: 8px;
  font-size: 0.875rem;
}

.success-banner {
  background: var(--success-bg);
  color: var(--success-text);
}

.error-banner {
  background: var(--danger-bg);
  color: var(--danger-text);
}

.banner-link {
  margin-left: 0.75rem;
  color: inherit;
  font-weight: 600;
  text-decoration: underline;
}

.covered-card {
  margin-top: 1.5rem;
}

.covered-note {
  margin: 0 0 0.5rem;
  color: var(--text-muted);
  font-size: 0.875rem;
}

.covered-list {
  margin: 0;
  padding-left: 1.25rem;
  color: var(--text-strong);
  font-size: 0.875rem;
}
</style>
