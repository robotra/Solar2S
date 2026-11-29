#pragma once
#include <stdint.h>
typedef enum { GPIO_NUM_33 = 33 } gpio_num_t;
typedef enum { ESP_SLEEP_WAKEUP_UNDEFINED, ESP_SLEEP_WAKEUP_EXT0, ESP_SLEEP_WAKEUP_TIMER, ESP_SLEEP_WAKEUP_GPIO } esp_sleep_wakeup_cause_t;
#define SOC_PM_SUPPORT_EXT0_WAKEUP 1
inline int esp_sleep_enable_timer_wakeup(uint64_t) { return 0; }
inline int esp_sleep_enable_ext0_wakeup(gpio_num_t, int) { return 0; }
inline esp_sleep_wakeup_cause_t esp_sleep_get_wakeup_cause() { return ESP_SLEEP_WAKEUP_TIMER; }
inline void esp_deep_sleep_start() {}
