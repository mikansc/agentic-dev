import type { PointerEvent, TouchEvent } from 'react';
import { describe, expect, it, vi } from 'vitest';
import {
  isNoDragTarget,
  isTouchPointer,
  LongPressTouchSensor,
  NO_DRAG_TARGET_SELECTOR,
  NonTouchPointerSensor,
  pointerSensorOptions,
  shouldActivateTouchDrag,
  touchSensorOptions,
} from './dragSensors';

/** The activator reads only `nativeEvent`; a structural event keeps jsdom out of the Touch/Pointer constructors. */
function pointerDown(init: { pointerType: string; isPrimary?: boolean; button?: number }) {
  return { nativeEvent: { isPrimary: true, button: 0, ...init } } as unknown as PointerEvent;
}

function touchStart(target: EventTarget | null, touches = 1) {
  return { nativeEvent: { target, touches: { length: touches } } } as unknown as TouchEvent;
}

function element(html: string): Element {
  const host = document.createElement('div');
  host.innerHTML = html;
  return host.firstElementChild as Element;
}

describe('sensor options', () => {
  it('keeps the mouse threshold at 5 px', () => {
    expect(pointerSensorOptions).toEqual({ activationConstraint: { distance: 5 } });
  });

  it('starts a touch drag after a 500 ms press that drifts at most 8 px', () => {
    expect(touchSensorOptions).toEqual({ activationConstraint: { delay: 500, tolerance: 8 } });
  });
});

describe('NonTouchPointerSensor', () => {
  const { eventName, handler } = NonTouchPointerSensor.activators[0]!;

  it('listens to pointerdown, like the stock sensor', () => {
    expect(eventName).toBe('onPointerDown');
  });

  it('refuses a finger', () => {
    const onActivation = vi.fn();

    expect(handler(pointerDown({ pointerType: 'touch' }), { onActivation })).toBe(false);
    expect(onActivation).not.toHaveBeenCalled();
  });

  it.each(['mouse', 'pen'])('activates for %s through the original handler', (pointerType) => {
    const onActivation = vi.fn();

    expect(handler(pointerDown({ pointerType }), { onActivation })).toBe(true);
    expect(onActivation).toHaveBeenCalledTimes(1);
  });

  it('still refuses what the original handler refuses (secondary button)', () => {
    const onActivation = vi.fn();

    expect(handler(pointerDown({ pointerType: 'mouse', button: 2 }), { onActivation })).toBe(false);
    expect(onActivation).not.toHaveBeenCalled();
  });
});

describe('LongPressTouchSensor', () => {
  const { eventName, handler } = LongPressTouchSensor.activators[0]!;

  it('listens to touchstart, like the stock sensor', () => {
    expect(eventName).toBe('onTouchStart');
  });

  it('activates for one finger on the card body through the original handler', () => {
    const onActivation = vi.fn();
    const body = element('<div><h4>Título</h4></div>');

    expect(handler(touchStart(body.firstElementChild), { onActivation })).toBe(true);
    expect(onActivation).toHaveBeenCalledTimes(1);
  });

  it('refuses a multi-touch gesture', () => {
    const onActivation = vi.fn();
    const body = element('<div></div>');

    expect(handler(touchStart(body, 2), { onActivation })).toBe(false);
    expect(onActivation).not.toHaveBeenCalled();
  });

  it.each([
    ['button', '<button aria-label="Mover para outro quadro"><svg></svg></button>'],
    ['link', '<a href="https://example.com">Closes #1</a>'],
    ['checkbox', '<input type="checkbox" />'],
    ['marked element', '<span data-no-drag><b>x</b></span>'],
  ])('refuses a press on a %s', (_name, html) => {
    const onActivation = vi.fn();
    const control = element(html);
    const inner = control.firstElementChild ?? control;

    expect(handler(touchStart(inner), { onActivation })).toBe(false);
    expect(onActivation).not.toHaveBeenCalled();
  });
});

describe('isTouchPointer', () => {
  it.each([
    ['touch', true],
    ['mouse', false],
    ['pen', false],
  ])('reads pointerType %s as %s', (pointerType, expected) => {
    expect(isTouchPointer({ pointerType })).toBe(expected);
  });
});

describe('isNoDragTarget', () => {
  it.each([
    ['button', '<button></button>'],
    ['anchor', '<a href="#"></a>'],
    ['input', '<input />'],
    ['select', '<select></select>'],
    ['textarea', '<textarea></textarea>'],
    ['label', '<label></label>'],
    ['data-no-drag', '<div data-no-drag></div>'],
  ])('matches a %s', (_name, html) => {
    expect(isNoDragTarget(element(html))).toBe(true);
  });

  it('matches an element nested inside a control', () => {
    expect(isNoDragTarget(element('<button><svg><path></path></svg></button>').querySelector('path'))).toBe(true);
  });

  it('does not match plain card content', () => {
    expect(isNoDragTarget(element('<div><p>texto</p></div>').querySelector('p'))).toBe(false);
  });

  it('does not match a missing or non-element target', () => {
    expect(isNoDragTarget(null)).toBe(false);
    expect(isNoDragTarget(document.createTextNode('x'))).toBe(false);
  });

  it('lists the controls the card uses', () => {
    expect(NO_DRAG_TARGET_SELECTOR).toBe('button, a, input, select, textarea, label, [data-no-drag]');
  });
});

describe('shouldActivateTouchDrag', () => {
  const body = element('<div></div>');

  it('accepts one finger on plain content', () => {
    expect(shouldActivateTouchDrag({ touches: { length: 1 } as TouchList, target: body })).toBe(true);
  });

  it('refuses two fingers', () => {
    expect(shouldActivateTouchDrag({ touches: { length: 2 } as TouchList, target: body })).toBe(false);
  });

  it('refuses a control even with one finger', () => {
    expect(shouldActivateTouchDrag({ touches: { length: 1 } as TouchList, target: element('<button></button>') })).toBe(
      false,
    );
  });
});
