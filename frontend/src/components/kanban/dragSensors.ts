import { PointerSensor, TouchSensor, type PointerSensorOptions, type TouchSensorOptions } from '@dnd-kit/core';
import type { PointerEvent, TouchEvent } from 'react';

/** Mouse and pen start a drag after moving this far, as before touch support (D1). */
export const POINTER_DRAG_DISTANCE_PX = 5;
/** A finger must rest this long on a card before the drag starts; a quicker gesture scrolls or taps (D1). */
export const TOUCH_DRAG_DELAY_MS = 500;
/** How far the finger may drift while pressing before the press is read as a scroll (D1). */
export const TOUCH_DRAG_TOLERANCE_PX = 8;
/** Controls inside a card that keep their own behaviour and never start a touch drag. */
export const NO_DRAG_TARGET_SELECTOR = 'button, a, input, select, textarea, label, [data-no-drag]';

export const pointerSensorOptions: PointerSensorOptions = {
  activationConstraint: { distance: POINTER_DRAG_DISTANCE_PX },
};

export const touchSensorOptions: TouchSensorOptions = {
  activationConstraint: { delay: TOUCH_DRAG_DELAY_MS, tolerance: TOUCH_DRAG_TOLERANCE_PX },
};

/** True for a pointer event that comes from a finger: the touch sensor owns those. */
export function isTouchPointer(event: Pick<globalThis.PointerEvent, 'pointerType'>): boolean {
  return event.pointerType === 'touch';
}

/** True when the touch landed on (or inside) a control that must not start a drag. */
export function isNoDragTarget(target: EventTarget | null): boolean {
  return target instanceof Element && target.closest(NO_DRAG_TARGET_SELECTOR) !== null;
}

/** A touch may start a long-press drag only with a single finger, outside the card's own controls. */
export function shouldActivateTouchDrag(event: Pick<globalThis.TouchEvent, 'touches' | 'target'>): boolean {
  return event.touches.length <= 1 && !isNoDragTarget(event.target);
}

/** Mouse and pen sensor: ignores fingers so a touch drag only ever starts through the long press. */
export class NonTouchPointerSensor extends PointerSensor {
  static activators = PointerSensor.activators.map((activator) => ({
    eventName: activator.eventName,
    handler: (event: PointerEvent, options: PointerSensorOptions) =>
      !isTouchPointer(event.nativeEvent) && activator.handler(event, options),
  }));
}

/** Touch sensor: a long press with one finger, never on a control inside the card. */
export class LongPressTouchSensor extends TouchSensor {
  static activators = TouchSensor.activators.map((activator) => ({
    eventName: activator.eventName,
    handler: (event: TouchEvent, options: TouchSensorOptions) =>
      shouldActivateTouchDrag(event.nativeEvent) && activator.handler(event, options),
  }));
}
