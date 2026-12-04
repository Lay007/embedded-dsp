#ifndef EXP002_TELEMETRY_H
#define EXP002_TELEMETRY_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef struct { char data[3072]; size_t length; bool ok; } json_line;
void telemetry_init(void);
bool telemetry_empty(void);
uint32_t telemetry_drops(void);
int telemetry_command(void);
void json_begin(json_line *line, const char *type);
void json_text(json_line *line, const char *text);
void json_u64(json_line *line, uint64_t value);
void json_field(json_line *line, const char *name, uint64_t value);
void json_string(json_line *line, const char *name, const char *value);
void json_bool(json_line *line, const char *name, bool value);
void json_hex(json_line *line, uint32_t value);
void json_send(json_line *line);
#endif
