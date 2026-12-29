const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** True when `value` has the canonical 8-4-4-4-12 hexadecimal UUID shape (any version, any case). */
export function isUuid(value: string): boolean {
  return UUID.test(value);
}
