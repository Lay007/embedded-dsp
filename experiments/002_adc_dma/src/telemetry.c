#include "telemetry.h"
#include "stm32f7xx.h"
#include <string.h>

enum { TX_CAPACITY = 8192 };
static char tx[TX_CAPACITY];
static volatile uint32_t head, tail;
static uint32_t dropped;

void telemetry_init(void)
{
    NVIC_SetPriority(USART3_IRQn, 10);
    NVIC_EnableIRQ(USART3_IRQn);
}

void USART3_IRQHandler(void)
{
    if ((USART3->CR1 & USART_CR1_TXEIE) && (USART3->ISR & USART_ISR_TXE)) {
        if (tail != head) {
            USART3->TDR = (uint8_t)tx[tail++ & (TX_CAPACITY - 1)];
        } else {
            USART3->CR1 &= ~USART_CR1_TXEIE;
        }
    }
}

bool telemetry_empty(void) { return head == tail && (USART3->ISR & USART_ISR_TC); }
uint32_t telemetry_drops(void) { return dropped; }
int telemetry_command(void)
{
    return USART3->ISR & USART_ISR_RXNE ? (int)(USART3->RDR & 0xffu) : -1;
}

void json_text(json_line *line, const char *text)
{
    const size_t count = strlen(text);
    if (line->length + count > sizeof(line->data)) {
        line->ok = false;
        return;
    }
    memcpy(line->data + line->length, text, count);
    line->length += count;
}

void json_u64(json_line *line, uint64_t value)
{
    char digits[21];
    size_t count = 0;
    do { digits[count++] = (char)('0' + value % 10u); value /= 10u; } while (value);
    if (line->length + count > sizeof(line->data)) { line->ok = false; return; }
    while (count) { line->data[line->length++] = digits[--count]; }
}

static void key(json_line *line, const char *name)
{
    json_text(line, ",\""); json_text(line, name); json_text(line, "\":");
}

void json_field(json_line *line, const char *name, uint64_t value)
{
    key(line, name); json_u64(line, value);
}

void json_string(json_line *line, const char *name, const char *value)
{
    key(line, name); json_text(line, "\""); json_text(line, value); json_text(line, "\"");
}

void json_bool(json_line *line, const char *name, bool value)
{
    key(line, name); json_text(line, value ? "true" : "false");
}

void json_begin(json_line *line, const char *type)
{
    line->length = 0; line->ok = true;
    json_text(line, "{\"type\":\""); json_text(line, type); json_text(line, "\"");
}

void json_hex(json_line *line, uint32_t value)
{
    static const char digits[] = "0123456789abcdef";
    char encoded[11] = { '"', 0, 0, 0, 0, 0, 0, 0, 0, '"', 0 };
    for (size_t n = 0; n < 8; ++n) { encoded[n + 1] = digits[(value >> (28u - 4u * n)) & 15u]; }
    json_text(line, encoded);
}

void json_send(json_line *line)
{
    json_text(line, "}\n");
    if (!line->ok || line->length > TX_CAPACITY - (head - tail)) {
        ++dropped;
        return;
    }
    const uint32_t next = head + (uint32_t)line->length;
    for (size_t n = 0; n < line->length; ++n) { tx[(head + n) & (TX_CAPACITY - 1)] = line->data[n]; }
    __DMB();
    const uint32_t mask = __get_PRIMASK();
    __disable_irq();
    head = next;
    USART3->CR1 |= USART_CR1_TXEIE;
    __set_PRIMASK(mask);
}
